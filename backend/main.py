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
from pydantic import BaseModel

from case_catalog import get_case, list_cases
from geometry_adapter import GeometryError, MAX_BYTES as MAX_GEOMETRY_BYTES, inspect_mesh_bytes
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


def _env_number(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return float(default)


TELEMETRY_INTERVAL = max(1.0, _env_number("FOIL_TELEMETRY_INTERVAL", 5))
STALL_SECONDS = max(10.0, _env_number("FOIL_STALL_SECONDS", 60))


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _append_event(job_id: str, event: dict) -> None:
    state = REGISTRY.get(job_id)
    if state is None:
        return
    event = {"at": _utc_now(), **event}
    events = state.setdefault("events", [])
    events.append(event)
    state["events"] = events[-40:]
    directory = state.get("directory")
    if directory is not None:
        try:
            with (Path(directory) / "telemetry.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event) + "\n")
        except OSError:
            pass
    if event.get("kind") in ("stall", "failed", "completed"):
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


_prune_jobs()


class SolveRequest(BaseModel):
    case_id: str = "naca0012"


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
    data = await request.body()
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


def _run_tool(args: list[str], timeout: int, log_path: Path | None = None) -> tuple[int, str, str]:
    """Run a tool, streaming stdout/stderr to ``log_path`` when given.

    Streaming matters: the stall monitor and the UI read the live log instead of
    waiting for the process to exit.
    """
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("w", encoding="utf-8") as fh:
            proc = subprocess.Popen(args, stdout=fh, stderr=subprocess.STDOUT, text=True)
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
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        return 124, (out or "") + f"\n[timed out after {timeout}s]\n", err or ""
    return proc.returncode, out or "", err or ""


def _monitor_job(job_id: str, case_dir: Path, stop: threading.Event) -> None:
    """Emit progress events and a verbose stall event; never silent."""
    last_sig = None
    last_change = time.time()
    last_stall = 0.0
    while not stop.wait(TELEMETRY_INTERVAL):
        state = REGISTRY.get(job_id)
        if not state or state.get("status") != "running":
            continue
        tool = state.get("tool") or ""
        snap = job_telemetry.snapshot(case_dir, tool)
        sig = job_telemetry.signature(snap)
        now = time.time()
        if last_sig is None or sig != last_sig:
            last_sig = sig
            last_change = now
            state["progress"] = snap
            state["last_progress_at"] = now
            state["stalled"] = False
            state["stall_seconds"] = 0
            state["log_tail"] = snap.get("log_tail", "")
            _append_event(job_id, {
                "kind": "progress",
                "tool": tool,
                "time": snap.get("time"),
                "cd": snap.get("cd"),
                "force_rows": snap.get("force_rows"),
                "log_bytes": snap.get("log_bytes"),
            })
        else:
            idle = now - last_change
            if idle >= STALL_SECONDS and now - last_stall >= STALL_SECONDS:
                last_stall = now
                event = job_telemetry.stall_event(snap, idle)
                state["stalled"] = True
                state["stall_seconds"] = event["idle_s"]
                state["log_tail"] = event.get("log_tail", "")
                _append_event(job_id, event)


def _run_solver(job_id: str, case_dir: Path) -> None:
    REGISTRY[job_id]["status"] = "running"
    REGISTRY[job_id]["started_at"] = time.time()
    log = []
    failure = ""
    external = (case_dir / "system" / "snappyHexMeshDict").is_file()
    stop = threading.Event()
    monitor = threading.Thread(target=_monitor_job, args=(job_id, case_dir, stop), daemon=True)
    monitor.start()
    try:
        if shutil.which("blockMesh"):
            REGISTRY[job_id]["tool"] = "blockMesh"
            rc, out, err = _run_tool(
                ["blockMesh", "-case", str(case_dir)],
                int(_env_number("FOIL_BLOCKMESH_TIMEOUT", 180)),
                log_path=case_dir / "log.blockMesh",
            )
            log.append(f"--- blockMesh (rc={rc}) ---\n{out[-4000:]}\n{err}")
            if rc != 0:
                failure = tool_failure("blockMesh", rc, out, err)

        if not failure and external:
            if shutil.which("snappyHexMesh"):
                REGISTRY[job_id]["tool"] = "snappyHexMesh"
                rc, out, err = _run_tool(
                    ["snappyHexMesh", "-case", str(case_dir), "-overwrite"],
                    int(_env_number("FOIL_SNAPPY_TIMEOUT", 900)),
                    log_path=case_dir / "log.snappyHexMesh",
                )
                log.append(f"--- snappyHexMesh (rc={rc}) ---\n{out[-4000:]}\n{err}")
                if rc != 0:
                    failure = tool_failure("snappyHexMesh", rc, out, err)
            else:
                failure = (
                    "external-aero case needs snappyHexMesh, which is not on PATH"
                )

        if not failure and external and shutil.which("checkMesh"):
            REGISTRY[job_id]["tool"] = "checkMesh"
            rc, out, err = _run_tool(
                ["checkMesh", "-case", str(case_dir)],
                int(_env_number("FOIL_CHECKMESH_TIMEOUT", 180)),
                log_path=case_dir / "log.checkMesh",
            )
            log.append(f"--- checkMesh (rc={rc}) ---\n{out[-4000:]}\n{err}")
            if rc != 0:
                failure = tool_failure("checkMesh", rc, out, err)

        if not failure and shutil.which("simpleFoam"):
            REGISTRY[job_id]["tool"] = "simpleFoam"
            rc, out, err = _run_tool(
                ["simpleFoam", "-case", str(case_dir)],
                int(_env_number("FOIL_SOLVER_TIMEOUT", 900)),
                log_path=case_dir / "log.simpleFoam",
            )
            log.append(f"--- simpleFoam (rc={rc}) ---\n{out[-4000:]}\n{err}")
            if rc != 0:
                failure = tool_failure("simpleFoam", rc, out, err)

        (case_dir / "case.foam").write_text("FOAM 4.1")

        if failure:
            REGISTRY[job_id]["status"] = "failed"
            REGISTRY[job_id]["error"] = failure
            _append_event(job_id, {"kind": "failed", "tool": REGISTRY[job_id].get("tool"), "error": failure[:2000]})
        else:
            REGISTRY[job_id]["status"] = "completed"
            _append_event(job_id, {"kind": "completed", "tool": REGISTRY[job_id].get("tool")})
    except Exception as exc:
        REGISTRY[job_id]["status"] = "failed"
        REGISTRY[job_id]["error"] = str(exc)
        (case_dir / "solver.log").write_text("\n".join(log) + f"\nERROR: {exc}")
        _append_event(job_id, {"kind": "failed", "tool": REGISTRY[job_id].get("tool"), "error": str(exc)[:2000]})
    finally:
        stop.set()
        monitor.join(timeout=5)




@app.post("/api/solve")
def solve(req: SolveRequest):
    _prune_jobs()
    if not CASE_ID_RE.fullmatch(req.case_id):
        raise HTTPException(400, "Invalid case_id")
    job_id = str(uuid.uuid4())
    job_dir = JOBS / job_id
    src = (CASES / req.case_id).resolve()
    if src.parent != CASES.resolve():
        raise HTTPException(400, "Invalid case_id")
    if src.exists():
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
        "progress": None,
        "events": [],
        "stalled": False,
        "stall_seconds": 0,
        "last_progress_at": None,
        "log_tail": "",
        "started_at": None,
    }
    threading.Thread(target=_run_solver, args=(job_id, job_dir), daemon=True).start()
    return {
        "job_id": job_id,
        "status": "queued",
        "case": get_case(req.case_id),
    }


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
        "progress": j.get("progress"),
        "stalled": j.get("stalled", False),
        "stall_seconds": j.get("stall_seconds", 0),
        "last_progress_at": j.get("last_progress_at"),
        "events": (j.get("events") or [])[-10:],
        "log_tail": j.get("log_tail", ""),
    }


@app.get("/api/jobs/{job_id}/analysis")
def job_analysis(job_id: str):
    if job_id not in REGISTRY:
        raise HTTPException(404, "Job not found")
    j = REGISTRY[job_id]
    if j["status"] != "completed":
        raise HTTPException(409, "Job not completed")
    from cfd_analysis import summarize_openfoam_case
    return summarize_openfoam_case(j["directory"], case_info=get_case(j.get("case_id", "")))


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
