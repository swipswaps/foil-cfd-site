#!/usr/bin/env python3
"""Render the solved 3DBenchy flow field with PyVista inside the backend image.

Run under xvfb-run inside the OpenFOAM backend container:
  xvfb-run -a python3 - <job-id> <render-dir> [frame-count]

Writes PNG frames and stills to <render-dir>. No network or OpenFOAM solve is
needed; it reads the completed job's level-3 OpenFOAM time directory.
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pyvista as pv
import vtk


def pick_level(job_dir: Path) -> Path:
    levels: list[tuple[int, Path]] = []
    for child in job_dir.iterdir():
        if not child.is_dir() or not child.name.startswith("level-"):
            continue
        try:
            level = int(child.name.split("-", 1)[1])
        except ValueError:
            continue
        if (child / "constant" / "polyMesh").is_dir():
            levels.append((level, child))
    if not levels:
        raise RuntimeError(f"no solved level directory under {job_dir}")
    return max(levels)[1]


def read_case(level_dir: Path):
    foam = level_dir / "case.foam"
    if not foam.exists():
        foam.write_text("FOAM 4.1", encoding="utf-8")
    reader = pv.get_reader(str(foam))
    times = list(getattr(reader, "time_values", []) or [])
    active_time = max(times) if times else None
    if active_time is not None:
        reader.set_active_time_value(active_time)
    data = reader.read()
    if not isinstance(data, pv.MultiBlock):
        raise RuntimeError("OpenFOAM reader returned no MultiBlock")
    mesh = None
    body = None
    for i in range(data.n_blocks):
        block = data[i]
        if isinstance(block, pv.MultiBlock):
            keys = [str(k) for k in block.keys()]
            for name in ("body", "wing", "aerofoil", "wall"):
                for j, key in enumerate(keys):
                    if key.lower() == name or name in key.lower():
                        candidate = block[j]
                        if candidate is not None and int(candidate.n_points) > 0:
                            body = candidate
                            break
                if body is not None:
                    break
        elif mesh is None and int(getattr(block, "n_points", 0)) > 0:
            mesh = block
    if mesh is None:
        raise RuntimeError("internal mesh block missing")
    return mesh, body, active_time


def prep_arrays(mesh):
    if "U" not in mesh.point_data and "U" in mesh.cell_data:
        mesh = mesh.cell_data_to_point_data()
    u = np.asarray(mesh.point_data["U"])
    mesh.point_data["Umag"] = np.linalg.norm(u, axis=1)
    return mesh


def clip_plane(mesh, body):
    cx, cy, cz = (float(v) for v in mesh.center)
    plane = mesh.slice(normal=(0, 1, 0), origin=(cx, cy, cz))
    if body is not None and int(getattr(body, "n_points", 0)) > 0:
        b = [float(v) for v in body.bounds]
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
    return prep_arrays(plane)


def add_common(
    plotter: pv.Plotter,
    plane,
    body,
    umag_max: float,
    title: str,
    scalar: str = "Umag",
    title_color: str = "#E2F4FF",
):
    clim = (0.0, max(umag_max, 1e-9))
    if scalar == "p":
        pvals = np.asarray(plane.point_data["p"])
        clim = (float(pvals.min()), float(pvals.max()))
    plotter.add_mesh(
        plane,
        scalars=scalar,
        cmap="turbo" if scalar == "Umag" else "coolwarm",
        clim=clim,
        lighting=False,
        scalar_bar_args={
            "title": "|U| (m/s) · flow +x" if scalar == "Umag" else "p (Pa)",
            "color": "#E2F4FF",
            "title_font_size": 16,
            "label_font_size": 12,
            "fmt": "%.4f" if scalar == "Umag" else "%.1e",
            "n_labels": 4,
            "vertical": False,
            "position_x": 0.56,
            "position_y": 0.08,
            "width": 0.36,
            "height": 0.045,
        },
    )
    if body is not None and int(getattr(body, "n_points", 0)) > 0:
        plotter.add_mesh(body, color="#E6EEF6", smooth_shading=True, specular=0.35, specular_power=18)
    plotter.set_background("#07131F")
    plotter.add_text(title, position="upper_left", font_size=12, color=title_color)


def trace_streamlines(mesh, body, max_normalized_x: float = 4.5):
    """Trace 3-D streamlines from the solved level-3 U field and normalize them."""
    if body is None or int(getattr(body, "n_points", 0)) == 0:
        return [], [0.0] * 6, 1.0
    b = [float(v) for v in body.bounds]
    xmin, xmax, ymin, ymax, zmin, zmax = b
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
    if out is None or int(out.n_points) == 0:
        return [], b, 1.0
    speeds = np.linalg.norm(np.asarray(out.point_data["U"]), axis=1)
    center = np.array([(xmin + xmax) / 2.0, (ymin + ymax) / 2.0, (zmin + zmax) / 2.0])
    max_dim = max(dx, dy, dz)
    scale = 2.5 / max_dim
    raw_lines = np.asarray(out.lines)
    paths = []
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
            paths.append({
                "points": [[round(float(c), 4) for c in p] for p in pts],
                "speeds": [round(float(s), 6) for s in sp],
            })
        idx += 1 + n
    return paths, b, scale


def camera_on_orbit(plotter: pv.Plotter, center, radius: float, theta: float, elevation: float = 0.35):
    cx, cy, cz = center
    pos = (
        cx + radius * math.cos(theta),
        cy + radius * math.sin(theta),
        cz + radius * elevation,
    )
    plotter.camera.focal_point = center
    plotter.camera.position = pos
    plotter.camera.up = (0.0, 0.0, 1.0)
    plotter.camera.clipping_range = (radius * 0.02, radius * 20.0)
    plotter.render()


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: render-flow-frames.py <job-id> <render-dir> [frames]", file=sys.stderr)
        return 2
    job_id = sys.argv[1]
    out_dir = Path(sys.argv[2])
    frames = int(sys.argv[3]) if len(sys.argv) > 3 else 120
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("frame_*.png"):
        old.unlink()
    started = time.time()
    job_dir = Path("/app/jobs") / job_id
    level_dir = pick_level(job_dir)
    mesh, body, active_time = read_case(level_dir)
    mesh = prep_arrays(mesh)
    plane = clip_plane(mesh, body)
    if body is not None:
        body = prep_arrays(body)
    u_max = float(np.asarray(plane.point_data["Umag"]).max())
    u_min = float(np.asarray(plane.point_data["Umag"]).min())
    pvals = np.asarray(plane.point_data["p"])
    bounds = [float(v) for v in plane.bounds]
    center = (
        (bounds[0] + bounds[1]) / 2.0,
        (bounds[2] + bounds[3]) / 2.0,
        (bounds[4] + bounds[5]) / 2.0,
    )
    span = max(bounds[1] - bounds[0], bounds[5] - bounds[4])
    radius = span * 1.05
    title = (
        f"3DBenchy · OpenFOAM simpleFoam {level_dir.name} · mid-plane y=0 · "
        f"|U| {u_min:.3g}–{u_max:.3g} m/s"
    )

    plotter = pv.Plotter(off_screen=True, window_size=(1280, 720))
    add_common(plotter, plane, body, u_max, title, "Umag")

    # Key stills for README/evidence.
    camera_on_orbit(plotter, center, radius, math.radians(-55), 0.35)
    plotter.screenshot(str(out_dir / "benchy-flow-3d.png"))
    camera_on_orbit(plotter, center, radius, math.radians(-90), 0.05)
    plotter.screenshot(str(out_dir / "benchy-flow-side.png"))

    # A pressure still uses a separate plotter so scalar bars are not mixed.
    p_max = float(pvals.max())
    p_min = float(pvals.min())
    pressure_title = (
        f"3DBenchy · OpenFOAM simpleFoam {level_dir.name} · mid-plane y=0 · "
        f"p {p_min:.1e} to {p_max:.1e} Pa"
    )
    pressure = pv.Plotter(off_screen=True, window_size=(1280, 720))
    add_common(pressure, plane, body, u_max, pressure_title, "p", title_color="#04101D")
    camera_on_orbit(pressure, center, radius, math.radians(-70), 0.25)
    pressure.screenshot(str(out_dir / "benchy-flow-pressure.png"))
    pressure.close()

    for i in range(frames):
        t = i / max(1, frames - 1)
        theta = math.radians(-90 + 360 * t)
        elevation = 0.25 + 0.15 * math.sin(2 * math.pi * t)
        camera_on_orbit(plotter, center, radius, theta, elevation)
        plotter.screenshot(str(out_dir / f"frame_{i:04d}.png"))

    plotter.close()
    streamlines, body_bounds, normalized_scale = trace_streamlines(mesh, body)
    (out_dir / "streamlines.json").write_text(
        json.dumps(
            {
                "source": f"OpenFOAM simpleFoam {level_dir.name}",
                "job_id": job_id,
                "active_time_s": active_time,
                "u_max_m_s": u_max,
                "bounds_m": body_bounds,
                "normalized_scale": normalized_scale,
                "streamlines": streamlines,
            },
            separators=(",", ":"),
        )
        + "\n",
        encoding="utf-8",
    )
    elapsed = round(time.time() - started, 2)
    summary = {
        "job_id": job_id,
        "level": level_dir.name,
        "active_time": active_time,
        "mesh_points": int(mesh.n_points),
        "mesh_cells": int(mesh.n_cells),
        "slice_points": int(plane.n_points),
        "slice_cells": int(plane.n_cells),
        "body_points": int(body.n_points) if body is not None else 0,
        "body_cells": int(body.n_cells) if body is not None else 0,
        "U_min_m_s": u_min,
        "U_max_m_s": u_max,
        "p_min_Pa": p_min,
        "p_max_Pa": p_max,
        "streamlines": len(streamlines),
        "streamline_points": sum(len(line["points"]) for line in streamlines),
        "frames": frames,
        "elapsed_s": elapsed,
        "output_dir": str(out_dir),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
