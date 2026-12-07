"""Read OpenFOAM force output into drag/lift numbers and coefficients.

The live solver has only ever produced a 2D channel case, so the UI could show
pressure and velocity but never a force. This module is the bridge from an
OpenFOAM ``forces`` / ``forceCoeffs`` function-object write to a value the lab
can show honestly:

* raw force components in newtons (pressure + viscous + porous),
* the dynamic pressure q = 0.5 * rho * V^2,
* drag and lift coefficients only when the caller supplies BOTH the reference
  area and the free-stream conditions. A coefficient without its reference area
  is not comparable across sources.

Sources:
* OpenFOAM Foundation, "forces" function object:
  "Default behaviour assumes that the case is compressible. For incompressible
   cases ... the rho entry can be used to set the free stream density."
  https://doc.openfoam.com/2606/tools/post-processing/function-objects/forces/forces/
* NASA Glenn, "Drag Equation":
  "In practice, drag coefficients are reported based on a wide variety of
   object areas."
  https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/drag-equation/

Dependency-free on purpose: the parser unit tests run without OpenFOAM, PyVista,
or NumPy, matching this repository's geometry-adapter test layer.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

_VECTOR_RE = re.compile(r"\(([^()]*)\)")
_NUMBER_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")

_AXIS_INDEX = {"x": 0, "y": 1, "z": 2}
_AXIS_SIGN = {"x": 1.0, "y": 1.0, "z": 1.0, "-x": -1.0, "-y": -1.0, "-z": -1.0}


@dataclass
class ForceSample:
    time: float
    pressure: tuple[float, float, float]
    viscous: tuple[float, float, float]
    porous: tuple[float, float, float]
    moment: tuple[float, float, float] | None = None

    @property
    def total(self) -> tuple[float, float, float]:
        return (
            self.pressure[0] + self.viscous[0] + self.porous[0],
            self.pressure[1] + self.viscous[1] + self.porous[1],
            self.pressure[2] + self.viscous[2] + self.porous[2],
        )


def _vector(text: str) -> tuple[float, float, float] | None:
    values = [float(v) for v in _NUMBER_RE.findall(text)]
    if len(values) < 3:
        return None
    return (values[0], values[1], values[2])


def _sum(*vectors: tuple[float, float, float] | None) -> tuple[float, float, float]:
    total = [0.0, 0.0, 0.0]
    for vector in vectors:
        if vector is None:
            continue
        for i in range(3):
            total[i] += vector[i]
    return (total[0], total[1], total[2])


def parse_forces_line(line: str) -> ForceSample | None:
    """Parse one data row from an OpenFOAM force file.

    Two shapes are accepted:

    * Parenthesised rows from older combined ``forces.dat``:
      ``force(pressure viscous porous) moment(...)``.
    * Flat rows from OpenFOAM v2312 ``force.dat`` (measured on 2026-12-05):
      ``Time  total(x y z)  pressure(x y z)  viscous(x y z)``.
      The first triple is the sum of the next two; the parser keeps pressure
      and viscous so ``.total`` matches the printed ``Cd`` without double
      counting.
    """
    stripped = line.strip()
    if not stripped or stripped.startswith("#") or stripped.startswith("//"):
        return None
    numbers = _NUMBER_RE.findall(stripped)
    if not numbers:
        return None
    time = float(numbers[0])
    groups = [v for v in (_vector(group) for group in _VECTOR_RE.findall(stripped)) if v]
    if not groups:
        values = [float(v) for v in numbers[1:]]
        if len(values) >= 9:
            pressure = (values[3], values[4], values[5])
            viscous = (values[6], values[7], values[8])
            porous = (values[9], values[10], values[11]) if len(values) >= 12 else (0.0, 0.0, 0.0)
            return ForceSample(time, pressure, viscous, porous, None)
        if len(values) >= 6:
            return ForceSample(
                time,
                (values[0], values[1], values[2]),
                (values[3], values[4], values[5]),
                (0.0, 0.0, 0.0),
                None,
            )
        return None
    if len(groups) >= 6:
        moment = _sum(groups[3], groups[4], groups[5])
        return ForceSample(time, groups[0], groups[1], groups[2], moment)
    if len(groups) == 4:
        moment = _sum(groups[2], groups[3])
        return ForceSample(time, groups[0], groups[1], (0.0, 0.0, 0.0), moment)
    if len(groups) == 3:
        return ForceSample(time, groups[0], groups[1], groups[2], None)
    if len(groups) == 2:
        return ForceSample(time, groups[0], groups[1], (0.0, 0.0, 0.0), None)
    return ForceSample(time, groups[0], (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), None)


def parse_forces_file(path: Path) -> list[ForceSample]:
    samples: list[ForceSample] = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        sample = parse_forces_line(line)
        if sample is not None:
            samples.append(sample)
    return samples


def find_latest_forces_file(case_dir: Path) -> Path | None:
    root = Path(case_dir) / "postProcessing" / "forces"
    if not root.is_dir():
        return None
    # OpenFOAM v2312 writes force.dat (and a separate moment.dat) per time dir.
    # Prefer force.dat, then the older combined forces.dat, and never fall back
    # to moment.dat: parsing moments as forces would be silently wrong.
    candidates = list(root.glob("*/force.dat"))
    if not candidates:
        candidates = list(root.glob("*/forces.dat"))
    if not candidates:
        candidates = [
            path for path in root.rglob("*.dat")
            if "moment" not in path.name.lower()
        ]
    if not candidates:
        return None

    def sort_key(path: Path) -> tuple[float, float]:
        try:
            time = float(path.parent.name)
        except ValueError:
            time = math.inf
        try:
            mtime = path.stat().st_mtime
        except OSError:
            mtime = 0.0
        return (time, mtime)

    return max(candidates, key=sort_key)


def _component(vector: tuple[float, float, float], axis: str) -> float:
    key = axis.lower()
    if key not in _AXIS_SIGN:
        raise ValueError(f"unknown axis {axis!r}; expected x, y, z, -x, -y, or -z")
    index = _AXIS_INDEX[key.lstrip("-")]
    return _AXIS_SIGN[key] * vector[index]


def _finite(value: float | None) -> float | None:
    if value is None:
        return None
    return value if math.isfinite(value) else None


def summarize_forces_file(
    path: Path,
    *,
    reference_area_m2: float | None = None,
    speed_ms: float | None = None,
    density_kg_m3: float | None = None,
    drag_axis: str = "x",
    lift_axis: str = "z",
) -> dict | None:
    samples = parse_forces_file(path)
    if not samples:
        return None
    last = samples[-1]
    total = last.total
    pressure = last.pressure
    viscous = last.viscous
    drag = _component(total, drag_axis)
    lift = _component(total, lift_axis)
    dynamic_pressure = None
    if speed_ms is not None and density_kg_m3 is not None:
        dynamic_pressure = 0.5 * density_kg_m3 * speed_ms * speed_ms
    cd = None
    cl = None
    if dynamic_pressure and reference_area_m2 and dynamic_pressure * reference_area_m2 > 0:
        qa = dynamic_pressure * reference_area_m2
        cd = drag / qa
        cl = lift / qa
    return {
        "source": "openfoam-forces",
        "path": str(path),
        "samples": len(samples),
        "time": _finite(last.time),
        "force_n": [_finite(v) for v in total],
        "pressure_n": [_finite(v) for v in pressure],
        "viscous_n": [_finite(v) for v in viscous],
        "moment_nm": [_finite(v) for v in last.moment] if last.moment else None,
        "drag_n": _finite(drag),
        "lift_n": _finite(lift),
        "drag_axis": drag_axis,
        "lift_axis": lift_axis,
        "dynamic_pressure_pa": _finite(dynamic_pressure),
        "reference_area_m2": _finite(reference_area_m2),
        "drag_coefficient": _finite(cd),
        "lift_coefficient": _finite(cl),
    }


def summarize_forces(
    case_dir: Path,
    *,
    reference_area_m2: float | None = None,
    speed_ms: float | None = None,
    density_kg_m3: float | None = None,
    drag_axis: str = "x",
    lift_axis: str = "z",
) -> dict | None:
    path = find_latest_forces_file(case_dir)
    if path is None:
        return None
    return summarize_forces_file(
        path,
        reference_area_m2=reference_area_m2,
        speed_ms=speed_ms,
        density_kg_m3=density_kg_m3,
        drag_axis=drag_axis,
        lift_axis=lift_axis,
    )


def find_latest_coefficient_file(case_dir: Path) -> Path | None:
    root = Path(case_dir) / "postProcessing" / "forceCoeffs"
    if not root.is_dir():
        return None
    # Prefer the canonical name, then fall back to any .dat in the object dir.
    candidates = list(root.glob("*/coefficient.dat"))
    if not candidates:
        candidates = list(root.rglob("*.dat"))
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def summarize_force_coefficients(case_dir: Path) -> dict | None:
    """Parse a ``forceCoeffs`` ``coefficient.dat`` when the case writes one.

    The ``forces`` object gives newton-valued components; ``forceCoeffs`` gives
    Cd/Cl/Cm directly. Reading both lets the UI prefer the coefficient file when
    present without inventing a reference area.
    """
    path = find_latest_coefficient_file(case_dir)
    if path is None:
        return None
    header: list[str] = []
    rows: list[dict[str, float]] = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            header = stripped.lstrip("#").split()
            continue
        if not stripped:
            continue
        values = [float(v) for v in _NUMBER_RE.findall(stripped)]
        if values and header:
            rows.append(dict(zip(header, values)))
    if not rows:
        return None
    result = {"source": "openfoam-forceCoeffs", "path": str(path)}
    # A long history is a transient (URANS) run: average the second half so the
    # reported Cd/Cl is a time mean, not one instantaneous shedding phase. Short
    # steady histories keep the last row so small fixtures stay exact.
    transient = len(rows) >= 20
    window = rows[len(rows) // 2:] if transient else rows[-1:]
    for name in ("Cm", "Cd", "Cl"):
        values = [row[name] for row in window if name in row]
        if values:
            result[name] = _finite(sum(values) / len(values))
    if transient:
        last = rows[-1]
        for name in ("Cd", "Cl"):
            if name in last and name in result:
                result[f"{name}_last"] = _finite(last[name])
        result["samples"] = len(window)
    if "Time" in rows[-1]:
        result["time"] = _finite(rows[-1]["Time"])
    return result
