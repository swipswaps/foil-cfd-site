"""Pure helpers for live job progress and stall diagnostics.

The app must not need a second terminal to watch a solve. The backend reads the
same artifacts OpenFOAM writes (force/coefficient rows, time directories, the
live tool log) and exposes progress plus a verbose stall snapshot.
"""
from __future__ import annotations

from pathlib import Path


def _data_rows(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]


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


def log_tail(case_dir: Path, tool: str | None, lines: int = 20) -> str:
    if not tool:
        return ""
    path = Path(case_dir) / f"log.{tool}"
    try:
        rows = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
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


def snapshot(case_dir: Path, tool: str | None = None) -> dict:
    case_dir = Path(case_dir)
    path = force_file(case_dir)
    rows = _data_rows(path) if path is not None else []
    time = None
    cd = None
    if rows:
        values = rows[-1].split()
        try:
            time = float(values[0])
        except (IndexError, ValueError):
            time = None
        if path is not None and path.name == "coefficient.dat" and len(values) > 1:
            try:
                cd = float(values[1])
            except ValueError:
                cd = None
    log_path = case_dir / f"log.{tool}" if tool else None
    try:
        log_bytes = log_path.stat().st_size if log_path is not None and log_path.is_file() else 0
    except OSError:
        log_bytes = 0
    return {
        "time": time,
        "cd": cd,
        "force_rows": len(rows),
        "log_bytes": log_bytes,
        "newest_time_dir": newest_time_dir(case_dir),
        "tool": tool,
        "log_tail": log_tail(case_dir, tool),
    }


def signature(state: dict) -> tuple:
    return (
        state.get("time"),
        state.get("force_rows"),
        state.get("log_bytes"),
        state.get("newest_time_dir"),
    )


def stall_event(state: dict, idle_s: float) -> dict:
    return {
        "kind": "stall",
        "tool": state.get("tool"),
        "idle_s": round(idle_s),
        "time": state.get("time"),
        "cd": state.get("cd"),
        "force_rows": state.get("force_rows"),
        "log_bytes": state.get("log_bytes"),
        "log_tail": state.get("log_tail", ""),
    }
