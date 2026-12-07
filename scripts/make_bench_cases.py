#!/usr/bin/env python3
"""Build the six benchmark case directories from the building template.

cube/cylinder x coarse/medium/fine. The generated dirs are gitignored; the
Docker build copies them into the image. Run this before
scripts/bench-external-aero.sh.
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CASES = REPO / "backend" / "cases"
TEMPLATE = CASES / "building"
LEVELS = {"coarse": "(1 2)", "medium": "(2 3)", "fine": "(3 4)"}
SHAPES = {
    # Cube: frontal area 1 m^2, lRef = side.
    "cube": {"area": 1.0, "lref": 1.0, "cofr": "(0.5 0.5 0.5)"},
    # Cylinder: y-axis infinite-span model. Frontal area = D * span = 1 * 10,
    # lRef = D, centre at mid-height (z = 3.5) between the tunnel walls.
    "cylinder": {"area": 10.0, "lref": 1.0, "cofr": "(0.5 0 3.5)"},
}
# The published targets are at Re ~ 1e5. With a 1 m characteristic length and
# nu = 1.5e-5 m^2/s, U = 1.5 m/s gives Re = 1e5. The building case keeps its own
# verified 10 m/s; only the benchmark cases are retuned to the target regime.
BENCH_SPEED_MS = 1.5


def load_stl():
    spec = importlib.util.spec_from_file_location(
        "bench_stl", Path(__file__).with_name("make_bench_stl.py")
    )
    if spec is None or spec.loader is None:
        raise SystemExit("cannot load make_bench_stl.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _set_patch_type(text: str, patch: str, patch_type: str) -> str:
    """Replace one boundaryField block with a single patch type (e.g. symmetry)."""
    pattern = re.compile(r"(\n\s*" + re.escape(patch) + r"\s*\{)[^}]*(\})")
    return pattern.sub(
        lambda match: (
            f"{match.group(1)}\n        type            {patch_type};\n    {match.group(2)}"
        ),
        text,
    )


def build_case(shape: str, level: str, stl) -> Path:
    cfg = SHAPES[shape]
    dst = CASES / f"bench-{shape}-{level}"
    dst.mkdir(parents=True, exist_ok=True)
    for src in TEMPLATE.rglob("*"):
        if src.is_dir():
            continue
        rel = src.relative_to(TEMPLATE)
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(src.read_bytes())

    body = stl.cube_stl() if shape == "cube" else stl.cylinder_span_stl()
    (dst / "constant" / "triSurface" / "body.stl").write_text(body, encoding="ascii")

    inlet = dst / "0" / "U"
    if inlet.is_file():
        text = inlet.read_text(encoding="utf-8").replace(
            "uniform (10 0 0)", f"uniform ({BENCH_SPEED_MS:g} 0 0)"
        )
        inlet.write_text(text, encoding="utf-8")

    snappy = dst / "system" / "snappyHexMeshDict"
    text = snappy.read_text(encoding="utf-8").replace(
        "level (1 2);", f"level {LEVELS[level]};"
    )
    if shape == "cylinder":
        # The seed point must sit in the fluid at the cylinder's mid-height.
        text = text.replace("locationInMesh (-3 0 3);", "locationInMesh (-3 0 3.5);")
    snappy.write_text(text, encoding="utf-8")

    control = dst / "system" / "controlDict"
    text = control.read_text(encoding="utf-8")
    text = text.replace("Aref            2;", f'Aref            {cfg["area"]:.1f};')
    text = text.replace("lRef            2;", f'lRef            {cfg["lref"]:.1f};')
    text = text.replace("CofR            (0.5 0.5 1)", f'CofR            {cfg["cofr"]}')
    # forceCoeffs normalizes by magUInf; it must match the inlet or Cd is scaled
    # by (U/magUInf)^2.
    text = text.replace("magUInf         10;", f"magUInf         {BENCH_SPEED_MS:g};")
    # The fine mesh exceeds 900 s at 300 steps; Cd is flat by ~235. Use 250.
    text = text.replace("endTime         300;", "endTime         250;")
    control.write_text(text, encoding="utf-8")

    if shape == "cylinder":
        # Spanwise-infinite model: the y-side patches become symmetry planes so
        # the spanwise-uniform flow reproduces the 2D cylinder solution.
        block_mesh = dst / "system" / "blockMeshDict"
        text = block_mesh.read_text(encoding="utf-8")
        text = text.replace("wallYmin  { type wall;", "wallYmin  { type symmetryPlane;")
        text = text.replace("wallYmax  { type wall;", "wallYmax  { type symmetryPlane;")
        block_mesh.write_text(text, encoding="utf-8")
        for field_name in ("U", "p", "k", "epsilon", "nut"):
            field_path = dst / "0" / field_name
            if not field_path.is_file():
                continue
            field_text = field_path.read_text(encoding="utf-8")
            for patch in ("wallYmin", "wallYmax"):
                # The field BC must match the blockMesh patch type
                # (symmetryPlane) in OpenFOAM v2312.
                field_text = _set_patch_type(field_text, patch, "symmetryPlane")
            field_path.write_text(field_text, encoding="utf-8")

    model = (
        "y-axis infinite-span cylinder (symmetryPlane span ends)"
        if shape == "cylinder"
        else "1 m closed cube"
    )
    (dst / "README.txt").write_text(
        f"Benchmark case: {shape}, mesh level {level} {LEVELS[level]}.\n"
        f"Model: {model}.\n"
        f"Reference area {cfg['area']} m^2, lRef {cfg['lref']} m.\n"
        f"Free-stream {BENCH_SPEED_MS:g} m/s (Re ~ 1e5, nu 1.5e-5 m^2/s).\n"
        "Generated by scripts/make_bench_cases.py; validation only.\n",
        encoding="utf-8",
    )
    return dst


def main() -> int:
    stl = load_stl()
    for shape in SHAPES:
        for level in LEVELS:
            path = build_case(shape, level, stl)
            print(f"wrote {path.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
