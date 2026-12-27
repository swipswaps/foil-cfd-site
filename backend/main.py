"""FOIL.CFD OpenFOAM/PyVista backend."""
from __future__ import annotations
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
        for key in ("id", "status", "case_id", "tool", "started_at", "timeout", "error", "synthetic", "study")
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
    return summarize_openfoam_case(j["directory"], case_info=case_info)


@app.get("/api/jobs/default/surface.vtp")
def default_surface():
    from cfd_analysis import ensure_default_surface
    vtp = ensure_default_surface(JOBS / "default-surface.vtp")
    return FileResponse(vtp, media_type="application/octet-stream", filename="surface.vtp")


@app.get("/api/jobs/{job_id}/surface.vtp")
def job_surface(job_id: str):
    if job_id not in REGISTRY:
        raise HTTPException(404, "Job not found")
    vtp = REGISTRY[job_id]["directory"] / "surface.vtp"
    if not vtp.exists() or vtp.stat().st_size == 0:
        from cfd_analysis import export_surface
        with SURFACE_LOCK:
            if not vtp.exists() or vtp.stat().st_size == 0:
                export_surface(REGISTRY[job_id]["directory"], vtp)
    return FileResponse(vtp, media_type="application/octet-stream", filename="surface.vtp")
