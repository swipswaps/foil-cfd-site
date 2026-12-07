#!/usr/bin/env bash
# bench-external-aero.sh — host benchmark: cube + cylinder at three mesh levels.
#
# Compares the medium Cd against a published target, checks mesh independence
# (medium vs fine), and writes docs/evidence/external-bench-<utc>.json.
#
# Usage (on the OpenFOAM host):
#   bash scripts/bench-external-aero.sh
#   FOIL_API=http://127.0.0.1:8002 FOIL_MAX_WAIT=2400 bash scripts/bench-external-aero.sh
#
# Exit: 0 accepted, 1 a benchmark failed / outside tolerance, 2 setup.
set -o pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API="${FOIL_API:-http://127.0.0.1:8002}"
MAX_WAIT="${FOIL_MAX_WAIT:-2400}"
if [ "${FOIL_CYLINDER_URANS:-0}" = "1" ]; then
    export FOIL_SOLVER_TIMEOUT="${FOIL_SOLVER_TIMEOUT:-3600}"
    if [ -z "${FOIL_MAX_WAIT:-}" ]; then MAX_WAIT=3600; fi
fi
OUT="${BENCH_OUT:-$REPO_ROOT/docs/evidence/external-bench-$(date -u +%Y%m%dT%H%M%SZ).json}"

