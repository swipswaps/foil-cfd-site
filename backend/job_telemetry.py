"""Pure helpers for live job messages and stall diagnostics.

The app must not need a second terminal to watch a solve. The backend reads the
same artifacts OpenFOAM writes (the live tool log, force/coefficient rows, time
directories) and exposes one stream of messages:

  status       -- lifecycle transitions
  progress     -- Time, Cd/Cl, residuals, continuity, execution time
  event        -- phase start/finish, mesh checks, milestones
  system       -- elapsed, timeout budget, log age, load, memory, disk, pid
  application  -- the relevant solver log lines (residuals, continuity, warnings)
  stall        -- idle seconds plus the application lines and system snapshot
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

_RESIDUAL = re.compile(
    r"^(?P<solver>\S+):\s+Solving for (?P<field>\S+), Initial residual = (?P<initial>[-+0-9.eE]+), "
    r"Final residual = (?P<final>[-+0-9.eE]+), No Iterations (?P<iterations>\d+)"
)
_CONTINUITY = re.compile(
    r"time step continuity errors\s*:\s*sum local = (?P<local>[-+0-9.eE]+), "
    r"global = (?P<global>[-+0-9.eE]+), cumulative = (?P<cumulative>[-+0-9.eE]+)"
)
_EXECUTION = re.compile(
    r"ExecutionTime = (?P<execution>[-+0-9.eE]+) s\s+ClockTime = (?P<clock>[-+0-9.eE]+) s"
)
_TIME = re.compile(r"^Time = (?P<time>[-+0-9.eE]+)")
_COURANT = re.compile(r"Courant Number mean: (?P<mean>\S+) max: (?P<max>\S+)")
_ERROR = re.compile(r"FOAM FATAL|Fatal error|\[timed out after|Segmentation fault|core dumped")
_WARN = re.compile(r"FOAM Warning|bounding|highly non-orthogonal|unbounded")
_MILESTONE = re.compile(r"^(End|Mesh OK|Finished meshing|Cells:|Writing|FOAM FATAL)")


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _data_rows(path: Path) -> list[str]:
    return [
        line for line in _text(path).splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def _float(value: str | None) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def force_file(case_dir: Path) -> Path | None:
    root = Path(case_dir)
    for pattern in (
        "postProcessing/forceCoeffs/*/coefficient.dat",
        "postProcessing/forces/*/force.dat",
    ):
        files = [path for path in root.glob(pattern) if path.is_file()]
        if files:
            return max(files, key=lambda path: path.stat().st_mtime)
    return None


def log_path(case_dir: Path, tool: str | None) -> Path | None:
    return Path(case_dir) / f"log.{tool}" if tool else None


def log_tail(case_dir: Path, tool: str | None, lines: int = 20) -> str:
    path = log_path(case_dir, tool)
    if path is None:
        return ""
    rows = _text(path).splitlines()
    return "\n".join(rows[-lines:])


def newest_time_dir(case_dir: Path) -> float | None:
    newest = None
    try:
        entries = list(Path(case_dir).iterdir())
    except OSError:
        return None
    for entry in entries:
        if not entry.is_dir():
            continue
        try:
            value = float(entry.name)
        except ValueError:
            continue
        newest = value if newest is None else max(newest, value)
    return newest


def _log_stats(case_dir: Path, tool: str | None) -> tuple[int, float | None]:
    path = log_path(case_dir, tool)
    try:
        stat = path.stat() if path is not None else None
    except OSError:
        stat = None
    if stat is None:
        return 0, None
    return stat.st_size, stat.st_mtime


def snapshot(case_dir: Path, tool: str | None = None) -> dict:
    case_dir = Path(case_dir)
    path = force_file(case_dir)
    rows = _data_rows(path) if path is not None else []
    time = None
    cd = None
    cl = None
    if rows:
        values = rows[-1].split()
        time = _float(values[0] if values else None)
        if path is not None and path.name == "coefficient.dat" and len(values) > 4:
            # forceCoeffs columns: Time Cd Cd(f) Cd(r) Cl ...; values[2] is the
            # friction-drag component, so lift is column 4, not column 2.
            cd = _float(values[1])
            cl = _float(values[4])
    log_bytes, log_mtime = _log_stats(case_dir, tool)
    return {
        "time": time,
        "cd": cd,
        "cl": cl,
        "force_rows": len(rows),
        "log_bytes": log_bytes,
        "log_mtime": log_mtime,
        "newest_time_dir": newest_time_dir(case_dir),
        "tool": tool,
        "log_tail": log_tail(case_dir, tool),
    }


def parse_progress(case_dir: Path, tool: str | None) -> dict:
    """Read the last time block of the live log into structured progress."""
    rows = _text(log_path(case_dir, tool)).splitlines() if tool else []
    last_time = None
    residuals: dict[str, dict] = {}
    continuity = None
    execution = None
    clock = None
    courant = None
    warnings: list[str] = []
    errors: list[str] = []
    if rows:
        indices = [i for i, line in enumerate(rows) if _TIME.match(line)]
        block = rows[indices[-1]:] if indices else rows[-40:]
        for line in block:
            match = _TIME.match(line)
            if match:
                last_time = _float(match.group("time"))
            match = _RESIDUAL.match(line)
            if match:
                residuals[match.group("field")] = {
                    "initial": _float(match.group("initial")),
                    "final": _float(match.group("final")),
                    "iterations": int(match.group("iterations")),
                }
            match = _CONTINUITY.search(line)
            if match:
                continuity = {
                    "local": _float(match.group("local")),
                    "global": _float(match.group("global")),
                    "cumulative": _float(match.group("cumulative")),
                }
            match = _EXECUTION.search(line)
            if match:
                execution = _float(match.group("execution"))
                clock = _float(match.group("clock"))
            match = _COURANT.search(line)
            if match:
                courant = {"mean": _float(match.group("mean")), "max": _float(match.group("max"))}
        warnings = [line for line in rows if _WARN.search(line)][-5:]
        errors = [line for line in rows if _ERROR.search(line)][-5:]
    return {
        "time": last_time,
        "residuals": residuals,
        "continuity": continuity,
        "execution_time": execution,
        "clock_time": clock,
        "courant": courant,
        "warnings": warnings,
        "errors": errors,
    }


def application_messages(case_dir: Path, tool: str | None, limit: int = 24) -> list[str]:
    """The relevant solver lines, not an undifferentiated tail."""
    rows = _text(log_path(case_dir, tool)).splitlines() if tool else []
    if not rows:
        return []
    keep: list[str] = []
    indices = [i for i, line in enumerate(rows) if _TIME.match(line)]
    start = indices[-1] if indices else max(0, len(rows) - limit)
    for line in rows[start:]:
        text = line.rstrip()
        if not text.strip():
            continue
        if _TIME.match(text) or _RESIDUAL.match(text):
            keep.append(text)
        elif _CONTINUITY.search(text):
            keep.append(text)
        elif _EXECUTION.search(text):
            keep.append(text)
        elif _WARN.search(text) or _ERROR.search(text):
            keep.append(text)
        elif _MILESTONE.match(text):
            keep.append(text)
    return keep[-limit:]


def system_info(
    case_dir: Path,
    started_at: float | None,
    timeout: float | None,
    pid: int | None = None,
    tool: str | None = None,
) -> dict:
    now = time.time()
    log_bytes, log_mtime = _log_stats(case_dir, tool)
    elapsed = round(now - started_at) if started_at else None
    remaining = None
    if timeout and elapsed is not None:
        remaining = max(0, int(timeout) - elapsed)
    load1 = None
    try:
        load1 = round(os.getloadavg()[0], 2)
    except (OSError, AttributeError):
        pass
    mem_available = mem_total = None
    for line in _text(Path("/proc/meminfo")).splitlines():
        key, _, value = line.partition(":")
        try:
            kb = int(value.split()[0])
        except (IndexError, ValueError):
            continue
        if key == "MemAvailable":
            mem_available = kb
        elif key == "MemTotal":
            mem_total = kb
    disk_free_gb = None
    try:
        stat = os.statvfs(case_dir)
        disk_free_gb = round(stat.f_bavail * stat.f_frsize / 1e9, 1)
    except OSError:
        pass
    proc_state = proc_rss_kb = proc_cpu_s = None
    if pid:
        try:
            raw = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
            fields = raw[raw.rfind(")") + 2:].split()
            proc_state = fields[0]
            proc_cpu_s = round((int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK"), 1)
            proc_rss_kb = int(fields[21]) * 4096 // 1024
        except (OSError, ValueError, IndexError):
            pass
    return {
        "elapsed_s": elapsed,
        "timeout_s": int(timeout) if timeout else None,
        "timeout_remaining_s": remaining,
        "log_bytes": log_bytes,
        "log_age_s": round(now - log_mtime) if log_mtime else None,
        "load1": load1,
        "mem_available_kb": mem_available,
        "mem_total_kb": mem_total,
        "disk_free_gb": disk_free_gb,
        "pid": pid,
        "proc_state": proc_state,
        "proc_rss_kb": proc_rss_kb,
        "proc_cpu_s": proc_cpu_s,
    }


def signature(state: dict) -> tuple:
    return (
        state.get("time"),
        state.get("force_rows"),
        state.get("log_bytes"),
        state.get("newest_time_dir"),
        state.get("execution_time"),
    )


def _format_residuals(residuals: dict | None) -> str:
    parts = []
    for field, data in (residuals or {}).items():
        initial = data.get("initial")
        if initial is not None:
            parts.append(f"{field} {initial:.1e}")
    return " ".join(parts)


def progress_message(progress: dict) -> str:
    tool = progress.get("tool") or "solver"
    bits = [f"{tool}"]
    if progress.get("time") is not None:
        bits.append(f"Time {progress['time']:g}")
    if progress.get("cd") is not None:
        bits.append(f"Cd {progress['cd']:.4f}")
    continuity = progress.get("continuity") or {}
    if continuity.get("cumulative") is not None:
        bits.append(f"continuity {continuity['cumulative']:.2e}")
    residuals = _format_residuals(progress.get("residuals"))
    if residuals:
        bits.append(residuals)
    if progress.get("execution_time") is not None:
        bits.append(f"exec {progress['execution_time']:.0f}s")
    return " · ".join(bits)


def system_message(system: dict) -> str:
    bits = []
    if system.get("elapsed_s") is not None:
        bits.append(f"elapsed {system['elapsed_s']}s")
    if system.get("timeout_remaining_s") is not None:
        bits.append(f"timeout {system['timeout_remaining_s']}s left")
    if system.get("log_age_s") is not None:
        bits.append(f"log age {system['log_age_s']}s")
    if system.get("load1") is not None:
        bits.append(f"load {system['load1']}")
    if system.get("mem_available_kb") and system.get("mem_total_kb"):
        bits.append(
            f"mem {system['mem_available_kb'] / 1e6:.1f}/{system['mem_total_kb'] / 1e6:.1f} GB"
        )
    if system.get("disk_free_gb") is not None:
        bits.append(f"disk {system['disk_free_gb']} GB")
    if system.get("pid"):
        bits.append(f"pid {system['pid']} ({system.get('proc_state')})")
    if system.get("proc_rss_kb"):
        bits.append(f"rss {system['proc_rss_kb'] / 1024:.0f} MB")
    if system.get("proc_cpu_s") is not None:
        bits.append(f"cpu {system['proc_cpu_s']}s")
    return " · ".join(bits)


def stall_event(state: dict, idle_s: float) -> dict:
    application = state.get("application") or []
    system = state.get("system") or {}
    tool = state.get("tool") or "solver"
    idle = round(idle_s)
    threshold = state.get("stall_threshold_s", 5)
    return {
        "kind": "stall",
        "level": "error",
        "event": f"{tool} phase running but the live log is not growing",
        "error": f"{tool} idle {idle}s with no new log bytes (threshold {threshold}s)",
        "tool": tool,
        "idle_s": idle,
        "time": state.get("time"),
        "cd": state.get("cd"),
        "cl": state.get("cl"),
        "force_rows": state.get("force_rows"),
        "log_bytes": state.get("log_bytes"),
        "message": f"{tool} idle {idle}s",
        "application": application,
        "system": system,
        "log_tail": state.get("log_tail", ""),
    }
