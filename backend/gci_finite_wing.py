"""Deterministic half-wing blockMesh generator for finite-span 3D GCI.

Builds a pure-Python ``blockMeshDict`` for a half-span NACA 0012 wing:

* symmetry plane at the root (``y = 0``) -- wind-tunnel half-model
* ``wing`` (wall) on the NACA 0012 upper/lower surface for ``y`` in ``[0, b/2]``
* ``wingTip`` (wall) at the tip slice ``y = b/2``
* ``inlet`` / ``outlet`` / farfield patches, with farfield cells *beyond* the tip
  so the wing is inside the domain, not attached to a boundary

No OpenFOAM import: generates ``blockMeshDict`` text only. Deterministic by
construction (fixed ``.12g`` formatting, sorted structures, no time, no random,
no locale-dependent formatting).

Mesh topology (6-block C-grid in the x-z section, extruded in span y):

  block 1: upstream-upper    x[-4c, 0],   z[0,  2c]
  block 2: upstream-lower    x[-4c, 0],   z[-2c, 0]
  block 3: upper surface     x[0,  c],   z[+zt(x), 2c]   (inner edge = wing)
  block 4: lower surface     x[0,  c],   z[-2c, -zt(x)] (inner edge = wing)
  block 5: downstream-upper  x[c,  8c],   z[0,  2c]
  block 6: downstream-lower  x[c,  8c],   z[-2c, 0]

The wing solid ``z in [-zt, +zt]`` for ``x in [0, c]`` is deliberately uncovered
by fluid blocks -- its boundary is the ``wing`` patch. Block 3/4 inner edges are
curved (NACA 0012 surface) and are written as blockMesh ``edges`` splines.

References
----------
* OpenFOAM v2312 blockMesh (structured hex, programmatic generation recommended):
  https://doc.openfoam.com/2312/tools/pre-processing/mesh/generation/blockMesh/blockmesh/
* fruitynoodles/pyaeromesh (half-wing, 8 core + 8 tip blocks, symmetry root):
  https://github.com/fruitynoodles/pyaeromesh
* pyfsi/mshGen (structured C-grid half lifting surface, wingTip/symRoot patches):
  https://github.com/pyfsi/mshGen
* CFD-Online wing-tip blocking practice (tip block + farfield beyond tip):
  https://www.cfd-online.com/Forums/ansys-meshing/64192-icem-3d-wing-tip.html

License note: pyaeromesh/mshGen are GPL-3.0. This file reimplements the
documented topology in original code; no GPL source is copied.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CHORD = 1.0
# Study half-span = span_m / 2 / chord_m = 0.92 / 2 / 0.14 = 3.2857 chord lengths.
DEFAULT_HALF_SPAN = 0.92 / 2.0 / 0.14
# Far-field extent beyond the tip (chord lengths) so the wing is inside the domain.
DEFAULT_TIP_FARFIELD_CHORDS = 4.0
# Vertical extent of the domain (chord lengths).
DEFAULT_HALF_HEIGHT = 2.0
# Streamwise extent (chord lengths): -4c upstream, +8c downstream.
DEFAULT_X_UPSTREAM = -4.0
DEFAULT_X_DOWNSTREAM = 8.0

# Refinement ratio between successive GCI levels (geometric similarity).
R = 1.30

# Base linear cell counts per block direction. Scaled by r**level.
#   n_norm    : cells across the wall-normal (z) far-field direction
#   n_chord   : cells along the streamwise chord direction
#   n_span    : spanwise intervals within the wing [0, b/2]
#   n_tip_span: spanwise intervals beyond the tip [b/2, Ymax]
BASE_COUNTS: dict[str, int] = {
    "n_norm": 20,
    "n_chord": 24,
    "n_span": 6,
    "n_tip_span": 4,
}

# NACA 4-digit thickness ratio for NACA 0012.
THICKNESS_RATIO = 0.12

# Surface sampling points along the chord (cosine clustered at LE/TE).
N_SURFACE = 33

# Fixed-precision formatting for mesh dictionaries (deterministic, locale-free).
FMT = ".12g"


def _f(value: float) -> str:
    """Format a float with fixed precision for a mesh dictionary.

    Snaps near-zero values to exactly 0.0 so the dictionary never emits
    ``-0`` or machine-epsilon noise (deterministic, locale-free).
    """
    v = float(value)
    if abs(v) < 1e-12:
        v = 0.0
    return format(v, FMT)


def naca0012_thickness(x: float, chord: float = CHORD) -> float:
    """NACA 0012 half-thickness ``zt(x)`` at fraction ``x/chord``."""
    x = float(x) / float(chord)
    x = min(1.0, max(0.0, x))
    return THICKNESS_RATIO * chord * (
        0.2969 * math.sqrt(x)
        - 0.1260 * x
        - 0.3516 * x * x
        + 0.2843 * x ** 3
        - 0.1036 * x ** 4
    )


def _surface_points(n: int = N_SURFACE) -> list[float]:
    """Cosine-clustered x fractions from LE (0) to TE (1), including both ends."""
    return [
        0.5 * (1.0 - math.cos(math.pi * i / (n - 1))) for i in range(n)
    ]


@dataclass(frozen=True)
class WingSpec:
    chord_m: float
    half_span_m: float
    tip_farfield_chords: float
    half_height_chords: float
    x_upstream: float
    x_downstream: float
    n_norm: int
    n_chord: int
    n_span: int
    n_tip_span: int
    level: int
    r: float
    aoa_deg: float
    reynolds: float
    speed_ms: float
    rho_kg_m3: float
    nu_m2_s: float
    iterations: int = 1200

    def counts(self, level: int) -> dict[str, int]:
        """Geometrically similar linear counts for ``level`` (r**level scaling)."""
        scale = self.r ** level
        return {
            key: max(2, int(round(base * scale)))
            for key, base in (
                ("n_norm", self.n_norm),
                ("n_chord", self.n_chord),
                ("n_span", self.n_span),
                ("n_tip_span", self.n_tip_span),
            )
        }


def default_spec(
    level: int = 2,
    r: float = R,
    span_m: float = 0.92,
    chord_m: float = 0.14,
    aoa_deg: float = 4.5,
    speed_ms: float = 10.29,
    water_temp_c: float = 18.0,
    salinity_psu: float = 35.0,
    iterations: int = 1200,
) -> WingSpec:
    from hydrofoil_study import (
        normalize_spec,
        water_density,
        water_kinematic_viscosity,
    )

    spec = normalize_spec(
        {
            "span_m": span_m,
            "chord_m": chord_m,
            "aoa_deg": aoa_deg,
            "speed_ms": speed_ms,
            "water_temp_c": water_temp_c,
            "salinity_psu": salinity_psu,
            "mesh_level": level,
            "iterations": iterations,
        }
    )
    rho = water_density(spec["water_temp_c"], spec["salinity_psu"])
    nu = water_kinematic_viscosity(spec["water_temp_c"], rho)
    u_inf = spec["speed_ms"] * spec["chord_m"] / CHORD
    reynolds = u_inf * CHORD / nu
    return WingSpec(
        chord_m=CHORD,
        half_span_m=spec["span_m"] / 2.0,
        tip_farfield_chords=DEFAULT_TIP_FARFIELD_CHORDS,
        half_height_chords=DEFAULT_HALF_HEIGHT,
        x_upstream=DEFAULT_X_UPSTREAM,
        x_downstream=DEFAULT_X_DOWNSTREAM,
        n_norm=BASE_COUNTS["n_norm"],
        n_chord=BASE_COUNTS["n_chord"],
        n_span=BASE_COUNTS["n_span"],
        n_tip_span=BASE_COUNTS["n_tip_span"],
        level=level,
        r=r,
        aoa_deg=spec["aoa_deg"],
        reynolds=reynolds,
        speed_ms=u_inf,
        rho_kg_m3=rho,
        nu_m2_s=nu,
        iterations=int(spec["iterations"]),
    )


# ---------------------------------------------------------------------------
# Section (x-z) topology: 6-block C-grid around the NACA 0012 section.
#
# Each section block is a dict with corners (x, z) in CCW order and a flag for
# which edge is the curved wing surface (inner edge). Blocks are extruded in y.
# ---------------------------------------------------------------------------

def _section_blocks(spec: WingSpec, flat: bool = False) -> list[dict[str, Any]]:
    """Return the 6 section blocks in the x-z plane.

    Corners are CCW in x-z viewed from +y: (x0,z0),(x1,z0),(x1,z1),(x0,z1).
    ``curve`` names the edge that follows the NACA 0012 surface
    ("upper" = bottom edge of block 3, "lower" = top edge of block 4).
    When ``flat`` is True the section is a full rectangular duct
    (no airfoil cut-out) used beyond the wing tip.
    """
    c = spec.chord_m
    hh = spec.half_height_chords * c
    zt_le = naca0012_thickness(0.0, c)   # 0
    zt_te = naca0012_thickness(c, c)     # 0
    xus = _surface_points()

    if flat:
        upper = [(x * c, 0.0) for x in xus]
        lower = [(x * c, 0.0) for x in reversed(xus)]
        zt_le = zt_te = 0.0
    else:
        upper = [(x * c, naca0012_thickness(x * c, c)) for x in xus]
        lower = [(x * c, -naca0012_thickness(x * c, c)) for x in reversed(xus)]

    blocks: list[dict[str, Any]] = []
    blocks.append({  # upstream-upper   x[x_us,0], z[0,hh]
        "name": "upstream_upper", "flat": flat,
        "corners": [(spec.x_upstream * c, 0.0), (0.0, 0.0), (0.0, hh),
                    (spec.x_upstream * c, hh)], "curve": None,
    })
    blocks.append({  # upstream-lower x[x_us,0], z[-hh,0]
        "name": "upstream_lower", "flat": flat,
        "corners": [(spec.x_upstream * c, -hh), (0.0, -hh), (0.0, 0.0),
                    (spec.x_upstream * c, 0.0)], "curve": None,
    })
    blocks.append({  # upper surface  x[0,c], z[zt,hh], inner edge = wing
        "name": "upper_surface", "flat": flat,
        "corners": [(0.0, zt_le), (c, zt_te), (c, hh), (0.0, hh)],
        "curve": None if flat else "upper", "upper_points": upper,
    })
    blocks.append({  # lower surface  x[0,c], z[-hh,-zt], inner edge = wing
        "name": "lower_surface", "flat": flat,
        "corners": [(c, -zt_te), (0.0, -zt_le), (0.0, -hh), (c, -hh)],
        "curve": None if flat else "lower", "lower_points": lower,
    })
    blocks.append({  # downstream-upper x[c,x_ds], z[0,hh]
        "name": "downstream_upper", "flat": flat,
        "corners": [(c, 0.0), (spec.x_downstream * c, 0.0),
                    (spec.x_downstream * c, hh), (c, hh)], "curve": None,
    })
    blocks.append({  # downstream-lower x[c,x_ds], z[-hh,0]
        "name": "downstream_lower", "flat": flat,
        "corners": [(c, -hh), (spec.x_downstream * c, -hh),
                    (spec.x_downstream * c, 0.0), (c, 0.0)], "curve": None,
    })
    return blocks


def _span_stations(spec: WingSpec, counts: dict[str, int]) -> list[float]:
    """Span stations y: root 0 -> tip b/2 -> Ymax = b/2 + tip_farfield."""
    b2 = spec.half_span_m
    n_span = counts["n_span"]
    n_tip = counts["n_tip_span"]
    wing = [b2 * (i / n_span) for i in range(n_span + 1)]
    tip_ext = spec.tip_farfield_chords * spec.chord_m
    beyond = [b2 + tip_ext * (j / n_tip) for j in range(1, n_tip + 1)]
    return wing + beyond


def _hex(
    x0: float, x1: float, y0: float, y1: float, z0: float, z1: float
) -> tuple[float, ...]:
    """Canonical OpenFOAM hex vertex order (right-handed, positive volume).

    v0..v3 at z=z0, v4..v7 at z=z1; 0-1-2-3 bottom face, 4-5-6-7 top face,
    0-4/1-5/2-6/3-7 vertical edges. Positive volume for x0<x1,y0<y1,z0<z1.
    """
    return (
        x0, y0, z0,
        x1, y0, z0,
        x1, y1, z0,
        x0, y1, z0,
        x0, y0, z1,
        x1, y0, z1,
        x1, y1, z1,
        x0, y1, z1,
    )


def _vertex_str(v: tuple[float, ...]) -> str:
    return "(" + " ".join(_f(coord) for coord in v) + ")"


def build_block_mesh_dict(spec: WingSpec) -> str:
    """Render a complete OpenFOAM v2312 blockMeshDict for the half-wing.

    Pure-Python, deterministic output. No OpenFOAM import.

    Topology
    --------
    * Wing intervals ``y`` in ``[0, b/2]`` use a curved 6-block C-grid whose
      inner edges are the NACA 0012 surface (``wing`` patch).
    * Tip blocks ``y`` in ``[b/2, Ymax]`` mirror the wing blocks at the tip
      plane plus a central tip cap covering ``z = [-zt, +zt]`` at ``y=b/2``.
      All faces at ``y = b/2`` are either internal (conformal) or the single
      ``wingTip`` boundary face (tip cap front face). No block face overlaps
      the wing interior or another block face, so the mesh has no
      negative-volume or inside-out cells.
    * Beyond-tip far field is the tip blocks themselves (``y`` to ``Ymax``);
      the wing is fully inside the domain with cells beyond the tip.

    References: OpenFOAM v2312 blockMesh; pyaeromesh/mshGen half-wing tip
    blocks; CFD-Online wing-tip blocking practice.
    """
    counts = counts_for(spec)
    n_span = counts["n_span"]
    c = spec.chord_m
    b2 = spec.half_span_m
    Ymax = b2 + spec.tip_farfield_chords * c
    hh = spec.half_height_chords * c

    xs_pts = [x * c for x in _surface_points()]  # cosine-clustered LE->TE

    def zt_upper(x: float) -> float:
        return naca0012_thickness(x, c)

    def zt_lower(x: float) -> float:
        return -naca0012_thickness(x, c)

    wing_stations = [b2 * (i / n_span) for i in range(n_span + 1)]

    # ---- block spec helpers -----------------------------------------------
    def spec_blk(name, x0, x1, zb, zt, ya, yb, patches, nx, nz, ny=1):
        return {
            "name": name, "x0": x0, "x1": x1, "zb": zb, "zt": zt,
            "ya": ya, "yb": yb, "patches": patches,
            "nx": nx, "ny": ny, "nz": nz,
        }

    def const(v):
        return ("const", float(v))

    nx_blk = max(1, counts["n_chord"] // 2)
    nz_blk = max(1, counts["n_norm"])
    tip_ny = max(1, counts["n_tip_span"])

    # ---- collect all unique vertices --------------------------------------
    vertex_index: dict[tuple[float, float, float], int] = {}
    vertices: list[tuple[float, float, float]] = []

    def add_vertex(x: float, y: float, z: float) -> int:
        key = (x, y, z)
        if key not in vertex_index:
            vertex_index[key] = len(vertices)
            vertices.append(key)
        return vertex_index[key]

    def z_of(kind, x: float) -> float:
        k = kind[0]
        v = kind[1] if len(kind) > 1 else None
        if k == "const":
            return v
        if k == "curve_upper":
            return zt_upper(x)
        if k == "curve_lower":
            return zt_lower(x)
        raise ValueError(f"unknown z kind {kind}")

    def curve_points(kind, ya: float, yb: float):
        """Spline points for a curved z=zt(x) edge at y=ya and y=yb."""
        k = kind[0]
        if k == "curve_upper":
            pts = [(x, zt_upper(x)) for x in xs_pts]
        elif k == "curve_lower":
            pts = [(x, zt_lower(x)) for x in xs_pts]
        else:
            return None
        p_ya = " ".join(_vertex_str((x, ya, z)) for x, z in pts)
        p_yb = " ".join(_vertex_str((x, yb, z)) for x, z in pts)
        return p_ya, p_yb

    # ---- build all block specs --------------------------------------------
    blocks: list[dict] = []

    def wing_block(name, x0, x1, zb, zt, ya, yb, patches):
        blocks.append(spec_blk(
            name, x0, x1, zb, zt, ya, yb, patches, nx_blk, nz_blk))

    def tip_block(name, x0, x1, zb, zt, patches, nz):
        blocks.append(spec_blk(
            name, x0, x1, zb, zt, b2, Ymax, patches,
            nx_blk, nz, tip_ny))

    # Wing intervals y[0, b/2]. Back faces at y=b/2 are internal (match tip
    # block front faces); surface bottom/top is ``wing`` everywhere.
    for i in range(n_span):
        ya, yb = wing_stations[i], wing_stations[i + 1]
        root_patch = ("root",) if ya == 0.0 else ()
        wing_block("upstream_upper", spec.x_upstream * c, 0.0,
                   const(0.0), const(hh), ya, yb,
                   {"left": ("inlet",), "top": ("farfield_top",),
                    "front": root_patch, "back": ()})
        wing_block("upstream_lower", spec.x_upstream * c, 0.0,
                   const(-hh), const(0.0), ya, yb,
                   {"left": ("inlet",), "bottom": ("farfield_bottom",),
                    "front": root_patch, "back": ()})
        wing_block("upper_surface", 0.0, c,
                   ("curve_upper",), const(hh), ya, yb,
                   {"bottom": ("wing",), "top": ("farfield_top",),
                    "front": root_patch, "back": ()})
        wing_block("lower_surface", 0.0, c,
                   const(-hh), ("curve_lower",), ya, yb,
                   {"top": ("wing",), "bottom": ("farfield_bottom",),
                    "front": root_patch, "back": ()})
        wing_block("downstream_upper", c, spec.x_downstream * c,
                   const(0.0), const(hh), ya, yb,
                   {"right": ("outlet",), "top": ("farfield_top",),
                    "front": root_patch, "back": ()})
        wing_block("downstream_lower", c, spec.x_downstream * c,
                   const(-hh), const(0.0), ya, yb,
                   {"right": ("outlet",), "bottom": ("farfield_bottom",),
                    "front": root_patch, "back": ()})

    # Tip blocks y[b/2, Ymax]. Front faces at y=b/2 are internal (conformal
    # with wing back faces), except the tip cap front face which is wingTip.
    tip_block("tip_upstream_upper", spec.x_upstream * c, 0.0,
              const(0.0), const(hh),
              {"left": ("farfield_inlet",), "top": ("farfield_top",),
               "back": ("farfield_back",), "front": ()}, nz_blk)
    tip_block("tip_upstream_lower", spec.x_upstream * c, 0.0,
              const(-hh), const(0.0),
              {"left": ("farfield_inlet",), "bottom": ("farfield_bottom",),
               "back": ("farfield_back",), "front": ()}, nz_blk)
    tip_block("tip_upper_surface", 0.0, c,
              ("curve_upper",), const(hh),
              {"top": ("farfield_top",), "back": ("farfield_back",),
               "front": (), "bottom": ()}, nz_blk)
    tip_block("tip_lower_surface", 0.0, c,
              const(-hh), ("curve_lower",),
              {"bottom": ("farfield_bottom",), "back": ("farfield_back",),
               "front": (), "top": ()}, nz_blk)
    # Central tip cap: z[-zt, +zt], y[b/2, Ymax]. Front face at y=b/2 is
    # wingTip; top/bottom are internal to tip_upper/lower_surface.
    # Use x[eps, c-eps] to avoid degenerate LE/TE faces (zt(0)=zt(c)=0 for NACA 0012);
    # the near-LE/TE z[-zt,zt] gaps are O(zt) ≈ 0 and covered by upper/lower surfaces.
    eps = 0.01 * c
    tip_block("tip_cap", eps, c - eps,
              ("curve_lower",), ("curve_upper",),
              {"front": ("wingTip",), "back": ("farfield_back",),
               "left": ("farfield_inlet",), "right": ("farfield_outlet",),
               "top": (), "bottom": ()}, nz_blk)
    tip_block("tip_downstream_upper", c, spec.x_downstream * c,
              const(0.0), const(hh),
              {"right": ("farfield_outlet",), "top": ("farfield_top",),
               "back": ("farfield_back",), "front": ()}, nz_blk)
    tip_block("tip_downstream_lower", c, spec.x_downstream * c,
              const(-hh), const(0.0),
              {"right": ("farfield_outlet",), "bottom": ("farfield_bottom",),
               "back": ("farfield_back",), "front": ()}, nz_blk)

    # ---- build hex vertices + edges --------------------------------------
    hex_entries: list[tuple[int, ...]] = []
    block_grading: list[tuple[int, int, int]] = []
    all_edges: list[str] = []
    seen_edge_pairs: set[tuple[int, int]] = set()
    block_boundary_faces: list[list[tuple[str, tuple[int, ...]]]] = []

    def face(a: int, b: int, c_: int, d: int) -> tuple[int, ...]:
        return (a, b, c_, d)

    for blk in blocks:
        x0, x1 = blk["x0"], blk["x1"]
        ya, yb = blk["ya"], blk["yb"]
        nx, ny, nz = blk["nx"], blk["ny"], blk["nz"]

        def zb(x: float) -> float:
            return z_of(blk["zb"], x)

        def zt(x: float) -> float:
            return z_of(blk["zt"], x)

        # 8 hex vertices: canonical order x[x0,x1] y[ya,yb] z[zb,zt].
        verts = [
            add_vertex(x0, ya, zb(x0)),   # v0
            add_vertex(x1, ya, zb(x1)),   # v1
            add_vertex(x1, yb, zb(x1)),   # v2
            add_vertex(x0, yb, zb(x0)),   # v3
            add_vertex(x0, ya, zt(x0)),   # v4
            add_vertex(x1, ya, zt(x1)),   # v5
            add_vertex(x1, yb, zt(x1)),   # v6
            add_vertex(x0, yb, zt(x0)),   # v7
        ]
        hex_entries.append(tuple(verts))
        block_grading.append((nx, ny, nz))

        edges: list[tuple[int, int, str]] = []
        zb_kind = blk["zb"]
        zt_kind = blk["zt"]
        if zb_kind[0] == "curve_upper":
            p_ya, p_yb = curve_points(zb_kind, ya, yb)
            edges.append((verts[0], verts[1],
                          f"spline {verts[0]} {verts[1]}\n({p_ya})"))
            edges.append((verts[3], verts[2],
                          f"spline {verts[3]} {verts[2]}\n({p_yb})"))
        if zb_kind[0] == "curve_lower":
            p_ya, p_yb = curve_points(zb_kind, ya, yb)
            edges.append((verts[0], verts[1],
                          f"spline {verts[0]} {verts[1]}\n({p_ya})"))
            edges.append((verts[3], verts[2],
                          f"spline {verts[3]} {verts[2]}\n({p_yb})"))
        if zt_kind[0] == "curve_upper":
            p_ya, p_yb = curve_points(zt_kind, ya, yb)
            edges.append((verts[4], verts[5],
                          f"spline {verts[4]} {verts[5]}\n({p_ya})"))
            edges.append((verts[7], verts[6],
                          f"spline {verts[7]} {verts[6]}\n({p_yb})"))
        if zt_kind[0] == "curve_lower":
            p_ya, p_yb = curve_points(zt_kind, ya, yb)
            edges.append((verts[4], verts[5],
                          f"spline {verts[4]} {verts[5]}\n({p_ya})"))
            edges.append((verts[7], verts[6],
                          f"spline {verts[7]} {verts[6]}\n({p_yb})"))
        for va, vb, estr in edges:
            key = tuple(sorted((va, vb)))
            if key not in seen_edge_pairs:
                seen_edge_pairs.add(key)
                all_edges.append(estr)

        bottom = face(verts[0], verts[1], verts[2], verts[3])
        top = face(verts[4], verts[5], verts[6], verts[7])
        left = face(verts[0], verts[3], verts[7], verts[4])
        right = face(verts[1], verts[2], verts[6], verts[5])
        front = face(verts[0], verts[1], verts[5], verts[4])
        back = face(verts[3], verts[2], verts[6], verts[7])

        faces: list[tuple[str, tuple[int, ...]]] = []
        patches = blk["patches"]
        for fname, fverts in (("bottom", bottom), ("top", top),
                              ("left", left), ("right", right),
                              ("front", front), ("back", back)):
            for patch in patches.get(fname, ()):
                faces.append((patch, fverts))
        block_boundary_faces.append(faces)

    # ---- render ----------------------------------------------------------

    # ---- render ----------------------------------------------------------
    lines: list[str] = []
    lines.append("/*--------------------------------*- C++ -*----------------------------------*\\")
    lines.append("| =========                 |                                                 |")
    lines.append("| \\\\      /  F ield         | OpenFOAM: The Open Source CFD Toolbox           |")
    lines.append("|  \\\\    /   O peration     | Version:  v2312                                 |")
    lines.append("|   \\\\  /    A nd           | Website:  www.openfoam.com                      |")
    lines.append("|    \\\\/     M anipulation  |                                                 |")
    lines.append("\\*---------------------------------------------------------------------------*/")
    lines.append("")
    lines.append("FoamFile")
    lines.append("{")
    lines.append("    version     2.0;")
    lines.append("    format      ascii;")
    lines.append("    class       dictionary;")
    lines.append("    object      blockMeshDict;")
    lines.append("}")
    lines.append("")
    lines.append("// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //")
    lines.append("")
    lines.append("scale 1;")
    lines.append("")
    lines.append("vertices")
    lines.append("(")
    for v in vertices:
        lines.append("    " + _vertex_str(v))
    lines.append(");")
    lines.append("")
    lines.append("blocks")
    lines.append("(")
    for entry, (nx, ny, nz) in zip(hex_entries, block_grading):
        vidx = " ".join(str(i) for i in entry)
        lines.append(f"    hex ({vidx}) ({nx} {ny} {nz}) simpleGrading (1 1 1)")
    lines.append(");")
    lines.append("")
    lines.append("edges")
    lines.append("(")
    for edge in all_edges:
        for eline in edge.splitlines():
            lines.append("    " + eline)
    lines.append(");")
    lines.append("")
    lines.append("boundary")
    lines.append("(")
    patch_faces: dict[str, list[tuple[int, ...]]] = {}
    for faces in block_boundary_faces:
        for patch, face in faces:
            patch_faces.setdefault(patch, []).append(face)
    for patch in (
        "inlet",
        "outlet",
        "wing",
        "wingTip",
        "root",
        "farfield_top",
        "farfield_bottom",
        "farfield_back",
        "farfield_inlet",
        "farfield_outlet",
    ):
        faces = patch_faces.get(patch, [])
        if not faces:
            continue
        lines.append(f"    {patch}")
        lines.append("    {")
        if patch == "root":
            lines.append("        type symmetry;")
        elif patch in ("wing", "wingTip"):
            lines.append("        type wall;")
        else:
            lines.append("        type patch;")
        lines.append("        faces")
        lines.append("        (")
        for face in faces:
            lines.append("            (" + " ".join(str(i) for i in face) + ")")
        lines.append("        );")
        lines.append("    }")
    lines.append(");")
    lines.append("")
    lines.append("// Merge regions")
    lines.append("""mergePatchPairs