log() { printf '[%s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }

main() {
    cd "$REPO_ROOT" || return 3
    command -v docker >/dev/null || { log "FAIL: docker not on PATH"; return 2; }
    command -v curl >/dev/null || { log "FAIL: curl not on PATH"; return 2; }
    command -v python3 >/dev/null || { log "FAIL: python3 not on PATH"; return 2; }

    log "generating bench cases"
    if ! python3 scripts/make_bench_cases.py; then
        log "FAIL: case generation"
        return 2
    fi

    log "building the OpenFOAM backend (cases baked into the image)"
    if ! docker compose -f docker-compose.openfoam.yml up -d --build backend; then
        log "FAIL: backend build"
        return 2
    fi
    local i=0
    until curl -fsS -m 5 "$API/api/health" > /dev/null; do
        i=$((i + 1))
        if [ "$i" -gt 60 ]; then
            log "FAIL: backend health did not answer"
            return 2
        fi
        sleep 2
    done

    mkdir -p "$(dirname "$OUT")"
    log "running benchmark solves (FOIL_BENCH_SHAPES=${FOIL_BENCH_SHAPES:-cube,cylinder})"
    python3 - "$API" "$MAX_WAIT" "$OUT" <<'PY'
import json
import os
import sys
import time
import urllib.request

api, max_wait, out_path = sys.argv[1], int(sys.argv[2]), sys.argv[3]
targets = {"cube": 1.05, "cylinder": 1.20}
SPEED_MS = 1.5  # matches make_bench_cases.py; Re = 1.5 * 1 m / 1.5e-5 ~ 1e5
NU = 1.5e-5
all_levels = ["coarse", "medium", "fine"]
levels = [
    l.strip()
    for l in os.environ.get("FOIL_BENCH_LEVELS", ",".join(all_levels)).split(",")
    if l.strip() in all_levels
] or all_levels
shapes = [
    s.strip()
    for s in os.environ.get("FOIL_BENCH_SHAPES", "cube,cylinder").split(",")
    if s.strip() in targets
] or list(targets)
urans = os.environ.get("FOIL_CYLINDER_URANS", "") == "1"
results = {}


def case_name(shape, level):
    if shape == "cylinder" and urans:
        return f"bench-cylinder-urans-{level}"
    return f"bench-{shape}-{level}"


def get(path):
    with urllib.request.urlopen(api + path, timeout=30) as res:
        return json.load(res)


def post(path, body):
    data = json.dumps(body).encode()
    req = urllib.request.Request(
        api + path, data=data,
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.load(res)


def run(case_id):
    job = post("/api/solve", {"case_id": case_id})
    job_id = job.get("job_id")
    print(f"  {case_id}: job {job_id}")
    start = time.monotonic()
    last_line = None
    last_system = None
    seen = set()
    while time.monotonic() - start < max_wait:
        status = get(f"/api/jobs/{job_id}")
        prog = status.get("progress") or {}
        system = status.get("system") or {}
        tool = status.get("tool") or ""
        residuals = " ".join(
            f"{field} {data.get('initial'):.1e}"
            for field, data in list((prog.get("residuals") or {}).items())[:4]
            if isinstance(data.get("initial"), (int, float))
        )
        continuity = (prog.get("continuity") or {}).get("cumulative")
        parts = [case_id, tool]
        if prog.get("time") is not None:
            parts.append(f"Time {prog['time']:g}")
        if prog.get("cd") is not None:
            parts.append(f"Cd {prog['cd']:.4f}")
        if prog.get("cl") is not None:
            parts.append(f"Cl {prog['cl']:.4f}")
        if residuals:
            parts.append(residuals)
        if isinstance(continuity, (int, float)):
            parts.append(f"continuity {continuity:.2e}")
        if prog.get("execution_time") is not None:
            parts.append(f"exec {prog['execution_time']:.0f}s")
        line = "  " + " · ".join(parts)
        if line != last_line:
            print(line)
            last_line = line
        sysparts = []
        if system.get("elapsed_s") is not None:
            sysparts.append(f"elapsed {system['elapsed_s']}s")
        if system.get("timeout_remaining_s") is not None:
            sysparts.append(f"timeout {system['timeout_remaining_s']}s left")
        if system.get("log_age_s") is not None:
            sysparts.append(f"log age {system['log_age_s']}s")
        if system.get("load1") is not None:
            sysparts.append(f"load {system['load1']}")
        if system.get("mem_available_kb") and system.get("mem_total_kb"):
            sysparts.append(
                f"mem {system['mem_available_kb'] / 1e6:.1f}/{system['mem_total_kb'] / 1e6:.1f} GB"
            )
        if system.get("disk_free_gb") is not None:
            sysparts.append(f"disk {system['disk_free_gb']} GB")
        if system.get("pid"):
            sysparts.append(f"pid {system['pid']} ({system.get('proc_state')})")
        sysline = "  " + " · ".join(sysparts)
        if sysline != last_system:
            print(sysline)
            last_system = sysline
        for event in status.get("events") or []:
            if event.get("kind") == "progress":
                continue
            key = (event.get("at"), event.get("kind"), event.get("message"))
            if key in seen:
                continue
            seen.add(key)
            level = event.get("level") or "info"
            print(f"  [{level}] {event.get('kind')}: {event.get('message') or event.get('error') or ''}")
            for app_line in (event.get("application") or [])[-4:]:
                print(f"        {app_line}")
        if status.get("stalled"):
            print(f"  STALL {case_id}: {status.get('stall_seconds')}s in {tool}")
            tail = status.get("log_tail") or ""
            if tail:
                print(tail[-1500:])
        if status.get("status") in ("completed", "failed"):
            if status.get("status") != "completed":
                return {"error": status.get("error") or "job failed"}
            return get(f"/api/jobs/{job_id}/analysis")
        time.sleep(5)
    return {"error": f"timeout after {max_wait}s"}


for shape in shapes:
    for level in levels:
        case_id = case_name(shape, level)
        analysis = run(case_id)
        if "error" in analysis:
            print(f"  FAIL {case_id}: {analysis['error']}")
            results[case_id] = {"error": analysis["error"]}
            continue
        coefs = analysis.get("force_coefficients") or {}
        forces = analysis.get("forces") or {}
        cd = coefs.get("Cd", forces.get("drag_coefficient"))
        cl = coefs.get("Cl", forces.get("lift_coefficient"))
        results[case_id] = {
            "Cd": cd, "Cl": cl,
            "source": analysis.get("source"),
            "note": analysis.get("note"),
        }
        print(f"  {case_id}: Cd={cd} Cl={cl}")

failed = []
check_level = "medium" if "medium" in levels else levels[-1]
for shape in shapes:
    target = targets[shape]
    cds = {}
    for level in levels:
        value = results.get(case_name(shape, level), {}).get("Cd")
        if value is None:
            failed.append(f"{shape}/{level}: no Cd")
            continue
        cds[level] = float(value)
        if level == check_level and abs(cds[level] - target) / target > 0.15:
            failed.append(f"{shape}/medium: Cd {cds[level]:.3f} vs target {target} (>15%)")
    if "coarse" in cds and "medium" in cds and "fine" in cds:
        for a, b in (("coarse", "medium"), ("medium", "fine")):
            change = abs(cds[b] - cds[a]) / max(cds[a], 1e-9)
            if change > 0.10:
                failed.append(f"{shape}: {a}->{b} Cd change {change:.1%} (>10%)")

payload = {
    "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "api": api,
    "free_stream_speed_ms": SPEED_MS,
    "reynolds": SPEED_MS * 1.0 / NU,
    "shapes": shapes,
    "levels": levels,
    "model": "urans" if urans else "steady",
    "targets": targets,
    "results": results,
    "failed": failed,
    "verdict": "PASS" if not failed else "FAIL",
}
with open(out_path, "w", encoding="utf-8") as fh:
    json.dump(payload, fh, indent=2)
    fh.write("\n")
print(f"bench verdict: {payload['verdict']} -> {out_path}")
for item in failed:
    print(f"  FAIL {item}")
raise SystemExit(0 if not failed else 1)
PY
    local rc=$?
    log "bench rc=$rc evidence=$OUT"
    return "$rc"
}

main "$@"
