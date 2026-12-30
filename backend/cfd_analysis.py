"""FOIL.CFD - PyVista analysis and VTP surface extraction."""
from __future__ import annotations
from pathlib import Path
import math
import numpy as np
import pyvista as pv
import vtk

from forces_reader import summarize_force_coefficients, summarize_forces


def _default_polydata() -> pv.PolyData:
    """3D wing surface matching public/demo/surface.vtp (246 pts, 320 polys)."""
    n = 41
    spans = (-1.4, 0.0, 1.4)
    beta = np.linspace(0.0, np.pi, n)
    xc = (1.0 - np.cos(beta)) / 2.0
    t = 0.12
    m, p = 0.04, 0.4
    yt = 5.0 * t * (
        0.2969 * np.sqrt(xc) - 0.1260 * xc
        - 0.3516 * xc ** 2 + 0.2843 * xc ** 3 - 0.1015 * xc ** 4
    )
    yc = np.where(
        xc < p,
        (m / p ** 2) * (2 * p * xc - xc ** 2),
        (m / (1 - p) ** 2) * ((1 - 2 * p) + 2 * p * xc - xc ** 2),
    )

    points = []
    pvals = []
    uvals = []
    tvals = []
    for z in spans:
        for side in (0, 1):
            y = yc + yt if side == 0 else yc - yt
            for i in range(n):
                points.append(((xc[i] - 0.5) * 2.0, y[i] * 4.0, z))
                cp = (
                    1.0 - 3.0 * math.sin(math.pi * xc[i]) ** 1.4
                    if side == 0
                    else 1.0 - 0.8 * math.sin(math.pi * xc[i]) ** 1.4
                )
                pvals.append(cp)
                u = math.sqrt(max(1.0 - cp, 0.0))
                uvals.append((u, 0.0, 0.0))
                tvals.append(300.0 + cp * 3.0)

    def idx(span: int, side: int, i: int) -> int:
        return (span * 2 + side) * n + i

    faces: list[int] = []
    for s in range(len(spans) - 1):
        for side in (0, 1):
            for i in range(n - 1):
                a = idx(s, side, i)
                b = idx(s, side, i + 1)
                c = idx(s + 1, side, i + 1)
                d = idx(s + 1, side, i)
                if side == 0:
                    faces.extend([3, a, d, c, 3, a, c, b])
                else:
                    faces.extend([3, a, b, c, 3, a, c, d])

    poly = pv.PolyData()
    poly.points = np.asarray(points, dtype=np.float32)
    poly.faces = np.asarray(faces, dtype=np.int64)
    cp_arr = np.asarray(pvals, dtype=np.float32)
    u_arr = np.asarray(uvals, dtype=np.float32)
    poly.point_data["p"] = cp_arr
    poly.point_data["U"] = u_arr
    poly.point_data["T"] = np.asarray(tvals, dtype=np.float32)
    return poly


def ensure_default_surface(output_path: Path) -> Path:
    if not output_path.exists():
        _default_polydata().save(str(output_path))
    else:
        try:
            existing = pv.read(str(output_path))
            if int(getattr(existing, "n_polys", 0)) == 0:
                _default_polydata().save(str(output_path))
        except Exception:
            _default_polydata().save(str(output_path))
    return output_path


def _with_point_fields(block):
    """Convert cell fields to point fields so the VTP viewer can colour them."""
    if block is None:
        return None
    try:
        if int(getattr(block, "n_points", 0)) == 0:
            return block
        point_data = getattr(block, "point_data", None)
        cell_data = getattr(block, "cell_data", None)
        if cell_data is not None and len(cell_data) > 0:
            if point_data is None or "U" not in point_data:
                return block.cell_data_to_point_data()
    except Exception:
        pass
    return block


def _resolve_case_dir(case_dir: Path) -> Path:
    """Pick the freshest GCI level case, or the job case itself."""
    if not (case_dir / "level-1").is_dir():
        return case_dir
    levels: list[tuple[int, Path]] = []
    for child in case_dir.iterdir():
        if not child.is_dir() or not child.name.startswith("level-"):
            continue
        try:
            level = int(child.name.split("-", 1)[1])
        except ValueError:
            continue
        if (child / "constant" / "polyMesh").is_dir():
            levels.append((level, child))
    return max(levels)[1] if levels else case_dir


def _read_case_data(case_dir: Path):
    target = _resolve_case_dir(case_dir)
    foam_file = target / "case.foam"
    if not foam_file.exists():
        foam_file.write_text("FOAM 4.1")
    reader = pv.get_reader(str(foam_file))
    try:
        raw_times = getattr(reader, "time_values", None)
        times = list(raw_times) if raw_times is not None else []
        if times:
            reader.set_active_time_value(max(times))
    except Exception:
        pass
    return reader.read()


