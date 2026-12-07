#!/usr/bin/env python3
"""Generate closed benchmark STLs: a 1 m cube and a D=1 m, H=2 m cylinder.

Both meshes are watertight and outward-wound so snappyHexMesh and the
geometry adapter accept them. Stdlib only; deterministic.

    python3 scripts/make_bench_stl.py cube /tmp/cube.stl
    python3 scripts/make_bench_stl.py cylinder /tmp/cylinder.stl
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

CUBE_VERTICES = [
    (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0),
    (0.0, 0.0, 1.0), (1.0, 0.0, 1.0), (1.0, 1.0, 1.0), (0.0, 1.0, 1.0),
]
CUBE_FACES = [
    (0, 3, 2), (0, 2, 1),
    (4, 5, 6), (4, 6, 7),
    (0, 1, 5), (0, 5, 4),
    (1, 2, 6), (1, 6, 5),
    (2, 3, 7), (2, 7, 6),
    (3, 0, 4), (3, 4, 7),
]


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _normal(a, b, c):
    n = _cross(_sub(b, a), _sub(c, a))
    length = (n[0] ** 2 + n[1] ** 2 + n[2] ** 2) ** 0.5
    return (0.0, 0.0, 0.0) if length == 0 else (n[0] / length, n[1] / length, n[2] / length)


def _stl(name: str, triangles) -> str:
    lines = [f"solid {name}"]
    for a, b, c in triangles:
        n = _normal(a, b, c)
        lines.append("  facet normal %.6f %.6f %.6f" % n)
        lines.append("    outer loop")
        for point in (a, b, c):
            lines.append("      vertex %.6f %.6f %.6f" % point)
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append(f"endsolid {name}")
    return "\n".join(lines) + "\n"


def cube_stl() -> str:
    triangles = [(CUBE_VERTICES[i], CUBE_VERTICES[j], CUBE_VERTICES[k]) for i, j, k in CUBE_FACES]
    return _stl("cube", triangles)


def cylinder_stl(segments: int = 32, radius: float = 0.5, height: float = 2.0) -> str:
    cx = cy = 0.5
    bottom = []
    top = []
    for i in range(segments):
        a = 2.0 * math.pi * i / segments
        bottom.append((cx + radius * math.cos(a), cy + radius * math.sin(a), 0.0))
        top.append((cx + radius * math.cos(a), cy + radius * math.sin(a), height))
    triangles = []
    for i in range(segments):
        j = (i + 1) % segments
        triangles.append((bottom[i], bottom[j], top[i]))
        triangles.append((bottom[j], top[j], top[i]))
    low_center = (cx, cy, 0.0)
    high_center = (cx, cy, height)
    for i in range(segments):
        j = (i + 1) % segments
        triangles.append((low_center, bottom[j], bottom[i]))
        triangles.append((high_center, top[i], top[j]))
    return _stl("cylinder", triangles)


def cylinder_span_stl(
    segments: int = 128,
    radius: float = 0.5,
    length: float = 11.0,
    center_x: float = 0.5,
    center_z: float = 3.5,
) -> str:
    """A y-axis cylinder that crosses the y = -5..5 symmetry planes.

    The axis is spanwise (y) and perpendicular to the +x flow. With a
    spanwise-uniform inflow and ``symmetryPlane`` span ends, the solution is
    two-dimensional, so the published 2D circular-cylinder target applies.
    """
    half = length / 2.0
    low = []
    high = []
    for i in range(segments):
        angle = 2.0 * math.pi * i / segments
        x = center_x + radius * math.cos(angle)
        z = center_z + radius * math.sin(angle)
        low.append((x, -half, z))
        high.append((x, half, z))
    triangles = []
    for i in range(segments):
        j = (i + 1) % segments
        triangles.append((low[i], low[j], high[i]))
        triangles.append((low[j], high[j], high[i]))
    low_center = (center_x, -half, center_z)
    high_center = (center_x, half, center_z)
    for i in range(segments):
        j = (i + 1) % segments
        triangles.append((low_center, low[j], low[i]))
        triangles.append((high_center, high[i], high[j]))
    return _stl("cylinder_span", triangles)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("shape", choices=("cube", "cylinder"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    text = cube_stl() if args.shape == "cube" else cylinder_stl()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(text, encoding="ascii")
    print(f"wrote {args.output} ({args.output.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
