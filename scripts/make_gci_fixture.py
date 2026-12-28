#!/usr/bin/env python3
"""Generate the deterministic closed-sphere fixture used by the STL/OBJ GCI path."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

RADIUS_M = 0.05
SUBDIVISIONS = 2
FMT = "%.9f"


def _normalize(vector: tuple[float, float, float]) -> tuple[float, float, float]:
    length = math.sqrt(sum(component * component for component in vector))
    return tuple(component / length for component in vector)


def _scaled(vector: tuple[float, float, float]) -> tuple[float, float, float]:
    return tuple(component * RADIUS_M for component in vector)


def _icosphere(subdivisions: int):
    phi = (1.0 + math.sqrt(5.0)) / 2.0
    raw = [
        (-1, phi, 0), (1, phi, 0), (-1, -phi, 0), (1, -phi, 0),
        (0, -1, phi), (0, 1, phi), (0, -1, -phi), (0, 1, -phi),
        (phi, 0, -1), (phi, 0, 1), (-phi, 0, -1), (-phi, 0, 1),
    ]
    vertices = [_scaled(_normalize(v)) for v in raw]
    faces = [
        (0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
        (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
        (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
        (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1),
    ]
    for _ in range(subdivisions):
        midpoint_cache: dict[tuple[int, int], int] = {}
        new_faces = []

        def midpoint(a: int, b: int) -> int:
            key = (a, b) if a < b else (b, a)
            if key in midpoint_cache:
                return midpoint_cache[key]
            point = _scaled(_normalize((
                vertices[a][0] + vertices[b][0],
                vertices[a][1] + vertices[b][1],
                vertices[a][2] + vertices[b][2],
            )))
            index = len(vertices)
            vertices.append(point)
            midpoint_cache[key] = index
            return index

        for a, b, c in faces:
            ab = midpoint(a, b)
            bc = midpoint(b, c)
            ca = midpoint(c, a)
            new_faces.extend([
                (a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca),
            ])
        faces = new_faces
    return vertices, faces


def _clean(value: float) -> float:
    return 0.0 if abs(value) < 1e-12 else value


def _normal(a, b, c):
    u = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    v = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    nx = u[1] * v[2] - u[2] * v[1]
    ny = u[2] * v[0] - u[0] * v[2]
    nz = u[0] * v[1] - u[1] * v[0]
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    if length == 0:
        return (0.0, 0.0, 0.0)
    return (nx / length, ny / length, nz / length)


def _signed_volume(vertices, faces) -> float:
    total = 0.0
    for a, b, c in faces:
        pa, pb, pc = vertices[a], vertices[b], vertices[c]
        total += (
            pa[0] * (pb[1] * pc[2] - pb[2] * pc[1])
            - pa[1] * (pb[0] * pc[2] - pb[2] * pc[0])
            + pa[2] * (pb[0] * pc[1] - pb[1] * pc[0])
        ) / 6.0
    return total


def render_sphere_stl() -> str:
    vertices, faces = _icosphere(SUBDIVISIONS)
    if _signed_volume(vertices, faces) < 0:
        faces = [(a, c, b) for a, b, c in faces]
    lines = ["solid gci-sphere"]
    for a, b, c in faces:
        pa, pb, pc = vertices[a], vertices[b], vertices[c]
        normal = _normal(pa, pb, pc)
        lines.append("  facet normal " + " ".join(FMT % _clean(v) for v in normal))
        lines.append("    outer loop")
        for point in (pa, pb, pc):
            lines.append("      vertex " + " ".join(FMT % _clean(v) for v in point))
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append("endsolid gci-sphere")
    return "\n".join(lines) + "\n"


REFERENCE_VALUES = {
    "reference_length_m": 0.1,
    "reference_area_m2": math.pi * RADIUS_M ** 2,
    "moment_center_m": [0.0, 0.0, 0.0],
    "lift_dir": [0.0, 0.0, 1.0],
    "drag_dir": [1.0, 0.0, 0.0],
    "pitch_axis": [0.0, 1.0, 0.0],
    "speed_ms": 10.0,
    "aoa_deg": 0.0,
    "water_temp_c": 18.0,
    "salinity_psu": 35.0,
    "iterations": 200,
}

BLUFF_BOX_REFERENCE_VALUES = {
    "reference_length_m": 1.0,
    "reference_area_m2": 1.0,
    "moment_center_m": [0.0, 0.0, 0.0],
    "lift_dir": [0.0, 0.0, 1.0],
    "drag_dir": [1.0, 0.0, 0.0],
    "pitch_axis": [0.0, 1.0, 0.0],
    "speed_ms": 10.0,
    "aoa_deg": 4.0,
    "water_temp_c": 18.0,
    "salinity_psu": 35.0,
    "iterations": 200,
}

_UNIT_CUBE_FACES = [
    ((0, 0, 0), (0, 1, 0), (1, 1, 0)),
    ((0, 0, 0), (1, 1, 0), (1, 0, 0)),
    ((0, 0, 1), (1, 0, 1), (1, 1, 1)),
    ((0, 0, 1), (1, 1, 1), (0, 1, 1)),
    ((0, 0, 0), (1, 0, 0), (1, 0, 1)),
    ((0, 0, 0), (1, 0, 1), (0, 0, 1)),
    ((1, 0, 0), (1, 1, 0), (1, 1, 1)),
    ((1, 0, 0), (1, 1, 1), (1, 0, 1)),
    ((1, 1, 0), (0, 1, 0), (0, 1, 1)),
    ((1, 1, 0), (0, 1, 1), (1, 1, 1)),
    ((0, 1, 0), (0, 0, 0), (0, 0, 1)),
    ((0, 1, 0), (0, 0, 1), (0, 1, 1)),
]


ELLIPSOID_REFERENCE_VALUES = {
    "reference_length_m": 1.0,
    "reference_area_m2": math.pi * 0.1 * 0.1,
    "moment_center_m": [0.0, 0.0, 0.0],
    "lift_dir": [0.0, 0.0, 1.0],
    "drag_dir": [1.0, 0.0, 0.0],
    "pitch_axis": [0.0, 1.0, 0.0],
    "speed_ms": 0.0001,
    "aoa_deg": 4.0,
    "water_temp_c": 18.0,
    "salinity_psu": 35.0,
    "iterations": 250,
    "turbulence": "laminar",
    "wall_layers": False,
    "refinement_box_level": 4,
    "refinement_box_margin": 0.15,
    "surface_features": False,
}


def render_ellipsoid_stl() -> str:
    """Smooth 2:0.4:0.4 prolate-spheroid fixture (icosphere subdivision 3, scaled)."""
    phi = (1.0 + math.sqrt(5.0)) / 2.0
    raw = [
        (-1, phi, 0), (1, phi, 0), (-1, -phi, 0), (1, -phi, 0),
        (0, -1, phi), (0, 1, phi), (0, -1, -phi), (0, 1, -phi),
        (phi, 0, -1), (phi, 0, 1), (-phi, 0, -1), (-phi, 0, 1),
    ]
    faces = [
        (0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
        (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
        (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
        (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1),
    ]

    def unit(vector):
        length = math.sqrt(sum(component * component for component in vector))
        return tuple(component / length for component in vector)

    def scaled(point):
        ux, uy, uz = point
        return (0.5 * ux, 0.1 * uy, 0.1 * uz)

    vertices = [scaled(unit(v)) for v in raw]
    for _ in range(3):
        cache = {}
        new_faces = []

        def midpoint(a, b):
            key = (a, b) if a < b else (b, a)
            if key in cache:
                return cache[key]
            point = unit((
                vertices[a][0] + vertices[b][0],
                vertices[a][1] + vertices[b][1],
                vertices[a][2] + vertices[b][2],
            ))
            index = len(vertices)
            vertices.append(scaled(point))
            cache[key] = index
            return index

        for a, b, c in faces:
            ab = midpoint(a, b)
            bc = midpoint(b, c)
            ca = midpoint(c, a)
            new_faces.extend([(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)])
        faces = new_faces
    signed = 0.0
    for a, b, c in faces:
        pa, pb, pc = vertices[a], vertices[b], vertices[c]
        signed += (
            pa[0] * (pb[1] * pc[2] - pb[2] * pc[1])
            - pa[1] * (pb[0] * pc[2] - pb[2] * pc[0])
            + pa[2] * (pb[0] * pc[1] - pb[1] * pc[0])
        ) / 6.0
    if signed < 0:
        faces = [(a, c, b) for a, b, c in faces]
    lines = ["solid gci-ellipsoid"]
    for a, b, c in faces:
        pa, pb, pc = vertices[a], vertices[b], vertices[c]
        normal = _normal(pa, pb, pc)
        lines.append("  facet normal " + " ".join(FMT % _clean(v) for v in normal))
        lines.append("    outer loop")
        for point in (pa, pb, pc):
            lines.append("      vertex " + " ".join(FMT % _clean(v) for v in point))
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append("endsolid gci-ellipsoid")
    return "\n".join(lines) + "\n"


def render_bluff_box_stl() -> str:
    """Axis-aligned 2:1:1 bluff rectangular prism (48 planar triangles).

    Axis-aligned planar faces stay exact under snappy cut-cell snapping, so the
    strict ``checkMesh -allGeometry`` gate reports Mesh OK on all three levels.
    """
    def transform(point):
        x, y, z = point
        return (2.0 * x - 1.0, y - 0.5, z - 0.5)

    def midpoint(a, b):
        return tuple((a[index] + b[index]) / 2.0 for index in range(3))

    triangles = []
    for a, b, c in _UNIT_CUBE_FACES:
        a, b, c = transform(a), transform(b), transform(c)
        ab, bc, ca = midpoint(a, b), midpoint(b, c), midpoint(c, a)
        triangles.extend([(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)])
    lines = ["solid gci-bluff-box"]
    for triangle in triangles:
        normal = _normal(*triangle)
        lines.append("  facet normal " + " ".join(FMT % _clean(v) for v in normal))
        lines.append("    outer loop")
        for point in triangle:
            lines.append("      vertex " + " ".join(FMT % _clean(v) for v in point))
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append("endsolid gci-bluff-box")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "backend" / "fixtures"))
    args = parser.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    data = render_sphere_stl().encode("ascii")
    stl_path = out_dir / "gci-sphere.stl"
    stl_path.write_bytes(data)
    manifest = {
        "fixture": "gci-sphere.stl",
        "description": "Closed manifold icosphere (subdivisions=2) for arbitrary STL/OBJ GCI validation",
        "format": "stl",
        "units": "m",
        "radius_m": RADIUS_M,
        "subdivisions": SUBDIVISIONS,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "reference_values": REFERENCE_VALUES,
    }
    (out_dir / "gci-sphere.manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    box_bytes = render_bluff_box_stl().encode("ascii")
    box_path = out_dir / "gci-bluff-box.stl"
    box_path.write_bytes(box_bytes)
    box_manifest = {
        "fixture": "gci-bluff-box.stl",
        "description": (
            "Closed 2:1:1 bluff rectangular prism (48 planar triangles, axes aligned) "
            "for arbitrary STL/OBJ GCI validation and benchmark attempts"
        ),
        "format": "stl",
        "units": "m",
        "dimensions_m": [2.0, 1.0, 1.0],
        "bytes": len(box_bytes),
        "sha256": hashlib.sha256(box_bytes).hexdigest(),
        "reference_values": BLUFF_BOX_REFERENCE_VALUES,
    }
    (out_dir / "gci-bluff-box.manifest.json").write_text(
        json.dumps(box_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    ellipsoid_bytes = render_ellipsoid_stl().encode("ascii")
    ellipsoid_path = out_dir / "gci-ellipsoid.stl"
    ellipsoid_path.write_bytes(ellipsoid_bytes)
    ellipsoid_manifest = {
        "fixture": "gci-ellipsoid.stl",
        "description": (
            "Smooth closed 2:0.4:0.4 prolate spheroid (icosphere subdivision 3, scaled axes) "
            "for the laminar low-Reynolds-number arbitrary STL/OBJ GCI benchmark"
        ),
        "format": "stl",
        "units": "m",
        "dimensions_m": [1.0, 0.2, 0.2],
        "triangles": 1280,
        "bytes": len(ellipsoid_bytes),
        "sha256": hashlib.sha256(ellipsoid_bytes).hexdigest(),
        "reference_values": ELLIPSOID_REFERENCE_VALUES,
    }
    (out_dir / "gci-ellipsoid.manifest.json").write_text(
        json.dumps(ellipsoid_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(
        {"sphere": manifest, "box": box_manifest, "ellipsoid": ellipsoid_manifest},
        indent=2, sort_keys=True,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
