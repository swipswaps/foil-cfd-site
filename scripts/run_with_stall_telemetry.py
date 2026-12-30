#!/usr/bin/env python3
"""Run a command while streaming output and emitting telemetry on >2 s stalls.

Usage:
  python3 scripts/run_with_stall_telemetry.py [--stall-seconds 2] -- <command...>

Prints the child's output unchanged. If no output arrives for at least the
stall threshold (default 2 s), emits a STALL JSON line with elapsed time,
silence age, child PID/state/RSS/CPU, load1 and the last output line. Every
telemetry line is also appended to logs/stall-telemetry-<utc>-<pid>.jsonl so a
downstream pipe (for example `| tail`) cannot hide the stall record.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import select
import shlex
import subprocess
import sys
import time
from pathlib import Path


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def load1() -> float | None:
    try:
        return float(Path("/proc/loadavg").read_text(encoding="utf-8").split()[0])
    except (OSError, ValueError, IndexError):
        return None


def proc_stats(pid: int) -> dict:
    stats: dict[str, object] = {"state": None, "rss_kb": None, "cpu_ticks": None}
    try:
        text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        fields = text[text.rfind(")") + 2:].split()
        stats["state"] = fields[0] if fields else None
        if len(fields) > 21:
            stats["cpu_ticks"] = int(fields[11]) + int(fields[12])
            stats["rss_kb"] = int(fields[21]) * 4
    except (OSError, ValueError, IndexError):
        pass
    return stats


def emit(line: str, log_path: Path | None, payload: dict | None = None) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()
    if log_path is None or payload is None:
        return
    try:
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, separators=(",", ":")) + "\n")
    except OSError:
        pass


def main() -> int:
    args = sys.argv[1:]
    stall_seconds = 2.0
    if len(args) >= 2 and args[0] == "--stall-seconds":
        try:
            stall_seconds = max(0.5, float(args[1]))
        except ValueError:
            sys.stderr.write("--stall-seconds must be a number\n")
            return 2
        args = args[2:]
    if args[:1] == ["--"]:
        args = args[1:]
    if not args:
        sys.stderr.write("usage: run_with_stall_telemetry.py [--stall-seconds 2] -- <command...>\n")
        return 2

    repo_root = Path(__file__).resolve().parent.parent
    logs_dir = repo_root / "logs"
    try:
        logs_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    log_path = logs_dir / f"stall-telemetry-{utc_now().replace(':', '').replace('-', '')}-{os.getpid()}.jsonl"
    command_text = " ".join(shlex.quote(arg) for arg in args)
    started = time.monotonic()
    start_payload = {
        "kind": "RUN",
        "timestamp_utc": utc_now(),
        "command": command_text,
        "stall_seconds": stall_seconds,
        "log_path": str(log_path),
    }
    emit(f"EVENT {json.dumps(start_payload, separators=(',', ':'))}", log_path, start_payload)

    try:
        child = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
        )
    except OSError as exc:
        payload = {
            "kind": "ERROR",
            "timestamp_utc": utc_now(),
            "command": command_text,
            "error": f"{type(exc).__name__}: {exc}",
        }
        emit(f"ERROR {json.dumps(payload, separators=(',', ':'))}", log_path, payload)
        return 2

    fd = child.stdout.fileno() if child.stdout is not None else None
    last_output = time.monotonic()
    last_emit = last_output
    last_line = ""
    partial = ""
    rc: int
    try:
        while True:
            now = time.monotonic()
            ready: list[int] = []
            if fd is not None:
                ready, _, _ = select.select([fd], [], [], 0.2)
            if ready and fd is not None:
                chunk = os.read(fd, 8192)
                if not chunk:
                    break
                text = chunk.decode("utf-8", errors="replace")
                sys.stdout.write(text)
                sys.stdout.flush()
                last_output = now
                combined = partial + text
                lines = combined.splitlines()
                if lines:
                    last_line = lines[-1][-240:]
                partial = combined.split("\n")[-1][-240:] if not combined.endswith("\n") else ""
            if child.poll() is not None and not ready:
                break
            now = time.monotonic()
            silent_for = now - last_output
            emit_interval = max(1.0, stall_seconds)
            if silent_for >= stall_seconds and (now - last_emit) >= emit_interval:
                stats = proc_stats(child.pid)
                payload = {
                    "kind": "STALL",
                    "timestamp_utc": utc_now(),
                    "command": command_text,
                    "pid": child.pid,
                    "elapsed_s": round(now - started, 2),
                    "silent_s": round(silent_for, 2),
                    "last_output_age_s": round(silent_for, 2),
                    "state": stats.get("state") if child.poll() is None else "exited",
                    "rss_kb": stats.get("rss_kb"),
                    "cpu_ticks": stats.get("cpu_ticks"),
                    "load1": load1(),
                    "last_line": last_line,
                    "log_path": str(log_path),
                }
                emit(f"STALL {json.dumps(payload, separators=(',', ':'))}", log_path, payload)
                last_emit = now
        rc = child.wait()
    except KeyboardInterrupt:
        child.terminate()
        try:
            rc = child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            rc = child.wait()
        payload = {
            "kind": "INTERRUPT",
            "timestamp_utc": utc_now(),
            "command": command_text,
            "rc": rc,
            "elapsed_s": round(time.monotonic() - started, 2),
        }
        emit(f"EVENT {json.dumps(payload, separators=(',', ':'))}", log_path, payload)
        return 130
    finally:
        if child.stdout is not None:
            child.stdout.close()

    exit_payload = {
        "kind": "EXIT",
        "timestamp_utc": utc_now(),
        "command": command_text,
        "rc": rc,
        "elapsed_s": round(time.monotonic() - started, 2),
        "log_path": str(log_path),
    }
    emit(f"EVENT {json.dumps(exit_payload, separators=(',', ':'))}", log_path, exit_payload)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
