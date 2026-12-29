#!/usr/bin/env bash
# start-local.sh — one-command local FOIL.CFD stack with transparent telemetry.
#
# Starts/reuses the OpenFOAM backend, builds the same-origin app, serves it on
# 127.0.0.1, prints the browser URL, and streams EVENT/ERROR/SYSTEM/APP JSON
# lines while writing the same JSONL log under logs/local-stack-*.jsonl.
#
# Usage:
#   bash scripts/start-local.sh                 # serve http://127.0.0.1:4174/foil-cfd-site/
#   bash scripts/start-local.sh --open          # also open the browser
#   bash scripts/start-local.sh --check         # start, verify UI + API, then stop
#   bash scripts/start-local.sh --no-build      # reuse existing dist/
#   bash scripts/start-local.sh --no-start-backend
#   bash scripts/start-local.sh --port 4400 --api http://127.0.0.1:8002
set -o pipefail

main() {
    local repo_root script
    repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" || return 3
    script="$repo_root/scripts/local_stack.py"
    if [ ! -f "$script" ]; then
        printf 'FAIL: missing %s\n' "$script" >&2
        return 3
    fi
    exec python3 "$script" "$@"
}

main "$@"
# END start-local.sh
