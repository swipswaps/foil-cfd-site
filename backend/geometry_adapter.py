"""Normalize CAD exports before they reach the CFD case builder.

Every CAD source (Onshape, FreeCAD, CadQuery, gmsh, OpenVSCAD, OpenVSP)
can export a triangle mesh. This adapter gives the backend one contract:
parse STL or OBJ, weld duplicate vertices, compute a small geometry manifest,
and report whether the mesh is closed and consistently oriented.

The adapter is intentionally dependency-free so the container can test it
without NumPy, VTK, PyVista, or Docker. STEP/Parasolid are rejected with a
clear message: they need a CAD kernel such as OpenCASCADE before this layer.

Citations for the formats and the checks:
- STL (ASCII and binary): 3D Systems, "STL File Format".
  https://www.fabbers.com/tech/STL_Format
- OBJ: Wavefront, "Object Files (.obj)".
  https://www.loc.gov/preservation/digital/formats/fdd/fdd000507.shtml
- Signed volume of a closed triangle mesh:
  divergence theorem; see Ericson, "Real-Time Collision Detection",
  ISBN 978-1-55860-732-3, section on signed volume.
- Edge-manifold/watertight test: every undirected edge must appear exactly
  twice, with opposite directions.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
from collections import Counter
from pathlib import Path

MAX_BYTES = 50 * 1024 * 1024
UNIT_TO_M = {
    "m": 1.0, "meter": 1.0, "meters": 1.0,
    "cm": 0.01, "centimeter": 0.01, "centimeters": 0.01,
    "mm": 0.001, "millimeter": 0.001, "millimeters": 0.001,
    "in": 0.0254, "inch": 0.0254, "inches": 0.0254,
    "ft": 0.3048, "foot": 0.3048, "feet": 0.3048,
}


class GeometryError(ValueError):
    """The input is not a usable triangle mesh."""


def _sub(a: tuple[float, float, float], b: tuple[float, float, float]):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _norm(a):
    return math.sqrt(_dot(a, a))


def _weld(vertices, triangles):
    """Merge coincident vertices so STL's triangle soup becomes edge-connected."""
    key_to_index: dict[tuple[float, float, float], int] = {}
    points: list[tuple[float, float, float]] = []
    remap: list[int] = []
    for point in vertices:
        key = tuple(round(float(value), 6) for value in point)
        index = key_to_index.get(key)
        if index is None:
            index = len(points)
            key_to_index[key] = index
            points.append(key)
        remap.append(index)
    welded = []
    for tri in triangles:
        welded.append(tuple(remap[index] for index in tri))
    return points, welded


def _parse_binary_stl(data: bytes):
    if len(data) < 84:
        return None
    count = struct.unpack_from("<I", data, 80)[0]
    if 84 + count * 50 != len(data):
        return None
    vertices = []
    triangles = []
    for index in range(count):
        offset = 84 + index * 50
        values = struct.unpack_from("<12fH", data, offset)
        base = len(vertices)
        vertices.extend([values[3:6], values[6:9], values[9:12]])
        triangles.append((base, base + 1, base + 2))
    return vertices, triangles


def _parse_ascii_stl(data: bytes):
    vertices = []
    triangles = []
    pending = []
    text = data.decode("utf-8", errors="replace")
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 4 and parts[0].lower() == "vertex":
            try:
                point = (float(parts[1]), float(parts[2]), float(parts[3]))
            except ValueError as exc:
                raise GeometryError(f"invalid STL vertex: {line.strip()}") from exc
            vertices.append(point)
            pending.append(point)
            if len(pending) == 3:
                base = len(vertices) - 3
                triangles.append((base, base + 1, base + 2))
                pending = []
    if not triangles:
        raise GeometryError("no STL facets found")
    return vertices, triangles


def _parse_obj(data: bytes):
    vertices = []
    triangles = []
    text = data.decode("utf-8", errors="replace")
    for line in text.splitlines():
        parts = line.strip().split()
        if not parts or parts[0].startswith("#"):
            continue
        if parts[0] == "v" and len(parts) >= 4:
            try:
                vertices.append((float(parts[1]), float(parts[2]), float(parts[3])))
            except ValueError as exc:
                raise GeometryError(f"invalid OBJ vertex: {line.strip()}") from exc
        elif parts[0] == "f" and len(parts) >= 4:
            indices = []
            for token in parts[1:]:
                raw = token.split("/", 1)[0]
                if not raw:
                    continue
                try:
                    index = int(raw)
                except ValueError as exc:
                    raise GeometryError(f"invalid OBJ face index: {token}") from exc
                if index < 0:
                    index = len(vertices) + index
                else:
                    index -= 1
                indices.append(index)
            if len(indices) < 3:
                continue
            for offset in range(1, len(indices) - 1):
                triangles.append((indices[0], indices[offset], indices[offset + 1]))
    if not triangles:
        raise GeometryError("no OBJ faces found")
    return vertices, triangles


def _connected_components(triangles) -> int:
    """Count connected triangle components (shells) via shared vertices."""
    parent: dict[int, int] = {}

    def find(node: int) -> int:
        root = node
        while parent[root] != root:
            root = parent[root]
        while parent[node] != root:
            parent[node], node = root, parent[node]
        return root

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for tri in triangles:
        for index in tri:
            parent.setdefault(index, index)
        union(tri[0], tri[1])
        union(tri[0], tri[2])
    return len({find(node) for node in parent})


