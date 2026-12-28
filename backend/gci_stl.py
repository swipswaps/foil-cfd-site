"""Arbitrary STL/OBJ 3D GCI case builder (snappyHexMesh path).

The analytic ``structured2d`` and ``structuredX3d`` GCI paths use hard-coded
NACA 0012 geometry. This module is the geometry-driven family: it validates an
uploaded closed STL/OBJ source with ``inspect_mesh_bytes``, stores the exact
bytes plus a hash, derives a deterministic domain from the geometry bounds, and
writes a runnable OpenFOAM v2312 case for one GCI level.

No OpenFOAM import. All generated dictionaries are pure text with fixed
precision (``.12g``), sorted JSON, and no timestamps or random values.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import struct
from pathlib import Path
from typing import Any

try:  # package import (python3 -m backend.gci_stl)
    from .geometry_adapter import (
        GeometryError,
        inspect_mesh_bytes,
        parse_mesh_geometry,
    )
    from .hydrofoil_study import (
        compute_gci,
        water_density,
        water_kinematic_viscosity,
    )
except ImportError:  # direct script / cwd=backend import
    from geometry_adapter import (
        GeometryError,
        inspect_mesh_bytes,
        parse_mesh_geometry,
    )
    from hydrofoil_study import (
        compute_gci,
        water_density,
        water_kinematic_viscosity,
    )

# Geometric refinement ratio > 1.3 (GCI requirement); r = 1.4 leaves margin
# above the minimum after integer block-count rounding and transition cells.
R = 1.40
MIN_ITERATIONS = 20
MAX_ITERATIONS = 2000
DEFAULT_ITERATIONS = 200
DEFAULT_SPEED_MS = 10.0
DEFAULT_AOA_DEG = 0.0
DEFAULT_WATER_TEMP_C = 18.0
DEFAULT_SALINITY_PSU = 35.0
MIN_DIMENSION_M = 1e-6
MAX_DIMENSION_M = 1e4
WALL_PATCH = "body"
TRISURFACE_NAME = "body"
OPENFOAM_VERSION = "v2312"
OPENFOAM_IMAGE = "opencfd/openfoam-default:2312"
FMT = ".12g"
DEFAULT_REFINEMENT_BOX_MARGIN = 0.15
SURFACE_FEATURE_ANGLE = 150

# Background cells per reference length at GCI level 1. Counts scale from the
# fixed outer domain (but not from NACA dimensions) with recursive ceil(n * R)
# so every level keeps refinement ratio >= R. Surface refinement is fixed at
# (0 0): local snappy refinement creates 2:1 transition polyhedra that fail
# strict ``checkMesh -allGeometry`` (concave cells) on this OpenFOAM v2312 image;
# scaling the background block counts keeps the family deterministic and
# Mesh OK while still snapping/cutting the body surface.
BASE_CELLS_PER_LENGTH = 1.5
MAX_LEVEL = 4
SURFACE_REFINEMENT_LEVELS = (0, 0)

UNIT_NAMES = ("m", "cm", "mm", "in", "ft")


def _f(value: float) -> str:
    number = float(value)
    if abs(number) < 1e-12:
        number = 0.0
    return format(number, FMT)


def _vec_text(vector) -> str:
    return "(" + " ".join(_f(value) for value in vector) + ")"


def _finite_number(value: Any, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be numeric") from exc
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


def _parse_vector3(value: Any, name: str, *, allow_zero: bool = False) -> list[float]:
    if isinstance(value, str):
        cleaned = (
            value.replace("(", " ").replace(")", " ")
            .replace("[", " ").replace("]", " ")
            .replace(",", " ").strip()
        )
        parts = cleaned.split()
        if len(parts) != 3:
            raise ValueError(f"{name} must have three components")
        values = [_finite_number(part, name) for part in parts]
    elif isinstance(value, (list, tuple)) and len(value) == 3:
        values = [_finite_number(part, name) for part in value]
    else:
        raise ValueError(f"{name} must be a three-component vector")
    if not allow_zero and all(abs(component) < 1e-15 for component in values):
        raise ValueError(f"{name} must be non-zero")
    return values


def _parse_bool(value: Any, name: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("1", "true", "yes", "on"):
            return True
        if lowered in ("0", "false", "no", "off"):
            return False
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    raise ValueError(f"{name} must be a boolean")


def _unit_vector(vector: list[float]) -> list[float]:
    length = math.sqrt(sum(component * component for component in vector))
    if length <= 0 or not math.isfinite(length):
        raise ValueError("direction vector must be finite and non-zero")
    return [component / length for component in vector]


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _cross(a: list[float], b: list[float]) -> list[float]:
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def _rotation_matrix(axis: list[float], angle_deg: float) -> list[list[float]]:
    axis = _unit_vector(axis)
    theta = math.radians(angle_deg)
    c = math.cos(theta)
    s = math.sin(theta)
    x, y, z = axis
    return [
        [c + x * x * (1 - c), x * y * (1 - c) - z * s, x * z * (1 - c) + y * s],
        [y * x * (1 - c) + z * s, c + y * y * (1 - c), y * z * (1 - c) - x * s],
        [z * x * (1 - c) - y * s, z * y * (1 - c) + x * s, c + z * z * (1 - c)],
    ]


def _apply_matrix(matrix: list[list[float]], vector: list[float]) -> list[float]:
    return [sum(row[i] * vector[i] for i in range(3)) for row in matrix]


def inspect_source(data: bytes, filename: str, units: str) -> dict[str, Any]:
    """Validate STL/OBJ bytes for the arbitrary GCI contract.

    Reuses ``inspect_mesh_bytes`` and adds the policy gate: known units,
    watertight/manifold positive-orientation single shell, finite positive
    dimensions, and a sane mesh scale.
    """
    safe_name = Path(str(filename)).name
    if not safe_name:
        raise GeometryError("source filename is required")
    suffix = Path(safe_name).suffix.lower().lstrip(".")
    if suffix not in ("stl", "obj"):
        raise GeometryError("unsupported format: export STL or OBJ; STEP needs a CAD kernel")
    if not isinstance(units, str) or not units.strip():
        raise GeometryError(f"units are required; use one of: {', '.join(UNIT_NAMES)}")
    manifest = inspect_mesh_bytes(data, safe_name, units.strip())
    if manifest.get("scale_to_m") is None:
        raise GeometryError(
            f"units unknown: {units!r}; use one of: {', '.join(UNIT_NAMES)}"
        )
    if manifest["degenerate_triangles"]:
        raise GeometryError(
            f"mesh has {manifest['degenerate_triangles']} degenerate triangle(s); "
            "remove zero-area faces in CAD and re-export"
        )
    if manifest["boundary_edges"]:
        raise GeometryError(
            f"mesh is not watertight: {manifest['boundary_edges']} boundary edge(s); "
            "close the surface in CAD and re-export"
        )
    if manifest["nonmanifold_edges"]:
        raise GeometryError(
            f"mesh has {manifest['nonmanifold_edges']} non-manifold edge(s); "
            "fix the surface in CAD and re-export"
        )
    if manifest["inconsistent_edges"]:
        raise GeometryError(
            f"mesh face orientation is inconsistent on {manifest['inconsistent_edges']} edge(s); "
            "make winding consistent in CAD and re-export"
        )
    if manifest["orientation"] != "positive":
        if manifest["orientation"] == "negative":
            raise GeometryError(
                "mesh orientation is negative (inward normals); flip normals in CAD and "
                "re-export (normals are not silently flipped)"
            )
        raise GeometryError("mesh has zero signed volume; cannot build a closed GCI body")
    if manifest["components"] != 1:
        raise GeometryError(
            f"mesh has {manifest['components']} disconnected components; "
            "GCI requires one closed component and multi-body parts are out of scope"
        )
    dimensions_m = manifest.get("dimensions_m")
    if not isinstance(dimensions_m, list) or len(dimensions_m) != 3:
        raise GeometryError("mesh dimensions could not be computed in metres")
    for dimension in dimensions_m:
        if not isinstance(dimension, (int, float)) or not math.isfinite(dimension):
            raise GeometryError("mesh has non-finite dimensions")
        if dimension <= 0:
            raise GeometryError("mesh has zero or negative dimensions")
    if min(dimensions_m) <= MIN_DIMENSION_M:
        raise GeometryError(
            f"mesh is too small for CFD meshing: minimum dimension {min(dimensions_m):.3g} m "
            f"(limit > {MIN_DIMENSION_M:g} m); check units"
        )
    if max(dimensions_m) >= MAX_DIMENSION_M:
        raise GeometryError(
            f"mesh is too large for CFD meshing: maximum dimension {max(dimensions_m):.3g} m "
            f"(limit < {MAX_DIMENSION_M:g} m); check units"
        )
    volume_m3 = manifest.get("volume_m3")
    if not isinstance(volume_m3, (int, float)) or not math.isfinite(volume_m3) or volume_m3 <= 0:
        raise GeometryError("mesh volume must be finite and positive in cubic metres")
    for key in ("min", "max"):
        values = manifest["bounds"][key]
        if len(values) != 3 or not all(math.isfinite(float(value)) for value in values):
            raise GeometryError("mesh bounds contain non-finite coordinates")
    scale = manifest["scale_to_m"]
    bounds_m = {
        "min": [float(value) * scale for value in manifest["bounds"]["min"]],
        "max": [float(value) * scale for value in manifest["bounds"]["max"]],
    }
    normalized = {
        "filename": safe_name,
        "format": manifest["format"],
        "bytes": manifest["source"]["bytes"],
        "sha256": manifest["source"]["sha256"],
        "units": manifest["units"],
        "scale_to_m": scale,
        "bounds": manifest["bounds"],
        "bounds_m": bounds_m,
        "dimensions": manifest["dimensions"],
        "dimensions_m": list(dimensions_m),
        "volume_m3": float(volume_m3),
        "surface_area_m2": manifest.get("surface_area_m2"),
        "watertight": manifest["watertight"],
        "orientation": manifest["orientation"],
        "components": manifest["components"],
        "warnings": list(manifest.get("warnings", [])),
        "geometry_manifest": manifest,
    }
    return normalized


def normalize_reference_values(
    spec: dict[str, Any] | None,
    source: dict[str, Any],
    *,
    iterations: int | None = None,
    turbulence: str | None = None,
    wall_layers: bool | None = None,
) -> dict[str, Any]:
    """Normalize explicit or derived reference values and flow settings."""
    provided = dict(spec or {})
    derived_fields: list[str] = []
    defaulted_fields: list[str] = []
    warnings: list[str] = []
    dimensions = source["dimensions_m"]
    bounds_m = source["bounds_m"]

    def has(key: str) -> bool:
        return key in provided and provided[key] is not None and provided[key] != ""

    reference_length = (
        _finite_number(provided["reference_length_m"], "reference_length_m")
        if has("reference_length_m")
        else max(float(value) for value in dimensions)
    )
    if not has("reference_length_m"):
        derived_fields.append("reference_length_m")
    if reference_length <= 0:
        raise ValueError("reference_length_m must be positive")

    if has("reference_area_m2"):
        reference_area = _finite_number(provided["reference_area_m2"], "reference_area_m2")
    else:
        dx, dy, dz = (float(value) for value in dimensions)
        reference_area = max(dx * dy, dx * dz, dy * dz)
        derived_fields.append("reference_area_m2")
    if reference_area <= 0:
        raise ValueError("reference_area_m2 must be positive")

    if has("moment_center_m"):
        moment_center = _parse_vector3(
            provided["moment_center_m"], "moment_center_m", allow_zero=True
        )
    else:
        moment_center = [
            0.5 * (float(bounds_m["min"][i]) + float(bounds_m["max"][i]))
            for i in range(3)
        ]
        derived_fields.append("moment_center_m")

    vectors = {}
    defaults = {
        "lift_dir": [0.0, 0.0, 1.0],
        "drag_dir": [1.0, 0.0, 0.0],
        "pitch_axis": [0.0, 1.0, 0.0],
    }
    for key, default in defaults.items():
        if has(key):
            vectors[key] = _unit_vector(_parse_vector3(provided[key], key))
        else:
            vectors[key] = list(default)
            defaulted_fields.append(key)
    lift_base = vectors["lift_dir"]
    drag_base = vectors["drag_dir"]
    pitch_axis = vectors["pitch_axis"]
    if abs(_dot(lift_base, drag_base)) > 0.999:
        raise ValueError("lift_dir and drag_dir must not be parallel")
    if abs(_dot(pitch_axis, drag_base)) > 0.999 or abs(_dot(pitch_axis, lift_base)) > 0.999:
        raise ValueError("pitch_axis must not be parallel to lift_dir or drag_dir")

    speed = (
        _finite_number(provided["speed_ms"], "speed_ms")
        if has("speed_ms")
        else DEFAULT_SPEED_MS
    )
    if not has("speed_ms"):
        defaulted_fields.append("speed_ms")
    if speed <= 0 or speed > 1000:
        raise ValueError("speed_ms must be between 0 and 1000")
    aoa_deg = (
        _finite_number(provided["aoa_deg"], "aoa_deg")
        if has("aoa_deg")
        else DEFAULT_AOA_DEG
    )
    if abs(aoa_deg) > 180:
        raise ValueError("aoa_deg must be between -180 and 180")
    water_temp_c = (
        _finite_number(provided["water_temp_c"], "water_temp_c")
        if has("water_temp_c")
        else DEFAULT_WATER_TEMP_C
    )
    if water_temp_c < 0 or water_temp_c > 40:
        raise ValueError("water_temp_c must be between 0 and 40")
    salinity_psu = (
        _finite_number(provided["salinity_psu"], "salinity_psu")
        if has("salinity_psu")
        else DEFAULT_SALINITY_PSU
    )
    if salinity_psu < 0 or salinity_psu > 45:
        raise ValueError("salinity_psu must be between 0 and 45")

    if iterations is not None:
        raw_iterations = iterations
    elif has("iterations"):
        raw_iterations = provided["iterations"]
    else:
        raw_iterations = DEFAULT_ITERATIONS
    try:
        iteration_count = int(raw_iterations)
    except (TypeError, ValueError) as exc:
        raise ValueError("iterations must be an integer") from exc
    if isinstance(raw_iterations, float) and not raw_iterations.is_integer():
        raise ValueError("iterations must be an integer")
    if iteration_count < MIN_ITERATIONS or iteration_count > MAX_ITERATIONS:
        raise ValueError(f"iterations must be between {MIN_ITERATIONS} and {MAX_ITERATIONS}")

    turb = turbulence if turbulence is not None else provided.get("turbulence", "kOmegaSST")
    if turb not in ("kOmegaSST", "kEpsilon", "laminar"):
        raise ValueError("turbulence must be kOmegaSST, kEpsilon, or laminar")
    if wall_layers is not None:
        layers_enabled = bool(wall_layers)
    else:
        layers_enabled = _parse_bool(provided.get("wall_layers", False), "wall_layers")
    raw_box_level = provided.get("refinement_box_level", 0)
    try:
        refinement_box_level = int(raw_box_level if raw_box_level is not None else 0)
    except (TypeError, ValueError) as exc:
        raise ValueError("refinement_box_level must be an integer") from exc
    if refinement_box_level < 0 or refinement_box_level > 6:
        raise ValueError("refinement_box_level must be between 0 and 6")
    refinement_box_margin = _finite_number(
        provided.get("refinement_box_margin", DEFAULT_REFINEMENT_BOX_MARGIN),
        "refinement_box_margin",
    )
    if refinement_box_margin <= 0 or refinement_box_margin > 2:
        raise ValueError("refinement_box_margin must be between 0 and 2")
    surface_features = _parse_bool(
        provided.get("surface_features", True), "surface_features"
    )

    rotation = _rotation_matrix(pitch_axis, -aoa_deg)
    lift_dir = _unit_vector(_apply_matrix(rotation, lift_base))
    drag_dir = _unit_vector(_apply_matrix(rotation, drag_base))
    u_vector = [speed * component for component in drag_dir]
    rho = water_density(water_temp_c, salinity_psu)
    nu = water_kinematic_viscosity(water_temp_c, rho)
    reynolds = speed * reference_length / nu

    if derived_fields:
        warnings.append(
            "Reference values derived from geometry bounds: "
            + ", ".join(sorted(derived_fields))
            + "; provide explicit values for verification evidence."
        )
    if defaulted_fields:
        warnings.append(
            "Documented defaults used for: " + ", ".join(sorted(defaulted_fields))
        )
    if derived_fields:
        source_tag = "derived_from_bounds"
    elif defaulted_fields:
        source_tag = "explicit_with_defaults"
    else:
        source_tag = "explicit"

    return {
        "reference_length_m": reference_length,
        "reference_area_m2": reference_area,
        "moment_center_m": moment_center,
        "lift_dir": lift_dir,
        "drag_dir": drag_dir,
        "pitch_axis": pitch_axis,
        "speed_ms": speed,
        "aoa_deg": aoa_deg,
        "water_temp_c": water_temp_c,
        "salinity_psu": salinity_psu,
        "iterations": iteration_count,
        "turbulence": turb,
        "wall_layers": layers_enabled,
        "refinement_box_level": refinement_box_level,
        "refinement_box_margin": refinement_box_margin,
        "surface_features": surface_features,
        "rho_kg_m3": rho,
        "nu_m2_s": nu,
        "reynolds": reynolds,
        "u_inf_vector": u_vector,
        "rotation_matrix": rotation,
        "base_lift_dir": lift_base,
        "base_drag_dir": drag_base,
        "reference_values_source": source_tag,
        "derived_fields": sorted(derived_fields),
        "defaulted_fields": sorted(defaulted_fields),
        "warnings": warnings,
    }


def domain_for_source(source: dict[str, Any], reference: dict[str, Any]) -> dict[str, Any]:
    """Outer domain box from geometry bounds and reference length."""
    length = float(reference["reference_length_m"])
    bounds_min = source["bounds_m"]["min"]
    bounds_max = source["bounds_m"]["max"]
    box = {
        "x0": float(bounds_min[0]) - 4.0 * length,
        "x1": float(bounds_max[0]) + 8.0 * length,
        "y0": float(bounds_min[1]) - 4.0 * length,
        "y1": float(bounds_max[1]) + 4.0 * length,
        "z0": float(bounds_min[2]) - 4.0 * length,
        "z1": float(bounds_max[2]) + 4.0 * length,
    }
    volume = (
        (box["x1"] - box["x0"])
        * (box["y1"] - box["y0"])
        * (box["z1"] - box["z0"])
    )
    location = [
        float(bounds_min[0]) - 0.5 * length,
        0.5 * (float(bounds_min[1]) + float(bounds_max[1])),
        0.5 * (float(bounds_min[2]) + float(bounds_max[2])),
    ]
    if not (
        box["x0"] < location[0] < box["x1"]
        and box["y0"] < location[1] < box["y1"]
        and box["z0"] < location[2] < box["z1"]
    ):
        raise ValueError("locationInMesh fell outside the computed domain")
    return {
        "box": box,
        "volume_m3": volume,
        "location_in_mesh": location,
        "padding_reference_lengths": {"upstream": 4.0, "downstream": 8.0, "lateral_vertical": 4.0},
    }


def refinement_box_for_source(
    source: dict[str, Any], reference: dict[str, Any]
) -> dict[str, Any] | None:
    """Deterministic body-hugging refinement box from bounds + reference margin."""
    level = int(reference.get("refinement_box_level", 0) or 0)
    if level <= 0:
        return None
    margin = float(reference["refinement_box_margin"]) * float(
        reference["reference_length_m"]
    )
    bounds_min = source["bounds_m"]["min"]
    bounds_max = source["bounds_m"]["max"]
    box = {
        "min": [float(bounds_min[i]) - margin for i in range(3)],
        "max": [float(bounds_max[i]) + margin for i in range(3)],
    }
    return {"level": level, "margin_m": margin, "box": box}


def planned_counts(
    domain: dict[str, Any], reference: dict[str, Any], level: int
) -> tuple[int, int, int]:
    if not isinstance(level, int) or level < 1 or level > MAX_LEVEL:
        raise ValueError(f"level must be between 1 and {MAX_LEVEL}")
    box = domain["box"]
    length = float(reference["reference_length_m"])
    extents = (
        box["x1"] - box["x0"],
        box["y1"] - box["y0"],
        box["z1"] - box["z0"],
    )
    counts = tuple(
        max(2, math.ceil(extent / length * BASE_CELLS_PER_LENGTH))
        for extent in extents
    )
    for _ in range(1, level):
        counts = tuple(max(2, math.ceil(count * R)) for count in counts)
    return counts


def _render_block_mesh(domain: dict[str, Any], counts: tuple[int, int, int]) -> str:
    box = domain["box"]
    x0, x1 = box["x0"], box["x1"]
    y0, y1 = box["y0"], box["y1"]
    z0, z1 = box["z0"], box["z1"]
    nx, ny, nz = counts
    vertices = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    lines = [
        "/*--------------------------------*- C++ -*----------------------------------*\\",
        "| =========                 |                                                 |",
        "| \\\\      /  F ield         | OpenFOAM: The Open Source CFD Toolbox           |",
        "|  \\\\    /   O peration     | Version:  v2312                                 |",
        "|   \\\\  /    A nd           | Website:  www.openfoam.com                      |",
        "|    \\\\/     M anipulation  |                                                 |",
        "\\*---------------------------------------------------------------------------*/",
        "FoamFile",
        "{",
        "    version     2.0;",
        "    format      ascii;",
        "    class       dictionary;",
        "    object      blockMeshDict;",
        "}",
        "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //",
        "",
        "scale 1;",
        "",
        "vertices",
        "(",
    ]
    for vertex in vertices:
        lines.append("    " + _vec_text(vertex))
    lines.extend([
        ");",
        "",
        "blocks",
        "(",
        f"    hex (0 1 2 3 4 5 6 7) ({nx} {ny} {nz}) simpleGrading (1 1 1)",
        ");",
        "",
        "edges",
        "(",
        ");",
        "",
        "boundary",
        "(",
        "    inlet",
        "    {",
        "        type patch;",
        "        faces ((0 4 7 3));",
        "    }",
        "    outlet",
        "    {",
        "        type patch;",
        "        faces ((1 2 6 5));",
        "    }",
        "    farfield",
        "    {",
        "        type patch;",
        "        faces ((0 1 5 4) (3 7 6 2) (0 3 2 1) (4 5 6 7));",
        "    }",
        ");",
        "",
        "mergePatchPairs",
        "(",
        ");",
        "",
        "// ************************************************************************* //",
        "",
    ])
    return "\n".join(lines)


def _render_snappy(
    domain: dict[str, Any],
    reference: dict[str, Any],
    refinement_box: dict[str, Any] | None,
) -> str:
    min_level, max_level = SURFACE_REFINEMENT_LEVELS
    location = domain["location_in_mesh"]
    add_layers = "true" if reference["wall_layers"] else "false"
    if reference["wall_layers"]:
        layers_block = "        body { nSurfaceLayers 5; }"
    else:
        layers_block = ""
    geometry_box = ""
    region_block = ""
    if refinement_box is not None:
        box = refinement_box["box"]
        geometry_box = (
            "    bodyBox\n"
            "    {\n"
            "        type box;\n"
            f"        min {_vec_text(box['min'])};\n"
            f"        max {_vec_text(box['max'])};\n"
            "    }\n"
        )
        region_block = (
            "        bodyBox\n"
            "        {\n"
            "            mode inside;\n"
            f"            levels ((1e15 {int(refinement_box['level'])}));\n"
            "        }\n"
        )
    if reference.get("surface_features", True):
        features_block = (
            "    features\n"
            "    (\n"
            "        {\n"
            '            file "body.eMesh";\n'
            "            level 0;\n"
            "        }\n"
            "    );"
        )
    else:
        features_block = "    features ();"
    return f"""FoamFile
{{
    version     2.0;
    format      ascii;
    class       dictionary;
    object      snappyHexMeshDict;
}}

