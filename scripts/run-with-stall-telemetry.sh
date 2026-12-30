#!/usr/bin/env bash
# run-with-stall-telemetry.sh — stream a command and emit STALL telemetry on >2 s silence.
#
# Usage:
#   bash scripts/run-with-stall-telemetry.sh [--stall-seconds 2] -- <command...>
#
# Do not pipe this through tail; it already emits progress/STALL lines and
# mirrors every telemetry row to logs/stall-telemetry-<utc>-<pid>.jsonl.
set -o pipefail

main() {
    local repo_root
    repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" || return 3
    python3 "$repo_root/scripts/run_with_stall_telemetry.py" "$@"
}

main "$@"