def _stats(points, triangles, units: str):
    if not points:
        raise GeometryError("mesh has no vertices")
    for point in points:
        if not all(math.isfinite(float(value)) for value in point):
            raise GeometryError("mesh has non-finite coordinates")
    bounds_min = [math.inf, math.inf, math.inf]
    bounds_max = [-math.inf, -math.inf, -math.inf]
    for point in points:
        for axis in range(3):
            bounds_min[axis] = min(bounds_min[axis], point[axis])
            bounds_max[axis] = max(bounds_max[axis], point[axis])

    area = 0.0
    signed_volume = 0.0
    degenerate = 0
    for tri in triangles:
        if len(set(tri)) < 3:
            degenerate += 1
            continue
        a, b, c = (points[tri[0]], points[tri[1]], points[tri[2]])
        ab = _sub(b, a)
        ac = _sub(c, a)
        cross = _cross(ab, ac)
        area += 0.5 * _norm(cross)
        # Signed volume contribution from the origin; sum over a closed mesh.
        signed_volume += _dot(a, _cross(b, c)) / 6.0

    edge_counts = Counter()
    directed = Counter()
    for tri in triangles:
        for index in range(3):
            u = tri[index]
            v = tri[(index + 1) % 3]
            edge_counts[tuple(sorted((u, v)))] += 1
            directed[(u, v)] += 1
    boundary_edges = sum(1 for count in edge_counts.values() if count == 1)
    nonmanifold_edges = sum(1 for count in edge_counts.values() if count > 2)
    inconsistent_edges = sum(
        1 for (u, v), count in edge_counts.items()
        if count == 2 and (directed.get((u, v), 0) != 1 or directed.get((v, u), 0) != 1)
    )
    watertight = (
        boundary_edges == 0
        and nonmanifold_edges == 0
        and inconsistent_edges == 0
        and degenerate == 0
        and len(triangles) > 0
    )

    scale = UNIT_TO_M.get(units.lower())
    dimensions = [bounds_max[i] - bounds_min[i] for i in range(3)]
    warnings = []
    if scale is None:
        warnings.append("units unknown; dimensions are in source units")
    if not watertight:
        warnings.append("mesh is not closed/manifold; CFD meshing may leak")
    if inconsistent_edges:
        warnings.append("face orientation is inconsistent")
    if degenerate:
        warnings.append(f"{degenerate} degenerate triangle(s)")

    manifest = {
        "format": None,
        "units": units,
        "scale_to_m": scale,
        "vertices": len(points),
        "triangles": len(triangles),
        "bounds": {"min": bounds_min, "max": bounds_max},
        "dimensions": dimensions,
        "dimensions_m": [value * scale for value in dimensions] if scale else None,
        "surface_area": area,
        "surface_area_m2": area * scale * scale if scale else None,
        "signed_volume": signed_volume,
        "volume": abs(signed_volume),
        "volume_m3": abs(signed_volume) * scale ** 3 if scale else None,
        "watertight": watertight,
        "boundary_edges": boundary_edges,
        "nonmanifold_edges": nonmanifold_edges,
        "inconsistent_edges": inconsistent_edges,
        "degenerate_triangles": degenerate,
        "components": _connected_components(triangles),
        "orientation": "positive" if signed_volume > 0 else "negative" if signed_volume < 0 else "zero",
        "warnings": warnings,
    }
    return manifest


def parse_mesh_geometry(data: bytes, filename: str = "mesh.stl"):
    """Parse and weld an STL/OBJ byte string into ``(points, triangles, format)``."""
    if not data:
        raise GeometryError("file is empty")
    if len(data) > MAX_BYTES:
        raise GeometryError(f"file exceeds {MAX_BYTES} bytes")
    suffix = Path(filename).suffix.lower().lstrip(".")
    if suffix == "stl":
        parsed = _parse_binary_stl(data)
        if parsed is None:
            parsed = _parse_ascii_stl(data)
        fmt = "stl"
    elif suffix == "obj":
        parsed = _parse_obj(data)
        fmt = "obj"
    else:
        raise GeometryError("unsupported format: export STL or OBJ; STEP needs a CAD kernel")
    vertices, triangles = parsed
    points, welded = _weld(vertices, triangles)
    return points, welded, fmt


def inspect_mesh_bytes(data: bytes, filename: str = "mesh.stl", units: str = "unknown") -> dict:
    """Return a deterministic manifest for an STL or OBJ byte string.

    The manifest is the proof that a CAD export is the geometry we think it is:
    source checksum, units, bounds, triangle/vertex counts, closure, and
    orientation. It is deliberately independent of the solver.
    """
    points, welded, fmt = parse_mesh_geometry(data, filename)
    manifest = _stats(points, welded, units)
    manifest["format"] = fmt
    manifest["source"] = {
        "filename": Path(filename).name,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect an STL/OBJ CAD export")
    parser.add_argument("--input", required=True)
    parser.add_argument("--units", default="unknown")
    args = parser.parse_args()
    data = Path(args.input).read_bytes()
    result = inspect_mesh_bytes(data, args.input, args.units)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