castellatedMesh true;
snap            true;
addLayers       {add_layers};

geometry
{{
    body.stl
    {{
        type triSurfaceMesh;
        name {TRISURFACE_NAME};
    }}
{geometry_box}}}

castellatedMeshControls
{{
    maxLocalCells       200000;
    maxGlobalCells      2000000;
    minRefinementCells  10;
    maxLoadUnbalance    0.10;
    nCellsBetweenLevels 3;
{features_block}
    refinementSurfaces
    {{
        {TRISURFACE_NAME}
        {{
            level ({min_level} {max_level});
            patchInfo {{ type wall; }}
        }}
    }}
    resolveFeatureAngle 30;
    refinementRegions
    {{
{region_block}    }}
    locationInMesh {_vec_text(location)};
    allowFreeStandingZoneFaces true;
}}

snapControls
{{
    nSmoothPatch       3;
    tolerance          2.0;
    nSolveIter         30;
    nRelaxIter         5;
    nFeatureSnapIter   10;
    implicitFeatureSnap false;
    explicitFeatureSnap true;
    multiRegionFeatureSnap false;
}}

addLayersControls
{{
    relativeSizes true;
    layers
    {{
{layers_block}
    }}
    expansionRatio          1.2;
    finalLayerThickness     0.3;
    minThickness            0.1;
    nGrow                   0;
    featureAngle            60;
    slipFeatureAngle        30;
    nRelaxIter              3;
    nSmoothSurfaceNormals   1;
    nSmoothNormals          3;
    nSmoothThickness        10;
    maxFaceThicknessRatio   0.5;
    maxThicknessToMedialRatio 0.3;
    minMedialAxisAngle      90;
    nBufferCellsNoExtrude   0;
    nLayerIter              50;
}}