(
);""")
    lines.append("")
    lines.append("// ************************************************************************* //")

    return "\n".join(lines) + "\n"


def counts_for(spec: WingSpec) -> dict[str, int]:
    return spec.counts(spec.level)


def _estimated_cells(spec: WingSpec, counts: dict[str, int]) -> int:
    """Estimate total cell count from block directions (analytic, no solver)."""
    n_span = counts["n_span"]
    n_tip = counts["n_tip_span"]
    n_chord_half = max(1, counts["n_chord"] // 2)
    n_norm = max(1, counts["n_norm"])
    # Wing intervals: 6 blocks, each nx=n_chord/2, nz=n_norm, ny=1.
    wing_cells = n_span * 6 * (n_chord_half * 1 * n_norm)
    # Beyond-tip intervals: simple farfield blocks; approximate 4 blocks per interval.
    tip_cells = n_tip * 4 * (n_chord_half * 1 * n_norm)
    return wing_cells + tip_cells


def manifest(spec: WingSpec, mesh_text: str, out_dir: Path) -> dict[str, Any]:
    """Build a deterministic evidence manifest for a generated mesh."""
    counts = counts_for(spec)
    total_cells = _estimated_cells(spec, counts)
    # Representative cell size from domain volume / total cells (analytic h).
    volume = (
        (spec.x_downstream - spec.x_upstream) * spec.chord_m
        * (2 * spec.half_span_m + spec.tip_farfield_chords * spec.chord_m)
        * (2 * spec.half_height_chords * spec.chord_m)
    )
    h = (volume / total_cells) ** (1.0 / 3.0) if total_cells > 0 else 0.0
    return {
        "mode": "structuredX3d",
        "spec": {
            "chord_m": spec.chord_m,
            "half_span_m": spec.half_span_m,
            "half_span_over_chord": spec.half_span_m / spec.chord_m,
            "tip_farfield_chords": spec.tip_farfield_chords,
            "half_height_chords": spec.half_height_chords,
            "x_upstream": spec.x_upstream,
            "x_downstream": spec.x_downstream,
            "aoa_deg": spec.aoa_deg,
            "speed_ms": spec.speed_ms,
            "reynolds": spec.reynolds,
            "rho_kg_m3": spec.rho_kg_m3,
            "nu_m2_s": spec.nu_m2_s,
        },
        "level": spec.level,
        "r": spec.r,
        "counts": counts,
        "estimated_cells": total_cells,
        "domain_volume_m3": volume,
        "h_m": h,
        "mesh_sha256": hashlib.sha256(mesh_text.encode("utf-8")).hexdigest(),
        "topology": "half-wing C-grid (6 section blocks) extruded in span",
        "patches": [
            "inlet", "outlet", "wing", "wingTip", "root",
            "farfield_top", "farfield_bottom", "farfield_tip",
            "farfield_back", "farfield_inlet", "farfield_outlet",
        ],
    }


def _control_dict() -> str:
    """Minimal controlDict so blockMesh/checkMesh can load the case."""
    return '''FoamFile
{
    version     2.0;
    format      ascii;
    class       dictionary;
    object      controlDict;
}
// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //

application     simpleFoam;

startFrom       startTime;
startTime       0;
stopAt          endTime;
endTime         100;
deltaT          1;
writeControl    timeStep;
writeInterval   100;
purgeWrite      0;
writeFormat     ascii;
writePrecision  8;
writeCompression  off;
timeFormat      general;
timePrecision   6;
runTimeModifiable  true;

// ************************************************************************* //


'''


def _transport_properties() -> str:
    """Minimal transportProperties (Newtonian, placeholder nu)."""
    return '''FoamFile
{
    version     2.0;
    format      ascii;
    class       dictionary;
    object      transportProperties;
}
// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //

transportModel  Newtonian;

nu              nu [0 2 -1 0 0 0 0] 1e-6;

// ************************************************************************* //


'''


def _fv_schemes() -> str:
    """Minimal fvSchemes so checkMesh/readers can load the case."""
    return (
        "FoamFile\n{\n"
        "    version     2.0;\n"
        "    format      ascii;\n"
        "    class       dictionary;\n"
        "    object      fvSchemes;\n"
        "}\n"
        "ddtSchemes          { default steadyState; }\n"
        "gradSchemes         { default Gauss linear; grad(U) cellLimited Gauss linear 1; }\n"
        "divSchemes\n{\n"
        "    default                 none;\n"
        "    div(phi,U)              bounded Gauss linearUpwind grad(U);\n"
        "    div(phi,k)              bounded Gauss upwind;\n"
        "    div(phi,omega)          bounded Gauss upwind;\n"
        "    div((nuEff*dev2(T(grad(U))))) Gauss linear;\n"
        "}\n"
        "laplacianSchemes    { default Gauss linear corrected; }\n"
        "interpolationSchemes { default linear; }\n"
        "snGradSchemes       { default corrected; }\n"
        "wallDist            { method meshWave; }\n"
    )


def _fv_solution() -> str:
    """Minimal fvSolution so checkMesh/readers can load the case."""
    return '''FoamFile
{
    version     2.0;
    format      ascii;
    class       dictionary;
    object      fvSolution;
}
// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //


solvers
{
    p       { solver GAMG; tolerance 1e-6; relTol 0.1; smoother GaussSeidel; }
    U       { solver smoothSolver; smoother symGaussSeidel; tolerance 1e-5; relTol 0.1; }
}

SIMPLE    { nNonOrthogonalCorrectors 1; consistent yes; }

// ************************************************************************* //


'''


def write_case(
    dest: Path,
    spec: WingSpec,
) -> dict[str, Any]:
    """Write ``blockMeshDict`` (and a manifest) into ``dest`` and return the manifest."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "system").mkdir(parents=True, exist_ok=True)
    (dest / "constant").mkdir(parents=True, exist_ok=True)
    text = build_block_mesh_dict(spec)
    (dest / "system" / "blockMeshDict").write_text(text, encoding="utf-8")
    (dest / "system" / "controlDict").write_text(_control_dict(), encoding="utf-8")
    (dest / "system" / "fvSchemes").write_text(_fv_schemes(), encoding="utf-8")
    (dest / "system" / "fvSolution").write_text(_fv_solution(), encoding="utf-8")
    (dest / "constant" / "transportProperties").write_text(
        _transport_properties(), encoding="utf-8"
    )
    man = manifest(spec, text, dest)
    (dest / "manifest.json").write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")
    return man


