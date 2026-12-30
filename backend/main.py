"""FOIL.CFD OpenFOAM/PyVista backend."""
from __future__ import annotations
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from case_catalog import get_case, list_cases
from geometry_adapter import GeometryError, MAX_BYTES as MAX_GEOMETRY_BYTES, inspect_mesh_bytes
from hydrofoil_study import (
    build_hydrofoil_case,
    finalize_gci,
    normalize_spec,
    parse_y_plus_log,
    synthetic_gci_response,
)
from gci_structured import build_structured_case
import gci_finite_wing as gfi
import gci_stl as gci_stl
from job_retention import DEFAULT_MAX_JOBS, DEFAULT_TTL_DAYS, prune_jobs
import job_telemetry
from solver_diagnostics import tool_failure

app = FastAPI(title="FOIL.CFD OpenFOAM Backend", version="1.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173", "http://127.0.0.1:5173",
        "http://localhost:4173", "http://127.0.0.1:4173",
        "http://localhost:4174", "http://127.0.0.1:4174",
        "https://swipswaps.github.io",
    ],
    # The local e2e runner picks a free port; allow any loopback port so the
    # browser can reach the OpenFOAM backend without pinning 4173/4174.
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1):\d+$",
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

# Chrome Local Network Access: a public page reaching a loopback backend sends a
# preflight with Access-Control-Request-Private-Network; the server must answer
# with Access-Control-Allow-Private-Network: true or the fetch is blocked even
# after the user grants permission. Starlette CORSMiddleware does not emit it.
from starlette.middleware.base import BaseHTTPMiddleware