meshQualityControls
{{
    maxNonOrtho         65;
    maxBoundarySkewness 20;
    maxInternalSkewness 4;
    maxConcave          80;
    minVol              1e-13;
    minTetQuality       1e-15;
    minArea             -1;
    minTwist            0.01;
    minDeterminant      0.001;
    minFaceWeight       0.02;
    minVolRatio         0.01;
    minTriangleTwist    -1;
    nSmoothScale        4;
    errorReduction      0.75;
}}

debug           0;
mergeTolerance  1e-6;
"""


def _foam_header(cls: str, obj: str) -> str:
    return (
        "FoamFile\n"
        "{\n"
        "    version     2.0;\n"
        "    format      ascii;\n"
        f"    class       {cls};\n"
        f"    object      {obj};\n"
        "}\n"
    )


def _render_field_u(reference: dict[str, Any]) -> str:
    u_text = _vec_text(reference["u_inf_vector"])
    return (
        _foam_header("volVectorField", "U")
        + "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n"
        "dimensions      [0 1 -1 0 0 0 0];\n"
        f"internalField   uniform {u_text};\n"
        "boundaryField\n"
        "{\n"
        "    inlet\n"
        "    {\n"
        "        type            fixedValue;\n"
        f"        value           uniform {u_text};\n"
        "    }\n"
        "    outlet\n"
        "    {\n"
        "        type            inletOutlet;\n"
        "        inletValue      uniform (0 0 0);\n"
        f"        value           uniform {u_text};\n"
        "    }\n"
        "    farfield\n"
        "    {\n"
        "        type            fixedValue;\n"
        f"        value           uniform {u_text};\n"
        "    }\n"
        f"    {WALL_PATCH}\n"
        "    {\n"
        "        type            noSlip;\n"
        "    }\n"
        "}\n"
        "// ************************************************************************* //\n"
    )


def _render_field_p() -> str:
    return (
        _foam_header("volScalarField", "p")
        + "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n"
        "dimensions      [0 2 -2 0 0 0 0];\n"
        "internalField   uniform 0;\n"
        "boundaryField\n"
        "{\n"
        "    inlet\n"
        "    {\n"
        "        type            zeroGradient;\n"
        "    }\n"
        "    outlet\n"
        "    {\n"
        "        type            fixedValue;\n"
        "        value           uniform 0;\n"
        "    }\n"
        "    farfield\n"
        "    {\n"
        "        type            zeroGradient;\n"
        "    }\n"
        f"    {WALL_PATCH}\n"
        "    {\n"
        "        type            zeroGradient;\n"
        "    }\n"
        "}\n"
        "// ************************************************************************* //\n"
    )


def _render_scalar_field(
    obj: str,
    dimensions: str,
    value: float,
    wall_type: str,
    *,
    inlet_type: str = "fixedValue",
) -> str:
    value_text = _f(value)
    inlet_block = (
        f"        type            {inlet_type};\n"
        f"        value           uniform {value_text};\n"
    )
    if inlet_type == "inletOutlet":
        inlet_block = (
            "        type            inletOutlet;\n"
            f"        inletValue      uniform {value_text};\n"
            f"        value           uniform {value_text};\n"
        )
    return (
        _foam_header("volScalarField", obj)
        + "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n"
        f"dimensions      {dimensions};\n"
        f"internalField   uniform {value_text};\n"
        "boundaryField\n"
        "{\n"
        "    inlet\n"
        "    {\n"
        f"{inlet_block}"
        "    }\n"
        "    outlet\n"
        "    {\n"
        "        type            zeroGradient;\n"
        "    }\n"
        "    farfield\n"
        "    {\n"
        f"{inlet_block}"
        "    }\n"
        f"    {WALL_PATCH}\n"
        "    {\n"
        f"        type            {wall_type};\n"
        f"        value           uniform {value_text};\n"
        "    }\n"
        "}\n"
        "// ************************************************************************* //\n"
    )


def _render_nut(turbulence: str) -> str:
    wall_type = "nutUSpaldingWallFunction" if turbulence == "kOmegaSST" else "nutkWallFunction"
    return (
        _foam_header("volScalarField", "nut")
        + "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n"
        "dimensions      [0 2 -1 0 0 0 0];\n"
        "internalField   uniform 0;\n"
        "boundaryField\n"
        "{\n"
        "    inlet\n"
        "    {\n"
        "        type            calculated;\n"
        "        value           uniform 0;\n"
        "    }\n"
        "    outlet\n"
        "    {\n"
        "        type            zeroGradient;\n"
        "    }\n"
        "    farfield\n"
        "    {\n"
        "        type            calculated;\n"
        "        value           uniform 0;\n"
        "    }\n"
        f"    {WALL_PATCH}\n"
        "    {\n"
        f"        type            {wall_type};\n"
        "        value           uniform 0;\n"
        "    }\n"
        "}\n"
        "// ************************************************************************* //\n"
    )


def _render_control_dict(reference: dict[str, Any]) -> str:
    iterations = int(reference["iterations"])
    write_interval = 50 if iterations >= 100 else max(1, iterations // 4)
    lift_dir = _vec_text(reference["lift_dir"])
    drag_dir = _vec_text(reference["drag_dir"])
    pitch_axis = _vec_text(reference["pitch_axis"])
    moment_center = _vec_text(reference["moment_center_m"])
    return f"""FoamFile
{{
    version     2.0;
    format      ascii;
    class       dictionary;
    object      controlDict;
}}
// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //

