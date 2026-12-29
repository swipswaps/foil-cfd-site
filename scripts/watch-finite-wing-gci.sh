#!/usr/bin/env bash
# scripts/watch-finite-wing-gci.sh — verbatim finite-wing GCI telemetry.
#
# Delegates to scripts/finite_wing_telemetry.py which prints one JSON object
# per line with explicit record labels:
#   EVENT  <exact raw line from events.jsonl>
#   ERROR  <verbatim error record from errors.json>
#   SYSTEM <host/process/active-level snapshot>
#   APP    <verbatim relevant application log lines>
#
# Usage:
#   bash scripts/watch-finite-wing-gci.sh
#   bash scripts/watch-finite-wing-gci.sh backend/jobs/finite-wing-gci-...
#   bash scripts/watch-finite-wing-gci.sh --once [root]
#
# Env: FOIL_WATCH_INTERVAL (5).
set -o pipefail

main() {
    local repo_root script
    repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" || return 3
    script="$repo_root/scripts/finite_wing_telemetry.py"
    if [ ! -f "$script" ]; then
        printf 'FAIL: missing %s\n' "$script" >&2
        return 3
    fi
    exec python3 -u "$script" "$@"
}

main "$@"
# END watch-finite-wing-gci
