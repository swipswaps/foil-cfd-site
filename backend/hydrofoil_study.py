"""Parametric 3D NACA 0012 hydrofoil case generation and GCI analysis.

Builds a deterministic closed wing STL and an OpenFOAM case from study inputs
(span, chord, pitch, speed, water temperature, salinity). Also computes a
three-grid Grid Convergence Index (GCI) using the Celik et al. (2008) / ASME
V&V 20 procedure from solved coefficients and cell counts.
"""
from __future__ import annotations

import json
import math
import re
import shutil
from pathlib import Path
from typing import Any

GRAVITY = 9.80665
KNOT_TO_MS = 0.514444
THICKNESS_RATIO = 0.12
SECTIONS = 32

DEFAULTS: dict[str, float | int] = {
    "span_m": 0.92,
    "chord_m": 0.14,
    "aoa_deg": 4.5,
    "speed_ms": 10.29,
    "depth_m": 0.65,
    "water_temp_c": 18.0,
    "salinity_psu": 35.0,
    "mesh_level": 2,
    "iterations": 300,
}

RANGES: dict[str, tuple[float, float]] = {
    "span_m": (0.4, 2.2),
    "chord_m": (0.08, 0.35),
    "aoa_deg": (-2.0, 12.0),
    "speed_ms": (1.0, 30.0),
    "depth_m": (0.15, 20.0),
    "water_temp_c": (0.0, 40.0),
    "salinity_psu": (0.0, 45.0),
    "mesh_level": (1, 3),
    "iterations": (20, 2000),
}

NORMAL_BLOCKS = {1: (40, 28, 28), 2: (48, 32, 32), 3: (64, 44, 44)}
GCI_BLOCKS = {1: (54, 36, 36), 2: (62, 42, 42), 3: (70, 48, 48)}


def normalize_spec(values: dict[str, Any] | None = None) -> dict[str, Any]:
    merged: dict[str, Any] = dict(DEFAULTS)
    for key, value in (values or {}).items():
        if key in DEFAULTS and value is not None:
            merged[key] = value
    out: dict[str, Any] = {}
    for key, default in DEFAULTS.items():
        raw = merged.get(key, default)
        try:
            number = int(raw) if key in ("mesh_level", "iterations") else float(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key} must be numeric") from exc
        if not math.isfinite(number):
            raise ValueError(f"{key} must be finite")
        lo, hi = RANGES[key]
        if number < lo or number > hi:
            raise ValueError(f"{key} must be between {lo} and {hi}")
        out[key] = number
    return out


def water_density(temp_c: float, salinity_psu: float) -> float:
    t = min(40.0, max(0.0, temp_c))
    s = min(45.0, max(0.0, salinity_psu))
    fresh = 1000.0 * (
        1.0
        - ((t + 288.9414) / (508929.2 * (t + 68.12963))) * (t - 3.9863) ** 2
    )
    return fresh + 0.78 * s


def water_kinematic_viscosity(temp_c: float, density: float) -> float:
    t = min(40.0, max(0.0, temp_c))
    mu = 2.414e-5 * 10 ** (247.8 / (t + 133.15))
    return mu / density


def vapor_pressure_pa(temp_c: float) -> float:
    return 610.78 * math.exp((17.27 * temp_c) / (temp_c + 237.3))