def _internal_block(dataset):
    if isinstance(dataset, pv.MultiBlock):
        for i in range(dataset.n_blocks):
            block = dataset[i]
            if block is None or isinstance(block, pv.MultiBlock):
                continue
            if int(getattr(block, "n_points", 0)) > 0:
                return _with_point_fields(block)
        return None
    return _with_point_fields(dataset)


def _preferred_patch(dataset):
    """Return the solid body wall patch when the OpenFOAM reader exposes one."""
    if not isinstance(dataset, pv.MultiBlock):
        return None
    wanted = ("body", "wing", "aerofoil", "airfoil", "wall")
    ignored = ("inlet", "outlet", "farfield", "frontandback", "front", "back", "top", "bottom")
    for i in range(dataset.n_blocks):
        block = dataset[i]
        if not isinstance(block, pv.MultiBlock):
            continue
        keys = [str(k) for k in block.keys()]
        for name in wanted:
            for j, key in enumerate(keys):
                if key.lower() == name or name in key.lower():
                    patch = block[j]
                    if patch is not None and int(getattr(patch, "n_points", 0)) > 0:
                        return _with_point_fields(patch)
        for j, key in enumerate(keys):
            if not any(word in key.lower() for word in ignored):
                patch = block[j]
                if isinstance(patch, pv.PolyData) and int(patch.n_points) > 0:
                    return _with_point_fields(patch)
    return None


def _read_case_block(case_dir: Path):
    dataset = _read_case_data(case_dir)
    block = _internal_block(dataset)
    if block is not None:
        return block
    patch = _preferred_patch(dataset)
    if patch is not None:
        return patch
    if isinstance(dataset, pv.MultiBlock):
        return dataset[0] if dataset.n_blocks else None
    return _with_point_fields(dataset)


def _finite(value, default=0.0) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) else default


def summarize_openfoam_case(case_dir: Path, case_info: dict | None = None) -> dict:
    case_info = case_info or {}
    note = ""
    block = None
    try:
        target = _resolve_case_dir(case_dir)
        block = _read_case_block(target)
    except Exception as exc:
        target = case_dir
        note = f"reader: {exc}"

    used_fallback = block is None or int(getattr(block, "n_points", 0)) == 0
    if used_fallback:
        block = _default_polydata()
        note = note or "fallback: default NACA surface (no solver fields in case)"

    stats = {
        "n_points": int(block.n_points),
        "n_cells": int(block.n_cells),
        "bounds": [_finite(b) for b in block.bounds],
        "point_fields": list(block.point_data.keys()),
        "cell_fields": list(block.cell_data.keys()),
        "source": "default" if used_fallback else "openfoam",
    }
    if note:
        stats["note"] = note

    if "U" in block.point_data:
        arr = np.asarray(block.point_data["U"])
        mags = np.linalg.norm(arr, axis=1) if arr.ndim > 1 else np.abs(arr)
        mags = np.nan_to_num(mags, nan=0.0, posinf=0.0, neginf=0.0)
        stats["velocity_magnitude_mean"] = _finite(mags.mean()) if mags.size else 0.0
        stats["velocity_magnitude_max"] = _finite(mags.max()) if mags.size else 0.0

    forces = summarize_forces(
        target,
        reference_area_m2=case_info.get("reference_area_m2"),
        speed_ms=case_info.get("free_stream_speed_ms"),
        density_kg_m3=case_info.get("fluid_density_kg_m3"),
        drag_axis=case_info.get("drag_axis", "x"),
        lift_axis=case_info.get("lift_axis", "z"),
    )
    if forces:
        stats["forces"] = forces
    coefficients = summarize_force_coefficients(target)
    if coefficients:
        stats["force_coefficients"] = coefficients
    return stats


def export_surface(case_dir: Path, output_vtp: Path) -> Path:
    try:
        dataset = _read_case_data(case_dir)
        patch = _preferred_patch(dataset)
        if patch is not None and int(getattr(patch, "n_points", 0)) > 0:
            patch.save(str(output_vtp), binary=False)
            return output_vtp
        block = _internal_block(dataset)
        if block is not None and int(getattr(block, "n_points", 0)) > 0:
            surf = block.extract_surface() if hasattr(block, "extract_surface") else block
            surf.save(str(output_vtp), binary=False)
            return output_vtp
    except Exception:
        pass
    return ensure_default_surface(output_vtp)