application     simpleFoam;

startFrom       startTime;
startTime       0;
stopAt          endTime;
endTime         {iterations};
deltaT          1;
writeControl    timeStep;
writeInterval   {write_interval};
purgeWrite      0;
writeFormat     ascii;
writePrecision  8;
writeCompression off;
timeFormat      general;
timePrecision   6;
runTimeModifiable true;

functions
{{
    forces
    {{
        type            forces;
        libs            ("libforces.so");
        patches         ({WALL_PATCH});
        rho             rhoInf;
        rhoInf          {_f(reference["rho_kg_m3"])};
        CofR            {moment_center};
        writeControl    timeStep;
        writeInterval   1;
    }}
    forceCoeffs
    {{
        type            forceCoeffs;
        libs            ("libforces.so");
        patches         ({WALL_PATCH});
        rho             rhoInf;
        rhoInf          {_f(reference["rho_kg_m3"])};
        liftDir         {lift_dir};
        dragDir         {drag_dir};
        CofR            {moment_center};
        pitchAxis       {pitch_axis};
        magUInf         {_f(reference["speed_ms"])};
        lRef            {_f(reference["reference_length_m"])};
        Aref            {_f(reference["reference_area_m2"])};
        writeControl    timeStep;
        writeInterval   1;
    }}
}}
// ************************************************************************* //
"""


def _render_fv_schemes(turbulence: str) -> str:
    if turbulence == "kOmegaSST":
        turb_div = "div(phi,k) $turbulence; div(phi,omega) $turbulence;"
    elif turbulence == "kEpsilon":
        turb_div = "div(phi,k) $turbulence; div(phi,epsilon) $turbulence;"
    else:
        turb_div = ""
    return (
        _foam_header("dictionary", "fvSchemes")
        + "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n"
        "ddtSchemes { default steadyState; }\n"
        "gradSchemes { default Gauss linear; grad(U) cellLimited Gauss linear 1; }\n"
        "divSchemes {\n"
        "    default none;\n"
        "    div(phi,U) bounded Gauss linearUpwind grad(U);\n"
        "    turbulence bounded Gauss limitedLinear 1;\n"
        f"    {turb_div}\n"
        "    div((nuEff*dev2(T(grad(U))))) Gauss linear;\n"
        "}\n"
        "laplacianSchemes { default Gauss linear corrected; }\n"
        "interpolationSchemes { default linear; }\n"
        "snGradSchemes { default corrected; }\n"
        "wallDist { method meshWave; }\n"
        "// ************************************************************************* //\n"
    )


def _render_fv_solution() -> str:
    return (
        _foam_header("dictionary", "fvSolution")
        + "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n"
        "solvers\n"
        "{\n"
        "    p { solver GAMG; tolerance 1e-6; relTol 0.1; smoother GaussSeidel; }\n"
        '    "(U|k|epsilon|omega)" { solver smoothSolver; smoother symGaussSeidel; tolerance 1e-5; relTol 0.1; }\n'
        "}\n"
        "SIMPLE { nNonOrthogonalCorrectors 1; consistent yes; }\n"
        "relaxationFactors { equations { U 0.7; \".*\" 0.7; } }\n"
        "// ************************************************************************* //\n"
    )


def _render_transport_properties(reference: dict[str, Any]) -> str:
    return (
        _foam_header("dictionary", "transportProperties")
        + "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n"
        "transportModel  Newtonian;\n"
        f"nu              nu [0 2 -1 0 0 0 0] {_f(reference['nu_m2_s'])};\n"
        "// ************************************************************************* //\n"
    )


def _render_turbulence_properties(turbulence: str) -> str:
    if turbulence == "laminar":
        return (
            _foam_header("dictionary", "turbulenceProperties")
            + "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n"
            "simulationType  laminar;\n"
            "// ************************************************************************* //\n"
        )
    return (
        _foam_header("dictionary", "turbulenceProperties")
        + "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n"
        "simulationType  RAS;\n"
        "RAS\n"
        "{\n"
        f"    RASModel        {turbulence};\n"
        "    turbulence      on;\n"
        "    printCoeffs     on;\n"
        "}\n"
        "// ************************************************************************* //\n"
    )


def _render_surface_feature_extract_dict() -> str:
    return (
        _foam_header("dictionary", "surfaceFeatureExtractDict")
        + "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n"
        "body.stl\n"
        "{\n"
        "    extractionMethod    extractFromSurface;\n"
        f"    includedAngle       {SURFACE_FEATURE_ANGLE};\n"
        "    geometricTestOnly   yes;\n"
        "    writeObj            no;\n"
        "}\n"
        "// ************************************************************************* //\n"
    )


def _render_binary_stl(
    points, triangles, scale: float = 1.0, header: str = "binary unit-scaled gci source"
) -> bytes:
    """Deterministic binary STL from welded points/triangles, scaled to metres."""
    chunks = [header.encode("ascii", errors="replace")[:80].ljust(80, b" ")]
    chunks.append(struct.pack("<I", len(triangles)))
    for tri in triangles:
        a, b, c = points[tri[0]], points[tri[1]], points[tri[2]]
        a = (a[0] * scale, a[1] * scale, a[2] * scale)
        b = (b[0] * scale, b[1] * scale, b[2] * scale)
        c = (c[0] * scale, c[1] * scale, c[2] * scale)
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        length = math.sqrt(nx * nx + ny * ny + nz * nz)
        if length > 0:
            nx, ny, nz = nx / length, ny / length, nz / length
        else:
            nx = ny = nz = 0.0
        chunks.append(struct.pack("<12fH", nx, ny, nz, *a, *b, *c, 0))
    return b"".join(chunks)


def _render_ascii_stl(points, triangles, solid_name: str = "gci-source") -> bytes:
    def normal(a, b, c):
        u = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        v = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
        nx = u[1] * v[2] - u[2] * v[1]
        ny = u[2] * v[0] - u[0] * v[2]
        nz = u[0] * v[1] - u[1] * v[0]
        length = math.sqrt(nx * nx + ny * ny + nz * nz)
        if length <= 0:
            return (0.0, 0.0, 0.0)
        return (nx / length, ny / length, nz / length)

    lines = [f"solid {solid_name}"]
    for tri in triangles:
        a, b, c = points[tri[0]], points[tri[1]], points[tri[2]]
        nx, ny, nz = normal(a, b, c)
        lines.append(f"  facet normal {_f(nx)} {_f(ny)} {_f(nz)}")
        lines.append("    outer loop")
        for point in (a, b, c):
            lines.append(f"      vertex {_f(point[0])} {_f(point[1])} {_f(point[2])}")
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append(f"endsolid {solid_name}")
    return ("\n".join(lines) + "\n").encode("ascii")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_stl_gci_case(
    dest: Path,
    source: bytes,
    filename: str,
    units: str,
    spec: dict[str, Any] | None = None,
    *,
    level: int,
    iterations: int | None = None,
    turbulence: str | None = None,
    wall_layers: bool | None = None,
) -> dict[str, Any]:
    """Write a deterministic OpenFOAM case for one STL/OBJ GCI level."""
    if not isinstance(level, int) or level < 1 or level > MAX_LEVEL:
        raise ValueError(f"level must be between 1 and {MAX_LEVEL}")
    source_manifest = inspect_source(source, filename, units)
    reference = normalize_reference_values(
        spec,
        source_manifest,
        iterations=iterations,
        turbulence=turbulence,
        wall_layers=wall_layers,
    )
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=False)
    for sub in ("0", "constant/triSurface", "source", "system"):
        (dest / sub).mkdir(parents=True, exist_ok=True)

    suffix = source_manifest["format"]
    scale_to_m = float(source_manifest["scale_to_m"])
    if suffix == "stl":
        source_stored_path = "source/body.stl"
        stored_bytes = source
        if scale_to_m == 1.0:
            tri_surface_bytes = source
            conversion = None
        else:
            points, triangles, _fmt = parse_mesh_geometry(source, filename)
            tri_surface_bytes = _render_binary_stl(points, triangles, scale=scale_to_m)
            conversion = "binary_stl_unit_scale_to_m_v1"
    else:
        source_stored_path = "source/body.obj"
        stored_bytes = source
        points, triangles, _fmt = parse_mesh_geometry(source, filename)
        scaled_points = [
            (point[0] * scale_to_m, point[1] * scale_to_m, point[2] * scale_to_m)
            for point in points
        ]
        tri_surface_bytes = _render_ascii_stl(scaled_points, triangles)
        conversion = (
            "obj_to_ascii_stl_v1" if scale_to_m == 1.0
            else "obj_to_ascii_stl_v1+unit_scale_to_m"
        )
    source_bytes_path = dest / source_stored_path
    source_bytes_path.write_bytes(stored_bytes)
    tri_surface_path = dest / "constant" / "triSurface" / "body.stl"
    tri_surface_path.write_bytes(tri_surface_bytes)
    if _sha256(source_bytes_path.read_bytes()) != source_manifest["sha256"]:
        raise GeometryError("stored source SHA-256 does not match manifest")
    if _sha256(tri_surface_path.read_bytes()) != _sha256(tri_surface_bytes):
        raise GeometryError("stored triSurface SHA-256 does not match generated bytes")

    reference = dict(reference)
    reference["source_staging_path"] = source_stored_path
    reference["tri_surface_path"] = "constant/triSurface/body.stl"
    reference["tri_surface_sha256"] = _sha256(tri_surface_bytes)
    reference["stored_source_sha256"] = _sha256(stored_bytes)
    reference["conversion"] = conversion

    domain = domain_for_source(source_manifest, reference)
    refinement_box = refinement_box_for_source(source_manifest, reference)
    counts = planned_counts(domain, reference, level)
    planned_cells = int(counts[0]) * int(counts[1]) * int(counts[2])
    planned_h = (domain["volume_m3"] / planned_cells) ** (1.0 / 3.0) if planned_cells else 0.0

    k_value = 1.5 * (0.05 * reference["speed_ms"]) ** 2
    omega_value = math.sqrt(k_value) / (0.09 ** 0.25 * 0.07 * reference["reference_length_m"])
    epsilon_value = (21.4 / (11.3 ** 3)) * reference["speed_ms"] ** 3 / reference["reference_length_m"]
    reference["k_initial"] = k_value
    reference["omega_initial"] = omega_value
    reference["epsilon_initial"] = epsilon_value

    files = {
        "system/blockMeshDict": _render_block_mesh(domain, counts),
        "system/snappyHexMeshDict": _render_snappy(domain, reference, refinement_box),
        "system/controlDict": _render_control_dict(reference),
        "system/fvSchemes": _render_fv_schemes(reference["turbulence"]),
        "system/fvSolution": _render_fv_solution(),
        "constant/transportProperties": _render_transport_properties(reference),
        "constant/turbulenceProperties": _render_turbulence_properties(reference["turbulence"]),
        "0/U": _render_field_u(reference),
        "0/p": _render_field_p(),
    }
    if reference["surface_features"]:
        files["system/surfaceFeatureExtractDict"] = _render_surface_feature_extract_dict()
    if reference["turbulence"] != "laminar":
        files["0/k"] = _render_scalar_field(
            "k", "[0 2 -2 0 0 0 0]", k_value, "kqRWallFunction"
        )
        files["0/nut"] = _render_nut(reference["turbulence"])
        if reference["turbulence"] == "kOmegaSST":
            files["0/omega"] = _render_scalar_field(
                "omega", "[0 0 -1 0 0 0 0]", omega_value, "omegaWallFunction"
            )
        else:
            files["0/epsilon"] = _render_scalar_field(
                "epsilon", "[0 2 -3 0 0 0 0]", epsilon_value, "epsilonWallFunction"
            )
    for relative, text in files.items():
        path = dest / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    file_hashes = {}
    for relative in sorted(
        [source_stored_path, "constant/triSurface/body.stl", *files.keys()]
    ):
        file_hashes[relative] = _sha256((dest / relative).read_bytes())

    source_record = dict(source_manifest)
    source_record.update({
        "stored_path": source_stored_path,
        "stored_sha256": _sha256(stored_bytes),
        "tri_surface_path": "constant/triSurface/body.stl",
        "tri_surface_sha256": _sha256(tri_surface_bytes),
        "converted": conversion is not None,
        "conversion": conversion,
    })
    manifest = {
        "mode": "snappyStl3d",
        "deterministic": True,
        "level": level,
        "r": R,
        "wall_patch": WALL_PATCH,
        "source": source_record,
        "reference_values": reference,
        "domain": domain,
        "refinement_box": refinement_box,
        "counts": {"nx": counts[0], "ny": counts[1], "nz": counts[2]},
        "planned_cells": planned_cells,
        "planned_h_m": planned_h,
        "domain_volume_m3": domain["volume_m3"],
        "h_basis": "actual_checkMesh_cells_and_blockMesh_domain_volume",
        "iterations": reference["iterations"],
        "turbulence_model": reference["turbulence"],
        "wall_layers": reference["wall_layers"],
        "surface_features": reference["surface_features"],
        "surface_refinement_levels": list(SURFACE_REFINEMENT_LEVELS),
        "meshing_notes": (
            "Background block counts scale by r**level. Optional body-box region refinement "
            "(refinement_box_level) resolves the source without local surface refinement; "
            "sharp-edge feature snapping uses surfaceFeatureExtract when surface_features is true. "
            "Primary mesh gate is standard checkMesh Mesh OK; -allGeometry concave counts are "
            "recorded as advisory (concave transition cells are common in snappyHexMesh)."
        ),
        "openfoam_version": OPENFOAM_VERSION,
        "openfoam_image": OPENFOAM_IMAGE,
        "file_hashes": file_hashes,
    }
    (dest / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def parse_checkmesh_log(text: str) -> dict[str, Any]:
    """Extract cell count, Mesh OK status, and quality metrics from checkMesh."""
    body = text or ""
    cells_match = re.search(r"cells:\s+(\d+)", body)
    cells = int(cells_match.group(1)) if cells_match else 0
    non_ortho = re.search(r"Mesh non-orthogonality Max:\s*([0-9.eE+-]+)", body)
    skew = re.search(r"Max skewness\s*=\s*([0-9.eE+-]+)", body)
    concave = re.search(r"Concave cells \(using face planes\) found, number of cells:\s*(\d+)", body)
    failed = re.search(r"Failed\s+(\d+)\s+mesh checks", body)
    mesh_ok = ("Mesh OK" in body) and ("Failed" not in body)
    return {
        "cells": cells,
        "mesh_ok": mesh_ok,
        "failed_mesh_checks": int(failed.group(1)) if failed else 0,
        "max_non_orthogonality": float(non_ortho.group(1)) if non_ortho else None,
        "max_skewness": float(skew.group(1)) if skew else None,
        "concave_cells": int(concave.group(1)) if concave else 0,
        "has_mesh_ok": "Mesh OK" in body,
    }


def parse_boundary_patches(text: str) -> dict[str, dict[str, Any]]:
    """Parse OpenFOAM polyMesh/boundary patch entries into a plain dict."""
    cleaned = re.sub(r"/\*.*?\*/", "", text or "", flags=re.S)
    cleaned = re.sub(r"//[^\n]*", "", cleaned)
    patches: dict[str, dict[str, Any]] = {}
    pattern = re.compile(
        r"(?m)^\s*([A-Za-z_][A-Za-z0-9_]*)\s*\n\s*\{([^{}]*)\}", re.S
    )
    for match in pattern.finditer(cleaned):
        name, body = match.group(1), match.group(2)
        if name in ("FoamFile", "boundary"):
            continue
        type_match = re.search(r"\btype\s+([A-Za-z0-9_]+)\s*;", body)
        faces_match = re.search(r"\bnFaces\s+(\d+)\s*;", body)
        start_match = re.search(r"\bstartFace\s+(\d+)\s*;", body)
        if not type_match or not faces_match:
            continue
        patches[name] = {
            "type": type_match.group(1),
            "n_faces": int(faces_match.group(1)),
            "start_face": int(start_match.group(1)) if start_match else None,
        }
    return patches


def validate_wall_patch(
    patches: dict[str, dict[str, Any]], expected: str = WALL_PATCH
) -> str:
    """Require the expected wall patch to exist with type wall and faces > 0."""
    if expected not in patches:
        raise ValueError(f"wall patch {expected!r} missing; patches={sorted(patches)}")
    entry = patches[expected]
    if entry.get("type") != "wall":
        raise ValueError(
            f"patch {expected!r} is type {entry.get('type')!r}, expected 'wall'"
        )
    if int(entry.get("n_faces", 0)) <= 0:
        raise ValueError(f"wall patch {expected!r} has zero faces")
    return expected


def parse_residual_history(text: str) -> dict[str, dict[str, Any]]:
    """Return first/last initial residual and log10 reduction per solved field."""
    history: dict[str, list[float]] = {}
    pattern = re.compile(
        r"Solving for\s+(\w+),\s+Initial residual\s*=\s*([0-9.eE+-]+)"
    )
    for match in pattern.finditer(text or ""):
        field_name = match.group(1)
        try:
            value = float(match.group(2))
        except ValueError:
            continue
        if math.isfinite(value):
            history.setdefault(field_name, []).append(value)
    result: dict[str, dict[str, Any]] = {}
    for field_name, values in history.items():
        if not values:
            continue
        first, last = values[0], values[-1]
        orders = (
            math.log10(max(first, 1e-30) / max(last, 1e-30))
            if first > 0 and last > 0
            else None
        )
        result[field_name] = {
            "first": first,
            "last": last,
            "samples": len(values),
            "orders_decrease": orders,
        }
    return result


def parse_coefficient_history(path: Path) -> dict[str, Any]:
    """Parse a forceCoeffs coefficient.dat into indexed column rows."""
    header: list[str] = []
    rows: list[dict[str, float]] = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            header = stripped.lstrip("#").split()
            continue
        if not header:
            continue
        try:
            values = [float(token) for token in stripped.split()]
        except ValueError:
            continue
        if len(values) >= len(header):
            rows.append({name: values[index] for index, name in enumerate(header)})
    return {"header": header, "rows": rows}


def coefficient_drift(path: Path, window: int = 20) -> dict[str, Any]:
    """Last-window relative Cd/Cl drift in percent for convergence gating."""
    history = parse_coefficient_history(path)
    rows = history["rows"]
    result: dict[str, Any] = {"rows": len(rows), "window": window}
    if len(rows) < 2:
        return result
    start = rows[max(0, len(rows) - max(2, window))]
    end = rows[-1]
    for name in ("Cd", "Cl"):
        if name not in end or name not in start:
            continue
        previous = start[name]
        current = end[name]
        scale = abs(current) if abs(current) > 1e-12 else 1.0
        result[f"{name.lower()}_drift_percent"] = abs(current - previous) / scale * 100.0
        result[f"{name.lower()}_last"] = current
        result[f"{name.lower()}_window_start"] = previous
    return result


def finalize_stl_gci(
    source: dict[str, Any],
    reference: dict[str, Any],
    levels: list[dict[str, Any]],
    *,
    synthetic: bool,
    method: str,
    note: str,
    iterations: int,
    domain_volume_m3: float,
    h_basis: str = "actual_checkMesh_cells_and_blockMesh_domain_volume",
    limitations: list[str] | None = None,
) -> dict[str, Any]:
    """Three-grid GCI result for arbitrary geometry (requires both Cd and Cl)."""
    normalized_levels = []
    for row in levels:
        item = dict(row)
        cells = item.get("cells")
        if isinstance(cells, (int, float)) and cells > 0 and not item.get("h_m"):
            item["h_m"] = (float(domain_volume_m3) / float(cells)) ** (1.0 / 3.0)
        normalized_levels.append(item)
    cd_gci = compute_gci(normalized_levels, "cd")
    cl_gci = compute_gci(normalized_levels, "cl")
    all_mesh_ok = all(item.get("mesh_ok", True) for item in normalized_levels)
    status = (
        "completed"
        if all_mesh_ok and cd_gci.get("status") == "ok" and cl_gci.get("status") == "ok"
        else "inconclusive"
    )
    base_limitations = [
        "Three-grid GCI checks discretization sensitivity only; it does not validate turbulence, cavitation, or geometry.",
        "Steady RANS coefficients remain screening evidence; correlate with experiment before design decisions.",
        "Use the same geometry, flow conditions, solver settings, and iteration count on all three meshes.",
        "Arbitrary uploaded geometry is screening-only unless it matches a recorded benchmark fixture SHA-256.",
        "Self-intersection is not detected by the geometry adapter; snappyHexMesh/checkMesh may still fail on it.",
        "Multi-body components and inward-oriented normals are rejected rather than silently repaired.",
    ]
    if limitations:
        base_limitations.extend(limitations)
    return {
        "status": status,
        "synthetic": synthetic,
        "mesh_mode": "snappyStl3d",
        "method": method,
        "note": note,
        "geometry": {
            "source": source,
            "reference_values": reference,
        },
        "source": source,
        "reference_values": reference,
        "domain_volume_m3": float(domain_volume_m3),
        "h_basis": h_basis,
        "iterations": int(iterations),
        "levels": normalized_levels,
        "gci": {"cd": cd_gci, "cl": cl_gci},
        "limitations": base_limitations,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build a deterministic OpenFOAM case for arbitrary STL/OBJ 3D GCI."
    )
    parser.add_argument("--input", required=True, help="STL or OBJ source file.")
    parser.add_argument("--units", required=True, help="Source units: m, cm, mm, in, ft.")
    parser.add_argument("--level", type=int, default=2, choices=range(1, MAX_LEVEL + 1))
    parser.add_argument("--out", required=True, help="Output case directory.")
    parser.add_argument("--reference-length-m", type=float, default=None)
    parser.add_argument("--reference-area-m2", type=float, default=None)
    parser.add_argument("--moment-center-m", nargs=3, type=float, default=None)
    parser.add_argument("--lift-dir", nargs=3, type=float, default=None)
    parser.add_argument("--drag-dir", nargs=3, type=float, default=None)
    parser.add_argument("--pitch-axis", nargs=3, type=float, default=None)
    parser.add_argument("--speed-ms", type=float, default=DEFAULT_SPEED_MS)
    parser.add_argument("--aoa-deg", type=float, default=DEFAULT_AOA_DEG)
    parser.add_argument("--water-temp-c", type=float, default=DEFAULT_WATER_TEMP_C)
    parser.add_argument("--salinity-psu", type=float, default=DEFAULT_SALINITY_PSU)
    parser.add_argument("--iterations", type=int, default=DEFAULT_ITERATIONS)
    parser.add_argument("--turbulence", default="kOmegaSST", choices=["kOmegaSST", "kEpsilon"])
    parser.add_argument("--wall-layers", action="store_true")
    args = parser.parse_args(argv)
    source_path = Path(args.input)
    if not source_path.is_file():
        parser.error(f"input not found: {args.input}")
    spec: dict[str, Any] = {
        "reference_length_m": args.reference_length_m,
        "reference_area_m2": args.reference_area_m2,
        "moment_center_m": args.moment_center_m,
        "lift_dir": args.lift_dir,
        "drag_dir": args.drag_dir,
        "pitch_axis": args.pitch_axis,
        "speed_ms": args.speed_ms,
        "aoa_deg": args.aoa_deg,
        "water_temp_c": args.water_temp_c,
        "salinity_psu": args.salinity_psu,
        "iterations": args.iterations,
        "turbulence": args.turbulence,
        "wall_layers": args.wall_layers,
    }
    manifest = build_stl_gci_case(
        Path(args.out),
        source_path.read_bytes(),
        source_path.name,
        args.units,
        spec,
        level=args.level,
        iterations=args.iterations,
        turbulence=args.turbulence,
        wall_layers=args.wall_layers,
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
