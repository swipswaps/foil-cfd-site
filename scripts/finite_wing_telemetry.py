#!/usr/bin/env python3
"""Print verbatim finite-wing telemetry records: EVENT, ERROR, SYSTEM, APP.

Records are emitted as one JSON object per line with a leading record-type
label so another terminal or log collector can parse them without prose:

    EVENT  {exact line from events.jsonl}
    ERROR  {error record from errors.json}
    SYSTEM {host/process/active-level snapshot}
    APP    {level, tool, log, raw relevant application lines}

Run directly or through scripts/watch-finite-wing-gci.sh.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import platform
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA = "foil-cfd.gci.telemetry.v1"
TOOL_NAMES = ("simpleFoam", "checkMesh", "blockMesh", "yPlus")


def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def rel(path: Path | str | None) -> str | None:
    if path is None:
        return None
    try:
        return str(Path(path).resolve().relative_to(REPO_ROOT.resolve()))
    except ValueError:
        return str(path)


def emit(record: str, payload: dict[str, Any]) -> None:
    print(f"{record} {json.dumps(payload, sort_keys=True)}", flush=True)


def emit_raw_event(raw_line: str) -> None:
    print(f"EVENT {raw_line.rstrip(chr(10))}", flush=True)


def _proc_info(pid: int) -> dict[str, Any] | None:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
        cmd_raw = Path(f"/proc/{pid}/cmdline").read_bytes()
        fields = stat[stat.rfind(")") + 2:].split()
        cmd = cmd_raw.replace(b"\x00", b" ").decode("utf-8", errors="replace").strip()
        return {
            "pid": pid,
            "state": fields[0] if fields else None,
            "utime_ticks": int(fields[11]) if len(fields) > 11 else None,
            "stime_ticks": int(fields[12]) if len(fields) > 12 else None,
            "rss_pages": int(fields[21]) if len(fields) > 21 else None,
            "cmdline_raw": cmd,
        }
    except (OSError, ValueError, IndexError):
        return None


def _matching_processes() -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    try:
        entries = os.listdir("/proc")
    except OSError:
        return found
    needles = ("finite_wing_gci_e2e.py", "finite_wing_telemetry.py", *TOOL_NAMES)
    for entry in entries:
        if not entry.isdigit():
            continue
        pid = int(entry)
        info = _proc_info(pid)
        if not info or not info.get("cmdline_raw"):
            continue
        cmd = info["cmdline_raw"]
        if any(needle in cmd for needle in needles) or "docker run" in cmd:
            found.append(info)
            if len(found) >= 24:
                break
    return found


def _meminfo() -> dict[str, str]:
    wanted = {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}
    result: dict[str, str] = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8", errors="replace").splitlines():
            key, _, value = line.partition(":")
            if key in wanted:
                result[key] = value.strip()
    except OSError:
        pass
    return result


def _loadavg_raw() -> str | None:
    try:
        return Path("/proc/loadavg").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def _last_time(log_path: Path) -> str | None:
    try:
        with log_path.open("rb") as handle:
            size = log_path.stat().st_size
            handle.seek(max(0, size - 8192))
            tail = handle.read().decode("utf-8", errors="replace")
        matches = re.findall(r"^Time = ([0-9.eE+-]+)", tail, re.M)
        return matches[-1] if matches else None
    except OSError:
        return None


def _tool_finished(tool: str | None, log_path: Path | None) -> bool | None:
    if not tool or log_path is None or not log_path.is_file():
        return None
    try:
        body = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    if tool == "checkMesh":
        return "Mesh OK" in body or "\nEnd\n" in body
    return "\nEnd\n" in body


def system_snapshot(
    *,
    root: Path | None = None,
    level: int | None = None,
    tool: str | None = None,
    log_path: Path | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    case_dir = root
    disk_free = None
    if case_dir is not None:
        try:
            st = os.statvfs(case_dir)
            disk_free = st.f_bavail * st.f_frsize
        except OSError:
            pass
    log_age = None
    log_size = None
    if log_path is not None and log_path.is_file():
        try:
            st = log_path.stat()
            log_age = round(time.time() - st.st_mtime, 3)
            log_size = st.st_size
        except OSError:
            pass
    payload: dict[str, Any] = {
        "schema_version": SCHEMA,
        "record_type": "system",
        "timestamp_utc": utc_now(),
        "host": platform.node(),
        "platform": platform.platform(),
        "cwd": str(Path.cwd()),
        "root": rel(root),
        "level": level,
        "tool": tool,
        "log_path": rel(log_path),
        "log_size_bytes": log_size,
        "log_age_s": log_age,
        "last_time": _last_time(log_path) if log_path else None,
        "tool_finished": _tool_finished(tool, log_path),
        "loadavg_raw": _loadavg_raw(),
        "meminfo": _meminfo(),
        "disk_free_bytes": disk_free,
        "processes": _matching_processes(),
        "pipeline_pid": os.getpid(),
        "pipeline_cmdline": Path("/proc/self/cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="replace").strip(),
    }
    if extra:
        payload.update(extra)
    return payload


def application_tail(
    log_path: Path,
    *,
    level: int | None,
    tool: str | None,
    max_lines: int = 24,
    max_bytes: int = 65536,
) -> dict[str, Any]:
    raw_lines: list[str] = []
    if log_path.is_file():
        try:
            size = log_path.stat().st_size
            with log_path.open("rb") as handle:
                handle.seek(max(0, size - max_bytes))
                tail = handle.read().decode("utf-8", errors="replace")
            raw_lines = [line for line in tail.splitlines() if line.strip()]
        except OSError:
            pass
    return {
        "schema_version": SCHEMA,
        "record_type": "application",
        "timestamp_utc": utc_now(),
        "level": level,
        "tool": tool,
        "log_path": rel(log_path),
        "lines": [{"raw": line} for line in raw_lines[-max_lines:]],
    }


def _newest_root() -> Path | None:
    jobs = REPO_ROOT / "backend" / "jobs"
    try:
        roots = [
            p for p in jobs.iterdir()
            if p.is_dir() and p.name.startswith("finite-wing-gci-")
        ]
    except OSError:
        return None
    if not roots:
        return None
    incomplete = [p for p in roots if not (p / "evaluation.json").is_file()]
    pool = incomplete or roots
    return max(pool, key=lambda p: p.stat().st_mtime)


def _highest_level(root: Path) -> tuple[int | None, Path | None]:
    levels = []
    for p in root.glob("level-*"):
        if not p.is_dir():
            continue
        try:
            n = int(p.name.split("-", 1)[1])
        except (IndexError, ValueError):
            continue
        levels.append((n, p))
    if not levels:
        return None, None
    n, path = max(levels, key=lambda item: item[0])
    return n, path


def _active_log(level_dir: Path) -> tuple[str | None, Path | None]:
    candidates = []
    for tool in ("simpleFoam", "yPlus", "checkMeshAll", "checkMesh", "blockMesh"):
        name = f"log.{tool}"
        p = level_dir / name
        if p.is_file():
            candidates.append((p.stat().st_mtime, tool, p))
    if not candidates:
        return None, None
    _, tool, path = max(candidates)
    if tool == "checkMeshAll":
        tool = "checkMesh"
    if tool == "yPlus":
        tool = "simpleFoam"
    return tool, path


def _evaluation(root: Path) -> dict[str, Any] | None:
    p = root / "evaluation.json"
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
        return data if isinstance(data, dict) else None
    except ValueError:
        return None


def monitor(root: Path, *, interval: float, once: bool, app_lines: int) -> int:
    seen_events: set[str] = set()
    seen_errors: set[str] = set()
    last_app_key: tuple[str, tuple[str, ...]] | None = None
    while True:
        events_path = root / "events.jsonl"
        if events_path.is_file():
            for raw in events_path.read_text(encoding="utf-8", errors="replace").splitlines():
                if not raw.strip():
                    continue
                try:
                    row = json.loads(raw)
                except ValueError:
                    continue
                eid = str(row.get("event_id") or "")
                if eid in seen_events:
                    continue
                seen_events.add(eid)
                emit_raw_event(raw)
        errors_path = root / "errors.json"
        if errors_path.is_file():
            try:
                loaded = json.loads(errors_path.read_text(encoding="utf-8", errors="replace"))
                rows = loaded if isinstance(loaded, list) else []
            except ValueError:
                rows = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                eid = str(row.get("error_id") or "")
                if eid in seen_errors:
                    continue
                seen_errors.add(eid)
                emit("ERROR", row)
        level_num, level_dir = _highest_level(root)
        tool = None
        log_path = None
        if level_dir is not None:
            tool, log_path = _active_log(level_dir)
        evaluation = _evaluation(root)
        status = (
            evaluation.get("status")
            if isinstance(evaluation, dict)
            else ("running" if (root / "events.jsonl").is_file() else "waiting")
        )
        sys_payload = system_snapshot(
            root=root,
            level=level_num,
            tool=tool,
            log_path=log_path,
            extra={
                "run_status": status,
                "gate_failures": evaluation.get("gate_failures") if isinstance(evaluation, dict) else None,
            },
        )
        emit("SYSTEM", sys_payload)
        if log_path is not None and app_lines > 0:
            app_payload = application_tail(
                log_path,
                level=level_num,
                tool=tool,
                max_lines=app_lines,
            )
            raw_lines = tuple(item["raw"] for item in app_payload["lines"])
            app_key = (str(log_path), raw_lines)
            if app_key != last_app_key and raw_lines:
                emit("APP", app_payload)
                last_app_key = app_key
        if once:
            return 0
        time.sleep(interval)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", default=None, help="finite-wing-gci root or job id")
    parser.add_argument("--interval", type=float, default=float(os.environ.get("FOIL_WATCH_INTERVAL", "5")))
    parser.add_argument("--app-lines", type=int, default=24)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args(argv)
    if args.root:
        root = Path(args.root)
        if not root.is_dir():
            candidate = REPO_ROOT / "backend" / "jobs" / args.root
            root = candidate if candidate.is_dir() else root
    else:
        root = _newest_root()
    if not root or not root.is_dir():
        print("FAIL: no finite-wing-gci-* root found", file=sys.stderr)
        return 2
    root = root.resolve()
    return monitor(root, interval=args.interval, once=args.once, app_lines=args.app_lines)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except OSError:
            pass
        raise SystemExit(0)
