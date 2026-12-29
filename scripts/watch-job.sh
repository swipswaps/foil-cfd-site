#!/usr/bin/env bash
# watch-job.sh — live status/progress/event/system/application for one job.
#
# Reads the job artifacts directly, so it works even when the running backend
# predates the message API. Usage (any terminal):
#   bash scripts/watch-job.sh                 # newest job under backend/jobs
#   bash scripts/watch-job.sh <job-id|path>
#
# Env: FOIL_WATCH_INTERVAL (5), FOIL_STALL_SECONDS (60),
#      FOIL_SOLVER_TIMEOUT (1500), FOIL_SNAPPY_TIMEOUT (1200).
set -o pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INTERVAL="${FOIL_WATCH_INTERVAL:-5}"
ONCE=0
if [ "${1:-}" = "--once" ]; then
    ONCE=1
    shift
fi
JOB="${1:-}"
if [ -n "$JOB" ] && [ ! -d "$JOB" ]; then
    # Accept a bare job id as well as a path.
    JOB="$REPO_ROOT/backend/jobs/$JOB"
fi

if [ -z "$JOB" ]; then
    JOB="$(python3 - "$REPO_ROOT/backend/jobs" <<'PYV'
import os
import sys

root = sys.argv[1]
try:
    dirs = [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))]
except OSError:
    dirs = []
print(max((os.path.join(root, d) for d in dirs), key=os.path.getmtime) if dirs else "")
PYV
    )"
fi
if [ -z "$JOB" ]; then
    printf 'no job dirs under %s/backend/jobs\n' "$REPO_ROOT"
    exit 2
fi

exec python3 -u - "$JOB" "$INTERVAL" "$ONCE" <<'PY'
import datetime
import json
import os
import re
import sys
import time
from pathlib import Path

job = Path(sys.argv[1]).resolve()
interval = float(sys.argv[2])
once = len(sys.argv) > 3 and sys.argv[3] == "1"
job_id = job.name

TIME = re.compile(r"^Time = (?P<time>[-+0-9.eE]+)")
RESIDUAL = re.compile(
    r"^(?P<solver>\S+):\s+Solving for (?P<field>\S+), Initial residual = (?P<initial>[-+0-9.eE]+), "
    r"Final residual = (?P<final>[-+0-9.eE]+), No Iterations (?P<iterations>\d+)"
)
CONTINUITY = re.compile(
    r"time step continuity errors\s*:\s*sum local = (?P<local>[-+0-9.eE]+), "
    r"global = (?P<global>[-+0-9.eE]+), cumulative = (?P<cumulative>[-+0-9.eE]+)"
)
EXECUTION = re.compile(
    r"ExecutionTime = (?P<execution>[-+0-9.eE]+) s\s+ClockTime = (?P<clock>[-+0-9.eE]+) s"
)
WARN = re.compile(r"FOAM Warning|FOAM FATAL|bounding|\[timed out after")
MILESTONE = re.compile(r"^(End|Mesh OK|Finished meshing|Cells:|Writing|FOAM FATAL)")

TOOL_TIMEOUTS = {
    "blockMesh": int(os.getenv("FOIL_BLOCKMESH_TIMEOUT", "180")),
    "snappyHexMesh": int(os.getenv("FOIL_SNAPPY_TIMEOUT", "1200")),
    "checkMesh": int(os.getenv("FOIL_CHECKMESH_TIMEOUT", "180")),
    "simpleFoam": int(os.getenv("FOIL_SOLVER_TIMEOUT", "1500")),
}
STALL_SECONDS = int(os.getenv("FOIL_STALL_SECONDS", "5"))


def text(name):
    try:
        return (job / name).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def mtime(name):
    try:
        return (job / name).stat().st_mtime
    except OSError:
        return None


