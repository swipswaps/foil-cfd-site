#!/usr/bin/env bash
# scripts/gci-stl-e2e.sh — arbitrary STL/OBJ 3-level GCI runner (evidence gate).
# Usage: bash scripts/gci-stl-e2e.sh [--fixture PATH] [--units m] [--iterations N] [--out DIR]
# If OpenFOAM is not on PATH, prints a labelled synthetic preview and never
# writes docs/evidence/gci-stl-benchmark.json.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec python3 "$REPO_ROOT/scripts/gci_stl_e2e.py" "$@"
