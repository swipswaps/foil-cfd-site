"""Deterministic half-wing blockMesh generator for finite-span 3D GCI.

Builds a pure-Python ``blockMeshDict`` for a half-span NACA 0012 wing:

* symmetry plane at the root (``y = 0``) -- wind-tunnel half-model
* ``wing`` (wall) on the NACA 0012 upper/lower surface plus small blunt LE/TE
  closure faces for ``y`` in ``[0, b/2]``
* ``wingTip`` (wall) on the airfoil cross-section at ``y = b/2``
* farfield cells *beyond* the tip so the wing is enclosed inside the domain

The section topology is a conformal H-grid: upstream, surface and downstream
streamwise zones, each split into upper, middle and lower vertical zones. In
the wing span the middle surface block is omitted (the airfoil solid); beyond
the tip that same block fills the section and its front face at ``y = b/2`` is
the ``wingTip`` wall. All block interfaces match exactly: one connected region,
no ``defaultFaces``, and conformal ``wing``/``wingTip``/``root`` patches.

The theoretical NACA 0012 section closes to zero thickness at LE and TE; a
finite-span structured tip cap needs a non-degenerate section, so the section
is truncated by a small amount at both ends (the tiny blunt closure faces are
part of the ``wing`` wall patch). Thickness uses the standard NACA 4-digit
formula scaled by ``5 * thickness_ratio``.

No OpenFOAM import: generates case dictionaries as text only. Deterministic by
construction (fixed ``.12g`` formatting, no time, no random, no
locale-dependent formatting).

References
----------
* OpenFOAM v2312 blockMesh (structured hex, programmatic generation recommended):
  https://doc.openfoam.com/2312/tools/pre-processing/mesh/generation/blockMesh/blockmesh/
* fruitynoodles/pyaeromesh (half-wing, tip blocks, symmetry root):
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
    "n_chord": 32,
    "n_span": 9,
    "n_tip_span": 8,
}

# NACA 4-digit thickness ratio for NACA 0012.
THICKNESS_RATIO = 0.12

# Section truncation (fraction of chord) so the blunt LE/TE closure faces give
# a non-degenerate tip-cap hex. The closure faces belong to the wing wall patch.
SECTION_LE_FRACTION = 0.005
SECTION_TE_FRACTION = 0.90

# Surface sampling points along the chord (cosine clustered at LE/TE).
N_SURFACE = 33

# Wall-normal grading defaults (pre-selected and audited against OpenFOAM 2312).
# ``wall_grading`` is the blockMesh cell-to-cell growth ratio; ``wall_layers``
# is the base level-1 wall-strip cell count; ``target_yplus`` is the flat-plate
# estimate used to size the first cell.
DEFAULT_WALL_GRADING = 1.2
DEFAULT_WALL_LAYERS = 4
DEFAULT_TARGET_YPLUS = 200.0

# Fixed-precision formatting for mesh dictionaries (deterministic, locale-free).
FMT = ".12g"

PATCH_ORDER: tuple[str, ...] = (
    "inlet", "outlet", "wing", "wingTip", "root",
    "farfield_top", "farfield_bottom", "farfield_tip",
    "farfield_back", "farfield_inlet", "farfield_outlet",
)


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
    return 5.0 * THICKNESS_RATIO * chord * (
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


def _section_x_fractions(n: int = N_SURFACE) -> list[float]:
    """Cosine-clustered x fractions across the truncated section [LE, TE]."""
    span = SECTION_TE_FRACTION - SECTION_LE_FRACTION
    return [
        SECTION_LE_FRACTION
        + span * 0.5 * (1.0 - math.cos(math.pi * i / (n - 1)))
        for i in range(n)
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
    wall_grading: float = DEFAULT_WALL_GRADING
    wall_layers: int = DEFAULT_WALL_LAYERS
    target_yplus: float = DEFAULT_TARGET_YPLUS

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
    wall_grading: float = DEFAULT_WALL_GRADING,
    wall_layers: int = DEFAULT_WALL_LAYERS,
    target_yplus: float = DEFAULT_TARGET_YPLUS,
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
    half_span_chords = (spec["span_m"] / 2.0) / spec["chord_m"]
    return WingSpec(
        chord_m=CHORD,
        half_span_m=half_span_chords * CHORD,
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
        wall_grading=float(wall_grading),
        wall_layers=int(wall_layers),
        target_yplus=float(target_yplus),
    )


# ---------------------------------------------------------------------------
# Section (x-z) topology: 6-block C-grid around the NACA 0012 section.
#
# Each section block is a dict with corners (x, z) in CCW order and a flag for
# which edge is the curved wing surface (inner edge). Blocks are extruded in y.
# ---------------------------------------------------------------------------

def _vertex_str(v: tuple[float, ...]) -> str:
    return "(" + " ".join(_f(coord) for coord in v) + ")"


def _zone_counts(counts: dict[str, int]) -> dict[str, int]:
    """Linear counts for each streamwise/vertical zone of the H-grid."""
    n_chord = max(4, counts["n_chord"])
    n_norm = max(6, counts["n_norm"])
    nz_upper = max(2, n_norm // 2)
    return {
        "nx_up": max(2, n_chord // 4),
        "nx_surface": max(2, n_chord // 2),
        "nx_down": max(2, n_chord // 3),
        "nz_upper": nz_upper,
        "nz_lower": nz_upper,
        "nz_mid": max(2, n_norm // 20),
    }


def _first_fraction_for_total_ratio(ratio: float, n_cells: int) -> float:
    """First-cell height fraction for blockMesh ``simpleGrading`` ratio.

    OpenFOAM's ``simpleGrading`` ratio ``R`` is the **total** last-cell /
    first-cell expansion ratio (verified on the pinned OpenFOAM 2312 image).
    The cell-to-cell ratio is ``q = R ** (1 / (n - 1))`` and the first-cell
    fraction of the block height is ``(q - 1) / (q**n - 1)``.
    """
    if n_cells <= 1:
        return 1.0
    if abs(ratio - 1.0) < 1e-12:
        return 1.0 / n_cells
    q = ratio ** (1.0 / (n_cells - 1))
    return (q - 1.0) / (q ** n_cells - 1.0)


def _grading_for_first_cell(
    n_cells: int,
    first_cell: float,
    total_height: float,
) -> float:
    """Solve blockMesh ``simpleGrading`` total ratio for a first-cell height."""
    if n_cells <= 1 or total_height <= 0.0 or first_cell <= 0.0:
        return 1.0
    target_fraction = first_cell / total_height
    if target_fraction >= 1.0 / n_cells - 1e-12:
        return 1.0

    low = 1.0 + 1e-9
    high = 2.0
    while (
        _first_fraction_for_total_ratio(high, n_cells) > target_fraction
        and high < 1e9
    ):
        high *= 2.0
    if _first_fraction_for_total_ratio(high, n_cells) > target_fraction:
        return high
    for _ in range(100):
        mid = 0.5 * (low + high)
        if _first_fraction_for_total_ratio(mid, n_cells) > target_fraction:
            low = mid
        else:
            high = mid
    return 0.5 * (low + high)


def wall_normal_layout(spec: WingSpec, counts: dict[str, int]) -> dict[str, Any]:
    """Pre-selected wall-strip layout: 4 layers at level 1, R=1.2, y+~200.

    A dedicated wall strip is inserted in every upper/lower block of the
    conformal H-grid; the strip has ``wall_layers`` cells at level 1 and
    scales with the geometric refinement (level 2 -> 5, level 3 -> 7).  The
    first-cell height is estimated from the turbulent flat-plate skin friction
    (Schlichting ``Cf = 0.058 Re_x^-0.2``) so the wall-normal grading is
    deterministic and independent of a previous solve.
    """
    grading = float(spec.wall_grading)
    if not math.isfinite(grading) or grading < 1.0:
        raise ValueError("wall_grading must be finite and >= 1")
    zc = _zone_counts(counts)
    nz_total = zc["nz_upper"]
    scale = spec.r ** max(0, spec.level - 1)
    n_layers = max(2, int(round(float(spec.wall_layers) * scale)))
    if n_layers > nz_total - 2:
        n_layers = max(2, nz_total // 2)
    n_outer = max(2, nz_total - n_layers)

    rey = max(float(spec.reynolds), 1.0)
    cf_est = 0.058 * rey ** (-0.2)
    u_tau_est = max(
        float(spec.speed_ms) * math.sqrt(max(cf_est, 1e-12) / 2.0), 1e-9
    )
    first_cell = max(
        float(spec.target_yplus) * float(spec.nu_m2_s) / u_tau_est, 1e-6
    )
    fraction = _first_fraction_for_total_ratio(grading, n_layers)
    layer_thickness = first_cell / max(fraction, 1e-9)
    hh = float(spec.half_height_chords) * float(spec.chord_m)
    max_layer_thickness = 0.25 * hh
    if layer_thickness > max_layer_thickness:
        scale_back = max_layer_thickness / layer_thickness
        first_cell *= scale_back
        layer_thickness = max_layer_thickness
    inner_ratio_per_cell = grading ** (1.0 / max(1, n_layers - 1))
    inner_last = first_cell * inner_ratio_per_cell ** max(0, n_layers - 1)
    # Keep the pre-selected total expansion ratio R=1.2 on the outer blocks
    # too; this avoids the extreme far-field growth a continuous-match solve
    # would create across only the coarse outer cell count.
    outer_grading = grading
    outer_first = _first_fraction_for_total_ratio(outer_grading, n_outer) * hh
    return {
        "n_layers": n_layers,
        "n_outer": n_outer,
        "grading": grading,
        "outer_grading": outer_grading,
        "first_cell_m": first_cell,
        "inner_last_cell_m": inner_last,
        "layer_thickness_m": layer_thickness,
        "outer_target_first_cell_m": outer_first,
        "u_tau_est_ms": u_tau_est,
        "cf_estimate": cf_est,
        "basis": (
            "blockMesh simpleGrading total expansion ratio R=1.2; first cell "
            "from target y+ and Schlichting Cf=0.058*Re^-0.2"
        ),
    }


def _offset_kind(kind: tuple, offset: float) -> tuple:
    """Translate a boundary-kind spec by ``offset`` in z."""
    key = kind[0]
    if key in ("upper", "upper_offset"):
        return ("upper_offset", offset)
    if key in ("lower", "lower_offset"):
        return ("lower_offset", offset)
    if key == "const":
        return ("const", float(kind[1]) + offset)
    if key == "linear":
        _, xa, za, xb, zb = kind
        return ("linear", xa, za + offset, xb, zb + offset)
    raise ValueError(f"unknown z kind {kind}")


def _span_intervals(spec: WingSpec, counts: dict[str, int]) -> list[dict[str, Any]]:
    """Deterministic spanwise block intervals from root to tip farfield.

    Tip-farfield stations are geometrically clustered toward the tip
    (``y = b/2``) with a total expansion ratio chosen so the first cell next
    to ``wingTip`` has the same wall-normal target first-cell height as the
    airfoil surface strip.
    """
    n_span = counts["n_span"]
    n_tip = counts["n_tip_span"]
    b2 = spec.half_span_m
    tip_ext = spec.tip_farfield_chords * spec.chord_m
    wing_stations = [b2 * (i / n_span) for i in range(n_span + 1)]
    tip_first = wall_normal_layout(spec, counts)["first_cell_m"]
    if n_tip <= 1:
        tip_stations = [b2 + tip_ext]
    else:
        tip_ratio = _grading_for_first_cell(n_tip, tip_first, tip_ext)
        if abs(tip_ratio - 1.0) < 1e-12:
            tip_stations = [b2 + tip_ext * (j / n_tip) for j in range(1, n_tip + 1)]
        else:
            q_tip = tip_ratio ** (1.0 / (n_tip - 1))
            denom = q_tip ** n_tip - 1.0
            tip_stations = [
                b2 + tip_ext * (q_tip ** j - 1.0) / denom
                for j in range(1, n_tip + 1)
            ]
    intervals: list[dict[str, Any]] = []
    for i in range(n_span):
        intervals.append({
            "ya": wing_stations[i],
            "yb": wing_stations[i + 1],
            "wing": True,
            "root": i == 0,
            "tip_cap": False,
            "ymax": False,
        })
    for j in range(n_tip):
        ya = b2 if j == 0 else tip_stations[j - 1]
        intervals.append({
            "ya": ya,
            "yb": tip_stations[j],
            "wing": False,
            "root": False,
            "tip_cap": j == 0,
            "ymax": j == n_tip - 1,
        })
    return intervals


def build_block_mesh_dict(spec: WingSpec) -> str:
    """Render a complete OpenFOAM v2312 blockMeshDict for the half-wing."""
    counts = counts_for(spec)
    zc = _zone_counts(counts)
    c = spec.chord_m
    hh = spec.half_height_chords * c
    x_up = spec.x_upstream * c
    x_dn = spec.x_downstream * c
    x_le = SECTION_LE_FRACTION * c
    x_te = SECTION_TE_FRACTION * c
    zt_le = naca0012_thickness(x_le, c)
    zt_te = naca0012_thickness(x_te, c)
    w_up_far = 0.5 * c
    w_dn_far = 0.5 * c
    section_fracs = _section_x_fractions()

    def const(value: float) -> tuple[str, float]:
        return ("const", float(value))

    def linear(xa: float, za: float, xb: float, zb: float) -> tuple:
        return ("linear", xa, za, xb, zb)

    def z_of(kind: tuple, x: float) -> float:
        key = kind[0]
        if key == "const":
            return float(kind[1])
        if key == "linear":
            _, xa, za, xb, zb = kind
            if xb == xa:
                return za
            t = (x - xa) / (xb - xa)
            if t <= 0.0:
                return float(za)
            if t >= 1.0:
                return float(zb)
            return za + (zb - za) * t
        if key in ("upper", "upper_offset"):
            offset = float(kind[1]) if len(kind) > 1 else 0.0
            return naca0012_thickness(x, c) + offset
        if key in ("lower", "lower_offset"):
            offset = float(kind[1]) if len(kind) > 1 else 0.0
            return -naca0012_thickness(x, c) + offset
        raise ValueError(f"unknown z kind {kind}")

    def curve_points(kind: tuple, y: float) -> list[tuple[float, float, float]]:
        key = kind[0]
        if key in ("upper", "upper_offset"):
            sign = 1.0
            offset = float(kind[1]) if len(kind) > 1 else 0.0
        else:
            sign = -1.0
            offset = float(kind[1]) if len(kind) > 1 else 0.0
        return [
            (x * c, y, sign * naca0012_thickness(x * c, c) + offset)
            for x in section_fracs
        ]

    interval_list = _span_intervals(spec, counts)

    vertex_index: dict[tuple[float, float, float], int] = {}
    vertices: list[tuple[float, float, float]] = []

    def add_vertex(x: float, y: float, z: float) -> int:
        key = (x, y, z)
        if key not in vertex_index:
            vertex_index[key] = len(vertices)
            vertices.append(key)
        return vertex_index[key]

    hex_entries: list[tuple[int, ...]] = []
    block_counts: list[tuple[int, int, int]] = []
    block_gradings: list[tuple[float, float, float]] = []
    all_edges: list[str] = []
    seen_edge_pairs: set[tuple[int, int]] = set()
    patch_faces: dict[str, list[tuple[int, ...]]] = {}

    def add_spline_edge(va: int, vb: int, kind: tuple, y: float) -> None:
        key = tuple(sorted((va, vb)))
        if key in seen_edge_pairs:
            return
        seen_edge_pairs.add(key)
        pts = " ".join(_vertex_str(p) for p in curve_points(kind, y))
        all_edges.append(f"spline {va} {vb}\n({pts})")

    def add_block(
        x0: float,
        x1: float,
        zb: tuple,
        zt: tuple,
        ya: float,
        yb: float,
        nx: int,
        nz: int,
        patches: dict[str, tuple[str, ...]],
        grading: tuple[float, float, float],
    ) -> None:
        verts = [
            add_vertex(x0, ya, z_of(zb, x0)),
            add_vertex(x1, ya, z_of(zb, x1)),
            add_vertex(x1, yb, z_of(zb, x1)),
            add_vertex(x0, yb, z_of(zb, x0)),
            add_vertex(x0, ya, z_of(zt, x0)),
            add_vertex(x1, ya, z_of(zt, x1)),
            add_vertex(x1, yb, z_of(zt, x1)),
            add_vertex(x0, yb, z_of(zt, x0)),
        ]
        hex_entries.append(tuple(verts))
        block_counts.append((nx, 1, nz))
        block_gradings.append(grading)

        edge_specs = (
            (zb, verts[0], verts[1], ya),
            (zb, verts[3], verts[2], yb),
            (zt, verts[4], verts[5], ya),
            (zt, verts[7], verts[6], yb),
        )
        for kind, va, vb, y in edge_specs:
            if kind[0] in ("upper", "lower", "upper_offset", "lower_offset"):
                add_spline_edge(va, vb, kind, y)

        face_vertices = {
            "bottom": (verts[0], verts[3], verts[2], verts[1]),
            "top": (verts[4], verts[5], verts[6], verts[7]),
            "left": (verts[0], verts[4], verts[7], verts[3]),
            "right": (verts[1], verts[2], verts[6], verts[5]),
            "front": (verts[0], verts[1], verts[5], verts[4]),
            "back": (verts[3], verts[7], verts[6], verts[2]),
        }
        for face_name, fverts in face_vertices.items():
            for patch in patches.get(face_name, ()):
                patch_faces.setdefault(patch, []).append(fverts)

    wlayout = wall_normal_layout(spec, counts)
    n_wall = int(wlayout["n_layers"])
    n_outer = int(wlayout["n_outer"])
    g_wall = float(wlayout["grading"])
    g_outer = float(wlayout["outer_grading"])
    delta = float(wlayout["layer_thickness_m"])
    g_up_inner = (1.0, 1.0, g_wall)
    g_low_inner = (1.0, 1.0, 1.0 / g_wall)
    g_up_outer = (1.0, 1.0, g_outer)
    g_low_outer = (1.0, 1.0, 1.0 / g_outer)
    g_mid = (1.0, 1.0, 1.0)
    wall_first = float(wlayout["first_cell_m"])
    # Cluster the streamwise cells toward the blunt LE/TE closure faces so the
    # middle-block wall cells there get the same first-cell target as the
    # airfoil surface strips.
    gx_up = 1.0 / _grading_for_first_cell(
        zc["nx_up"], wall_first, max(x_le - x_up, 1e-9)
    )
    gx_dn = _grading_for_first_cell(
        zc["nx_down"], wall_first, max(x_dn - x_te, 1e-9)
    )
    g_up_inner_up = (gx_up, 1.0, g_wall)
    g_low_inner_up = (gx_up, 1.0, 1.0 / g_wall)
    g_up_outer_up = (gx_up, 1.0, g_outer)
    g_low_outer_up = (gx_up, 1.0, 1.0 / g_outer)
    g_mid_up = (gx_up, 1.0, 1.0)
    g_up_inner_dn = (gx_dn, 1.0, g_wall)
    g_low_inner_dn = (gx_dn, 1.0, 1.0 / g_wall)
    g_up_outer_dn = (gx_dn, 1.0, g_outer)
    g_low_outer_dn = (gx_dn, 1.0, 1.0 / g_outer)
    g_mid_dn = (gx_dn, 1.0, 1.0)

    for interval in interval_list:
        ya, yb = interval["ya"], interval["yb"]
        wing = interval["wing"]
        root = interval["root"]
        ymax = interval["ymax"]

        left_patch = "inlet" if wing else "farfield_inlet"
        right_patch = "outlet" if wing else "farfield_outlet"
        root_patch = ("root",) if root else ()
        back_base = ("farfield_back",) if ymax else ()
        back_surf = ("farfield_tip",) if ymax else ()
        wing_patch = ("wing",) if wing else ()

        # Upstream upper: wall strip (inner) + outer block.
        zb_up = linear(x_up, w_up_far, x_le, zt_le)
        zb_up_int = _offset_kind(zb_up, +delta)
        add_block(
            x_up, x_le, zb_up, zb_up_int, ya, yb,
            zc["nx_up"], n_wall,
            {"left": (left_patch,), "front": root_patch, "back": back_base},
            g_up_inner_up,
        )
        add_block(
            x_up, x_le, zb_up_int, const(hh), ya, yb,
            zc["nx_up"], n_outer,
            {"top": ("farfield_top",), "left": (left_patch,),
             "front": root_patch, "back": back_base},
            g_up_outer_up,
        )
        add_block(
            x_up, x_le,
            linear(x_up, -w_up_far, x_le, -zt_le),
            linear(x_up, w_up_far, x_le, zt_le), ya, yb,
            zc["nx_up"], zc["nz_mid"],
            {"left": (left_patch,), "right": wing_patch,
             "front": root_patch, "back": back_base},
            g_mid_up,
        )
        # Upstream lower: outer block + wall strip (inner).
        zt_lo_up = linear(x_up, -w_up_far, x_le, -zt_le)
        zt_lo_up_int = _offset_kind(zt_lo_up, -delta)
        add_block(
            x_up, x_le, const(-hh), zt_lo_up_int, ya, yb,
            zc["nx_up"], n_outer,
            {"bottom": ("farfield_bottom",), "left": (left_patch,),
             "front": root_patch, "back": back_base},
            g_low_outer_up,
        )
        add_block(
            x_up, x_le, zt_lo_up_int, zt_lo_up, ya, yb,
            zc["nx_up"], n_wall,
            {"left": (left_patch,), "front": root_patch, "back": back_base},
            g_low_inner_up,
        )

        # Surface upper: wall strip + outer block.
        zb_su = ("upper",)
        zb_su_int = _offset_kind(zb_su, +delta)
        add_block(
            x_le, x_te, zb_su, zb_su_int, ya, yb,
            zc["nx_surface"], n_wall,
            {"bottom": wing_patch, "front": root_patch, "back": back_surf},
            g_up_inner,
        )
        add_block(
            x_le, x_te, zb_su_int, const(hh), ya, yb,
            zc["nx_surface"], n_outer,
            {"top": ("farfield_top",), "front": root_patch, "back": back_surf},
            g_up_outer,
        )
        # Surface lower: outer block + wall strip.
        zt_sl = ("lower",)
        zt_sl_int = _offset_kind(zt_sl, -delta)
        add_block(
            x_le, x_te, const(-hh), zt_sl_int, ya, yb,
            zc["nx_surface"], n_outer,
            {"bottom": ("farfield_bottom",), "front": root_patch, "back": back_surf},
            g_low_outer,
        )
        add_block(
            x_le, x_te, zt_sl_int, zt_sl, ya, yb,
            zc["nx_surface"], n_wall,
            {"top": wing_patch, "front": root_patch, "back": back_surf},
            g_low_inner,
        )
        if not wing:
            add_block(
                x_le, x_te, ("lower",), ("upper",), ya, yb,
                zc["nx_surface"], zc["nz_mid"],
                {"front": (("wingTip",) if interval["tip_cap"] else ()),
                 "back": back_surf},
                g_mid,
            )

        # Downstream upper: wall strip + outer block.
        zb_dn = linear(x_te, zt_te, x_dn, w_dn_far)
        zb_dn_int = _offset_kind(zb_dn, +delta)
        add_block(
            x_te, x_dn, zb_dn, zb_dn_int, ya, yb,
            zc["nx_down"], n_wall,
            {"right": (right_patch,), "front": root_patch, "back": back_base},
            g_up_inner_dn,
        )
        add_block(
            x_te, x_dn, zb_dn_int, const(hh), ya, yb,
            zc["nx_down"], n_outer,
            {"top": ("farfield_top",), "right": (right_patch,),
             "front": root_patch, "back": back_base},
            g_up_outer_dn,
        )
        add_block(
            x_te, x_dn,
            linear(x_te, -zt_te, x_dn, -w_dn_far),
            linear(x_te, zt_te, x_dn, w_dn_far), ya, yb,
            zc["nx_down"], zc["nz_mid"],
            {"left": wing_patch, "right": (right_patch,),
             "front": root_patch, "back": back_base},
            g_mid_dn,
        )
        # Downstream lower: outer block + wall strip.
        zt_lo_dn = linear(x_te, -zt_te, x_dn, -w_dn_far)
        zt_lo_dn_int = _offset_kind(zt_lo_dn, -delta)
        add_block(
            x_te, x_dn, const(-hh), zt_lo_dn_int, ya, yb,
            zc["nx_down"], n_outer,
            {"bottom": ("farfield_bottom",), "right": (right_patch,),
             "front": root_patch, "back": back_base},
            g_low_outer_dn,
        )
        add_block(
            x_te, x_dn, zt_lo_dn_int, zt_lo_dn, ya, yb,
            zc["nx_down"], n_wall,
            {"right": (right_patch,), "front": root_patch, "back": back_base},
            g_low_inner_dn,
        )

    lines: list[str] = [
        "FoamFile",
        "{",
        "    version     2.0;",
        "    format      ascii;",
        "    class       dictionary;",
        "    object      blockMeshDict;",
        "}",
        "",
        "scale 1;",
        "",
        "vertices",
        "(",
    ]
    for v in vertices:
        lines.append("    " + _vertex_str(v))
    lines.append(");")
    lines.append("")
    lines.append("blocks")
    lines.append("(")
    for entry, (nx, ny, nz), (gx, gy, gz) in zip(
        hex_entries, block_counts, block_gradings
    ):
        vidx = " ".join(str(i) for i in entry)
        lines.append(
            f"    hex ({vidx}) ({nx} {ny} {nz}) "
            f"simpleGrading ({_f(gx)} {_f(gy)} {_f(gz)})"
        )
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
    for patch in PATCH_ORDER:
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
    lines.append("mergePatchPairs")
    lines.append("(")
    lines.append(");")
    lines.append("")
    return "\n".join(lines) + "\n"


def counts_for(spec: WingSpec) -> dict[str, int]:
    return spec.counts(spec.level)


def _estimated_cells(spec: WingSpec, counts: dict[str, int]) -> int:
    """Exact blockMesh cell count for the generated H-grid topology."""
    zc = _zone_counts(counts)
    wing_interval = (
        (zc["nx_up"] + zc["nx_down"])
        * (zc["nz_upper"] + zc["nz_mid"] + zc["nz_lower"])
        + zc["nx_surface"] * (zc["nz_upper"] + zc["nz_lower"])
    )
    tip_interval = wing_interval + zc["nx_surface"] * zc["nz_mid"]
    return counts["n_span"] * wing_interval + counts["n_tip_span"] * tip_interval


def manifest(spec: WingSpec, mesh_text: str, out_dir: Path) -> dict[str, Any]:
    """Build a deterministic evidence manifest for a generated mesh."""
    counts = counts_for(spec)
    total_cells = _estimated_cells(spec, counts)
    wlayout = wall_normal_layout(spec, counts)
    # Representative cell size from domain volume / total cells (analytic h).
    volume = (
        (spec.x_downstream - spec.x_upstream) * spec.chord_m
        * (spec.half_span_m + spec.tip_farfield_chords * spec.chord_m)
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
        "topology": "half-wing conformal H-grid with wall-strip split (14 wing / 15 tip blocks per span interval)",
        "wall_normal_grading": {
            "enabled": True,
            "target_yplus": spec.target_yplus,
            "grading": spec.wall_grading,
            "wall_layers": wlayout["n_layers"],
            "outer_cells": wlayout["n_outer"],
            "outer_grading": wlayout["outer_grading"],
            "first_cell_m": wlayout["first_cell_m"],
            "layer_thickness_m": wlayout["layer_thickness_m"],
            "basis": wlayout["basis"],
        },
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
    pFinal  { solver GAMG; tolerance 1e-6; relTol 0; smoother GaussSeidel; }
    "(U|k|omega)"
    {
        solver smoothSolver;
        smoother symGaussSeidel;
        tolerance 1e-5;
        relTol 0.1;
    }
    "(U|k|omega)Final"
    {
        solver smoothSolver;
        smoother symGaussSeidel;
        tolerance 1e-5;
        relTol 0;
    }
}

SIMPLE    { nNonOrthogonalCorrectors 1; consistent yes; }

relaxationFactors
{
    fields
    {
        p               0.3;
    }
    equations
    {
        U               0.7;
        k               0.7;
        omega           0.7;
    }
}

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
    man["wall_normal_grading"] = dict(man.get("wall_normal_grading") or {})
    man["wall_normal_grading"]["enabled"] = True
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
    parser.add_argument(
        "--wall-grading", type=float, default=DEFAULT_WALL_GRADING,
        help="Wall-strip cell-to-cell growth ratio (default 1.2).",
    )
    parser.add_argument(
        "--wall-layers", type=int, default=DEFAULT_WALL_LAYERS,
        help="Base wall-strip cell count at level 1 (default 4).",
    )
    parser.add_argument(
        "--target-yplus", type=float, default=DEFAULT_TARGET_YPLUS,
        help="Flat-plate y+ target used to size the first wall cell (default 200).",
    )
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
        wall_grading=args.wall_grading,
        wall_layers=args.wall_layers,
        target_yplus=args.target_yplus,
    )
    out = Path(args.out)
    man = write_case(out, spec)
    print(json.dumps(man, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
