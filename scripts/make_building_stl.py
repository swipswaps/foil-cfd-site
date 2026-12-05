#!/usr/bin/env python3
"""Write a deterministic closed building box STL for the external-aero case.

The geometry is a 1 m x 1 m footprint, 2 m tall box in metres, with outward
winding so snappyHexMesh and the watertight checker both accept it. Regenerate
with:

    python3 scripts/make_building_stl.py backend/cases/building/constant/triSurface/body.stl
"""
from __future__ import annotations

import argparse
from pathlib import Path

VERTICES = [
    (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0),
    (0.0, 0.0, 2.0), (1.0, 0.0, 2.0), (1.0, 1.0, 2.0), (0.0, 1.0, 2.0),
]

FACES = [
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
    if length == 0:
        return (0.0, 0.0, 0.0)
    return (n[0] / length, n[1] / length, n[2] / length)


def render() -> str:
    lines = ["solid building"]
    for i, j, k in FACES:
        a, b, c = VERTICES[i], VERTICES[j], VERTICES[k]
        n = _normal(a, b, c)
        lines.append("  facet normal %.6f %.6f %.6f" % n)
        lines.append("    outer loop")
        for point in (a, b, c):
            lines.append("      vertex %.6f %.6f %.6f" % point)
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append("endsolid building")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(), encoding="ascii")
    print(f"wrote {args.output} ({args.output.stat().st_size} bytes, {len(FACES)} triangles)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