def iso(ts):
    if not ts:
        return ""
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_at(value):
    try:
        return datetime.datetime.strptime(
            value, "%Y-%m-%dT%H:%M:%SZ"
        ).replace(tzinfo=datetime.timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def first_at(records, tool=None):
    for record in records:
        if tool is None or record.get("tool") == tool:
            ts = parse_at(record.get("at"))
            if ts:
                return ts
    return None


def telemetry():
    rows = []
    for line in text("telemetry.jsonl").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def current_tool():
    for tool in ("simpleFoam", "checkMesh", "snappyHexMesh", "blockMesh"):
        if (job / f"log.{tool}").exists():
            return tool
    return None


def force_row():
    path = job / "postProcessing" / "forceCoeffs"
    files = sorted(path.glob("*/coefficient.dat"), key=lambda p: p.stat().st_mtime) if path.exists() else []
    if not files:
        return None, None, None, 0
    rows = [line for line in files[-1].read_text(errors="replace").splitlines()
            if line.strip() and not line.startswith("#")]
    if not rows:
        return None, None, None, 0
    values = rows[-1].split()

    def num(i):
        try:
            return float(values[i])
        except (IndexError, ValueError):
            return None

    return num(0), num(1), num(2), len(rows)


def block(tool):
    rows = text(f"log.{tool}").splitlines() if tool else []
    indices = [i for i, line in enumerate(rows) if TIME.match(line)]
    return rows[indices[-1]:] if indices else rows[-40:]


def progress(tool):
    time_value, cd, cl, force_rows = force_row()
    rows_block = block(tool)
    residuals = {}
    continuity = None
    execution = None
    for line in rows_block:
        match = TIME.match(line)
        if match:
            time_value = float(match.group("time"))
        match = RESIDUAL.match(line)
        if match:
            residuals[match.group("field")] = {
                "initial": float(match.group("initial")),
                "final": float(match.group("final")),
                "iterations": int(match.group("iterations")),
            }
        match = CONTINUITY.search(line)
        if match:
            continuity = {
                "local": float(match.group("local")),
                "global": float(match.group("global")),
                "cumulative": float(match.group("cumulative")),
            }
        match = EXECUTION.search(line)
        if match:
            execution = float(match.group("execution"))
    return {
        "tool": tool, "time": time_value, "cd": cd, "cl": cl,
        "force_rows": force_rows, "residuals": residuals,
        "continuity": continuity, "execution_time": execution,
    }


def application(tool):
    keep = []
    for line in block(tool):
        if TIME.match(line) or RESIDUAL.match(line) or CONTINUITY.search(line):
            keep.append(line.rstrip())
        elif EXECUTION.search(line) or WARN.search(line) or MILESTONE.match(line):
            keep.append(line.rstrip())
    return keep[-24:]


def pid_of(tool):
    if not tool:
        return None
    needle = f"{tool} -case {job}"
    try:
        entries = os.listdir("/proc")
    except OSError:
        return None
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            raw = Path(f"/proc/{entry}/cmdline").read_bytes()
        except OSError:
            continue
        if needle in raw.replace(b"\x00", b" ").decode(errors="replace"):
            return int(entry)
    return None


def proc_info(pid):
    if not pid:
        return None, None, None
    try:
        raw = Path(f"/proc/{pid}/stat").read_text(errors="replace")
        fields = raw[raw.rfind(")") + 2:].split()
        state = fields[0]
        cpu = round((int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK"), 1)
        rss = int(fields[21]) * 4096 // 1024
        return state, cpu, rss
    except (OSError, ValueError, IndexError):
        return None, None, None


def system(tool, records):
    now = time.time()
    start = first_at(records) or mtime("log.blockMesh") or job.stat().st_ctime
    log = job / f"log.{tool}" if tool else None
    log_stat = log.stat() if log is not None and log.exists() else None
    solver_start = first_at(records, "simpleFoam") or mtime("log.simpleFoam")
    timeout = TOOL_TIMEOUTS.get(tool or "")
    solver_elapsed = round(now - solver_start) if solver_start else None
    remaining = max(0, timeout - solver_elapsed) if timeout and solver_elapsed is not None else None
    load = None
    try:
        load = round(os.getloadavg()[0], 2)
    except (OSError, AttributeError):
        pass
    mem_available = mem_total = None
    meminfo = text("/proc/meminfo")
    for line in meminfo.splitlines():
        key, _, value = line.partition(":")
        try:
            kb = int(value.split()[0])
        except (IndexError, ValueError):
            continue
        if key == "MemAvailable":
            mem_available = kb
        elif key == "MemTotal":
            mem_total = kb
    disk_free = None
    try:
        stat = os.statvfs(job)
        disk_free = round(stat.f_bavail * stat.f_frsize / 1e9, 1)
    except OSError:
        pass
    pid = pid_of(tool)
    proc_state, proc_cpu, proc_rss = proc_info(pid)
    return {
        "elapsed_s": round(now - start),
        "solver_elapsed_s": solver_elapsed,
        "timeout_s": timeout,
        "timeout_remaining_s": remaining,
        "log_bytes": log_stat.st_size if log_stat else 0,
        "log_age_s": round(now - log_stat.st_mtime) if log_stat else None,
        "load1": load,
        "mem_available_kb": mem_available,
        "mem_total_kb": mem_total,
        "disk_free_gb": disk_free,
        "pid": pid,
        "proc_state": proc_state,
        "proc_cpu_s": proc_cpu,
        "proc_rss_kb": proc_rss,
    }


def events(records):
    found = []
    for name in ("blockMesh", "snappyHexMesh", "checkMesh", "simpleFoam"):
        ts = first_at(records, name) or mtime(f"log.{name}")
        if ts:
            found.append({"at": iso(ts), "kind": "event", "level": "info",
                          "phase": name, "message": f"{name} started"})
    for name, needle, message in (
        ("log.blockMesh", "\nEnd\n", "blockMesh: finished"),
        ("log.snappyHexMesh", "Finished meshing", "snappyHexMesh: finished meshing"),
        ("log.checkMesh", "Mesh OK", "checkMesh: Mesh OK"),
        ("log.simpleFoam", "\nEnd\n", "simpleFoam: finished"),
    ):
        if needle in text(name):
            found.append({"at": iso(mtime(name)), "kind": "event", "level": "ok",
                          "message": message})
    for record in records:
        if record.get("kind") in ("stall", "completed", "failed", "timeout"):
            found.append({
                "at": record.get("at"), "kind": record.get("kind"),
                "level": record.get("level", "info"),
                "message": record.get("message") or record.get("error") or "",
                "application": record.get("application") or [],
                "log_tail": record.get("log_tail"),
            })
    return found


def tool_finished(tool):
    if not tool:
        return False
    if tool == "checkMesh":
        body = text("log.checkMesh")
        return "Mesh OK" in body or "\nEnd\n" in body
    return "\nEnd\n" in text(f"log.{tool}")


def status(tool, records):
    for record in reversed(records):
        if record.get("kind") in ("completed", "failed"):
            return record["kind"]
    if tool and tool_finished(tool):
        return "finished"
    return "running" if tool else "queued"


seen = set()
print(f"job={job_id}\ndir={job}\n(Ctrl-C to stop; interval {interval:g}s)")


def show():
    records = telemetry()
    tool = current_tool()
    state = status(tool, records)
    prog = progress(tool)
    sysinfo = system(tool, records)
    print(f"\nstatus={state} tool={tool or '—'}")
    parts = [tool or "—"]
    if prog["time"] is not None:
        parts.append(f"Time {prog['time']:g}")
    if prog["cd"] is not None:
        parts.append(f"Cd {prog['cd']:.4f}")
    if prog["cl"] is not None:
        parts.append(f"Cl {prog['cl']:.4f}")
    for field, data in list(prog["residuals"].items())[:4]:
        parts.append(f"{field} {data['initial']:.1e}")
    if prog["continuity"]:
        parts.append(f"continuity {prog['continuity']['cumulative']:.1e}")
    if prog["execution_time"] is not None:
        parts.append(f"exec {prog['execution_time']:.0f}s")
    print("progress " + " · ".join(parts))
    sysparts = []
    if sysinfo["elapsed_s"] is not None:
        sysparts.append(f"elapsed {sysinfo['elapsed_s']}s")
    if sysinfo["solver_elapsed_s"] is not None:
        sysparts.append(f"tool {sysinfo['solver_elapsed_s']}s")
    if state == "running" and sysinfo["timeout_remaining_s"] is not None:
        sysparts.append(f"timeout {sysinfo['timeout_remaining_s']}s left")
    if sysinfo["log_age_s"] is not None:
        sysparts.append(f"log age {sysinfo['log_age_s']}s")
    if sysinfo["load1"] is not None:
        sysparts.append(f"load {sysinfo['load1']}")
    if sysinfo["mem_available_kb"] and sysinfo["mem_total_kb"]:
        sysparts.append(f"mem {sysinfo['mem_available_kb']/1e6:.1f}/{sysinfo['mem_total_kb']/1e6:.1f} GB")
    if sysinfo["disk_free_gb"] is not None:
        sysparts.append(f"disk {sysinfo['disk_free_gb']} GB")
    if sysinfo["pid"]:
        sysparts.append(f"pid {sysinfo['pid']} ({sysinfo['proc_state']})")
    print("system " + " · ".join(sysparts))
    for event in events(records):
        key = (event.get("at"), event.get("kind"), event.get("message"))
        if key in seen:
            continue
        seen.add(key)
        print(f"[{event.get('level')}] {event.get('kind')}: {event.get('message')}")
        for line in (event.get("application") or [])[-4:]:
            print(f"    {line}")
    output = application(tool)
    if output:
        print("solver output:")
        for line in output:
            print(f"    {line}")
    log_age = sysinfo["log_age_s"]
    if state == "running" and log_age is not None and log_age >= STALL_SECONDS:
        print(
            f"!! STALL {log_age}s in {tool}: "
            f"event={tool} phase running but the live log is not growing; "
            f"error={tool} idle {log_age}s with no new log bytes (threshold {STALL_SECONDS}s)"
        )
        print("    application (verbatim):")
        for line in output[-8:]:
            print(f"    {line}")
        print("    system " + " · ".join(sysparts))


while True:
    try:
        show()
    except Exception as exc:  # never die silently mid-solve
        print(f"watch error: {exc}")
    if once:
        break
    time.sleep(interval)
PY
