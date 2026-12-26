"""Structured 2D NACA 0012 C-grid builder for GCI verification.

Uses the standard body-fitted NACA 0012 C-grid block topology from the OpenFOAM
v2312 aerofoilNACA0012 tutorial (blockMesh projections + extrudeMesh one empty
layer), scaled so the section chord is 1 m and the free-stream velocity gives the
same Reynolds number as the study brief. This is a 2D infinite-span verification
of the section discretization; it does not include 3D wing-tip effects.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from hydrofoil_study import (
    normalize_spec,
    render_naca0012_stl,
    water_density,
    water_kinematic_viscosity,
)

STRUCTURED_LEVELS: dict[int, dict[str, int]] = {
    1: {"z": 40, "xu": 15, "xm": 15, "xd": 20},
    2: {"z": 64, "xu": 24, "xm": 24, "xd": 32},
    3: {"z": 100, "xu": 38, "xm": 38, "xd": 50},
}
STRUCTURED_CELLS = {1: 4000, 2: 10240, 3: 25200}
CHORD_2D = 1.0
SPAN_THICKNESS_2D = 0.1
TEMPLATE_DIR = Path(__file__).with_name("cases") / "naca0012-2d"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _fields(u_inf: float, alpha_deg: float, k: float, omega: float) -> dict[str, str]:
    alpha = math.radians(alpha_deg)
    ux, uz = u_inf * math.cos(alpha), u_inf * math.sin(alpha)
    return {
        "U": f'''FoamFile {{ version 2.0; format ascii; class volVectorField; object U; }}
dimensions [0 1 -1 0 0 0 0];
internalField uniform ({ux:.8g} 0 {uz:.8g});
boundaryField {{
    freestream {{ type freestreamVelocity; freestreamValue uniform ({ux:.8g} 0 {uz:.8g}); value uniform ({ux:.8g} 0 {uz:.8g}); }}
    wall {{ type noSlip; }}
    #includeEtc "caseDicts/setConstraintTypes"
}}
''',
        "p": '''FoamFile { version 2.0; format ascii; class volScalarField; object p; }
dimensions [0 2 -2 0 0 0 0];
internalField uniform 0;
boundaryField {
    freestream { type freestreamPressure; freestreamValue uniform 0; value uniform 0; }
    wall { type zeroGradient; }
    #includeEtc "caseDicts/setConstraintTypes"
}
''',
        "k": f'''FoamFile {{ version 2.0; format ascii; class volScalarField; object k; }}
dimensions [0 2 -2 0 0 0 0];
internalField uniform {k:.8g};
boundaryField {{
    freestream {{ type inletOutlet; inletValue uniform {k:.8g}; value uniform {k:.8g}; }}
    wall {{ type kqRWallFunction; value uniform {k:.8g}; }}
    #includeEtc "caseDicts/setConstraintTypes"
}}
''',
        "omega": f'''FoamFile {{ version 2.0; format ascii; class volScalarField; object omega; }}
dimensions [0 0 -1 0 0 0 0];
internalField uniform {omega:.8g};
boundaryField {{
    freestream {{ type inletOutlet; inletValue uniform {omega:.8g}; value uniform {omega:.8g}; }}
    wall {{ type omegaWallFunction; value uniform {omega:.8g}; }}
    #includeEtc "caseDicts/setConstraintTypes"
}}
''',
        "nut": '''FoamFile { version 2.0; format ascii; class volScalarField; object nut; }
dimensions [0 2 -1 0 0 0 0];
internalField uniform 0;
boundaryField {
    freestream { type calculated; value uniform 0; }
    wall { type nutUSpaldingWallFunction; value uniform 0; }
    #includeEtc "caseDicts/setConstraintTypes"
}
''',
    }


def _system_dicts(u_inf: float, rho: float, alpha_deg: float, iterations: int) -> dict[str, str]:
    alpha = math.radians(alpha_deg)
    cos_a, sin_a = math.cos(alpha), math.sin(alpha)
    return {
        "fvSchemes": '''FoamFile { version 2.0; format ascii; class dictionary; object fvSchemes; }
ddtSchemes { default steadyState; }
gradSchemes { default Gauss linear; grad(U) cellLimited Gauss linear 1; }
divSchemes { default none; div(phi,U) bounded Gauss linearUpwind grad(U); turbulence bounded Gauss limitedLinear 1; div(phi,k) $turbulence; div(phi,omega) $turbulence; div((nuEff*dev2(T(grad(U))))) Gauss linear; }
laplacianSchemes { default Gauss linear corrected; }
interpolationSchemes { default linear; }
snGradSchemes { default corrected; }
wallDist { method meshWave; }
''',
        "fvSolution": '''FoamFile { version 2.0; format ascii; class dictionary; object fvSolution; }
solvers { p { solver GAMG; tolerance 1e-6; relTol 0.1; smoother GaussSeidel; } "(U|k|epsilon|omega)" { solver smoothSolver; smoother symGaussSeidel; tolerance 1e-5; relTol 0.1; } }
SIMPLE { nNonOrthogonalCorrectors 1; consistent yes; }
relaxationFactors { equations { U 0.7; ".*" 0.7; } }
''',
        "controlDict": f'''FoamFile {{ version 2.0; format ascii; class dictionary; object controlDict; }}
application simpleFoam;
startFrom startTime; startTime 0; stopAt endTime; endTime {iterations};
deltaT 1; writeControl timeStep; writeInterval {iterations}; purgeWrite 0; writeFormat ascii; writePrecision 8; writeCompression off;
timeFormat general; timePrecision 6; runTimeModifiable true;
functions {{
    forces {{ type forces; libs ("libforces.so"); patches (aerofoil); rho rhoInf; rhoInf {rho:.6g}; CofR (0.25 0 0); writeControl timeStep; writeInterval 1; }}
    forceCoeffs {{ type forceCoeffs; libs ("libforces.so"); patches (aerofoil); rho rhoInf; rhoInf {rho:.6g}; liftDir ({-sin_a:.8g} 0 {cos_a:.8g}); dragDir ({cos_a:.8g} 0 {sin_a:.8g}); CofR (0.25 0 0); pitchAxis (0 1 0); magUInf {u_inf:.8g}; lRef {CHORD_2D}; Aref {CHORD_2D * SPAN_THICKNESS_2D:.8g}; writeControl timeStep; writeInterval 1; }}
}}
''',
        "extrudeMeshDict": '''FoamFile { version 2.0; format ascii; class dictionary; object extrudeMeshDict; }
constructFrom patch;
sourceCase "<case>";
sourcePatches (back);
exposedPatchName front;
extrudeModel linearDirection;
direction (0 -1 0);
thickness 0.1;
flipNormals false;
mergeFaces false;
''',
    }


def build_structured_case(
    dest: Path,
    values: dict[str, Any],
    *,
    level: int = 2,
    iterations: int = 1200,
) -> dict[str, Any]:
    spec = normalize_spec(values)
    if level not in STRUCTURED_LEVELS:
        raise ValueError("structured level must be 1, 2, or 3")
    if iterations < 100 or iterations > 4000:
        raise ValueError("structured iterations must be between 100 and 4000")
    blocks = STRUCTURED_LEVELS[level]
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=False)
    template_block = (TEMPLATE_DIR / "system" / "blockMeshDict").read_text(encoding="utf-8")
    for old, new in (
        ("zCells  80;", f"zCells  {blocks['z']};"),
        ("xUCells 30;", f"xUCells {blocks['xu']};"),
        ("xMCells 30;", f"xMCells {blocks['xm']};"),
        ("xDCells 40;", f"xDCells {blocks['xd']};"),
    ):
        template_block = template_block.replace(old, new)
    _write(dest / "system" / "blockMeshDict", template_block)
    _write(dest / "constant" / "geometry" / "NACA0012.stl", render_naca0012_stl(1.0, 1.0, 0.0))

    rho = water_density(spec["water_temp_c"], spec["salinity_psu"])
    nu = water_kinematic_viscosity(spec["water_temp_c"], rho)
    u_inf = spec["speed_ms"] * spec["chord_m"] / CHORD_2D
    reynolds = u_inf * CHORD_2D / nu
    k = 1.5 * (0.05 * u_inf) ** 2
    omega = math.sqrt(k) / (0.09 ** 0.25 * 0.07 * CHORD_2D)
    for name, text in _fields(u_inf, spec["aoa_deg"], k, omega).items():
        _write(dest / "0" / name, text)
    _write(dest / "constant" / "transportProperties", f'''FoamFile {{ version 2.0; format ascii; class dictionary; object transportProperties; }}
transportModel Newtonian;
nu nu [0 2 -1 0 0 0 0] {nu:.8g};
''')
    _write(dest / "constant" / "turbulenceProperties", '''FoamFile { version 2.0; format ascii; class dictionary; object turbulenceProperties; }
simulationType RAS;
RAS { RASModel kOmegaSST; turbulence on; printCoeffs on; }
''')
    for name, text in _system_dicts(u_inf, rho, spec["aoa_deg"], iterations).items():
        _write(dest / "system" / name, text)
    return {
        "mode": "structured2d",
        "spec": spec,
        "level": level,
        "blocks": blocks,
        "iterations": iterations,
        "verification_chord_m": CHORD_2D,
        "verification_speed_ms": u_inf,
        "reynolds": reynolds,
        "rho_kg_m3": rho,
        "nu_m2_s": nu,
        "k": k,
        "omega": omega,
        "angle_of_attack_deg": spec["aoa_deg"],
        "span_thickness_m": SPAN_THICKNESS_2D,
        "noted": "2D infinite-span section at matched Reynolds number; no wing-tip effects",
    }