def export_flow_field(case_dir: Path, output_vtp: Path) -> Path:
    """Export a mid-plane velocity/pressure slice of the solved flow field."""
    dataset = _read_case_data(case_dir)
    mesh = _internal_block(dataset)
    if mesh is None or int(getattr(mesh, "n_points", 0)) == 0:
        raise ValueError("no solved mesh available for flow extraction")
    if "U" not in mesh.point_data and "U" in mesh.cell_data:
        mesh = mesh.cell_data_to_point_data()
    cx, cy, cz = (float(v) for v in mesh.center)
    plane = mesh.slice(normal=(0, 1, 0), origin=(cx, cy, cz))
    if plane is None or int(plane.n_points) == 0:
        raise ValueError("flow slice is empty")
    patch = _preferred_patch(dataset)
    if patch is not None and int(getattr(patch, "n_points", 0)) > 0:
        b = [float(v) for v in patch.bounds]
        dx = max(b[1] - b[0], 1e-6)
        dz = max(b[5] - b[4], 1e-6)
        box = [b[0] - 0.4 * dx, b[1] + 1.1 * dx, -1e9, 1e9, b[4] - 0.5 * dz, b[5] + 0.5 * dz]
        try:
            clipped = plane.clip_box(box, invert=False)
            if clipped is not None and int(clipped.n_points) > 0:
                plane = clipped.extract_surface() if not isinstance(clipped, pv.PolyData) else clipped
        except Exception:
            pass
    if not isinstance(plane, pv.PolyData):
        plane = plane.extract_surface()
    plane.save(str(output_vtp), binary=False)
    return output_vtp


def export_streamlines(case_dir: Path, max_normalized_x: float = 4.5) -> dict:
    """Trace 3-D streamlines from the solved U field and normalise to model space."""
    dataset = _read_case_data(case_dir)
    mesh = _internal_block(dataset)
    if mesh is None or int(getattr(mesh, "n_points", 0)) == 0:
        raise ValueError("no solved mesh available for streamline extraction")
    if "U" not in mesh.point_data and "U" in mesh.cell_data:
        mesh = mesh.cell_data_to_point_data()
    if "U" not in mesh.point_data:
        raise ValueError("solved mesh has no U field")
    body = _preferred_patch(dataset)
    bounds = [float(v) for v in (body.bounds if body is not None else mesh.bounds)]
    xmin, xmax, ymin, ymax, zmin, zmax = bounds
    dx = max(xmax - xmin, 1e-6)
    dy = max(ymax - ymin, 1e-6)
    dz = max(zmax - zmin, 1e-6)
    seed_x = xmin - 0.45 * dx
    seed_pts = []
    for y in np.linspace(ymin - 0.25 * dy, ymax + 0.25 * dy, 7):
        for z in np.linspace(zmin - 0.1 * dz, zmax + 0.15 * dz, 7):
            seed_pts.append([seed_x, float(y), float(z)])
    seed_poly = pv.PolyData(np.asarray(seed_pts, dtype=np.float32))
    tracer = vtk.vtkStreamTracer()
    tracer.SetInputData(mesh)
    tracer.SetInputArrayToProcess(0, 0, 0, vtk.vtkDataObject.FIELD_ASSOCIATION_POINTS, "U")
    tracer.SetSourceData(seed_poly)
    tracer.SetMaximumPropagation(1000.0)
    tracer.SetIntegrationStepUnit(vtk.vtkStreamTracer.LENGTH_UNIT)
    tracer.SetInitialIntegrationStep(0.0003)
    tracer.SetMinimumIntegrationStep(0.00005)
    tracer.SetMaximumIntegrationStep(0.005)
    tracer.SetIntegratorTypeToRungeKutta45()
    tracer.SetIntegrationDirectionToForward()
    tracer.Update()
    out = pv.wrap(tracer.GetOutput())
    if out is None or int(getattr(out, "n_points", 0)) == 0:
        raise ValueError("streamline tracer returned no points")
    speeds = np.linalg.norm(np.asarray(out.point_data["U"]), axis=1)
    center = np.array([(xmin + xmax) / 2.0, (ymin + ymax) / 2.0, (zmin + zmax) / 2.0])
    max_dim = max(dx, dy, dz)
    scale = 2.5 / max_dim
    raw_lines = np.asarray(out.lines)
    streamlines = []
    idx = 0
    while idx < len(raw_lines):
        n = int(raw_lines[idx])
        if n < 2:
            idx += 1
            continue
        ids = raw_lines[idx + 1: idx + 1 + n]
        if len(ids) != n:
            break
        pts = (np.asarray(out.points[ids]) - center) * scale
        sp = np.asarray(speeds[ids])
        keep = pts[:, 0] <= max_normalized_x
        if int(keep.sum()) >= 3:
            pts = pts[keep]
            sp = sp[keep]
            streamlines.append({
                "points": [[round(float(c), 4) for c in p] for p in pts],
                "speeds": [round(float(s), 6) for s in sp],
            })
        idx += 1 + n
    if not streamlines:
        raise ValueError("no streamlines survived extraction")
    target = _resolve_case_dir(case_dir)
    return {
        "source": f"OpenFOAM solved {target.name}",
        "active_time_s": _latest_numeric_time(target),
        "u_max_m_s": float(speeds.max()) if speeds.size else 0.0,
        "bounds_m": bounds,
        "normalized_scale": scale,
        "streamlines": streamlines,
    }


def _latest_numeric_time(case_dir: Path) -> float | None:
    values: list[float] = []
    for child in case_dir.iterdir():
        if child.is_dir():
            try:
                values.append(float(child.name))
            except ValueError:
                continue
    return max(values) if values else None
