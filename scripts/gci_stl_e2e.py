#!/usr/bin/env python3
"""Run the arbitrary STL/OBJ 3-level GCI workflow and apply the evidence gate."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND = REPO_ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import gci_stl  # noqa: E402
from forces_reader import summarize_force_coefficients, summarize_forces  # noqa: E402
from hydrofoil_study import parse_y_plus_log  # noqa: E402

EVIDENCE = REPO_ROOT / "docs" / "evidence" / "gci-stl-benchmark.json"
ATTEMPT_EVIDENCE = REPO_ROOT / "docs" / "evidence" / "gci-stl-benchmark-attempt.json"
OPENFOAM_TOOLS = ("blockMesh", "snappyHexMesh", "checkMesh", "simpleFoam")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run(command: list[str], log_path: Path, timeout: int | None = None) -> int:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("wb") as sink:
        proc = subprocess.Popen(command, stdout=sink, stderr=subprocess.STDOUT)
        try:
            return proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            return 124


def _check_h_ratios(levels: list[dict]) -> dict:
    ordered = sorted(levels, key=lambda row: row["h_m"])
    if len(ordered) != 3:
        return {"ok": False, "reason": "expected three levels"}
    h1, h2, h3 = (row["h_m"] for row in ordered)
    r21 = h2 / h1
    r32 = h3 / h2
    return {
        "ok": r21 >= 1.3 and r32 >= 1.3,
        "r21": r21,
        "r32": r32,
        "h_fine_m": h1,
        "h_medium_m": h2,
        "h_coarse_m": h3,
    }


def _run_level(
    root: Path,
    level: int,
    source_bytes: bytes,
    source_name: str,
    units: str,
    spec: dict,
    iterations: int,
    turbulence: str,
    wall_layers: bool,
) -> tuple[dict, dict]:
    case_dir = root / f"level-{level}"
    manifest = gci_stl.build_stl_gci_case(
        case_dir,
        source_bytes,
        source_name,
        units,
        spec,
        level=level,
        iterations=iterations,
        turbulence=turbulence,
        wall_layers=wall_layers,
    )
    ref = manifest["reference_values"]
    started = time.time()
    tools = [
        ("blockMesh", ["blockMesh", "-case", str(case_dir)], "log.blockMesh", 300),
    ]
    if (case_dir / "system" / "surfaceFeatureExtractDict").is_file():
        tools.append((
            "surfaceFeatureExtract",
            ["surfaceFeatureExtract", "-case", str(case_dir)],
            "log.surfaceFeatureExtract",
            120,
        ))
    tools.extend([
        ("snappyHexMesh", ["snappyHexMesh", "-case", str(case_dir), "-overwrite"], "log.snappyHexMesh", 1200),
        ("checkMesh", ["checkMesh", "-case", str(case_dir)], "log.checkMesh", 300),
        ("simpleFoam", ["simpleFoam", "-case", str(case_dir)], "log.simpleFoam", 1800),
    ])
    for name, command, log_name, timeout in tools:
        rc = _run(command, case_dir / log_name, timeout)
        if rc != 0:
            raise RuntimeError(f"level {level} {name} failed rc={rc}; log {case_dir / log_name}")
    check = gci_stl.parse_checkmesh_log(
        (case_dir / "log.checkMesh").read_text(encoding="utf-8", errors="replace")
    )
    if not check["mesh_ok"] or check["cells"] <= 0:
        raise RuntimeError(
            f"level {level} checkMesh gate failed: mesh_ok={check['mesh_ok']} cells={check['cells']}"
        )
    check_all_rc = _run(
        ["checkMesh", "-case", str(case_dir), "-allGeometry", "-allTopology"],
        case_dir / "log.checkMeshAll",
        300,
    )
    check_all = (
        gci_stl.parse_checkmesh_log(
            (case_dir / "log.checkMeshAll").read_text(encoding="utf-8", errors="replace")
        )
        if check_all_rc == 0
        else {"failed_mesh_checks": -1, "concave_cells": None}
    )
    boundary_text = (case_dir / "constant" / "polyMesh" / "boundary").read_text(
        encoding="utf-8", errors="replace"
    )
    patches = gci_stl.parse_boundary_patches(boundary_text)
    wall_patch = gci_stl.validate_wall_patch(patches, manifest.get("wall_patch", "body"))

    last_time = str(iterations)
    text_dirs = [p.name for p in case_dir.iterdir() if p.is_dir() and p.name.isdigit()]
    if text_dirs:
        last_time = max(text_dirs, key=lambda value: float(value))
    yplus_rc = _run(
        ["simpleFoam", "-case", str(case_dir), "-postProcess", "-time", last_time, "-func", "yPlus"],
        case_dir / "log.yPlus",
        120,
    )
    y_plus = (
        parse_y_plus_log(
            (case_dir / "log.yPlus").read_text(encoding="utf-8", errors="replace"),
            patch=wall_patch,
        )
        if yplus_rc == 0
        else None
    )
    coefficients = summarize_force_coefficients(case_dir) or {}
    cd = coefficients.get("Cd")
    cl = coefficients.get("Cl")
    coefficient_source = "forceCoeffs"
    if cd is None or cl is None:
        forces = summarize_forces(
            case_dir,
            reference_area_m2=ref["reference_area_m2"],
            speed_ms=ref["speed_ms"],
            density_kg_m3=ref["rho_kg_m3"],
        ) or {}
        cd = forces.get("drag_coefficient")
        cl = forces.get("lift_coefficient")
        coefficient_source = "forces"
    if cd is None or cl is None:
        raise RuntimeError(f"level {level} produced no force coefficients")
    drift_path = None
    for candidate in (case_dir / "postProcessing" / "forceCoeffs").glob("*/coefficient.dat"):
        drift_path = candidate
    drift = gci_stl.coefficient_drift(drift_path) if drift_path else {}
    residuals = gci_stl.parse_residual_history(
        (case_dir / "log.simpleFoam").read_text(encoding="utf-8", errors="replace")
    )
    domain_volume = float(manifest["domain_volume_m3"])
    h_m = (domain_volume / float(check["cells"])) ** (1.0 / 3.0)
    log_hashes = {
        name: _sha256(case_dir / name)
        for name in (
            "log.blockMesh", "log.surfaceFeatureExtract", "log.snappyHexMesh",
            "log.checkMesh", "log.checkMeshAll", "log.simpleFoam", "log.yPlus",
        )
        if (case_dir / name).is_file()
    }
    level_row = {
        "level": level,
        "cells": check["cells"],
        "h_m": h_m,
        "h_basis": "actual_checkMesh_cells_and_blockMesh_domain_volume",
        "domain_volume_m3": domain_volume,
        "cd": float(cd),
        "cl": float(cl),
        "coefficient_source": coefficient_source,
        "mesh_ok": check["mesh_ok"],
        "checkmesh": check,
        "checkmesh_all_advisory": check_all,
        "boundary_patches": patches,
        "wall_patch": wall_patch,
        "patches": sorted(patches),
        "iterations": iterations,
        "elapsed_s": round(time.time() - started, 1),
        "y_plus": y_plus,
        "residuals": residuals,
        "coefficient_drift": drift,
        "log_hashes": log_hashes,
    }
    manifest["level_result"] = level_row
    (case_dir / "gci-level.json").write_text(
        json.dumps(level_row, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest, level_row


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", default=str(REPO_ROOT / "backend" / "fixtures" / "gci-ellipsoid.stl"))
    parser.add_argument("--units", default="m")
    parser.add_argument("--iterations", type=int, default=None)
    parser.add_argument("--turbulence", default=None, choices=["kOmegaSST", "kEpsilon", "laminar"])
    parser.add_argument("--wall-layers", action="store_true")
    parser.add_argument("--out", default=None)
    parser.add_argument("--levels", nargs="+", type=int, default=[1, 2, 3])
    args = parser.parse_args(argv)

    fixture_path = Path(args.fixture).resolve()
    if not fixture_path.is_file():
        parser.error(f"fixture not found: {fixture_path}")
    fixture_bytes = fixture_path.read_bytes()
    fixture_manifest_path = fixture_path.with_suffix(".manifest.json")
    if fixture_manifest_path.is_file():
        fixture_manifest = json.loads(fixture_manifest_path.read_text(encoding="utf-8"))
        spec = dict(fixture_manifest.get("reference_values") or {})
    else:
        spec = {
            "speed_ms": 10.0,
            "reference_values_source": "derived_from_bounds",
        }
    iterations = args.iterations if args.iterations is not None else int(spec.get("iterations", 200))
    spec["iterations"] = iterations
    if args.turbulence:
        spec["turbulence"] = args.turbulence
    if args.wall_layers:
        spec["wall_layers"] = True
    source = gci_stl.inspect_source(fixture_bytes, fixture_path.name, args.units)
    reference = gci_stl.normalize_reference_values(
        spec, source, iterations=iterations,
        turbulence=spec.get("turbulence", "kOmegaSST"),
        wall_layers=bool(spec.get("wall_layers", False)),
    )
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    root = Path(args.out) if args.out else REPO_ROOT / "backend" / "jobs" / f"gci-stl-e2e-{stamp}"
    root.mkdir(parents=True, exist_ok=True)
    (root / "source").mkdir(exist_ok=True)
    stored = root / "source" / f"body.{source['format']}"
    stored.write_bytes(fixture_bytes)
    if _sha256(stored) != source["sha256"]:
        print("FAIL: stored fixture SHA-256 mismatch", file=sys.stderr)
        return 2

    missing = [tool for tool in OPENFOAM_TOOLS if shutil.which(tool) is None]
    if missing:
        preview = {
            "status": "inconclusive",
            "synthetic": True,
            "mesh_mode": "snappyStl3d",
            "method": "synthetic-preview (arbitrary STL/OBJ snappy)",
            "note": (
                "OpenFOAM tools are not on PATH; this is a labelled synthetic preview, "
                "not mesh-convergence evidence. Evidence file was not written."
            ),
            "missing_tools": missing,
            "source": source,
            "reference_values": reference,
        }
        (root / "gci.json").write_text(json.dumps(preview, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(preview, indent=2, sort_keys=True))
        return 0

    manifests = []
    levels = []
    failure = None
    try:
        for level in args.levels:
            print(f"== level {level} ==", flush=True)
            manifest, row = _run_level(
                root, level, fixture_bytes, fixture_path.name, args.units, spec,
                iterations, reference["turbulence"], bool(reference["wall_layers"]),
            )
            manifests.append(manifest)
            levels.append(row)
            print(
                f"level {level}: cells={row['cells']} h={row['h_m']:.6g} "
                f"cd={row['cd']:.6g} cl={row['cl']:.6g}",
                flush=True,
            )
    except Exception as exc:
        failure = str(exc)
        print(f"FAIL: {failure}", file=sys.stderr)

    if failure:
        attempt = {
            "status": "failed",
            "synthetic": False,
            "mesh_mode": "snappyStl3d",
            "error": failure,
            "source": source,
            "reference_values": reference,
            "levels": levels,
            "evidence_written": False,
        }
        (root / "gci.json").write_text(json.dumps(attempt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return 1

    domain_volume = float(manifests[0]["domain_volume_m3"])
    turbulence = reference["turbulence"]
    method = (
        "OpenFOAM snappyHexMesh + simpleFoam arbitrary STL/OBJ GCI"
        + (" (laminar low-Re verification fixture)" if turbulence == "laminar" else f" ({turbulence})")
    )
    result = gci_stl.finalize_stl_gci(
        source,
        reference,
        levels,
        synthetic=False,
        method=method,
        note=(
            "Geometry-driven snappyHexMesh family: fixed outer domain from source bounds, "
            f"background block-count refinement with r={gci_stl.R}, body-box refinement level "
            f"{reference.get('refinement_box_level', 0)}, surface refinement fixed at "
            f"{list(gci_stl.SURFACE_REFINEMENT_LEVELS)}, feature snapping="
            f"{reference.get('surface_features', True)}. Primary mesh gate is standard "
            "checkMesh Mesh OK; -allGeometry/-allTopology concave cells are recorded as advisory "
            "(common in split-hex snappy meshes; CFD-Online and OpenFOAM practice gate single-phase "
            "solves on standard checkMesh)."
        ),
        iterations=iterations,
        domain_volume_m3=domain_volume,
        limitations=[
            "Mesh gate uses standard checkMesh Mesh OK; the stricter -allGeometry/-allTopology pass "
            "is run and its concave-cell count is recorded as advisory only (split-hex snappy "
            "transition/snap cells commonly flag there while the solver runs on standard checkMesh).",
            "The named fixture is a laminar low-Reynolds-number (Re about 97) verification case; it "
            "verifies mesh/solver discretization convergence, not turbulence-model or marine-scale accuracy.",
            "Wall layers are off by default for arbitrary uploads; wall-function y+ may exceed 300 "
            "unless wall_layers is enabled or a finer near-wall mesh is used.",
        ],
    )
    result["source"] = {**source, "stored_sha256": _sha256(stored)}
    result["reference_values"] = reference
    result["host_date_utc"] = stamp
    result["openfoam_version"] = gci_stl.OPENFOAM_VERSION
    result["openfoam_image"] = gci_stl.OPENFOAM_IMAGE
    result["fixture"] = fixture_path.name
    result["checkmesh_policy"] = {
        "primary": "checkMesh (standard) Mesh OK",
        "advisory": "checkMesh -allGeometry -allTopology (concave cells recorded, not a gate failure)",
        "sources": [
            "https://www.openfoam.com/documentation/user-guide/4-mesh-generation-and-conversion/4.4-mesh-generation-with-the-snappyhexmesh-utility",
            "https://www.cfd-online.com/Forums/openfoam-meshing/257368-resolving-high-concave-cells-after-snappyhexmesh-question-about-checkmesh.html",
        ],
    }
    result["level_manifests"] = [
        {
            "level": m["level"],
            "case_file_hashes": m["file_hashes"],
            "planned_cells": m["planned_cells"],
            "domain_volume_m3": m["domain_volume_m3"],
            "surface_refinement_levels": m["surface_refinement_levels"],
        }
        for m in manifests
    ]
    h_ratios = _check_h_ratios(levels)
    result["h_ratios"] = h_ratios
    gate_failures = []
    if not h_ratios.get("ok"):
        gate_failures.append(f"h ratios below 1.3: {h_ratios}")
    if result["status"] != "completed":
        gate_failures.append("Cd/Cl GCI not both ok")
    for row in levels:
        y_plus = row.get("y_plus") or {}
        if not y_plus:
            gate_failures.append(f"level {row['level']} missing y+")
        elif float(y_plus.get("body_max", 0)) > 300:
            gate_failures.append(
                f"level {row['level']} wall y+ max {y_plus.get('body_max'):.1f} > 300 "
                "(unlayered faces; record exception, not a pass)"
            )
        drift = row.get("coefficient_drift") or {}
        for key in ("cd_drift_percent", "cl_drift_percent"):
            if key in drift and drift[key] >= 0.5:
                gate_failures.append(
                    f"level {row['level']} {key}={drift[key]:.3f}% >= 0.5%"
                )
        residuals = row.get("residuals") or {}
        for field_name in ("Ux", "Uy", "Uz", "p", "k"):
            info = residuals.get(field_name)
            if info and (info.get("orders_decrease") is not None and info["orders_decrease"] < 3.0):
                gate_failures.append(
                    f"level {row['level']} {field_name} residual reduction "
                    f"{info['orders_decrease']:.2f} orders < 3"
                )
    result["gate_failures"] = gate_failures
    result["evidence_written"] = False
    if gate_failures:
        result["status"] = "inconclusive"
    else:
        result["status"] = "completed"
    (root / "gci.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if result["status"] == "completed":
        evidence = dict(result)
        evidence["synthetic"] = False
        evidence["evidence_file"] = "docs/evidence/gci-stl-benchmark.json"
        EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
        EVIDENCE.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        ATTEMPT_EVIDENCE.unlink(missing_ok=True)
        result["evidence_written"] = True
        print(f"Evidence written: {EVIDENCE}", flush=True)
    else:
        print("GCI inconclusive; evidence NOT written.", flush=True)
        attempt = dict(result)
        attempt["evidence_file"] = None
        attempt["attempt_file"] = "docs/evidence/gci-stl-benchmark-attempt.json"
        attempt["note"] = (
            (attempt.get("note") or "")
            + " INCONCLUSIVE ATTEMPT: docs/evidence/gci-stl-benchmark.json was not written."
        ).strip()
        ATTEMPT_EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
        ATTEMPT_EVIDENCE.write_text(
            json.dumps(attempt, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        print(f"Inconclusive attempt recorded: {ATTEMPT_EVIDENCE}", flush=True)
        for item in gate_failures:
            print(f"  gate: {item}", flush=True)
    print(json.dumps({
        "status": result["status"],
        "synthetic": result["synthetic"],
        "mesh_mode": result["mesh_mode"],
        "h_ratios": h_ratios,
        "gate_failures": gate_failures,
        "root": str(root),
    }, indent=2, sort_keys=True))
    return 0 if result["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