class PrivateNetworkAccess(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        response.headers["Access-Control-Allow-Private-Network"] = "true"
        return response


app.add_middleware(PrivateNetworkAccess)

BASE = Path(__file__).resolve().parent
JOBS = BASE / "jobs"
CASES = BASE / "cases"
JOBS.mkdir(exist_ok=True)

REGISTRY: dict[str, dict] = {}
CASE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
SURFACE_LOCK = threading.Lock()
MAX_GEOMETRY_UPLOAD = MAX_GEOMETRY_BYTES


def _env_number(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return float(default)


TELEMETRY_INTERVAL = max(1.0, _env_number("FOIL_TELEMETRY_INTERVAL", 5))
STALL_SECONDS = max(1.0, _env_number("FOIL_STALL_SECONDS", 5))
SYSTEM_INTERVAL = max(5.0, _env_number("FOIL_SYSTEM_INTERVAL", 30))
MAX_CONCURRENT_SOLVES = max(1, int(_env_number("FOIL_MAX_CONCURRENT_SOLVES", 1)))
SOLVE_SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT_SOLVES)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _solver_application(case_dir: Path) -> str:
    """Read the OpenFOAM solver binary from ``controlDict`` (default simpleFoam)."""
    try:
        text = (Path(case_dir) / "system" / "controlDict").read_text(encoding="utf-8")
    except OSError:
        return "simpleFoam"
    match = re.search(r"^\s*application\s+([A-Za-z0-9_]+)\s*;", text, re.MULTILINE)
    return match.group(1) if match else "simpleFoam"


def _persist_job(job_id: str) -> None:
    """Write durable metadata so /api/jobs survives a backend restart."""
    state = REGISTRY.get(job_id)
    if state is None:
        return
    directory = state.get("directory")
    if directory is None:
        return
    meta = {
        key: state.get(key)
        for key in (
            "id", "status", "case_id", "tool", "started_at", "timeout", "error",
            "synthetic", "study", "kind", "mesh_mode", "source", "reference_values",
            "result", "levels",
        )
    }
    try:
        (Path(directory) / "job.json").write_text(
            json.dumps(meta, indent=2) + "\n", encoding="utf-8"
        )
    except OSError:
        pass


def _load_registry() -> None:
    """Rebuild REGISTRY from job.json on startup so saved jobs stay reachable."""
    for meta_path in sorted(JOBS.glob("*/job.json")):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        directory = meta_path.parent
        job_id = str(meta.get("id") or directory.name)
        if not job_id or job_id in REGISTRY:
            continue
        status = meta.get("status") or "unknown"
        if status in ("queued", "running", "submitting"):
            # The solver process does not survive a restart; mark it stopped
            # rather than pretending it is still live.
            status = "failed"
            meta["error"] = (
                meta.get("error")
                or "Backend restarted while this job was running; run it again."
            )
        events = []
        try:
            lines = (directory / "telemetry.jsonl").read_text(
                encoding="utf-8"
            ).splitlines()
            for line in lines[-80:]:
                try:
                    events.append(json.loads(line))
                except ValueError:
                    continue
        except OSError:
            pass
        REGISTRY[job_id] = {
            "id": job_id,
            "status": status,
            "directory": directory,
            "case_id": meta.get("case_id"),
            "tool": meta.get("tool"),
            "synthetic": bool(meta.get("synthetic", False)),
            "study": meta.get("study"),
            "kind": meta.get("kind"),
            "mesh_mode": meta.get("mesh_mode"),
            "source": meta.get("source"),
            "reference_values": meta.get("reference_values"),
            "result": meta.get("result"),
            "levels": meta.get("levels"),
            "progress": None,
            "system": None,
            "events": events,
            "stalled": False,
            "stall_seconds": 0,
            "last_progress_at": None,
            "log_tail": "",
            "started_at": meta.get("started_at"),
            "timeout": meta.get("timeout"),
            "pid": None,
            "error": meta.get("error"),
        }


def _append_event(job_id: str, event: dict) -> None:
    state = REGISTRY.get(job_id)
    if state is None:
        return
    event.setdefault("level", "info")
    event = {"at": _utc_now(), **event}
    directory = state.get("directory")
    if directory is not None:
        try:
            with (Path(directory) / "telemetry.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event) + "\n")
        except OSError:
            pass
    # Progress has its own live field; the message list keeps the
    # status/event/system/application history so it is not flooded by ticks.
    if event.get("kind") != "progress":
        events = state.setdefault("events", [])
        events.append(event)
        state["events"] = events[-80:]
    if event.get("kind") in ("status", "completed", "failed", "timeout"):
        _persist_job(job_id)
    if event.get("kind") in ("stall", "failed", "completed", "timeout") or event.get("level") in (
        "warn", "error"
    ):
        print(f"[telemetry] job={job_id} {json.dumps(event)}", flush=True)


def _prune_jobs() -> None:
    running = {
        jid for jid, meta in list(REGISTRY.items())
        if meta.get("status") in ("queued", "running")
    }
    removed = prune_jobs(
        JOBS,
        keep=int(_env_number("FOIL_MAX_JOBS", DEFAULT_MAX_JOBS)),
        max_age_days=_env_number("FOIL_JOB_TTL_DAYS", DEFAULT_TTL_DAYS),
        exclude=running,
    )
    for jid in removed:
        REGISTRY.pop(jid, None)
    for jid, meta in list(REGISTRY.items()):
        directory = meta.get("directory")
        if directory is not None and not directory.is_dir():
            REGISTRY.pop(jid, None)


_load_registry()
_prune_jobs()


class HydrofoilSpecRequest(BaseModel):
    span_m: float = Field(0.92, ge=0.4, le=2.2)
    chord_m: float = Field(0.14, ge=0.08, le=0.35)
    aoa_deg: float = Field(4.5, ge=-2, le=12)
    speed_ms: float = Field(10.29, ge=1, le=30)
    depth_m: float = Field(0.65, ge=0.15, le=20)
    water_temp_c: float = Field(18, ge=0, le=40)
    salinity_psu: float = Field(35, ge=0, le=45)
    mesh_level: int = Field(2, ge=1, le=3)
    iterations: int = Field(300, ge=20, le=600)


class SolveRequest(BaseModel):
    case_id: str = "naca0012"
    hydrofoil: HydrofoilSpecRequest | None = None


class GciRequest(HydrofoilSpecRequest):
    iterations: int = Field(200, ge=30, le=2000)
    mode: str = Field("snappy3d", pattern="^(snappy3d|structured2d|structuredX3d)$")


async def _read_limited_body(request: Request, limit: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        if not chunk:
            continue
        total += len(chunk)
        if total > limit:
            raise HTTPException(413, f"Geometry exceeds {limit} bytes")
        chunks.append(chunk)
    return b"".join(chunks)


def _parse_multipart_form(content_type: str, body: bytes) -> dict[str, dict]:
    match = re.search(r'boundary=("?)([^";]+)\1', content_type or "")
    if not match:
        raise HTTPException(400, "multipart/form-data boundary is missing")
    boundary = match.group(2).encode("ascii", errors="ignore")
    delimiter = b"--" + boundary
    parts = body.split(delimiter)
    parsed: dict[str, dict] = {}
    for raw in parts[1:]:
        if raw.startswith(b"--"):
            break
        if raw.startswith(b"\r\n"):
            raw = raw[2:]
        if raw.endswith(b"\r\n"):
            raw = raw[:-2]
        separator = raw.find(b"\r\n\r\n")
        if separator < 0:
            continue
        header_text = raw[:separator].decode("utf-8", errors="replace")
        payload = raw[separator + 4:]
        headers: dict[str, str] = {}
        for line in header_text.splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                headers[key.strip().lower()] = value.strip()
        disposition = headers.get("content-disposition", "")
        name_match = re.search(r'name="([^"]*)"', disposition)
        if not name_match:
            continue
        filename_match = re.search(r'filename="([^"]*)"', disposition)
        parsed[name_match.group(1)] = {
            "filename": filename_match.group(1) if filename_match else None,
            "content_type": headers.get("content-type"),
            "data": payload,
        }
    return parsed


def _extract_geometry_form(request: Request, body: bytes) -> tuple[bytes, str, dict[str, str]]:
    content_type = request.headers.get("content-type", "")
    fields: dict[str, str] = {}
    file_data: bytes | None = None
    filename: str | None = None
    if content_type.lower().startswith("multipart/form-data"):
        parts = _parse_multipart_form(content_type, body)
        for name, part in parts.items():
            if part.get("filename") is not None:
                if name == "file" or file_data is None:
                    file_data = part["data"]
                    filename = part["filename"]
            else:
                fields[name] = part["data"].decode("utf-8", errors="replace")
        if file_data is None or filename is None:
            raise HTTPException(400, "multipart field 'file' is required")
    else:
        file_data = body
        filename = request.query_params.get("filename") or "mesh.stl"
        for key, value in request.query_params.items():
            if key != "filename":
                fields[key] = value
        if "spec" in fields:
            try:
                spec_value = json.loads(fields["spec"])
            except ValueError as exc:
                raise HTTPException(400, "spec query parameter must be valid JSON") from exc
            if isinstance(spec_value, dict):
                fields.update({
                    str(key): json.dumps(value) if isinstance(value, (list, dict)) else str(value)
                    for key, value in spec_value.items()
                })
    cleaned_name = Path(str(filename).replace("\\", "/")).name
    if not cleaned_name:
        raise HTTPException(400, "source filename is required")
    return file_data, cleaned_name, fields


@app.post("/api/geometry/inspect")
async def geometry_inspect(request: Request, filename: str = "mesh.stl", units: str = "unknown"):
    """Validate a CAD export before it becomes a CFD case."""
    declared = request.headers.get("content-length")
    if declared:
        try:
            too_large = int(declared) > MAX_GEOMETRY_BYTES
        except ValueError:
            too_large = False
        if too_large:
            raise HTTPException(413, f"Geometry exceeds {MAX_GEOMETRY_BYTES} bytes")
    data = await _read_limited_body(request, MAX_GEOMETRY_UPLOAD)
    try:
        return inspect_mesh_bytes(data, filename=filename, units=units)
    except GeometryError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/geometry/gci")
async def geometry_gci(request: Request):
    """Start an asynchronous 3-level snappyHexMesh GCI for an uploaded STL/OBJ."""
    content_length = request.headers.get("content-length")
    body_limit = MAX_GEOMETRY_UPLOAD + 256 * 1024
    if content_length:
        try:
            if int(content_length) > body_limit:
                raise HTTPException(413, f"Geometry exceeds {MAX_GEOMETRY_UPLOAD} bytes")
        except ValueError:
            pass
    body = await _read_limited_body(request, body_limit)
    source_bytes, filename, fields = _extract_geometry_form(request, body)
    if len(source_bytes) > MAX_GEOMETRY_UPLOAD:
        raise HTTPException(413, f"Geometry exceeds {MAX_GEOMETRY_UPLOAD} bytes")
    units = str(fields.get("units", "")).strip()
    if not units:
        raise HTTPException(400, "units is required (m, cm, mm, in, ft)")
    try:
        source = gci_stl.inspect_source(source_bytes, filename, units)
    except GeometryError as exc:
        raise HTTPException(400, str(exc)) from exc
    spec: dict[str, Any] = {}
    for key in (
        "reference_length_m", "reference_area_m2", "moment_center_m",
        "lift_dir", "drag_dir", "pitch_axis", "speed_ms", "aoa_deg",
        "water_temp_c", "salinity_psu", "iterations", "turbulence", "wall_layers",
        "refinement_box_level", "refinement_box_margin", "surface_features",
    ):
        if key in fields and str(fields[key]).strip() != "":
            spec[key] = str(fields[key]).strip()
    try:
        reference = gci_stl.normalize_reference_values(spec, source)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not SOLVE_SLOTS.acquire(blocking=False):
        raise HTTPException(
            429,
            f"Solver is busy ({MAX_CONCURRENT_SOLVES} concurrent job max); wait for the running job to finish.",
        )
    started = False
    try:
        _prune_jobs()
        job_id = str(uuid.uuid4())
        job_dir = JOBS / job_id
        job_dir.mkdir(parents=True, exist_ok=False)
        (job_dir / "source").mkdir(exist_ok=True)
        extension = source["format"]
        stored_relative = f"source/body.{extension}"
        stored = job_dir / stored_relative
        stored.write_bytes(source_bytes)
        stored_sha = hashlib.sha256(stored.read_bytes()).hexdigest()
        if stored_sha != source["sha256"]:
            raise HTTPException(500, "Stored geometry SHA-256 mismatch")
        source_record = {
            **source,
            "stored_path": stored_relative,
            "stored_sha256": stored_sha,
        }
        REGISTRY[job_id] = {
            "id": job_id,
            "status": "queued",
            "directory": job_dir,
            "case_id": None,
            "tool": None,
            "synthetic": False,
            "study": None,
            "kind": "geometry-gci",
            "mesh_mode": "snappyStl3d",
            "source": source_record,
            "reference_values": reference,
            "result": None,
            "levels": [],
            "progress": None,
            "system": None,
            "events": [],
            "stalled": False,
            "stall_seconds": 0,
            "last_progress_at": None,
            "log_tail": "",
            "started_at": None,
            "timeout": None,
            "pid": None,
            "error": None,
        }
        _persist_job(job_id)
        threading.Thread(
            target=_run_stl_gci_job,
            args=(job_id, job_dir, source_bytes, filename, units, spec),
            daemon=True,
        ).start()
        started = True
        return {
            "job_id": job_id,
            "status": "queued",
            "kind": "geometry-gci",
            "mesh_mode": "snappyStl3d",
            "source": source_record,
            "reference_values": reference,
            "links": {"job": f"/api/jobs/{job_id}", "result": f"/api/jobs/{job_id}"},
        }
    finally:
        if not started:
            SOLVE_SLOTS.release()


@app.get("/api/health")
def health():
    return {
        "status": "online",
        "backend": "OpenFOAM/PyVista",
        "solver_available": shutil.which("simpleFoam") is not None,
        "blockMesh_available": shutil.which("blockMesh") is not None,
        "snappyHexMesh_available": shutil.which("snappyHexMesh") is not None,
        "checkMesh_available": shutil.which("checkMesh") is not None,
        "vtk_data_available": True,
    }


@app.get("/api/cases")
def cases():
    """List bundled cases with honest kind, provenance, and verification flags."""
    return {"cases": list_cases()}


def _run_tool(
    args: list[str],
    timeout: int,
    log_path: Path | None = None,
    on_start=None,
) -> tuple[int, str, str]:
    """Run a tool, streaming stdout/stderr to ``log_path`` when given.

    Streaming matters: the stall monitor and the UI read the live log instead of
    waiting for the process to exit. ``on_start`` receives the pid so the system
    message can report the running solver.
    """
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("w", encoding="utf-8") as fh:
            proc = subprocess.Popen(args, stdout=fh, stderr=subprocess.STDOUT, text=True)
            if on_start is not None:
                try:
                    on_start(proc.pid)
                except Exception:
                    pass
            try:
                rc = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                rc = 124
        text = log_path.read_text(encoding="utf-8", errors="replace")
        if rc == 124:
            text += f"\n[timed out after {timeout}s]\n"
        return rc, text, ""
    proc = subprocess.Popen(
        args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    if on_start is not None:
        try:
            on_start(proc.pid)
        except Exception:
            pass
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        return 124, (out or "") + f"\n[timed out after {timeout}s]\n", err or ""
    return proc.returncode, out or "", err or ""


def _monitor_job(job_id: str, case_dir: Path, stop: threading.Event) -> None:
    """Emit status/progress/event/system/application messages; never silent."""
    last_sig = None
    last_change = time.time()
    last_stall = 0.0
    last_system = 0.0
    last_tool = None
    while not stop.wait(TELEMETRY_INTERVAL):
        state = REGISTRY.get(job_id)
        if not state or state.get("status") != "running":
            continue
        tool = state.get("tool") or ""
        snap = job_telemetry.snapshot(case_dir, tool)
        progress = job_telemetry.parse_progress(case_dir, tool)
        if progress.get("time") is None:
            progress["time"] = snap.get("time")
        progress.update({
            "tool": tool,
            "cd": snap.get("cd"),
            "cl": snap.get("cl"),
            "force_rows": snap.get("force_rows"),
            "log_bytes": snap.get("log_bytes"),
            "newest_time_dir": snap.get("newest_time_dir"),
        })
        if tool and tool != last_tool:
            last_tool = tool
            _append_event(job_id, {
                "kind": "event", "level": "info", "phase": tool, "status": "start",
                "message": f"{tool} started",
            })
        system = job_telemetry.system_info(
            case_dir, state.get("started_at"), state.get("timeout"), state.get("pid"), tool
        )
        sig = job_telemetry.signature(progress)
        now = time.time()
        if last_sig is None or sig != last_sig:
            last_sig = sig
            last_change = now
            state["progress"] = progress
            state["system"] = system
            state["last_progress_at"] = now
            state["stalled"] = False
            state["stall_seconds"] = 0
            state["log_tail"] = snap.get("log_tail", "")
            application = job_telemetry.application_messages(case_dir, tool)
            progress["application"] = application[-8:]
            state["progress"] = progress
            _append_event(job_id, {
                "kind": "progress",
                "level": "info",
                "tool": tool,
                "message": job_telemetry.progress_message(progress),
                "time": progress.get("time"),
                "cd": progress.get("cd"),
                "cl": progress.get("cl"),
                "force_rows": progress.get("force_rows"),
                "log_bytes": progress.get("log_bytes"),
                "log_age_s": system.get("log_age_s"),
                "residuals": progress.get("residuals"),
                "continuity": progress.get("continuity"),
                "execution_time": progress.get("execution_time"),
                "application": application[-6:],
            })
        else:
            idle = now - last_change
            if idle >= STALL_SECONDS and now - last_stall >= STALL_SECONDS:
                last_stall = now
                stalled_state = {
                    **snap,
                    "tool": tool,
                    "application": job_telemetry.application_messages(case_dir, tool),
                    "system": system,
                    "log_tail": snap.get("log_tail", ""),
                    "stall_threshold_s": STALL_SECONDS,
                }
                event = job_telemetry.stall_event(stalled_state, idle)
                state["stalled"] = True
                state["stall_seconds"] = event["idle_s"]
                state["system"] = system
                state["log_tail"] = event.get("log_tail", "")
                _append_event(job_id, event)
        if now - last_system >= SYSTEM_INTERVAL:
            last_system = now
            state["system"] = system
            _append_event(job_id, {
                "kind": "system", "level": "info",
                "message": job_telemetry.system_message(system),
                "system": system,
            })


def _run_solver(job_id: str, case_dir: Path) -> None:
    state = REGISTRY[job_id]
    state["status"] = "running"
    state["started_at"] = time.time()
    _append_event(job_id, {
        "kind": "status", "level": "info", "status": "running",
        "message": f"solve started for {state.get('case_id')}",
    })
    log = []
    failure = ""
    synthetic = False
    external = (case_dir / "system" / "snappyHexMeshDict").is_file()
    stop = threading.Event()
    monitor = threading.Thread(target=_monitor_job, args=(job_id, case_dir, stop), daemon=True)
    monitor.start()

    def on_start(pid: int) -> None:
        state["pid"] = pid

    def run_tool(tool: str, args: list[str], timeout: int, log_name: str):
        state["tool"] = tool
        state["timeout"] = timeout
        started = time.time()
        rc, out, err = _run_tool(args, timeout, log_path=case_dir / log_name, on_start=on_start)
        state["pid"] = None
        elapsed = round(time.time() - started)
        if rc == 124:
            message = f"{tool} timed out after {timeout}s"
            _append_event(job_id, {
                "kind": "timeout", "level": "error", "tool": tool,
                "timeout_s": timeout, "elapsed_s": elapsed, "message": message,
                "application": job_telemetry.application_messages(case_dir, tool),
                "system": job_telemetry.system_info(
                    case_dir, state.get("started_at"), timeout, None, tool
                ),
            })
        else:
            _append_event(job_id, {
                "kind": "event", "level": "ok" if rc == 0 else "error",
                "phase": tool, "status": "finished", "rc": rc, "elapsed_s": elapsed,
                "message": f"{tool} finished rc={rc} in {elapsed}s",
            })
        return rc, out, err

    try:
        if shutil.which("blockMesh"):
            rc, out, err = run_tool(
                "blockMesh",
                ["blockMesh", "-case", str(case_dir)],
                int(_env_number("FOIL_BLOCKMESH_TIMEOUT", 180)),
                "log.blockMesh",
            )
            log.append(f"--- blockMesh (rc={rc}) ---\n{out[-4000:]}\n{err}")
            if rc != 0:
                failure = tool_failure("blockMesh", rc, out, err)

        if not failure and external:
            if shutil.which("snappyHexMesh"):
                rc, out, err = run_tool(
                    "snappyHexMesh",
                    ["snappyHexMesh", "-case", str(case_dir), "-overwrite"],
                    int(_env_number("FOIL_SNAPPY_TIMEOUT", 900)),
                    "log.snappyHexMesh",
                )
                log.append(f"--- snappyHexMesh (rc={rc}) ---\n{out[-4000:]}\n{err}")
                if rc != 0:
                    failure = tool_failure("snappyHexMesh", rc, out, err)
            elif shutil.which("blockMesh") or shutil.which("simpleFoam"):
                failure = (
                    "external-aero case needs snappyHexMesh, which is not on PATH"
                )
            else:
                _append_event(job_id, {
                    "kind": "event", "level": "warn",
                    "message": "OpenFOAM tools not on PATH; synthetic preview only",
                })

        if not failure and external and shutil.which("checkMesh"):
            rc, out, err = run_tool(
                "checkMesh",
                ["checkMesh", "-case", str(case_dir)],
                int(_env_number("FOIL_CHECKMESH_TIMEOUT", 180)),
                "log.checkMesh",
            )
            log.append(f"--- checkMesh (rc={rc}) ---\n{out[-4000:]}\n{err}")
            if rc != 0:
                failure = tool_failure("checkMesh", rc, out, err)

        solver = _solver_application(case_dir)
        if not failure and shutil.which(solver):
            rc, out, err = run_tool(
                solver,
                [solver, "-case", str(case_dir)],
                int(_env_number("FOIL_SOLVER_TIMEOUT", 900)),
                f"log.{solver}",
            )
            log.append(f"--- {solver} (rc={rc}) ---\n{out[-4000:]}\n{err}")
            if rc != 0:
                failure = tool_failure(solver, rc, out, err)
        elif not failure:
            synthetic = True
            _append_event(job_id, {
                "kind": "event", "level": "warn",
                "message": f"{solver} not on PATH; synthetic preview only",
            })

        (case_dir / "case.foam").write_text("FOAM 4.1")

        state["synthetic"] = synthetic
        if failure:
            state["status"] = "failed"
            state["error"] = failure
            _append_event(job_id, {
                "kind": "failed", "level": "error", "tool": state.get("tool"),
                "error": failure[:2000],
                "message": failure.splitlines()[0][:240],
            })
        else:
            state["status"] = "completed"
            _append_event(job_id, {
                "kind": "completed", "level": "ok", "tool": state.get("tool"),
                "message": "solve completed",
            })
    except Exception as exc:
        state["status"] = "failed"
        state["error"] = str(exc)
        (case_dir / "solver.log").write_text("\n".join(log) + f"\nERROR: {exc}")
        _append_event(job_id, {
            "kind": "failed", "level": "error", "tool": state.get("tool"),
            "error": str(exc)[:2000], "message": str(exc)[:240],
        })
    finally:
        stop.set()
        monitor.join(timeout=5)
        SOLVE_SLOTS.release()


def _geometry_provenance(source: dict) -> dict:
    """Mark uploaded geometry verified only when it matches recorded evidence."""
    evidence_paths = [
        BASE / "evidence" / "gci-stl-benchmark.json",
        Path("docs/evidence/gci-stl-benchmark.json"),
        BASE.parent / "docs" / "evidence" / "gci-stl-benchmark.json",
    ]
    for path in evidence_paths:
        try:
            if not path.is_file():
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        recorded = (data.get("source") or {}).get("sha256")
        if recorded and recorded == source.get("sha256") and data.get("synthetic") is False:
            return {
                "source_sha256": source.get("sha256"),
                "verified": True,
                "label": "verified benchmark fixture",
                "evidence_file": "docs/evidence/gci-stl-benchmark.json",
            }
    return {
        "source_sha256": source.get("sha256"),
        "verified": False,
        "label": "screening / unverified geometry",
        "evidence_file": None,
    }


def _stl_synthetic_response(source: dict, reference: dict) -> dict:
    return {
        "status": "inconclusive",
        "synthetic": True,
        "mesh_mode": "snappyStl3d",
        "method": "synthetic-preview (arbitrary STL/OBJ snappy)",
        "note": (
            "OpenFOAM tools are not on PATH in this backend; this is a labelled synthetic "
            "preview of the arbitrary STL/OBJ GCI response shape, not mesh-convergence evidence."
        ),
        "source": source,
        "reference_values": reference,
        "domain_volume_m3": None,
        "h_basis": "actual_checkMesh_cells_and_blockMesh_domain_volume",
        "levels": [],
        "gci": {
            "cd": {"status": "inconclusive", "warning": "synthetic preview only"},
            "cl": {"status": "inconclusive", "warning": "synthetic preview only"},
        },
        "limitations": [
            "Synthetic preview only; OpenFOAM tools are not on PATH.",
            "No evidence file was written and this is not a convergence claim.",
        ],
        "provenance": _geometry_provenance(source),
    }


def _stl_gate_failures(levels: list[dict], result: dict) -> list[str]:
    failures: list[str] = []
    ordered = sorted(levels, key=lambda row: row.get("h_m", 0.0))
    if len(ordered) == 3:
        h1, h2, h3 = (float(row["h_m"]) for row in ordered)
        r21 = h2 / h1 if h1 else 0.0
        r32 = h3 / h2 if h2 else 0.0
        result["h_ratios"] = {
            "ok": r21 >= 1.3 and r32 >= 1.3,
            "r21": r21,
            "r32": r32,
            "h_fine_m": h1,
            "h_medium_m": h2,
            "h_coarse_m": h3,
        }
        if r21 < 1.3 or r32 < 1.3:
            failures.append(f"h ratios below 1.3: r21={r21:.3f} r32={r32:.3f}")
    else:
        failures.append(f"expected three processed levels, got {len(ordered)}")
    if result.get("gci", {}).get("cd", {}).get("status") != "ok":
        failures.append("Cd GCI not ok")
    if result.get("gci", {}).get("cl", {}).get("status") != "ok":
        failures.append("Cl GCI not ok")
    for row in levels:
        y_plus = row.get("y_plus") or {}
        if not y_plus:
            failures.append(f"level {row.get('level')} missing y+")
        elif float(y_plus.get("body_max", 0)) > 300:
            failures.append(
                f"level {row.get('level')} wall y+ max {y_plus.get('body_max'):.1f} > 300 "
                "(unlayered faces; record exception, not a pass)"
            )
        drift = row.get("coefficient_drift") or {}
        for key in ("cd_drift_percent", "cl_drift_percent"):
            if key in drift and float(drift[key]) >= 0.5:
                failures.append(f"level {row.get('level')} {key}={float(drift[key]):.3f}% >= 0.5%")
        residuals = row.get("residuals") or {}
        for field_name in ("Ux", "Uy", "Uz", "p", "k"):
            info = residuals.get(field_name)
            orders = info.get("orders_decrease") if isinstance(info, dict) else None
            if orders is not None and orders < 3.0:
                failures.append(
                    f"level {row.get('level')} {field_name} residual reduction {orders:.2f} orders < 3"
                )
    return failures


def _run_stl_gci_job(
    job_id: str,
    job_dir: Path,
    source_bytes: bytes,
    filename: str,
    units: str,
    spec: dict,
) -> None:
    state = REGISTRY[job_id]
    state["status"] = "running"
    state["started_at"] = time.time()
    source = state.get("source") or {}
    source_sha = source.get("sha256", "")
    reference = state.get("reference_values") or {}
    _append_event(job_id, {
        "kind": "status", "level": "info", "status": "running",
        "source_sha256": source_sha, "source_filename": source.get("filename"),
        "message": f"geometry GCI started (sha256={source_sha[:12]}, {source.get('format')})",
    })
    _persist_job(job_id)

    def emit_tool(level: int, tool: str, phase: str, message: str, **extra) -> None:
        _append_event(job_id, {
            "kind": "progress", "level": "info", "gci_level": level, "tool": tool,
            "phase": phase, "source_sha256": source_sha, "message": message, **extra,
        })
        state["progress"] = {
            "level": level, "tool": tool, "phase": phase,
            "source_sha256": source_sha, "message": message, **extra,
        }

    try:
        tools = ["blockMesh", "snappyHexMesh", "checkMesh", "simpleFoam"]
        missing = [tool for tool in tools if shutil.which(tool) is None]
        if missing:
            result = _stl_synthetic_response(source, reference)
            state["synthetic"] = True
            state["result"] = result
            state["status"] = "completed"
            (job_dir / "gci.json").write_text(
                json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
            _append_event(job_id, {
                "kind": "completed", "level": "ok", "source_sha256": source_sha,
                "message": "geometry GCI synthetic preview only (OpenFOAM tools missing)",
            })
            return

        iterations = int(reference["iterations"])
        total_timeout = int(_env_number("FOIL_STL_TOTAL_TIMEOUT", 5400))
        started = time.time()
        levels: list[dict] = []
        domain_volume = 0.0
        from forces_reader import (
            summarize_force_coefficients,
            summarize_forces,
            find_latest_coefficient_file,
        )
        from gci_stl import parse_checkmesh_log, parse_boundary_patches, validate_wall_patch

        def run_tool(level: int, tool: str, args: list[str], timeout: int, log_name: str) -> None:
            if time.time() - started > total_timeout:
                raise TimeoutError(
                    f"geometry GCI total timeout of {total_timeout}s exceeded before level {level} {tool}"
                )
            log_path = job_dir / f"level-{level}" / log_name
            state["tool"] = f"level-{level}:{tool}"
            state["timeout"] = timeout
            state["pid"] = None
            emit_tool(level, tool, "start", f"level {level} {tool} started", log=str(log_path))
            tool_started = time.time()

            def on_start(pid: int) -> None:
                state["pid"] = pid

            rc, out, err = _run_tool(args, timeout, log_path=log_path, on_start=on_start)
            state["pid"] = None
            elapsed = round(time.time() - tool_started, 1)
            if rc == 124:
                _append_event(job_id, {
                    "kind": "timeout", "level": "error", "tool": tool, "gci_level": level,
                    "source_sha256": source_sha, "timeout_s": timeout, "elapsed_s": elapsed,
                    "log": str(log_path), "message": f"level {level} {tool} timed out after {timeout}s",
                })
                raise TimeoutError(
                    f"level {level} {tool} timed out after {timeout}s; log {log_path}"
                )
            if rc != 0:
                _append_event(job_id, {
                    "kind": "event", "level": "error", "phase": tool, "status": "failed",
                    "gci_level": level, "source_sha256": source_sha, "rc": rc,
                    "elapsed_s": elapsed, "log": str(log_path),
                    "message": f"level {level} {tool} failed rc={rc}; log {log_path}",
                })
                raise RuntimeError(f"level {level} {tool} failed rc={rc}; log {log_path}")
            emit_tool(level, tool, "finished", f"level {level} {tool} finished rc=0",
                      rc=0, elapsed_s=elapsed, log=str(log_path))

        for level in (1, 2, 3):
            case_dir = job_dir / f"level-{level}"
            manifest = gci_stl.build_stl_gci_case(
                case_dir,
                source_bytes,
                filename,
                units,
                spec,
                level=level,
                iterations=iterations,
                turbulence=reference.get("turbulence", "kOmegaSST"),
                wall_layers=bool(reference.get("wall_layers", False)),
            )
            domain_volume = float(manifest["domain_volume_m3"])
            emit_tool(level, "build", "finished", f"level {level} case generated",
                      case_dir=str(case_dir), planned_cells=manifest["planned_cells"])
            level_started = time.time()
            run_tool(
                level, "blockMesh", ["blockMesh", "-case", str(case_dir)],
                int(_env_number("FOIL_STL_BLOCKMESH_TIMEOUT", _env_number("FOIL_BLOCKMESH_TIMEOUT", 180))),
                "log.blockMesh",
            )
            if (case_dir / "system" / "surfaceFeatureExtractDict").is_file():
                run_tool(
                    level, "surfaceFeatureExtract",
                    ["surfaceFeatureExtract", "-case", str(case_dir)],
                    int(_env_number("FOIL_STL_FEATURE_TIMEOUT", 120)),
                    "log.surfaceFeatureExtract",
                )
            run_tool(
                level, "snappyHexMesh",
                ["snappyHexMesh", "-case", str(case_dir), "-overwrite"],
                int(_env_number("FOIL_STL_SNAPPY_TIMEOUT", _env_number("FOIL_SNAPPY_TIMEOUT", 1200))),
                "log.snappyHexMesh",
            )
            run_tool(
                level, "checkMesh",
                ["checkMesh", "-case", str(case_dir)],
                int(_env_number("FOIL_STL_CHECKMESH_TIMEOUT", _env_number("FOIL_CHECKMESH_TIMEOUT", 300))),
                "log.checkMesh",
            )
            check_text = (case_dir / "log.checkMesh").read_text(encoding="utf-8", errors="replace")
            check = parse_checkmesh_log(check_text)
            if not check["mesh_ok"] or check["cells"] <= 0:
                raise RuntimeError(
                    f"level {level} checkMesh gate failed: mesh_ok={check['mesh_ok']} "
                    f"cells={check['cells']} failed_checks={check['failed_mesh_checks']}"
                )
            check_all = None
            if shutil.which("checkMesh"):
                run_tool(
                    level, "checkMeshAll",
                    ["checkMesh", "-case", str(case_dir), "-allGeometry", "-allTopology"],
                    int(_env_number("FOIL_STL_CHECKMESH_TIMEOUT", _env_number("FOIL_CHECKMESH_TIMEOUT", 300))),
                    "log.checkMeshAll",
                )
                check_all = parse_checkmesh_log(
                    (case_dir / "log.checkMeshAll").read_text(encoding="utf-8", errors="replace")
                )
            boundary_text = (case_dir / "constant" / "polyMesh" / "boundary").read_text(
                encoding="utf-8", errors="replace"
            )
            patches = parse_boundary_patches(boundary_text)
            wall_patch = validate_wall_patch(patches, manifest.get("wall_patch", "body"))
            run_tool(
                level, "simpleFoam",
                ["simpleFoam", "-case", str(case_dir)],
                int(_env_number("FOIL_STL_SOLVER_TIMEOUT", _env_number("FOIL_GCI_SOLVER_TIMEOUT", 1800))),
                "log.simpleFoam",
            )
            time_dirs = [p.name for p in case_dir.iterdir() if p.is_dir() and p.name.isdigit()]
            last_time = max(time_dirs, key=lambda value: float(value)) if time_dirs else str(iterations)
            log_path = case_dir / "log.yPlus"
            emit_tool(level, "yPlus", "start", f"level {level} yPlus started", log=str(log_path))
            yp_rc, _yp_out, _yp_err = _run_tool(
                ["simpleFoam", "-case", str(case_dir), "-postProcess", "-time", last_time, "-func", "yPlus"],
                int(_env_number("FOIL_STL_YPLUS_TIMEOUT", _env_number("FOIL_YPLUS_TIMEOUT", 120))),
                log_path=log_path,
            )
            y_plus = (
                parse_y_plus_log(
                    log_path.read_text(encoding="utf-8", errors="replace"), patch=wall_patch
                )
                if yp_rc == 0
                else None
            )
            emit_tool(level, "yPlus", "finished", f"level {level} yPlus finished rc={yp_rc}",
                      rc=yp_rc, y_plus=y_plus)
            coefficients = summarize_force_coefficients(case_dir) or {}
            cd = coefficients.get("Cd")
            cl = coefficients.get("Cl")
            coefficient_source = "forceCoeffs"
            if cd is None or cl is None:
                forces = summarize_forces(
                    case_dir,
                    reference_area_m2=reference["reference_area_m2"],
                    speed_ms=reference["speed_ms"],
                    density_kg_m3=reference["rho_kg_m3"],
                ) or {}
                cd = forces.get("drag_coefficient")
                cl = forces.get("lift_coefficient")
                coefficient_source = "forces"
            if cd is None or cl is None:
                raise RuntimeError(f"level {level} produced no force coefficients")
            coefficient_path = find_latest_coefficient_file(case_dir)
            drift = (
                gci_stl.coefficient_drift(coefficient_path)
                if coefficient_path is not None
                else {}
            )
            residuals = gci_stl.parse_residual_history(
                (case_dir / "log.simpleFoam").read_text(encoding="utf-8", errors="replace")
            )
            h_m = (domain_volume / float(check["cells"])) ** (1.0 / 3.0)
            log_hashes = {
                name: hashlib.sha256((case_dir / name).read_bytes()).hexdigest()
                for name in (
                    "log.blockMesh", "log.surfaceFeatureExtract", "log.snappyHexMesh",
                    "log.checkMesh", "log.checkMeshAll", "log.simpleFoam", "log.yPlus",
                )
                if (case_dir / name).is_file()
            }
            row = {
                "level": level,
                "cells": check["cells"],
                "h_m": h_m,
                "h_basis": "actual_checkMesh_cells_and_blockMesh_domain_volume",
                "domain_volume_m3": domain_volume,
                "cd": float(cd),
                "cl": float(cl),
                "coefficient_source": coefficient_source,
                "mesh_ok": check["mesh_ok"],
                "checkmesh": check,
                "checkmesh_all_advisory": check_all,
                "boundary_patches": patches,
                "wall_patch": wall_patch,
                "patches": sorted(patches),
                "iterations": iterations,
                "elapsed_s": round(time.time() - level_started, 1),
                "y_plus": y_plus,
                "residuals": residuals,
                "coefficient_drift": drift,
                "log_hashes": log_hashes,
                "source_sha256": source_sha,
            }
            levels.append(row)
            state["levels"] = list(levels)
            (case_dir / "gci-level.json").write_text(
                json.dumps(row, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
            emit_tool(
                level, "level", "finished",
                f"level {level} finished cells={check['cells']} cd={float(cd):.5g} cl={float(cl):.5g}",
                cells=check["cells"], h_m=h_m, cd=float(cd), cl=float(cl),
                y_plus=y_plus,
            )
            _persist_job(job_id)

        result = gci_stl.finalize_stl_gci(
            source,
            reference,
            levels,
            synthetic=False,
            method=(
                "OpenFOAM snappyHexMesh + simpleFoam arbitrary STL/OBJ GCI"
                + (" (laminar)" if reference.get("turbulence") == "laminar" else
                   f" ({reference.get('turbulence', 'RANS')})")
            ),
            note=(
                "Geometry-driven snappyHexMesh family: fixed outer domain from source bounds, "
                f"background block-count refinement with r={gci_stl.R}, body-box refinement level "
                f"{reference.get('refinement_box_level', 0)}, surface refinement fixed at "
                f"{list(gci_stl.SURFACE_REFINEMENT_LEVELS)}, feature snapping="
                f"{reference.get('surface_features', True)}. Primary mesh gate is standard "
                "checkMesh Mesh OK; -allGeometry/-allTopology concave cells are recorded as advisory."
            ),
            iterations=iterations,
            domain_volume_m3=domain_volume,
            limitations=[
                "Mesh gate uses standard checkMesh Mesh OK; -allGeometry/-allTopology concave counts are "
                "recorded as advisory (split-hex snappy transition/snap cells commonly flag there).",
                "Wall layers are off by default; wall-function y+ may exceed 300 unless wall_layers is enabled "
                "or a finer near-wall mesh is used.",
                "Uploaded geometry is screening-only unless its SHA-256 matches a recorded benchmark evidence file.",
            ],
        )
        result["source"] = {**source, "stored_sha256": source_sha}
        result["reference_values"] = reference
        result["openfoam_version"] = gci_stl.OPENFOAM_VERSION
        result["openfoam_image"] = gci_stl.OPENFOAM_IMAGE
        result["provenance"] = _geometry_provenance(source)
        failures = _stl_gate_failures(levels, result)
        result["gate_failures"] = failures
        if failures:
            result["status"] = "inconclusive"
        state["result"] = result
        state["synthetic"] = False
        state["status"] = "completed"
        (job_dir / "gci.json").write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        _append_event(job_id, {
            "kind": "completed", "level": "ok", "source_sha256": source_sha,
            "result_status": result["status"],
            "message": f"geometry GCI finished: {result['status']}",
        })
    except Exception as exc:
        state["status"] = "failed"
        state["error"] = str(exc)
        result = {
            "status": "failed",
            "synthetic": False,
            "mesh_mode": "snappyStl3d",
            "error": str(exc),
            "source": state.get("source"),
            "reference_values": state.get("reference_values"),
            "levels": state.get("levels") or [],
            "provenance": _geometry_provenance(state.get("source") or {}),
        }
        state["result"] = result
        try:
            (job_dir / "gci.json").write_text(
                json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        except OSError:
            pass
        _append_event(job_id, {
            "kind": "failed", "level": "error", "source_sha256": source_sha,
            "error": str(exc)[:2000], "message": str(exc)[:240],
        })
    finally:
        state["pid"] = None
        try:
            _persist_job(job_id)
        finally:
            SOLVE_SLOTS.release()


@app.post("/api/solve")
def solve(req: SolveRequest):
    if not SOLVE_SLOTS.acquire(blocking=False):
        raise HTTPException(
            429,
            f"Solver is busy ({MAX_CONCURRENT_SOLVES} concurrent job max); wait for the running job to finish.",
        )
    started = False
    try:
        _prune_jobs()
        if not CASE_ID_RE.fullmatch(req.case_id):
            raise HTTPException(400, "Invalid case_id")
        job_id = str(uuid.uuid4())
        job_dir = JOBS / job_id
        src = (CASES / req.case_id).resolve()
        if src.parent != CASES.resolve():
            raise HTTPException(400, "Invalid case_id")
        study_meta = None
        if req.case_id == "hydrofoil" and req.hydrofoil is not None:
            try:
                study_meta = build_hydrofoil_case(
                    job_dir,
                    req.hydrofoil.model_dump(),
                    CASES / "hydrofoil",
                )
            except (ValueError, OSError) as exc:
                raise HTTPException(400, f"Invalid hydrofoil request: {exc}") from exc
        elif src.exists():
            shutil.copytree(src, job_dir)
        else:
            job_dir.mkdir(parents=True, exist_ok=True)
            (job_dir / "case.foam").write_text("FOAM 4.1")

        REGISTRY[job_id] = {
            "id": job_id,
            "status": "queued",
            "directory": job_dir,
            "case_id": req.case_id,
            "tool": None,
            "synthetic": False,
            "study": study_meta,
            "progress": None,
            "system": None,
            "events": [],
            "stalled": False,
            "stall_seconds": 0,
            "last_progress_at": None,
            "log_tail": "",
            "started_at": None,
            "timeout": None,
            "pid": None,
        }
        _persist_job(job_id)
        threading.Thread(target=_run_solver, args=(job_id, job_dir), daemon=True).start()
        started = True
        return {
            "job_id": job_id,
            "status": "queued",
            "case": get_case(req.case_id),
        }
    finally:
        if not started:
            SOLVE_SLOTS.release()


def _structured_gci(req: GciRequest, spec_values: dict) -> dict:
    tools = ["blockMesh", "transformPoints", "extrudeMesh", "checkMesh", "simpleFoam"]
    if not all(shutil.which(tool) for tool in tools):
        result = synthetic_gci_response(spec_values)
        result["mesh_mode"] = "structured2d"
        result["method"] = "synthetic-preview (structured 2D)"
        result["note"] = (
            "OpenFOAM tools are not on PATH in this backend; this is a synthetic preview of the "
            "structured 2D section GCI response shape, not mesh-convergence evidence."
        )
        return result
    if not SOLVE_SLOTS.acquire(blocking=False):
        raise HTTPException(
            429,
            f"Solver is busy ({MAX_CONCURRENT_SOLVES} concurrent job max); wait before running a structured GCI study.",
        )
    root = JOBS / f"gci2d-{uuid.uuid4()}"
    try:
        root.mkdir(parents=True, exist_ok=False)
        iterations = int(req.iterations)
        solver_timeout = int(_env_number("FOIL_GCI_SOLVER_TIMEOUT", 1800))
        levels = []
        verification_meta = None
        from forces_reader import summarize_force_coefficients
        for level in (1, 2, 3):
            case_dir = root / f"level-{level}"
            meta = build_structured_case(case_dir, spec_values, level=level, iterations=iterations)
            verification_meta = meta
            started = time.time()
            steps = [
                (["blockMesh", "-case", str(case_dir)], "log.blockMesh", 180),
                (["transformPoints", "-case", str(case_dir), "-scale", "(1 0 1)"], "log.transform", 120),
                (["extrudeMesh", "-case", str(case_dir)], "log.extrude", 120),
            ]
            for command, log_name, limit in steps:
                rc, _, _ = _run_tool(command, limit, log_path=case_dir / log_name)
                if rc != 0:
                    raise HTTPException(500, f"Structured GCI level {level} {command[0]} failed rc={rc}; log {case_dir / log_name}")
            check_rc, _, _ = _run_tool(
                ["checkMesh", "-case", str(case_dir)],
                int(_env_number("FOIL_CHECKMESH_TIMEOUT", 180)),
                log_path=case_dir / "log.checkMesh",
            )
            check_text = (case_dir / "log.checkMesh").read_text(encoding="utf-8", errors="replace")
            cells_match = re.search(r"cells:\s+(\d+)", check_text)
            cells = int(cells_match.group(1)) if cells_match else 0
            mesh_ok = check_rc == 0 and "Mesh OK" in check_text and cells > 0
            if not mesh_ok:
                raise HTTPException(500, f"Structured GCI level {level} checkMesh failed; log {case_dir / 'log.checkMesh'}")
            rc, _, _ = _run_tool(
                ["simpleFoam", "-case", str(case_dir)],
                solver_timeout,
                log_path=case_dir / "log.simpleFoam",
            )
            if rc != 0:
                raise HTTPException(500, f"Structured GCI level {level} simpleFoam failed rc={rc}; log {case_dir / 'log.simpleFoam'}")
            yp_rc, _, _ = _run_tool(
                ["simpleFoam", "-case", str(case_dir), "-postProcess", "-time", str(iterations), "-func", "yPlus"],
                120,
                log_path=case_dir / "log.yPlus",
            )
            y_plus = parse_y_plus_log(
                (case_dir / "log.yPlus").read_text(encoding="utf-8", errors="replace"), patch="aerofoil"
            ) if yp_rc == 0 else None
            coefficients = summarize_force_coefficients(case_dir) or {}
            cd = coefficients.get("Cd")
            cl = coefficients.get("Cl")
            if cd is None or cl is None:
                raise HTTPException(500, f"Structured GCI level {level} produced no force coefficients; log {case_dir / 'log.simpleFoam'}")
            levels.append({
                "level": level,
                "cells": cells,
                "blocks": meta["blocks"],
                "cd": float(cd),
                "cl": float(cl),
                "mesh_ok": mesh_ok,
                "iterations": iterations,
                "elapsed_s": round(time.time() - started, 1),
                "y_plus": y_plus,
            })
        result = finalize_gci(
            spec_values,
            levels,
            synthetic=False,
            method="OpenFOAM structured 2D C-grid GCI (NACA 0012, kOmegaSST)",
            note=(
                "Structured body-fitted 2D C-grid at chord 1 scaled to the study Reynolds number "
                "and angle of attack (infinite span; no 3D wing-tip effects); prism-free graded wall cells."
            ),
            iterations=iterations,
        )
        result["turbulence_model"] = "kOmegaSST"
        result["wall_layers"] = False
        result["mesh_mode"] = "structured2d"
        result["verification"] = {
            "chord_m": verification_meta["verification_chord_m"],
            "speed_ms": verification_meta["verification_speed_ms"],
            "reynolds": verification_meta["reynolds"],
            "angle_of_attack_deg": verification_meta["angle_of_attack_deg"],
            "span_thickness_m": verification_meta["span_thickness_m"],
            "note": "2D infinite-span section verification at matched Reynolds number; not the finite-span 3D case.",
        }
        result["root"] = str(root)
        (root / "gci.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        return result
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Structured GCI study failed: {exc}") from exc
    finally:
        SOLVE_SLOTS.release()


def _finite_wing_gci(req: GciRequest, spec_values: dict) -> dict:
    """Full finite-span 3D structured GCI (M0 → M3).

    Runs a 3-level mesh-convergence study (blockMesh → checkMesh → simpleFoam →
    yPlus → forceCoeffs) and calls ``finalize_gci`` to produce Cd/Cl GCI values.
    Only after a real host pass is recorded in
    ``docs/evidence/hydrofoil-gci-finite-wing.json`` may the result be claimed as
    evidence; see HANDOFF-2026-12-26-finite-span-3d-structured-gci.md.
    """
    tools = ["blockMesh", "checkMesh", "simpleFoam"]
    if not all(shutil.which(tool) for tool in tools):
        return {
            "status": "inconclusive",
            "mesh_mode": "structuredX3d",
            "method": "synthetic-preview (finite-span 3D structured)",
            "note": (
                "OpenFOAM tools are not on PATH in this backend; this is a synthetic preview "
                "of the finite-span 3D structured GCI response shape, not mesh-convergence evidence."
            ),
        }
    if not SOLVE_SLOTS.acquire(blocking=False):
        raise HTTPException(
            429,
            f"Solver is busy ({MAX_CONCURRENT_SOLVES} concurrent job max); wait before running a finite-wing GCI study.",
        )
    root = JOBS / f"gci3d-{uuid.uuid4()}"
    try:
        root.mkdir(parents=True, exist_ok=False)
        iterations = int(req.iterations)
        solver_timeout = int(_env_number("FOIL_SOLVER_TIMEOUT", 1800))
        check_timeout = int(_env_number("FOIL_CHECKMESH_TIMEOUT", 180))
        levels: list[dict[str, Any]] = []
        from forces_reader import summarize_force_coefficients
        from hydrofoil_study import parse_y_plus_log

        for level in (1, 2, 3):
            case_dir = root / f"level-{level}"
            spec = gfi.default_spec(
                level=level,
                r=1.30,
                span_m=spec_values["span_m"],
                chord_m=spec_values["chord_m"],
                aoa_deg=spec_values["aoa_deg"],
                speed_ms=spec_values["speed_ms"],
                water_temp_c=spec_values["water_temp_c"],
                salinity_psu=spec_values["salinity_psu"],
                iterations=iterations,
            )
            # Write a runnable OpenFOAM case (mesh + 0/ fields + turbulence + functions)
            gfi.write_flow_case(case_dir, spec)

            # --- blockMesh ---
            rc, _, _ = _run_tool(
                ["blockMesh", "-case", str(case_dir)],
                int(_env_number("FOIL_BLOCKMESH_TIMEOUT", 180)),
                log_path=case_dir / "log.blockMesh",
            )
            if rc != 0:
                raise HTTPException(
                    500,
                    f"Finite-wing GCI level {level} blockMesh failed rc={rc}; log {case_dir / 'log.blockMesh'}",
                )

            # --- checkMesh ---
            check_rc, _, _ = _run_tool(
                ["checkMesh", "-case", str(case_dir)],
                check_timeout,
                log_path=case_dir / "log.checkMesh",
            )
            check_text = (case_dir / "log.checkMesh").read_text(encoding="utf-8", errors="replace")
            cells_match = re.search(r"cells:\s+(\d+)", check_text)
            cells = int(cells_match.group(1)) if cells_match else 0
            mesh_ok = check_rc == 0 and "Mesh OK" in check_text and cells > 0
            if not mesh_ok:
                raise HTTPException(
                    500,
                    f"Finite-wing GCI level {level} checkMesh failed; log {case_dir / 'log.checkMesh'} "
                    f"(rc={check_rc}, cells={cells}, Mesh_OK present={'Mesh OK' in check_text})",
                )

            # --- simpleFoam ---
            rc, _, _ = _run_tool(
                ["simpleFoam", "-case", str(case_dir)],
                solver_timeout,
                log_path=case_dir / "log.simpleFoam",
            )
            if rc != 0:
                raise HTTPException(
                    500,
                    f"Finite-wing GCI level {level} simpleFoam failed rc={rc}; log {case_dir / 'log.simpleFoam'}",
                )

            # --- yPlus ---
            yp_rc, _, _ = _run_tool(
                ["simpleFoam", "-case", str(case_dir), "-postProcess", "-time", str(iterations), "-func", "yPlus"],
                120,
                log_path=case_dir / "log.yPlus",
            )
            y_plus = parse_y_plus_log(
                (case_dir / "log.yPlus").read_text(encoding="utf-8", errors="replace"), patch="wing"
            ) if yp_rc == 0 else None

            # --- force coefficients ---
            coefficients = summarize_force_coefficients(case_dir) or {}
            cd = coefficients.get("Cd")
            cl = coefficients.get("Cl")
            if cd is None or cl is None:
                raise HTTPException(
                    500,
                    f"Finite-wing GCI level {level} produced no force coefficients; log {case_dir / 'log.simpleFoam'}",
                )

            levels.append({
                "level": level,
                "cells": cells,
                "cd": float(cd),
                "cl": float(cl),
                "mesh_ok": mesh_ok,
                "iterations": iterations,
                "elapsed_s": 0,  # coarse estimate; real timing from logs if needed
                "y_plus": y_plus,
            })

        # --- finalize GCI ---
        result = finalize_gci(
            spec_values,
            levels,
            synthetic=False,
            method="OpenFOAM finite-span 3D structured C-grid GCI (kOmegaSST)",
            note=(
                "Finite-span 3D C-grid at chord 1 scaled to the study Reynolds number and "
                "angle of attack; three mesh levels with refinement ratio 1.3; convergence "
                "and GCI are provisional until correlated with experiment."
            ),
            iterations=iterations,
        )
        result["turbulence_model"] = "kOmegaSST"
        result["wall_layers"] = True
        result["mesh_mode"] = "structuredX3d"
        result["root"] = str(root)
        (root / "gci.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

        # --- write evidence file (HANDOFF gate: only after a real host pass) ---
        evidence_path = Path("docs/evidence/hydrofoil-gci-finite-wing.json")
        evidence_path.parent.mkdir(parents=True, exist_ok=True)
        # Recompute from the just-completed run; keep backward-compatible shape.
        evidence_manifest = {
            "status": result["status"],
            "mesh_mode": "structuredX3d",
            "method": result["method"],
            "geometry": result.get("geometry", {}),
            "iterations": iterations,
            "levels": result.get("levels", []),
            "gci": result.get("gci", {}),
            "limitations": result.get("limitations", []),
        }
        if result["status"] == "completed":
            evidence_path.write_text(json.dumps(evidence_manifest, indent=2) + "\n", encoding="utf-8")

        return result
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Finite-wing GCI study failed: {exc}") from exc
    finally:
        SOLVE_SLOTS.release()


@app.post("/api/hydrofoil/gci")
def hydrofoil_gci(req: GciRequest):
    spec_values = normalize_spec(req.model_dump())
    if req.mode == "structured2d":
        return _structured_gci(req, spec_values)
    if req.mode == "structuredX3d":
        return _finite_wing_gci(req, spec_values)
    tools = ["blockMesh", "snappyHexMesh", "checkMesh", "simpleFoam"]
    if not all(shutil.which(tool) for tool in tools):
        return synthetic_gci_response(spec_values)
    if not SOLVE_SLOTS.acquire(blocking=False):
        raise HTTPException(
            429,
            f"Solver is busy ({MAX_CONCURRENT_SOLVES} concurrent job max); wait before running a GCI study.",
        )
    root = JOBS / f"gci-{uuid.uuid4()}"
    try:
        root.mkdir(parents=True, exist_ok=False)
        iterations = int(spec_values["iterations"])
        solver_timeout = int(_env_number("FOIL_GCI_SOLVER_TIMEOUT", 1800))
        levels = []
        verification_meta = None
        from forces_reader import summarize_force_coefficients, summarize_forces
        for level in (1, 2, 3):
            case_dir = root / f"level-{level}"
            meta = build_hydrofoil_case(
                case_dir,
                spec_values,
                CASES / "hydrofoil",
                compact=True,
                level=level,
                iterations=iterations,
                turbulence="kEpsilon",
                wall_layers=True,
            )
            started = time.time()
            rc, _, _ = _run_tool(
                ["blockMesh", "-case", str(case_dir)],
                int(_env_number("FOIL_BLOCKMESH_TIMEOUT", 180)),
                log_path=case_dir / "log.blockMesh",
            )
            if rc != 0:
                raise HTTPException(500, f"GCI level {level} blockMesh failed rc={rc}; log {case_dir / 'log.blockMesh'}")
            rc, _, _ = _run_tool(
                ["snappyHexMesh", "-case", str(case_dir), "-overwrite"],
                int(_env_number("FOIL_SNAPPY_TIMEOUT", 900)),
                log_path=case_dir / "log.snappyHexMesh",
            )
            if rc != 0:
                raise HTTPException(500, f"GCI level {level} snappyHexMesh failed rc={rc}; log {case_dir / 'log.snappyHexMesh'}")
            check_rc, _, _ = _run_tool(
                ["checkMesh", "-case", str(case_dir)],
                int(_env_number("FOIL_CHECKMESH_TIMEOUT", 180)),
                log_path=case_dir / "log.checkMesh",
            )
            mesh_text = (case_dir / "log.checkMesh").read_text(encoding="utf-8", errors="replace")
            cells_match = re.search(r"cells:\s+(\d+)", mesh_text)
            cells = int(cells_match.group(1)) if cells_match else 0
            mesh_ok = check_rc == 0 and "Mesh OK" in mesh_text and cells > 0
            if not mesh_ok:
                raise HTTPException(500, f"GCI level {level} checkMesh failed; log {case_dir / 'log.checkMesh'}")
            rc, _, _ = _run_tool(
                ["simpleFoam", "-case", str(case_dir)],
                solver_timeout,
                log_path=case_dir / "log.simpleFoam",
            )
            if rc != 0:
                raise HTTPException(500, f"GCI level {level} simpleFoam failed rc={rc}; log {case_dir / 'log.simpleFoam'}")
            coefficients = summarize_force_coefficients(case_dir) or {}
            cd = coefficients.get("Cd")
            cl = coefficients.get("Cl")
            if cd is None or cl is None:
                forces = summarize_forces(
                    case_dir,
                    reference_area_m2=meta["area_m2"],
                    speed_ms=meta["speed_ms"],
                    density_kg_m3=meta["rho_kg_m3"],
                ) or {}
                cd = forces.get("drag_coefficient")
                cl = forces.get("lift_coefficient")
            if cd is None or cl is None:
                raise HTTPException(500, f"GCI level {level} produced no force coefficients; log {case_dir / 'log.simpleFoam'}")
            time_dirs = [p.name for p in case_dir.iterdir() if p.is_dir() and p.name.isdigit()]
            last_time = max(time_dirs, key=lambda value: float(value)) if time_dirs else str(iterations)
            yp_rc, yp_out, yp_err = _run_tool(
                ["simpleFoam", "-case", str(case_dir), "-postProcess", "-time", last_time, "-func", "yPlus"],
                int(_env_number("FOIL_YPLUS_TIMEOUT", 120)),
                log_path=case_dir / "log.yPlus",
            )
            y_plus = parse_y_plus_log((case_dir / "log.yPlus").read_text(encoding="utf-8", errors="replace")) if yp_rc == 0 else None
            levels.append({
                "level": level,
                "cells": cells,
                "cd": float(cd),
                "cl": float(cl),
                "mesh_ok": mesh_ok,
                "iterations": iterations,
                "elapsed_s": round(time.time() - started, 1),
                "y_plus": y_plus,
            })
        result = finalize_gci(
            spec_values,
            levels,
            synthetic=False,
            method="OpenFOAM three-grid GCI (prism layers, kEpsilon)",
            note="OpenFOAM blockMesh + snappyHexMesh with 5 prism layers + simpleFoam kEpsilon on three nested meshes.",
            iterations=iterations,
        )
        result["turbulence_model"] = "kEpsilon"
        result["wall_layers"] = True
        result["root"] = str(root)
        (root / "gci.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        return result
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"GCI study failed: {exc}") from exc
    finally:
        SOLVE_SLOTS.release()


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    if job_id not in REGISTRY:
        raise HTTPException(404, "Job not found")
    j = REGISTRY[job_id]
    return {
        "job_id": j["id"],
        "status": j["status"],
        "error": j.get("error"),
        "case_id": j.get("case_id"),
        "tool": j.get("tool"),
        "synthetic": bool(j.get("synthetic", False)),
        "study": j.get("study"),
        "kind": j.get("kind"),
        "mesh_mode": j.get("mesh_mode"),
        "source": j.get("source"),
        "reference_values": j.get("reference_values"),
        "result": j.get("result"),
        "levels": j.get("levels") or [],
        "progress": j.get("progress"),
        "system": j.get("system"),
        "stalled": j.get("stalled", False),
        "stall_seconds": j.get("stall_seconds", 0),
        "last_progress_at": j.get("last_progress_at"),
        "events": (j.get("events") or [])[-40:],
        "log_tail": j.get("log_tail", ""),
        "started_at": j.get("started_at"),
    }


@app.get("/api/jobs/{job_id}/analysis")
def job_analysis(job_id: str):
    if job_id not in REGISTRY:
        raise HTTPException(404, "Job not found")
    j = REGISTRY[job_id]
    if j["status"] != "completed":
        raise HTTPException(409, "Job not completed")
    from cfd_analysis import summarize_openfoam_case
    case_info = get_case(j.get("case_id", "")) or {}
    study = j.get("study")
    if study:
        spec = study.get("spec", {})
        case_info = {
            **case_info,
            "case_id": "hydrofoil",
            "label": (
                f"Parametric NACA 0012 ({spec.get('span_m')} m x {spec.get('chord_m')} m, "
                f"{spec.get('aoa_deg')} deg)"
            ),
            "external_aero": True,
            "verified": False,
            "reference_area_basis": "planform area (chord x span)",
            "reference_area_m2": study.get("area_m2"),
            "fluid_density_kg_m3": study.get("rho_kg_m3"),
            "free_stream_speed_ms": study.get("speed_ms"),
            "drag_axis": "x",
            "lift_axis": "z",
            "note": "Generated from study inputs; screening evidence, separate from the verified reference case.",
        }
    elif j.get("kind") == "geometry-gci":
        ref = j.get("reference_values") or {}
        source = j.get("source") or {}
        case_info = {
            **case_info,
            "case_id": "geometry-gci",
            "label": f"{source.get('filename', 'geometry')} · arbitrary STL/OBJ 3D GCI",
            "external_aero": True,
            "verified": False,
            "reference_area_m2": ref.get("reference_area_m2"),
            "fluid_density_kg_m3": ref.get("rho_kg_m3"),
            "free_stream_speed_ms": ref.get("speed_ms"),
            "drag_axis": "x",
            "lift_axis": "z",
            "note": "Geometry-GCI job; surface and flow field exported from the finest solved level.",
        }
    return summarize_openfoam_case(j["directory"], case_info=case_info)


@app.get("/api/jobs/default/surface.vtp")
def default_surface():
    from cfd_analysis import ensure_default_surface
    vtp = ensure_default_surface(JOBS / "default-surface.vtp")
    return FileResponse(vtp, media_type="application/octet-stream", filename="surface.vtp")


def _cached_job_vtp(job_id: str, name: str, exporter):
    directory = REGISTRY[job_id]["directory"]
    vtp = directory / name
    marker = directory / f"{name}.source"
    from cfd_analysis import _resolve_case_dir
    target = str(_resolve_case_dir(directory)) + "|v2"
    try:
        fresh = (
            vtp.exists()
            and vtp.stat().st_size > 0
            and marker.exists()
            and marker.read_text(encoding="utf-8").strip() == target
        )
    except OSError:
        fresh = False
    if not fresh:
        with SURFACE_LOCK:
            try:
                fresh = (
                    vtp.exists()
                    and vtp.stat().st_size > 0
                    and marker.exists()
                    and marker.read_text(encoding="utf-8").strip() == target
                )
            except OSError:
                fresh = False
            if not fresh:
                exporter(directory, vtp)
                marker.write_text(target + "\n", encoding="utf-8")
    return vtp


@app.get("/api/jobs/{job_id}/surface.vtp")
def job_surface(job_id: str):
    if job_id not in REGISTRY:
        raise HTTPException(404, "Job not found")
    from cfd_analysis import export_surface
    vtp = _cached_job_vtp(job_id, "surface.vtp", export_surface)
    return FileResponse(vtp, media_type="application/octet-stream", filename="surface.vtp")


@app.get("/api/jobs/{job_id}/flow.vtp")
def job_flow(job_id: str):
    if job_id not in REGISTRY:
        raise HTTPException(404, "Job not found")
    from cfd_analysis import export_flow_field
    try:
        vtp = _cached_job_vtp(job_id, "flow.vtp", export_flow_field)
    except Exception as exc:
        raise HTTPException(404, f"Flow field not available for this job: {exc}") from exc
    return FileResponse(vtp, media_type="application/octet-stream", filename="flow.vtp")


@app.get("/api/jobs/{job_id}/streamlines.json")
def job_streamlines(job_id: str):
    if job_id not in REGISTRY:
        raise HTTPException(404, "Job not found")
    directory = REGISTRY[job_id]["directory"]
    out = directory / "streamlines.json"
    marker = directory / "streamlines.json.source"
    from cfd_analysis import _resolve_case_dir, export_streamlines
    target = str(_resolve_case_dir(directory)) + "|streamlines-v2"
    fresh = False
    try:
        fresh = (
            out.exists()
            and out.stat().st_size > 0
            and marker.exists()
            and marker.read_text(encoding="utf-8").strip() == target
        )
    except OSError:
        fresh = False
    if not fresh:
        try:
            payload = export_streamlines(directory)
        except Exception as exc:
            raise HTTPException(404, f"Streamlines not available for this job: {exc}") from exc
        job = REGISTRY[job_id]
        source = job.get("source") or {}
        payload.update({
            "job_id": job_id,
            "kind": job.get("kind") or job.get("case_id"),
            "source_filename": source.get("filename"),
            "source_sha256": source.get("sha256"),
        })
        out.write_text(json.dumps(payload, separators=(",", ":")) + "\n", encoding="utf-8")
        marker.write_text(target + "\n", encoding="utf-8")
    return FileResponse(out, media_type="application/json", filename="streamlines.json")


@app.get("/api/flow-match")
def flow_match(sha256: str = "", filename: str = ""):
    sha = sha256.strip().lower()
    if sha and not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise HTTPException(400, "sha256 must be 64 hex characters")
    name = Path(filename.replace("\\", "/")).name if filename else ""
    matches: list[tuple[float, str, dict]] = []
    for job_id, job in REGISTRY.items():
        if job.get("status") != "completed":
            continue
        source = job.get("source") or {}
        if sha and source.get("sha256") == sha:
            matches.append((float(job.get("started_at") or 0.0), job_id, source))
        elif not sha and name and source.get("filename") == name:
            matches.append((float(job.get("started_at") or 0.0), job_id, source))
    if not matches:
        return {
            "matched": False,
            "detail": "no completed solved flow matches this geometry",
        }
    _, job_id, source = max(matches, key=lambda item: item[0])
    return {
        "matched": True,
        "job_id": job_id,
        "kind": REGISTRY[job_id].get("kind") or REGISTRY[job_id].get("case_id"),
        "source": {
            "filename": source.get("filename"),
            "sha256": source.get("sha256"),
        },
        "streamlines_url": f"/api/jobs/{job_id}/streamlines.json",
        "surface_url": f"/api/jobs/{job_id}/surface.vtp",
        "flow_url": f"/api/jobs/{job_id}/flow.vtp",
    }
