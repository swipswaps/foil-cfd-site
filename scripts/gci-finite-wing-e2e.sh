#!/usr/bin/env bash
# scripts/gci-finite-wing-e2e.sh — reusable finite-span 3D structured GCI runner.
#
# Thin wrapper around scripts/finite_wing_gci_e2e.py. It generates the graded
# half-wing mesh family, runs blockMesh/checkMesh/simpleFoam/yPlus, applies the
# GCI + y+ gates, and writes event/error/evaluation telemetry plus the gated
# evidence JSON.
#
# Usage:
#   bash scripts/gci-finite-wing-e2e.sh --mesh-only
#   bash scripts/gci-finite-wing-e2e.sh --levels 1 2 3 --iterations 1200
#   bash scripts/gci-finite-wing-e2e.sh --resume
set -o pipefail

main() {
    local repo_root script
    repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" || return 3
    script="$repo_root/scripts/finite_wing_gci_e2e.py"
    if [ ! -f "$script" ]; then
        printf 'FAIL: missing %s\n' "$script" >&2
        return 3
    fi
    exec python3 "$script" "$@"
}

main "$@"
# END finite-wing-gci-e2e
