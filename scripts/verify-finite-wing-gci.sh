#!/usr/bin/env bash
# scripts/verify-finite-wing-gci.sh — verify, export and summarize a GCI run.
#
# Thin wrapper for scripts/finite_wing_gci_verify.py. Reads the canonical
# evaluation.json/gci.json/events.jsonl/errors.json, verifies hashes and
# counts, writes evaluation-summary.json + gci_errors.json +
# telemetry-once.jsonl, and prints the verbatim EVENT/ERROR/SYSTEM/APP records.
# It never overwrites evaluation.json.
#
# Usage:
#   bash scripts/verify-finite-wing-gci.sh [root]
#   bash scripts/verify-finite-wing-gci.sh --require-pass [root]
#   bash scripts/verify-finite-wing-gci.sh --ui [root]
#
# Env: FOIL_GCI_ROOT (default: newest finite-wing-gci-* root).
set -o pipefail

main() {
    local repo_root script
    repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" || return 3
    script="$repo_root/scripts/finite_wing_gci_verify.py"
    if [ ! -f "$script" ]; then
        printf 'FAIL: missing %s\n' "$script" >&2
        return 3
    fi
    exec python3 -u "$script" "$@"
}

main "$@"
# END verify-finite-wing-gci
