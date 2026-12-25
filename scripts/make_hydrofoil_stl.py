#!/usr/bin/env python3
"""Write a deterministic closed 3D NACA 0012 wing STL for the hydrofoil case.

Chord is 1 m along +x (flow direction), span is 2 m along y, thickness is along
z, and the section is pitched 4 degrees nose-up about the quarter chord. The
mesh is watertight and outward-wound so snappyHexMesh and the geometry adapter
accept it. Regenerate with:

    python3 scripts/make_hydrofoil_stl.py backend/cases/hydrofoil/constant/triSurface/body.stl
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

CHORD = 1.0
SPAN = 2.0
THICKNESS = 0.12
AOA_DEG = 4.0
SECTIONS = 32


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
    if length == 0:
        return (0.0, 0.0, 0.0)
    return (n[0] / length, n[1] / length, n[2] / length)


def _section_loop() -> list[tuple[float, float]]:
    beta = [math.pi * i / (SECTIONS - 1) for i in range(SECTIONS)]
    xs = [(1.0 - math.cos(b)) / 2.0 for b in beta]
    zs = [
        5.0 * THICKNESS * (
            0.2969 * math.sqrt(x) - 0.1260 * x - 0.3516 * x ** 2
            + 0.2843 * x ** 3 - 0.1036 * x ** 4
        )
        for x in xs
    ]
    upper = [(xs[i], zs[i]) for i in range(SECTIONS)]
    lower = [(xs[i], -zs[i]) for i in range(SECTIONS - 2, 0, -1)]
    loop = upper + lower

    angle = math.radians(AOA_DEG)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    pivot_x = 0.25 * CHORD
    rotated = []
    for x, z in loop:
        dx, dz = x * CHORD - pivot_x, z * CHORD
        rotated.append((
            pivot_x + dx * cos_a + dz * sin_a,
            -dx * sin_a + dz * cos_a,
        ))
    return rotated


def _triangles() -> list[tuple[tuple[float, float, float], ...]]:
    loop = _section_loop()
    y0, y1 = -SPAN / 2.0, SPAN / 2.0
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
    return triangles


def render() -> str:
    lines = ["solid hydrofoil"]
    for a, b, c in _triangles():
        n = _normal(a, b, c)
        lines.append("  facet normal %.6f %.6f %.6f" % n)
        lines.append("    outer loop")
        for point in (a, b, c):
            lines.append("      vertex %.6f %.6f %.6f" % point)
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append("endsolid hydrofoil")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    text = render()
    args.output.write_text(text, encoding="ascii")
    triangles = text.count("facet normal")
    print(f"wrote {args.output} ({args.output.stat().st_size} bytes, {triangles} triangles)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
