"""Static metadata for the bundled OpenFOAM cases.

The UI must not present a channel flow or an unverified external-aero template
as if it were a validated design result. This catalog carries the honest label,
the geometry kind, whether the case is external aerodynamics, whether it has
been verified on an OpenFOAM host, and the reference-area basis a force
coefficient needs.

The ``verified`` flag is deliberately conservative. A new case ships with
``verified=False`` until a host run produces ``postProcessing/forces`` and the
numbers are checked. Changing this flag is a claim, not a cleanup.
"""
from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EVIDENCE_DIR = REPO_ROOT / "docs" / "evidence"

CASE_CATALOG: dict[str, dict] = {
    "naca0012": {
        "case_id": "naca0012",
        "label": "Bundled 2D channel (placeholder)",
        "kind": "foil",
        "mesh": "blockMesh",
        "solver": "simpleFoam",
        "external_aero": False,
        "verified": True,
        "reference_area_basis": "unit depth (2D channel)",
        "note": (
            "Internal channel flow, not flow over a body. It exists so the "
            "solver path runs end to end; do not read it as an airfoil result."
        ),
    },
    "hydrofoil": {
        "case_id": "hydrofoil",
        "label": "3D NACA 0012 hydrofoil (1 m chord, 2 m span)",
        "kind": "foil",
        "mesh": "blockMesh+snappyHexMesh",
        "solver": "simpleFoam",
        "external_aero": True,
        "verified": True,
        "verified_at": "2026-12-25",
        "reference_area_basis": "planform area (chord x span)",
        "reference_area_m2": 2.0,
        "free_stream_speed_ms": 11.3,
        "fluid_density_kg_m3": 1025.0,
        "drag_axis": "x",
        "lift_axis": "z",
        "note": (
            "Verified on an OpenFOAM host 2026-12-25: 3D NACA 0012 wing "
            "(1 m chord, 2 m span, 4 degrees nose-up) at 11.3 m/s in seawater; "
            "Cd 0.0405, Cl 0.2256 with a 2 m^2 planform area (job 3c9e1382). "
            "Screening evidence only, not a cavitation or structural design."
        ),
    },
    "building": {
        "case_id": "building",
        "label": "External bluff body (building screening)",
        "kind": "building",
        "mesh": "blockMesh+snappyHexMesh",
        "solver": "simpleFoam",
        "external_aero": True,
        "verified": True,
        "verified_at": "2026-12-05",
        "reference_area_basis": "projected frontal area",
        "reference_area_m2": 2.0,
        "free_stream_speed_ms": 10.0,
        "fluid_density_kg_m3": 1.225,
        "drag_axis": "x",
        "lift_axis": "z",
        "note": (
            "Verified on an OpenFOAM host 2026-12-05: Cd 1.148, Cl -0.0187 at "
            "10 m/s with a 2 m^2 reference area (job e607a317). Screening "
            "evidence only, not an ASCE/SEI 7-22 design load."
        ),
    },
}

# Benchmarks are validation cases, not customer cases. They are hidden from the
# app selector (the frontend filters `benchmark`) and stay unverified until the
# host bench writes its evidence.
for _shape, _area, _target_cd in (("cube", 1.0, 1.05), ("cylinder", 2.0, 1.20)):
    for _level in ("coarse", "medium", "fine"):
        _case_id = f"bench-{_shape}-{_level}"
        CASE_CATALOG[_case_id] = {
            "case_id": _case_id,
            "label": f"{_shape.title()} benchmark · {_level} mesh",
            "kind": "building",
            "mesh": "blockMesh+snappyHexMesh",
            "solver": "simpleFoam",
            "external_aero": True,
            "verified": False,
            "benchmark": True,
            "reference_area_basis": "projected frontal area",
            "reference_area_m2": _area,
            "free_stream_speed_ms": 10.0,
            "fluid_density_kg_m3": 1.225,
            "drag_axis": "x",
            "lift_axis": "z",
            "target_cd": _target_cd,
            "note": (
                f"Validation benchmark (published Cd ~{_target_cd}). Not a customer "
                "case; verification follows docs/EXTERNAL-AERO-VALIDATION.md."
            ),
        }


def list_cases() -> list[dict]:
    return [dict(info) for info in CASE_CATALOG.values()]


def get_case(case_id: str) -> dict | None:
    info = CASE_CATALOG.get(case_id)
    return dict(info) if info else None


def evidence_path(case_id: str) -> Path:
    """Where a verified external case must record its measured host run."""
    return EVIDENCE_DIR / f"external-case-{case_id}.json"


def verification_problem(case_id: str) -> str | None:
    """Return a reason an external case must not be called verified, or None.

    A non-external case (the channel placeholder) is exempt: its evidence is
    the CI solve itself. An external case may only set ``verified=True`` when a
    committed evidence file records the run and the measured coefficients. This
    makes a false verification claim a failing test instead of a silent edit.
    """
    info = CASE_CATALOG.get(case_id)
    if info is None:
        return f"unknown case {case_id!r}"
    if not info.get("external_aero") or not info.get("verified"):
        return None
    path = evidence_path(case_id)
    if not path.is_file():
        return f"{case_id} is verified but {path} is missing"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return f"{path} is unreadable: {exc}"
    required = ("case_id", "measured_at", "forces_present", "drag_coefficient")
    missing = [key for key in required if key not in data]
    if missing:
        return f"{path} is missing keys {missing}"
    if data["case_id"] != case_id:
        return f"{path} records case_id {data['case_id']!r}, not {case_id!r}"
    if data["forces_present"] is not True:
        return f"{path} does not record forces_present=true"
    if not isinstance(data["drag_coefficient"], (int, float)):
        return f"{path} does not record a numeric drag_coefficient"
    return None


def verification_problems() -> dict[str, str]:
    problems: dict[str, str] = {}
    for case_id in CASE_CATALOG:
        problem = verification_problem(case_id)
        if problem:
            problems[case_id] = problem
    return problems
