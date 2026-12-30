#!/usr/bin/env bash
# gh-run-watch-telemetry.sh — watch a GitHub Actions run with >2 s stall telemetry.
#
# Usage:
#   bash scripts/gh-run-watch-telemetry.sh <run-id> [gh run watch args...]
#
# Example:
#   bash scripts/gh-run-watch-telemetry.sh 52844589092 --exit-status --interval 15
#
# Do not pipe through tail; STALL lines every >2 s of silence and the full
# transcript are written to logs/stall-telemetry-<utc>-<pid>.jsonl.
set -o pipefail

main() {
    local repo_root
    repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" || return 3
    if [ "$#" -lt 1 ]; then
        printf '%s\n' 'usage: gh-run-watch-telemetry.sh <run-id> [gh run watch args...]' >&2
        return 2
    fi
    python3 "$repo_root/scripts/run_with_stall_telemetry.py" --stall-seconds 2 -- gh run watch "$@"
}

main "$@"