def render_naca0012_stl(
    span_m: float,
    chord_m: float,
    aoa_deg: float,
    sections: int = SECTIONS,
    thickness_ratio: float = THICKNESS_RATIO,
) -> str:
    if sections < 8:
        raise ValueError("sections must be at least 8")
    beta = [math.pi * i / (sections - 1) for i in range(sections)]
    xs = [(1.0 - math.cos(b)) / 2.0 for b in beta]
    zs = [
        5.0 * thickness_ratio * (
            0.2969 * math.sqrt(x) - 0.1260 * x - 0.3516 * x ** 2
            + 0.2843 * x ** 3 - 0.1036 * x ** 4
        )
        for x in xs
    ]
    upper = [(xs[i] * chord_m, zs[i] * chord_m) for i in range(sections)]
    lower = [(xs[i] * chord_m, -zs[i] * chord_m) for i in range(sections - 2, 0, -1)]
    loop = upper + lower
    angle = math.radians(aoa_deg)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    pivot_x = 0.25 * chord_m
    rotated = []
    for x, z in loop:
        dx, dz = x - pivot_x, z
        rotated.append((pivot_x + dx * cos_a + dz * sin_a, -dx * sin_a + dz * cos_a))
    loop = rotated
    y0, y1 = -span_m / 2.0, span_m / 2.0
    area2 = sum(
        loop[i][0] * loop[(i + 1) % len(loop)][1]
        - loop[(i + 1) % len(loop)][0] * loop[i][1]
        for i in range(len(loop))
    )
    flip = area2 < 0
    low = [(x, y0, z) for x, z in loop]
    high = [(x, y1, z) for x, z in loop]
    centroid = (
        sum(p[0] for p in loop) / len(loop),
        sum(p[1] for p in loop) / len(loop),
    )
    low_c = (centroid[0], y0, centroid[1])
    high_c = (centroid[0], y1, centroid[1])

    def cross(a, b):
        return (
            a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0],
        )

    def normal(a, b, c):
        u = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        v = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
        n = cross(u, v)
        length = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
        if length == 0:
            return (0.0, 0.0, 0.0)
        return (n[0] / length, n[1] / length, n[2] / length)

    triangles = []
    count = len(loop)
    for i in range(count):
        j = (i + 1) % count
        a, b, c, d = low[i], low[j], high[j], high[i]
        if flip:
            triangles.append((a, b, c))
            triangles.append((a, c, d))
            triangles.append((low_c, low[j], low[i]))
            triangles.append((high_c, high[i], high[j]))
        else:
            triangles.append((a, c, b))
            triangles.append((a, d, c))
            triangles.append((low_c, low[i], low[j]))
            triangles.append((high_c, high[j], high[i]))
    lines = ["solid hydrofoil"]
    for a, b, c in triangles:
        n = normal(a, b, c)
        lines.append("  facet normal %.6f %.6f %.6f" % n)
        lines.append("    outer loop")
        for point in (a, b, c):
            lines.append("      vertex %.6f %.6f %.6f" % point)
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append("endsolid hydrofoil")
    return "\n".join(lines) + "\n"


def domain_for(spec: dict[str, Any], compact: bool = False) -> dict[str, float]:
    chord = float(spec["chord_m"])
    span = float(spec["span_m"])
    if compact:
        return {
            "x0": -3.0 * chord,
            "x1": 6.0 * chord,
            "half_y": max(2.5 * chord, span / 2.0 + chord),
            "half_z": 2.5 * chord,
        }
    return {
        "x0": -4.0 * chord,
        "x1": 8.0 * chord,
        "half_y": max(4.0 * chord, span / 2.0 + 2.0 * chord),
        "half_z": 4.0 * chord,
    }


def _block_mesh_dict(domain: dict[str, float], blocks: tuple[int, int, int]) -> str:
    x0, x1 = domain["x0"], domain["x1"]
    hy, hz = domain["half_y"], domain["half_z"]
    nx, ny, nz = blocks
    return f"""FoamFile {{ version 2.0; format ascii; class dictionary; object blockMeshDict; }}
scale 1;
vertices (
    ({x0:.8g} {-hy:.8g} {-hz:.8g}) ({x1:.8g} {-hy:.8g} {-hz:.8g}) ({x1:.8g} {hy:.8g} {-hz:.8g}) ({x0:.8g} {hy:.8g} {-hz:.8g})
    ({x0:.8g} {-hy:.8g} {hz:.8g}) ({x1:.8g} {-hy:.8g} {hz:.8g}) ({x1:.8g} {hy:.8g} {hz:.8g}) ({x0:.8g} {hy:.8g} {hz:.8g})
);
blocks (
    hex (0 1 2 3 4 5 6 7) ({nx} {ny} {nz}) simpleGrading (1 1 1)
);
edges ();
boundary (
    inlet     {{ type patch; faces ((0 4 7 3)); }}
    outlet    {{ type patch; faces ((1 2 6 5)); }}
    wallYmin  {{ type wall;  faces ((0 1 5 4)); }}
    wallYmax  {{ type wall;  faces ((3 7 6 2)); }}
    ground    {{ type wall;  faces ((0 3 2 1)); }}
    atmosphere {{ type patch; faces ((4 5 6 7)); }}
);
"""


def _replace_uniform(text: str, value: str) -> str:
    return re.sub(r"uniform\s+[0-9.eE+-]+", f"uniform {value}", text)