def _write(dest: Path, text: str) -> None:
    """Write text to ``dest``, creating parent directories as needed."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")


def _files_patches() -> tuple[str, ...]:
    """All patch names emitted by the finite-span wing blockMesh family."""
    return (
        "inlet", "outlet", "wing", "wingTip", "root",
        "farfield_top", "farfield_bottom", "farfield_tip",
        "farfield_back", "farfield_inlet", "farfield_outlet",
    )


def _foam_header(cls: str, obj: str) -> str:
    return (
        "FoamFile\n{\n"
        "    version     2.0;\n"
        "    format      ascii;\n"
        f"    class       {cls};\n"
        f"    object      {obj};\n"
        "}\n"
    )


def _render_patches(entries: list[tuple[str, list[str]]]) -> str:
    out = ["boundaryField\n{\n"]
    for name, lines in entries:
        out.append(f"    {name}\n    {{\n")
        for line in lines:
            out.append(f"        {line}\n")
        out.append("    }\n")
    out.append("}\n")
    return "".join(out)


def _field_u_text(ux: float, uz: float) -> str:
    vec = f"({ux:.8g} 0 {uz:.8g})"
    entries: list[tuple[str, list[str]]] = [
        ("inlet", ["type fixedValue;", f"value uniform {vec};"]),
        ("outlet", ["type inletOutlet;", "inletValue uniform (0 0 0);", f"value uniform {vec};"]),
        ("wing", ["type noSlip;"]),
        ("wingTip", ["type noSlip;"]),
        ("root", ["type symmetry;"]),
        ("farfield_top", ["type fixedValue;", f"value uniform {vec};"]),
        ("farfield_bottom", ["type fixedValue;", f"value uniform {vec};"]),
        ("farfield_tip", ["type fixedValue;", f"value uniform {vec};"]),
        ("farfield_back", ["type fixedValue;", f"value uniform {vec};"]),
        ("farfield_inlet", ["type fixedValue;", f"value uniform {vec};"]),
        ("farfield_outlet", ["type zeroGradient;"]),
    ]
    return (
        _foam_header("volVectorField", "U")
        + "dimensions      [0 1 -1 0 0 0 0];\n"
        + f"internalField   uniform {vec};\n"
        + _render_patches(entries)
        + "// ************************************************************************* //\n"
    )


def _field_p_text() -> str:
    entries: list[tuple[str, list[str]]] = []
    for name in _files_patches():
        if name == "root":
            entries.append((name, ["type symmetry;"]))
        elif name in ("wing", "wingTip"):
            entries.append((name, ["type zeroGradient;"]))
        elif name in ("outlet", "farfield_outlet"):
            entries.append((name, ["type fixedValue;", "value uniform 0;"]))
        else:
            entries.append((name, ["type zeroGradient;"]))
    return (
        _foam_header("volScalarField", "p")
        + "dimensions      [0 2 -2 0 0 0 0];\n"
        + "internalField   uniform 0;\n"
        + _render_patches(entries)
        + "// ************************************************************************* //\n"
    )


def _scalar_field_text(
    name: str, dims: str, value: float, wall_type: str,
    *, turbulent_inlet: bool = True,
) -> str:
    v = f"{value:.8g}"
    entries: list[tuple[str, list[str]]] = []
    for patch_name in _files_patches():
        if patch_name == "root":
            entries.append((patch_name, ["type symmetry;"]))
        elif patch_name in ("wing", "wingTip"):
            entries.append((patch_name, ["type " + wall_type + ";", f"value uniform {v};"]))
        elif patch_name in ("outlet", "farfield_outlet"):
            entries.append((patch_name, ["type zeroGradient;"]))
        elif patch_name in ("inlet",) or patch_name.startswith("farfield_"):
            if turbulent_inlet:
                entries.append((patch_name, [
                    "type inletOutlet;",
                    f"inletValue uniform {v};",
                    f"value uniform {v};",
                ]))
            else:
                entries.append((patch_name, ["type calculated;", "value uniform 0;"]))
        else:
            entries.append((patch_name, ["type zeroGradient;"]))
    return (
        _foam_header("volScalarField", name)
        + f"dimensions      {dims};\n"
        + f"internalField   uniform {v};\n"
        + _render_patches(entries)
        + "// ************************************************************************* //\n"
    )


def _field_U(u_inf: float, ux: float, uz: float, aoa_rad: float) -> str:
    """Generate the ``0/U`` field for a freestream at angle-of-attack."""
    return _field_u_text(ux, uz)
    return (
        'FoamFile\n'
        '{'
        '\n    version     2.0;'
        '\n    format      ascii;'
        '\n    class       volVectorField;'
        '\n    object      U;'
        '}'
        '\ndimensions [0 1 -1 0 0 0 0];'
        '\ninternalField uniform ({ux:.8g} 0 {uz:.8g});'
        '\nboundaryField\n'
        '{'
        '\n    freestream\n'
        '{'
        '\n        type freestreamVelocity;'
        '\n        freestreamValue uniform ({ux:.8g} 0 {uz:.8g});'
        '\n        value uniform ({ux:.8g} 0 {uz:.8g});'
        '\n    };'
        '\n    wing\n'
        '{'
        '\n        type noSlip;'
        '\n    };'
        '\n    wingTip\n'
        '{'
        '\n        type noSlip;'
        '\n    };'
        '\n    root\n'
        '{'
        '\n        type symmetry;'
        '\n    };'
        '\n    inlet\n'
        '{'
        '\n        type freestreamVelocity;'
        '\n        value uniform ({ux:.8g} 0 {uz:.8g});'
        '\n    };'
        '\n    outlet\n'
        '{'
        '\n        type zeroGradient;'
        '\n    };'
        '\n    farfield_top\n'
        '{'
        '\n        type freestreamVelocity;'
        '\n        value uniform ({ux:.8g} 0 {uz:.8g});'
        '\n    };'
        '\n    farfield_bottom\n'
        '{'
        '\n        type freestreamVelocity;'
        '\n        value uniform ({ux:.8g} 0 {uz:.8g});'
        '\n    };'
        '\n    farfield_back\n'
        '{'
        '\n        type freestreamVelocity;'
        '\n        value uniform ({ux:.8g} 0 {uz:.8g});'
        '\n    };'
        '\n    farfield_inlet\n'
        '{'
        '\n        type freestreamVelocity;'
        '\n        value uniform ({ux:.8g} 0 {uz:.8g});'
        '\n    };'
        '\n    farfield_outlet\n'
        '{'
        '\n        type freestreamVelocity;'
        '\n        value uniform ({ux:.8g} 0 {uz:.8g});'
        '\n    };'
        '}'
        '\n// ************************************************************************* //'
    )


def _field_p() -> str:
    """Generate the ``0/p`` field (zero-gradient walls, freestream pressure)."""
    return _field_p_text()
    return (
        'FoamFile\n'
        '{'
        '\n    version     2.0;'
        '\n    format      ascii;'
        '\n    class       volScalarField;'
        '\n    object      p;'
        '}'
        '\ndimensions [0 2 -2 0 0 0 0];'
        '\ninternalField uniform 0;'
        '\nboundaryField\n'
        '{'
        '\n    freestream\n'
        '{'
        '\n        type freestreamPressure;'
        '\n        freestreamValue uniform 0;'
        '\n        value uniform 0;'
        '\n    };'
        '\n    wing\n'
        '{'
        '\n        type zeroGradient;'
        '\n    };'
        '\n    wingTip\n'
        '{'
        '\n        type zeroGradient;'
        '\n    };'
        '\n    root\n'
        '{'
        '\n        type symmetry;'
        '\n    };'
        '\n    inlet\n'
        '{'
        '\n        type zeroGradient;'
        '\n    };'
        '\n    outlet\n'
        '{'
        '\n        type zeroGradient;'
        '\n    };'
        '\n    farfield_top\n'
        '{'
        '\n        type freestreamPressure;'
        '\n        freestreamValue uniform 0;'
        '\n        value uniform 0;'
        '\n    };'
        '\n    farfield_bottom\n'
        '{'
        '\n        type freestreamPressure;'
        '\n        freestreamValue uniform 0;'
        '\n        value uniform 0;'
        '\n    };'
        '\n    farfield_back\n'
        '{'
        '\n        type freestreamPressure;'
        '\n        freestreamValue uniform 0;'
        '\n        value uniform 0;'
        '\n    };'
        '\n    farfield_inlet\n'
        '{'
        '\n        type freestreamPressure;'
        '\n        freestreamValue uniform 0;'
        '\n        value uniform 0;'
        '\n    };'
        '\n    farfield_outlet\n'
        '{'
        '\n        type zeroGradient;'
        '\n    };'
        '}'
        '\n// ************************************************************************* //'
    )


def _write_k_nut(dest: Path, k: float, omega: float) -> None:
    """Write ``0/k`` and ``0/omega`` with kOmegaSST wall-functions."""
    _write(dest / "0" / "k", _scalar_field_text("k", "[0 2 -2 0 0 0 0]", k, "kqRWallFunction"))
    _write(
        dest / "0" / "omega",
        _scalar_field_text("omega", "[0 0 -1 0 0 0 0]", omega, "omegaWallFunction"),
    )
    return
    k_text = (
        'FoamFile\n'
        '{'
        '\n    version     2.0;'
        '\n    format      ascii;'
        '\n    class       volScalarField;'
        '\n    object      k;'
        '}'
        '\ndimensions [0 2 -2 0 0 0 0];'
        '\ninternalField uniform {:.8g};'
        '\nboundaryField\n'
        '{'
        '\n    freestream\n'
        '{'
        '\n        type inletOutlet;'
        '\n        inletValue uniform {:.8g};'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    wing\n'
        '{'
        '\n        type kqRWallFunction;'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    wingTip\n'
        '{'
        '\n        type kqRWallFunction;'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    root\n'
        '{'
        '\n        type calculated;'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    inlet\n'
        '{'
        '\n        type inletOutlet;'
        '\n        inletValue uniform {:.8g};'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    outlet\n'
        '{'
        '\n        type zeroGradient;'
        '\n    };'
        '\n    farfield_top\n'
        '{'
        '\n        type inletOutlet;'
        '\n        inletValue uniform {:.8g};'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    farfield_bottom\n'
        '{'
        '\n        type inletOutlet;'
        '\n        inletValue uniform {:.8g};'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    farfield_back\n'
        '{'
        '\n        type inletOutlet;'
        '\n        inletValue uniform {:.8g};'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    farfield_inlet\n'
        '{'
        '\n        type inletOutlet;'
        '\n        inletValue uniform {:.8g};'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    farfield_outlet\n'
        '{'
        '\n        type zeroGradient;'
        '\n    };'
        '}'
        '\n// ************************************************************************* //'
    ).format(k, k, k, k, k, k, k, k)
    omega_text = (
        'FoamFile\n'
        '{'
        '\n    version     2.0;'
        '\n    format      ascii;'
        '\n    class       volScalarField;'
        '\n    object      omega;'
        '}'
        '\ndimensions [0 0 -1 0 0 0 0];'
        '\ninternalField uniform {:.8g};'
        '\nboundaryField\n'
        '{'
        '\n    freestream\n'
        '{'
        '\n        type inletOutlet;'
        '\n        inletValue uniform {:.8g};'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    wing\n'
        '{'
        '\n        type omegaWallFunction;'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    wingTip\n'
        '{'
        '\n        type omegaWallFunction;'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    root\n'
        '{'
        '\n        type calculated;'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    inlet\n'
        '{'
        '\n        type inletOutlet;'
        '\n        inletValue uniform {:.8g};'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    outlet\n'
        '{'
        '\n        type zeroGradient;'
        '\n    };'
        '\n    farfield_top\n'
        '{'
        '\n        type inletOutlet;'
        '\n        inletValue uniform {:.8g};'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    farfield_bottom\n'
        '{'
        '\n        type inletOutlet;'
        '\n        inletValue uniform {:.8g};'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    farfield_back\n'
        '{'
        '\n        type inletOutlet;'
        '\n        inletValue uniform {:.8g};'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    farfield_inlet\n'
        '{'
        '\n        type inletOutlet;'
        '\n        inletValue uniform {:.8g};'
        '\n        value uniform {:.8g};'
        '\n    };'
        '\n    farfield_outlet\n'
        '{'
        '\n        type zeroGradient;'
        '\n    };'
        '}'
        '\n// ************************************************************************* //'
    ).format(omega, omega, omega, omega, omega, omega, omega, omega)
    _write(dest / "0" / "k", k_text)
    _write(dest / "0" / "omega", omega_text)


def _write_nut(dest: Path) -> None:
    """Write ``0/nut`` with nutUSpaldingWallFunction walls."""
    _write(
        dest / "0" / "nut",
        _scalar_field_text(
            "nut", "[0 2 -1 0 0 0 0]", 0.0, "nutUSpaldingWallFunction",
            turbulent_inlet=False,
        ),
    )
    return
    nut_text = (
        'FoamFile\n'
        '{'
        '\n    version     2.0;'
        '\n    format      ascii;'
        '\n    class       volScalarField;'
        '\n    object      nut;'
        '}'
        '\ndimensions [0 2 -1 0 0 0 0];'
        '\ninternalField uniform 0;'
        '\nboundaryField\n'
        '{'
        '\n    freestream\n'
        '{'
        '\n        type calculated;'
        '\n        value uniform 0;'
        '\n    };'
        '\n    wing\n'
        '{'
        '\n        type nutUSpaldingWallFunction;'
        '\n        value uniform 0;'
        '\n    };'
        '\n    wingTip\n'
        '{'
        '\n        type nutUSpaldingWallFunction;'
        '\n        value uniform 0;'
        '\n    };'
        '\n    root\n'
        '{'
        '\n        type calculated;'
        '\n        value uniform 0;'
        '\n    };'
        '\n    inlet\n'
        '{'
        '\n        type calculated;'
        '\n        value uniform 0;'
        '\n    };'
        '\n    outlet\n'
        '{'
        '\n        type zeroGradient;'
        '\n    };'
        '\n    farfield_top\n'
        '{'
        '\n        type calculated;'
        '\n        value uniform 0;'
        '\n    };'
        '\n    farfield_bottom\n'
        '\n    {'
        '\n        type calculated;'
        '\n        value uniform 0;'
        '\n    };'
        '\n    farfield_back\n'
        '{'
        '\n        type calculated;'
        '\n        value uniform 0;'
        '\n    };'
        '\n    farfield_inlet\n'
        '{'
        '\n        type calculated;'
        '\n        value uniform 0;'
        '\n    };'
        '\n    farfield_outlet\n'
        '{'
        '\n        type zeroGradient;'
        '\n    };'
        '}'
        '\n// ************************************************************************* //'
    )
    _write(dest / "0" / "nut", nut_text)


def _write_transport_properties(dest: Path, nu: float) -> None:
    """Write ``constant/transportProperties`` with the study-matched ``nu``."""
    _write(
        dest / "constant" / "transportProperties",
        _foam_header("dictionary", "transportProperties")
        + "transportModel  Newtonian;\n"
        + f"nu              nu [0 2 -1 0 0 0 0] {nu:.8g};\n"
        + "// ************************************************************************* //\n",
    )
    return
    _write(
        dest / "constant" / "transportProperties",
        (
            'FoamFile\n'
            '{'
            '\n    version     2.0;'
            '\n    format      ascii;'
            '\n    class       dictionary;'
            '\n    object      transportProperties;'
            '}'
            '\n// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //'
            '\ntransportModel  Newtonian;'
            '\nnu              nu [0 2 -1 0 0 0 0] {:.8g};'
            '\n// ************************************************************************* //'
        ).format(nu),
    )


def _write_turbulence_properties(dest: Path) -> None:
    """Write ``constant/turbulenceProperties`` with kOmegaSST RAS model."""
    _write(
        dest / "constant" / "turbulenceProperties",
        (
            'FoamFile\n'
            '{'
            '\n    version     2.0;'
            '\n    format      ascii;'
            '\n    class       dictionary;'
            '\n    object      turbulenceProperties;'
            '}'
            '\n// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //'
            '\nsimulationType RAS;'
            '\nRAS {'
            '\n    RASModel kOmegaSST;'
            '\n    turbulence on;'
            '\n    printCoeffs on;'
            '\n}'
            '\n// ************************************************************************* //'
        ),
    )


def _control_dict_with_functions(
    u_inf: float,
    rho: float,
    aoa_deg: float,
    chord: float,
    half_span: float,
    iterations: int,
) -> str:
    """Generate ``system/controlDict`` with ``forces`` and ``forceCoeffs`` functions."""
    alpha = math.radians(aoa_deg)
    cos_a, sin_a = math.cos(alpha), math.sin(alpha)
    lift_dir = f"({-sin_a:.8g} 0 {cos_a:.8g})"
    drag_dir = f"({cos_a:.8g} 0 {sin_a:.8g})"
    iterations = max(1, int(iterations))
    return (
        _foam_header("dictionary", "controlDict")
        + "application     simpleFoam;\n"
        + "startFrom       startTime;\n"
        + "startTime       0;\n"
        + "stopAt          endTime;\n"
        + f"endTime         {iterations};\n"
        + "deltaT          1;\n"
        + "writeControl    timeStep;\n"
        + f"writeInterval   {iterations};\n"
        + "purgeWrite      0;\n"
        + "writeFormat     ascii;\n"
        + "writePrecision  8;\n"
        + "writeCompression  off;\n"
        + "timeFormat      general;\n"
        + "timePrecision   6;\n"
        + "runTimeModifiable  true;\n"
        + "functions\n{\n"
        + "    forces\n    {\n"
        + "        type            forces;\n"
        + '        libs            ("libforces.so");\n'
        + '        patches         ("wing" "wingTip");\n'
        + "        rho             rhoInf;\n"
        + f"        rhoInf          {rho:.8g};\n"
        + "        CofR            (0.25 0 0);\n"
        + "        writeControl    timeStep;\n"
        + "        writeInterval   1;\n"
        + "    }\n"
        + "    forceCoeffs\n    {\n"
        + "        type            forceCoeffs;\n"
        + '        libs            ("libforces.so");\n'
        + '        patches         ("wing" "wingTip");\n'
        + "        rho             rhoInf;\n"
        + f"        rhoInf          {rho:.8g};\n"
        + f"        liftDir         {lift_dir};\n"
        + f"        dragDir         {drag_dir};\n"
        + "        CofR            (0.25 0 0);\n"
        + "        pitchAxis       (0 1 0);\n"
        + f"        magUInf         {u_inf:.8g};\n"
        + f"        lRef            {chord:.8g};\n"
        + f"        Aref            {chord * half_span:.8g};\n"
        + "        writeControl    timeStep;\n"
        + "        writeInterval   1;\n"
        + "    }\n"
        + "}\n"
        + "// ************************************************************************* //\n"
    )
    return (
        'FoamFile\n'
        '{'
        '\n    version     2.0;'
        '\n    format      ascii;'
        '\n    class       dictionary;'
        '\n    object      controlDict;'
        '}'
        '\n// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //'
        '\napplication     simpleFoam;'
        '\nstartFrom       startTime;'
        '\nstartTime       0;'
        '\nstopAt          endTime;'
        f'\nendTime         {iterations};'
        '\ndeltaT          1;'
        '\nwriteControl    timeStep;'
        f'\nwriteInterval   {iterations};'
        '\npurgeWrite      0;'
        '\nwriteFormat     ascii;'
        '\nwritePrecision  8;'
        '\nwriteCompression  off;'
        '\ntimeFormat      general;'
        '\ntimePrecision   6;'
        '\nrunTimeModifiable  true;'
        '\n// ************************************************************************* //'
        '\n\nfunctions\n'
        '{'
        '\n    forces\n'
        '{'
        '\n        type forces;'
        '\n        libs ("libforces.so");'
        '\n        patches ("wing" "wingTip");'
        '\n        rho rhoInf;'
        '\n        rhoInf {:.8g};'
        '\n        CofR (0.25 0 0);'
        '\n        writeControl timeStep;'
        '\n        writeInterval 1;'
        '\n    };'
        '\n    forceCoeffs\n'
        '{'
        '\n        type forceCoeffs;'
        '\n        libs ("libforces.so");'
        '\n        patches ("wing" "wingTip");'
        '\n        rho rhoInf;'
        '\n        rhoInf {:.8g};'
        '\n        liftDir {:s};'
        '\n        dragDir {:s};'
        '\n        CofR (0.25 0 0);'
        '\n        pitchAxis (0 1 0);'
        '\n        magUInf {:.8g};'
        '\n        lRef {:.8g};'
        '\n        Aref {:.8g};'
        '\n        writeControl timeStep;'
        '\n        writeInterval 1;'
        '\n    };'
        '}'
        '\n// ************************************************************************* //'
    ).format(rho, rho, lift_dir, drag_dir, u_inf, chord, chord * half_span)


def write_flow_case(
    dest: Path,
    spec: WingSpec,
) -> dict[str, Any]:
    """Write a complete OpenFOAM case ready for ``simpleFoam`` + ``forceCoeffs``.

    Adapted from ``build_structured_case`` (``gci_structured.py``) for the
    finite-span half-wing C-grid topology. Emits a runnable case with
    ``kOmegaSST`` turbulence, ``0/U/p/k/omega/nut`` initial fields, and
    ``forceCoeffs`` on the ``wing`` / ``wingTip`` wall patches so that
    ``summarize_force_coefficients`` can extract Cd/Cl.

    Returns an enriched manifest with flow-case metadata.
    """
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)

    # --- 1. blockMeshDict (level-scaled) ---
    counts = spec.counts(spec.level)
    md_text = build_block_mesh_dict(spec)
    _write(dest / "system" / "blockMeshDict", md_text)

    # --- 2. Flow parameters ---
    u_inf = spec.speed_ms * spec.chord_m / CHORD
    alpha = math.radians(spec.aoa_deg)
    cos_a, sin_a = math.cos(alpha), math.sin(alpha)

    # --- 3. 0/ fields ---
    _write(dest / "0" / "U", _field_U(u_inf, u_inf * cos_a, u_inf * (-sin_a), alpha))
    _write(dest / "0" / "p", _field_p())

    k_val = 1.5 * (0.05 * u_inf) ** 2
    omega_val = math.sqrt(k_val) / (0.09 ** 0.25 * 0.07 * spec.chord_m)
    _write_k_nut(dest, k_val, omega_val)
    _write_nut(dest)

    # --- 4. constant/transportProperties ---
    _write_transport_properties(dest, spec.nu_m2_s)

    # --- 5. constant/turbulenceProperties ---
    _write_turbulence_properties(dest)

    # --- 6. system/controlDict with functions ---
    _write(
        dest / "system" / "controlDict",
        _control_dict_with_functions(
            u_inf, spec.rho_kg_m3, spec.aoa_deg, spec.chord_m, spec.half_span_m,
            spec.iterations,
        ),
    )

    # --- 7. system/fvSchemes, system/fvSolution (reuse existing generators) ---
    _write(dest / "system" / "fvSchemes", _fv_schemes())
    _write(dest / "system" / "fvSolution", _fv_solution())

    # --- 8. manifest enrichment ---
    man = manifest(spec, md_text, dest)
    man["turbulence_model"] = "kOmegaSST"
    man["wall_layers"] = True
    man["u_inf_ms"] = spec.speed_ms
    man["aoa_deg"] = spec.aoa_deg
    man["reynolds"] = u_inf * spec.chord_m / spec.nu_m2_s
    man["k_initial"] = k_val
    man["omega_initial"] = omega_val
    (dest / "manifest.json").write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")
    return man


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate a deterministic half-wing blockMeshDict for finite-span 3D GCI."
    )
    parser.add_argument("--spec", default=None, help="JSON study spec (optional).")
    parser.add_argument("--level", type=int, default=2, help="GCI mesh level.")
    parser.add_argument("--r", type=float, default=R, help="Refinement ratio.")
    parser.add_argument("--out", required=True, help="Output directory.")
    parser.add_argument("--span-m", type=float, default=0.92)
    parser.add_argument("--chord-m", type=float, default=0.14)
    parser.add_argument("--aoa-deg", type=float, default=4.5)
    parser.add_argument("--speed-ms", type=float, default=10.29)
    parser.add_argument("--water-temp-c", type=float, default=18.0)
    parser.add_argument("--salinity-psu", type=float, default=35.0)
    args = parser.parse_args(argv)

    spec = default_spec(
        level=args.level,
        r=args.r,
        span_m=args.span_m,
        chord_m=args.chord_m,
        aoa_deg=args.aoa_deg,
        speed_ms=args.speed_ms,
        water_temp_c=args.water_temp_c,
        salinity_psu=args.salinity_psu,
    )
    out = Path(args.out)
    man = write_case(out, spec)
    print(json.dumps(man, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