def _omega_field(omega: float) -> str:
    return f"""FoamFile {{ version 2.0; format ascii; class volScalarField; object omega; }}

dimensions      [0 0 -1 0 0 0 0];

internalField   uniform {omega:.6g};

boundaryField
{{
    inlet
    {{
        type            fixedValue;
        value           uniform {omega:.6g};
    }}
    outlet
    {{
        type            zeroGradient;
    }}
    wallYmin
    {{
        type            omegaWallFunction;
        value           uniform {omega:.6g};
    }}
    wallYmax
    {{
        type            omegaWallFunction;
        value           uniform {omega:.6g};
    }}
    ground
    {{
        type            omegaWallFunction;
        value           uniform {omega:.6g};
    }}
    atmosphere
    {{
        type            zeroGradient;
    }}
    body
    {{
        type            omegaWallFunction;
        value           uniform {omega:.6g};
    }}
}}
"""


def build_hydrofoil_case(
    dest_dir: Path,
    values: dict[str, Any],
    template_dir: Path,
    *,
    compact: bool = False,
    level: int | None = None,
    iterations: int | None = None,
    turbulence: str = "kEpsilon",
    wall_layers: bool = False,
) -> dict[str, Any]:
    if turbulence not in ("kEpsilon", "kOmegaSST"):
        raise ValueError("turbulence must be kEpsilon or kOmegaSST")
    spec = normalize_spec(values)
    mesh_level = int(level if level is not None else spec["mesh_level"])
    if mesh_level not in NORMAL_BLOCKS:
        raise ValueError("mesh_level must be 1, 2, or 3")
    iteration_count = int(iterations if iterations is not None else spec["iterations"])
    if iteration_count < 20 or iteration_count > 600:
        raise ValueError("iterations must be between 20 and 600")
    template = Path(template_dir)
    if not (template / "constant" / "transportProperties").is_file():
        raise FileNotFoundError(f"hydrofoil template missing: {template}")
    dest = Path(dest_dir)
    if dest.exists():
        raise FileExistsError(f"destination already exists: {dest}")
    shutil.copytree(template, dest)
    chord = spec["chord_m"]
    span = spec["span_m"]
    aoa = spec["aoa_deg"]
    speed = spec["speed_ms"]
    rho = water_density(spec["water_temp_c"], spec["salinity_psu"])
    nu = water_kinematic_viscosity(spec["water_temp_c"], rho)
    pv = vapor_pressure_pa(spec["water_temp_c"])
    area = span * chord
    k = 1.5 * (0.05 * speed) ** 2
    epsilon = (21.4 / (11.3 ** 3)) * speed ** 3 / chord
    domain = domain_for(spec, compact=compact)
    blocks = (GCI_BLOCKS if compact else NORMAL_BLOCKS)[mesh_level]
    (dest / "constant" / "triSurface" / "body.stl").write_text(
        render_naca0012_stl(span, chord, aoa), encoding="ascii"
    )
    (dest / "system" / "blockMeshDict").write_text(
        _block_mesh_dict(domain, blocks), encoding="utf-8"
    )
    snappy = (dest / "system" / "snappyHexMeshDict").read_text(encoding="utf-8")
    location = (
        f"({domain['x0'] + 0.25 * chord:.6g} 0 {domain['half_z'] * 0.5:.6g})"
    )
    snappy = re.sub(
        r"locationInMesh\s+\([^)]*\);", f"locationInMesh {location};", snappy
    )
    if wall_layers:
        snappy = snappy.replace("addLayers       false;", "addLayers       true;")
        snappy = snappy.replace(
            "    layers\n    {\n    }",
            "    layers\n    {\n        body { nSurfaceLayers 5; }\n    }",
        )
        snappy = snappy.replace(
            "    relativeSizes true;",
            "    relativeSizes false;\n    thicknessModel firstAndExpansion;\n    firstLayerThickness 0.0013;",
        )
        snappy = snappy.replace("    finalLayerThickness     0.3;", "")
        snappy = snappy.replace("    minThickness            0.1;", "    minThickness            0.00005;")
        snappy = snappy.replace(
            "    nRelaxIter              3;",
            "    nRelaxIter              10;\n    nRelaxedIter            0;",
        )
        snappy = snappy.replace("    nLayerIter              50;", "    nLayerIter              100;")
        snappy = snappy.replace("    featureAngle            60;", "    featureAngle            180;")
        snappy = snappy.replace(
            "meshQualityControls\n{",
            "meshQualityControls\n{\n    relaxed { maxNonOrtho 80; minVolRatio 1e-4; minTriangleTwist -1; minFaceWeight 1e-3; minDeterminant 1e-5; maxInternalSkewness 4; maxBoundarySkewness 20; }",
        )
    (dest / "system" / "snappyHexMeshDict").write_text(snappy, encoding="utf-8")
    write_interval = 50 if iteration_count >= 100 else max(1, iteration_count // 4)
    control = (dest / "system" / "controlDict").read_text(encoding="utf-8")
    control = re.sub(r"(?m)^endTime\s+\S+;", f"endTime         {iteration_count};", control)
    control = re.sub(
        r"(?m)^writeInterval\s+\S+;", f"writeInterval   {write_interval};", control
    )
    control = re.sub(r"\brhoInf\s+\S+;", f"rhoInf          {rho:.6f};", control)
    control = re.sub(r"\bCofR\s+\([^)]*\);", f"CofR            ({0.5 * chord:.6g} 0 0);", control)
    control = re.sub(r"\bmagUInf\s+\S+;", f"magUInf         {speed:.6g};", control)
    control = re.sub(r"\blRef\s+\S+;", f"lRef            {chord:.6g};", control)
    control = re.sub(r"\bAref\s+\S+;", f"Aref            {area:.6g};", control)
    (dest / "system" / "controlDict").write_text(control, encoding="utf-8")
    transport = (dest / "constant" / "transportProperties").read_text(encoding="utf-8")
    transport = re.sub(r"\bnu\s+[^;]+;", f"nu              {nu:.6g};", transport)
    (dest / "constant" / "transportProperties").write_text(transport, encoding="utf-8")
    velocity = (dest / "0" / "U").read_text(encoding="utf-8")
    velocity = re.sub(r"uniform\s+\([^)]*\)", f"uniform ({speed:.6g} 0 0)", velocity)
    (dest / "0" / "U").write_text(velocity, encoding="utf-8")
    for name, value in (("k", k), ("epsilon", epsilon)):
        text = (dest / "0" / name).read_text(encoding="utf-8")
        (dest / "0" / name).write_text(_replace_uniform(text, f"{value:.6g}"), encoding="utf-8")
    if turbulence == "kEpsilon" and wall_layers:
        nut = (dest / "0" / "nut").read_text(encoding="utf-8").replace(
            "type            nutkWallFunction;",
            "type            nutUSpaldingWallFunction;",
        )
        (dest / "0" / "nut").write_text(nut, encoding="utf-8")
    if turbulence == "kOmegaSST":
        omega = math.sqrt(k) / (0.09 ** 0.25 * 0.07 * chord)
        (dest / "0" / "omega").write_text(_omega_field(omega), encoding="utf-8")
        turb = (dest / "constant" / "turbulenceProperties").read_text(encoding="utf-8")
        turb = turb.replace("RASModel        kEpsilon;", "RASModel        kOmegaSST;")
        (dest / "constant" / "turbulenceProperties").write_text(turb, encoding="utf-8")
        nut = (dest / "0" / "nut").read_text(encoding="utf-8").replace(
            "type            nutkWallFunction;",
            "type            nutUSpaldingWallFunction;",
        )
        (dest / "0" / "nut").write_text(nut, encoding="utf-8")
        kfield = (dest / "0" / "k").read_text(encoding="utf-8").replace(
            "type            kqRWallFunction;",
            "type            kLowReWallFunction;",
        )
        (dest / "0" / "k").write_text(kfield, encoding="utf-8")
        schemes = (dest / "system" / "fvSchemes").read_text(encoding="utf-8")
        if "div(phi,omega)" not in schemes:
            schemes = schemes.replace(
                "div(phi,epsilon) $turbulence;",
                "div(phi,epsilon) $turbulence;\n    div(phi,omega) $turbulence;",
            )
        (dest / "system" / "fvSchemes").write_text(schemes, encoding="utf-8")
        solution = (dest / "system" / "fvSolution").read_text(encoding="utf-8").replace(
            '"(U|k|epsilon)"', '"(U|k|epsilon|omega)"'
        )
        (dest / "system" / "fvSolution").write_text(solution, encoding="utf-8")
    volume = (
        (domain["x1"] - domain["x0"]) * (2 * domain["half_y"]) * (2 * domain["half_z"])
    )
    meta = {
        "spec": spec,
        "rho_kg_m3": rho,
        "nu_m2_s": nu,
        "vapor_pressure_pa": pv,
        "k": k,
        "epsilon": epsilon,
        "area_m2": area,
        "speed_ms": speed,
        "iterations": iteration_count,
        "mesh_level": mesh_level,
        "turbulence_model": turbulence,
        "wall_layers": bool(wall_layers),
        "blocks": list(blocks),
        "domain": domain,
        "domain_volume_m3": volume,
        "compact": compact,
        "template": str(template),
    }
    (dest / "study.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def parse_y_plus_log(text: str, patch: str = "body") -> dict[str, float] | None:
    pattern = re.compile(
        rf"patch\s+{re.escape(patch)}\s+y\+\s*:\s*min\s*=\s*([0-9.eE+-]+),\s*max\s*=\s*([0-9.eE+-]+),\s*average\s*=\s*([0-9.eE+-]+)"
    )
    matches = pattern.findall(text or "")
    if not matches:
        return None
    lo, hi, avg = matches[-1]
    return {"body_min": float(lo), "body_max": float(hi), "body_avg": float(avg)}


def _bisect_order(r21: float, r32: float, ratio: float) -> float | None:
    def g(p: float) -> float:
        return (r21 ** p) * (r32 ** p - 1.0) - ratio * (r21 ** p - 1.0)

    grid = [0.01 + 0.01 * i for i in range(1500)]
    prev_p = grid[0]
    prev_g = g(prev_p)
    for p in grid[1:]:
        value = g(p)
        if prev_g == 0:
            return prev_p
        if prev_g * value <= 0:
            lo, hi = prev_p, p
            for _ in range(80):
                mid = 0.5 * (lo + hi)
                if g(lo) * g(mid) <= 0:
                    hi = mid
                else:
                    lo = mid
            return 0.5 * (lo + hi)
        prev_p, prev_g = p, value
    return None


def compute_gci(samples: list[dict[str, Any]], field: str = "cd") -> dict[str, Any]:
    valid = []
    for sample in samples:
        value = sample.get(field)
        cells = sample.get("cells")
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            return {"status": "inconclusive", "warning": f"missing {field} for a mesh level"}
        if not isinstance(cells, (int, float)) or cells <= 0:
            return {"status": "inconclusive", "warning": "missing cell count for a mesh level"}
        h = sample.get("h_m")
        if not isinstance(h, (int, float)) or h <= 0:
            h = (1.0 / float(cells)) ** (1.0 / 3.0)
        valid.append((float(h), float(value), int(cells), int(sample.get("level", 0))))
    if len(valid) != 3:
        return {"status": "inconclusive", "warning": "GCI needs exactly three mesh levels"}
    valid.sort(key=lambda item: item[0])
    (h1, f1, n1, l1), (h2, f2, n2, l2), (h3, f3, n3, l3) = valid
    r21 = h2 / h1
    r32 = h3 / h2
    if r21 <= 1.0 or r32 <= 1.0:
        return {"status": "inconclusive", "warning": "mesh spacings are not distinct"}
    d21 = f2 - f1
    d32 = f3 - f2
    if d21 == 0 or d32 == 0:
        return {
            "status": "inconclusive",
            "warning": "coefficients are identical across meshes; cannot estimate order",
            "r21": r21,
            "r32": r32,
            "fine": f1,
            "medium": f2,
            "coarse": f3,
            "cells": [n1, n2, n3],
        }
    monotonic = d21 * d32 > 0
    if not monotonic:
        return {
            "status": "inconclusive",
            "warning": "oscillatory convergence; apparent order cannot be trusted",
            "r21": r21,
            "r32": r32,
            "fine": f1,
            "medium": f2,
            "coarse": f3,
            "cells": [n1, n2, n3],
            "monotonic": False,
        }
    ratio = d32 / d21
    p = _bisect_order(r21, r32, ratio)
    if p is None or not math.isfinite(p) or p <= 0.05 or p > 12:
        return {
            "status": "inconclusive",
            "warning": "could not bracket a physical apparent order",
            "r21": r21,
            "r32": r32,
            "fine": f1,
            "medium": f2,
            "coarse": f3,
            "cells": [n1, n2, n3],
            "monotonic": True,
        }
    rp21 = r21 ** p
    rp32 = r32 ** p
    extrapolated = (rp21 * f1 - f2) / (rp21 - 1.0)
    ea21 = abs((f1 - f2) / f1) if f1 else abs(f1 - f2)
    ea32 = abs((f2 - f3) / f2) if f2 else abs(f2 - f3)
    gci21 = 1.25 * ea21 / (rp21 - 1.0) * 100.0
    gci32 = 1.25 * ea32 / (rp32 - 1.0) * 100.0
    asym = gci32 / (rp21 * gci21) if gci21 else None
    converged = bool(asym is not None and 0.9 <= asym <= 1.1 and 0.5 <= p <= 8.0)
    return {
        "status": "ok" if converged else "inconclusive",
        "field": field,
        "fine": f1,
        "medium": f2,
        "coarse": f3,
        "cells": [n1, n2, n3],
        "levels_ordered_fine_to_coarse": [l1, l2, l3],
        "r21": r21,
        "r32": r32,
        "order": p,
        "extrapolated": extrapolated,
        "gci_fine_percent": gci21,
        "gci_medium_percent": gci32,
        "asymptotic_ratio": asym,
        "monotonic": True,
        "converged": converged,
        "warning": None if converged else "outside the asymptotic range; report GCI as provisional",
    }


def finalize_gci(
    spec_values: dict[str, Any] | None,
    levels: list[dict[str, Any]],
    *,
    synthetic: bool,
    method: str,
    note: str,
    iterations: int,
) -> dict[str, Any]:
    spec = normalize_spec(spec_values)
    compact = True
    domain = domain_for(spec, compact=compact)
    volume = (domain["x1"] - domain["x0"]) * (2 * domain["half_y"]) * (2 * domain["half_z"])
    normalized_levels = []
    for item in levels:
        row = dict(item)
        cells = row.get("cells")
        if isinstance(cells, (int, float)) and cells > 0 and not row.get("h_m"):
            row["h_m"] = (volume / float(cells)) ** (1.0 / 3.0)
        normalized_levels.append(row)
    cd_gci = compute_gci(normalized_levels, "cd")
    cl_gci = compute_gci(normalized_levels, "cl")
    all_mesh_ok = all(item.get("mesh_ok", True) for item in normalized_levels)
    status = (
        "completed"
        if all_mesh_ok and cd_gci.get("status") == "ok" and cl_gci.get("status") == "ok"
        else "inconclusive"
    )
    return {
        "status": status,
        "synthetic": synthetic,
        "method": method,
        "note": note,
        "geometry": spec,
        "iterations": iterations,
        "levels": normalized_levels,
        "gci": {"cd": cd_gci, "cl": cl_gci},
        "limitations": [
            "Three-grid GCI checks discretization sensitivity only; it does not validate turbulence, cavitation, or geometry.",
            "Steady RANS coefficients remain screening evidence; correlate with experiment before design decisions.",
            "Use the same geometry, flow conditions, solver settings, and iteration count on all three meshes.",
        ],
    }


def synthetic_gci_response(values: dict[str, Any] | None = None) -> dict[str, Any]:
    spec = normalize_spec(values)
    chord = spec["chord_m"]
    span = spec["span_m"]
    rho = water_density(spec["water_temp_c"], spec["salinity_psu"])
    speed = spec["speed_ms"]
    ar = span / chord
    alpha = math.radians(spec["aoa_deg"])
    alpha0 = math.radians(-2.2)
    cl = 2.0 * math.pi * (alpha - alpha0) / (1.0 + 2.0 / max(1.5, ar))
    cl = min(1.4, max(-1.0, cl))
    cd = 0.0115 + (cl * cl) / (math.pi * 0.88 * max(1.5, ar))
    cells = [18000, 32000, 58000]
    factors_cd = [1.025, 1.008, 1.0]
    factors_cl = [1.018, 1.006, 1.0]
    levels = []
    for index, level in enumerate((1, 2, 3)):
        levels.append({
            "level": level,
            "cells": cells[index],
            "cd": cd * factors_cd[index],
            "cl": cl * factors_cl[index],
            "mesh_ok": True,
            "iterations": int(spec["iterations"]),
            "elapsed_s": 0,
            "synthetic": True,
        })
    return finalize_gci(
        spec,
        levels,
        synthetic=True,
        method="synthetic-preview",
        note=(
            "OpenFOAM tools are not on PATH in this backend; these coefficients are a deterministic "
            "preview of the GCI response shape, not mesh-convergence evidence."
        ),
        iterations=int(spec["iterations"]),
    )
