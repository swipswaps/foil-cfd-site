# Gateway X response — draft for review (2026-12-05)

This file has two parts. **Part 1 is the email to send.** **Part 2 is a reviewer appendix** with the claim ledger, standards citations, and the proposed code shape. Do not send Part 2.

## Reviewer notes (do not send)

Status update since the previous draft: PR #19 is merged at `707e352` (verified external case + solver forces), PR #18 is merged, the stereolithography (STL) and Wavefront object (OBJ) geometry check is live, the Python suite is 39 passed on the host, and a first external-aero case (flow over a closed building body) is verified at Cd 1.148 and Cl -0.0187. The GitHub Pages deploy of the merged UI is run `47553934347`, which is green; the live `CfdLab-BJnKIFNO.js` chunk contains `Solver forces` and `forceCoeffs`. That is screening evidence, not ASCE/SEI 7-22 compliance.

### In plain terms

This is a small, local-first engineering tool: it gives a fast screening answer, it is honest about what is only a preview, and it keeps the expensive solve on the customer’s computer. The business fits a seed round because it does not need a cloud data center to start.

### What will fail

- Sending the email with “code-compliant” language for buildings or solar will fail: American Society of Civil Engineers / Structural Engineering Institute (ASCE/SEI) 7-22 and a licensed engineer still govern those designs.
- Sending the email as if a paying customer already exists will fail: there is no customer contract yet.
- Treating one verified box case as full external-aero validation will fail: it is one geometry at one speed, not a general building or solar design.
- Asking Gateway X for hosted compute will fail: it conflicts with the capital-efficient, local-compute thesis.

---

## Part 1 — Email

**Subject: Re: foil.cfd**

Jesse,

Thanks for the nudge. One-sentence answer first, then the longer reply.

foil.cfd is a browser-first, local-first computational fluid dynamics (CFD) screening workbench for foils, hydrofoils, buildings, solar arrays, tents, and vegetation: a three-dimensional (3D) geometry viewer and mesh-inspection path, a fast 2D channel solve today, a first verified external-aero building case, and broader external geometry next — and I am the person to build it because I shipped the whole stack solo and fixed the real OpenFOAM failures, not just the demo.

### 1) What it does, who it is for, why me

foil.cfd starts with foils and hydrofoils, but the architecture is deliberately geometry-agnostic. The same viewer and screening model cover buildings, solar arrays, tents, and vegetation; the external-aero solver path is the next milestone. It is for small engineering teams, e-foil and racing-foil builders, marine designers, solar and construction planners, and university fluids groups that need a fast first answer before buying a CAD or simulation seat.

I built the whole path solo: the React, three.js, and Visualization Toolkit (VTK) interface; the FastAPI and OpenFOAM backend; Docker; continuous integration (CI); and secure remote access. I fixed the actual OpenFOAM case and solver failures, not just the demo. When the local backend is connected, the app also validates stereolithography (STL) and Wavefront OBJ exports for watertightness, scale, orientation, and volume before a file can become a case. That matters because a beautiful viewer over a leaking mesh is worse than no answer.

### 2) The problem and the insight

CFD is either expensive desktop software or a static demo that looks real but is not. The real problem is trust and time-to-first-answer: engineers cannot tell preview from solve, and they cannot tell a screening estimate from a code-compliant design. My insight is to make provenance a product feature: label the geometry and case honestly, keep the solve local and private, make jobs reproducible, and export the mesh, fields, and force tables instead of trapping results in a viewer.

The default live solver runs a bundled two-dimensional (2D) channel case end to end, and a first external-aero case — flow over a closed building body — is now verified, merged, and live at Cd 1.15 and Cl -0.019 for 10 m/s with a 2 m² reference area. Verified here means one closed building body at one speed, with the two OpenFOAM force files agreeing; it does not mean every building is validated. The next milestone is broader external geometry and validation. For buildings and rooftop solar, the output is screening evidence, not a replacement for American Society of Civil Engineers / Structural Engineering Institute (ASCE/SEI) 7-22 or a licensed engineer. For trees and foliage, it is an empirical sail-area and porosity model, not a building-code claim. I would rather say that than overclaim a full Reynolds-averaged Navier–Stokes (RANS) sweep.

### 3) Charging and reaching customers

The model is deliberately capital-efficient: the heavy compute stays on the customer’s machine, not our cloud. Free open-core browser screening plus a self-hosted Docker solver is the top of funnel. Paid revenue comes from private or managed deployments, a white-label configurator for foil, solar, and tent or awning brands, and engineering support for custom geometry and meshing, priced per seat or per project.

I would reach the first customers directly: marine and e-foil teams, solar installers, construction planners, tent and facade manufacturers, university fluids courses, and foil-shaping or CAD partners. The live site is the demo. The first revenue should come from one narrow design-shop use case, not a broad software-as-a-service (SaaS) launch.

### Where we are already on the same page

This is a seedstrappable business: one small round, a narrow niche, low capital expenditure, customer-funded growth, and founder control. Because the solver runs locally, the business does not carry a cloud graphics-processing-unit (GPU) cost base. The next layer I would build is AI-assisted setup and report writing on top of deterministic OpenFOAM, with a human reviewing the result.

To build solo without lowering the bar, I use an opencode, DeepSeek, and Jev Engineering Framework (JEF) harness that gates every change: preflight, lint, type check, dependency audit, source guard, bundle budget, browser end-to-end tests, mobile and accessibility checks, and the live solver path. It is leverage, not magic: it raises the floor and makes regressions visible before a customer sees them.

### The outstanding gaps — and how a partner closes them

There are two kinds of gaps, and I mean “outstanding” in both senses. The work still outstanding is technical and commercial: the live solver has one verified external case but needs broader external geometry, and there is no paying customer yet. The commitment still outstanding is capital and customer proof: one round to reach first revenue and then profitability.

The next 30 days are five design-shop interviews, one paid pilot, and one real geometry solve (the verified building case is the first). Gateway X’s customer introductions, pricing and go-to-market (GTM) feedback, and the Fellowship structure would bridge exactly those gaps faster than I can alone.

Where I would want help: customer introductions to foil, solar, and construction design shops; pricing and GTM feedback; and a read on whether this fits the Fellowship. Not hosted compute — keeping compute local is the point.

Happy to walk you through the live app and the gaps.

Jose

---

## Part 2 — Reviewer appendix (do not send)

### Claim ledger

| Claim in the email | Evidence | Status |
|---|---|---|
| The site is live | <https://swipswaps.github.io/foil-cfd-site/> returns the application shell; the fetched asset contains `Watertight` and `/api/geometry/inspect` | verified 2026-12-05 |
| PR #18 is merged | `main` is `065aa54c052f565c3e47c2c96c4877c731a35522`; merge message names PR #18 | verified |
| The host suites are green | 25 live-backend Playwright tests passed; 40 offline tests passed with 1 expected skip; the Python suite was re-run locally at 39 passed | operator host run 2026-12-05; Python re-run 2026-12-05 |
| STL and OBJ validation exists | `backend/geometry_adapter.py`, `backend/fixtures/cube.stl`, and the geometry-inspection endpoint | verified |
| Buildings and solar are screening, not code compliance | ASCE/SEI 7-22 is the governing loading standard; the app does not implement its load cases | verified boundary |
| Trees and foliage are empirical | Cullen (2002) treats wind load as a function of wind speed; species, sail area, and porosity still need measured inputs | verified boundary |
| No paying customer yet | No customer contract or payment evidence exists in the repository | honest gap |
| The default live solver case is 2D | `backend/main.py` copies `backend/cases/naca0012`; the default solve is still the channel case | honest gap |
| A first external-aero case is verified | job `e607a317` (endTime 300): Cd 1.147972, Cl -0.018732 at 10 m/s with a 2 m² reference area; `force.dat` and `coefficient.dat` agree to 6 decimals; evidence in `docs/evidence/external-case-building.json` | verified 2026-12-05; merged `707e352`; deploy `47553934347` green; live chunk `CfdLab-BJnKIFNO.js` |

### Primary-source citations and verbatim quotes

#### Lift and drag

National Aeronautics and Space Administration (NASA) Glenn Research Center, “Lift Equation”:

> “The lift equation states that lift L is equal to the lift coefficient Cl times the density rho (ρ) times half of the velocity V squared times the wing area A.”

<https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/lift-equation/>

NASA Glenn Research Center, “Drag Equation”:

> “The drag equation states that drag D is equal to the drag coefficient Cd times the density rho (ρ) times half of the velocity V squared times the reference area A.”

<https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/drag-equation/>

The same NASA page warns that the reference area is not universal:

> “In practice, drag coefficients are reported based on a wide variety of object areas.”

<https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/drag-equation/>

#### Building and solar wind loads

ASCE/SEI 7-22, *Minimum Design Loads and Associated Criteria for Buildings and Other Structures*, American Society of Civil Engineers, 2022. Print International Standard Book Number (ISBN) 978-0-7844-1578-8; PDF ISBN 978-0-7844-8349-7.

ASCE’s public page states:

> “ASCE 7 is the nationally adopted loading standard for general structural design. This standard prescribes design loads for all hazards including dead, live, soil, flood, tsunami, snow, rain, atmospheric ice, seismic, wind, and fire, as well as how to evaluate load combinations.”

<https://www.asce.org/publications-and-news/codes-and-standards/asce-sei-7-22>

Implication: a building or rooftop-solar result from foil.cfd must be labelled screening, not code-compliant.

#### OpenFOAM force integration

OpenFOAM Foundation, “forces” function object:

> “Default behaviour assumes that the case is compressible. For incompressible cases, i.e. solved using the kinematic pressure the rho entry can be used to set the free stream density:”

<https://doc.openfoam.com/2606/tools/post-processing/function-objects/forces/forces/>

#### Foil section data

Abbott and von Doenhoff, *Theory of Wing Sections, Including a Summary of Airfoil Data*, Dover, 1959. ISBN 978-0-486-60586-9.

The publisher description states:

> “Intended to be primarily a reference work for engineers and students, the book devotes over 300 pages to theoretical and experimental considerations.”

<https://store.doverpublications.com/products/9780486605869>

#### Tree and foliage wind

Cullen, S. (2002). “Trees and Wind: Wind Scales and Speeds.” *Arboriculture & Urban Forestry* 28(5). Digital Object Identifier (DOI) 10.48044/jauf.2002.036.

> “Wind load is a function of wind speed.”

https://doi.org/10.48044/jauf.2002.036

Implication: tree and foliage screening needs measured sail area, porosity, and species data; it is not an ASCE 7 building-load calculation.

### Code shape: shipped screening model, started external-aero extension

The geometry-agnostic screening model is not a proposal. It shipped in PR #17
(`src/lib/aeroCase.ts`, `src/components/ScreeningCard.tsx`). The OpenFOAM force
bridge and external case template are started but unverified
(`backend/forces_reader.py`, `backend/case_catalog.py`,
`backend/cases/building/`); the catalog keeps `verified=False` until a host run
is reviewed. The snippets below are reference, not a claim that external-aero
results already exist.

#### 1. Geometry-agnostic screening model

```ts
/**
 * Shipped in src/lib/aeroCase.ts (PR #17); shown for reference.
 * Citations verified 2026-12-05.
 *
 * NASA Glenn, "Lift Equation":
 *   "The lift equation states that lift L is equal to the lift coefficient Cl
 *    times the density rho (ρ) times half of the velocity V squared times the
 *    wing area A."
 *   https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/lift-equation/
 *
 * NASA Glenn, "Drag Equation":
 *   "The drag equation states that drag D is equal to the drag coefficient Cd
 *    times the density rho (ρ) times half of the velocity V squared times the
 *    reference area A."
 *   https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/drag-equation/
 *
 * The reference area is part of the answer, not an implementation detail:
 * NASA says, "In practice, drag coefficients are reported based on a wide
 * variety of object areas." The UI must show whether the area is wing
 * planform, frontal/projected area, panel area, or crown/sail area.
 */
export type GeometryKind =
  | 'foil'        // wing planform; lift is the primary output
  | 'hydrofoil'   // same geometry, water density; cavitation is separate
  | 'building'    // projected frontal area; ASCE 7-22 load cases
  | 'solar'       // panel area; rooftop or ground-mount rules
  | 'tent'        // projected fabric area; uplift and anchorage
  | 'vegetation'; // crown/sail area; empirical drag and porosity

/** A coefficient is an input, not a code-compliance result. */
export interface ScreeningCase {
  kind: GeometryKind;
  fluidDensityKgM3: number; // air ~1.225, seawater ~1025
  windSpeedMs: number;
  referenceAreaM2: number;
  liftCoefficient?: number; // absent where "lift" is ambiguous
  dragCoefficient: number;  // must document its reference area
}

export function dynamicPressurePa(rho: number, velocity: number): number {
  // q = 0.5 * rho * V^2, the dynamic-pressure term in both NASA equations.
  return 0.5 * rho * velocity * velocity;
}

export function screeningForces(c: ScreeningCase) {
  const q = dynamicPressurePa(c.fluidDensityKgM3, c.windSpeedMs);
  return {
    liftN: c.liftCoefficient === undefined
      ? null
      : c.liftCoefficient * q * c.referenceAreaM2,
    dragN: c.dragCoefficient * q * c.referenceAreaM2,
  };
}

/**
 * Buildings and rooftop solar are not "just another Cd".
 *
 * ASCE/SEI 7-22 (ISBN 978-0-7844-1578-8) states:
 *   "ASCE 7 is the nationally adopted loading standard for general structural
 *    design. This standard prescribes design loads for all hazards including
 *    dead, live, soil, flood, tsunami, snow, rain, atmospheric ice, seismic,
 *    wind, and fire, as well as how to evaluate load combinations."
 *   https://www.asce.org/publications-and-news/codes-and-standards/asce-sei-7-22
 *
 * Therefore building and solar cases must return provenance = 'screening',
 * and the UI must say "screening, not a code-compliant design".
 *
 * Vegetation is outside that standard. Cullen (2002), "Trees and Wind:
 * Wind Scales and Speeds", DOI 10.48044/jauf.2002.036, says:
 *   "Wind load is a function of wind speed."
 * Use measured sail area and porosity; do not imply ASCE 7 compliance.
 */
export type Provenance = 'preview' | 'screening' | 'solver' | 'code-compliant';
```

#### 2. OpenFOAM force integration

```text
// Started: backend/cases/building/system/controlDict (template, unverified).
//
// OpenFOAM's forces documentation says:
//   "Default behaviour assumes that the case is compressible. For
//    incompressible cases, i.e. solved using the kinematic pressure the rho
//    entry can be used to set the free stream density:"
//   https://doc.openfoam.com/2606/tools/post-processing/function-objects/forces/forces/
//
// This is the bridge from a solved pressure field to lift/drag numbers.
// Without it the UI can only show Cp and velocity, not force coefficients.

functions
{
    forces
    {
        type            forces;
        libs            ("libforces.so");
        patches         (body);      // STL-derived wall patch
        rho             rhoInf;
        rhoInf          1.225;       // air; use 1025 for seawater
        CofR            (0 0 0);     // centre of rotation for moments
        writeControl    timeStep;
        writeInterval   1;
    }
}
```

#### 3. Why the current Cp chart cannot be reused blindly

```ts
/**
 * The current src/lib/cp.ts and src/sections/CfdLab.tsx treat the surface as
 * an airfoil: x is the chord direction, points split into upper and lower
 * surfaces, and the chart is Cp versus x/c.
 *
 * That is correct for foils and hydrofoils. It is not correct for a building,
 * tent, or tree crown, where the useful output is a surface integral or a
 * force coefficient over a closed body.
 *
 * Abbott and von Doenhoff, Theory of Wing Sections (Dover, 1959),
 * ISBN 978-0-486-60586-9, is the reference for the section-data assumptions
 * that make the chordwise chart meaningful:
 *   "Intended to be primarily a reference work for engineers and students,
 *    the book devotes over 300 pages to theoretical and experimental
 *    considerations."
 *   https://store.doverpublications.com/products/9780486605869
 *
 * For bluff bodies, use the OpenFOAM forces output plus the case's documented
 * reference area. Do not relabel a chordwise Cp chart as a building wind load.
 */
```

### How this request is handled in JEF and foil.cfd

**In JEF (opencode, DeepSeek, and the JEF harness):**

- The request becomes a scoped change: update the one-sentence positioning, the letter, the root documentation and lab copy, the case model, the force model, the standards and provenance wording, and the tests.
- Preflight runs before spend; then lint, type check, dependency audit, source guard, build, bundle budget, Python tests, Playwright desktop/mobile/accessibility tests, and the same-origin tailnet test.
- The harness forces “measure before assert.” That is how the National Advisory Committee for Aeronautics (NACA)-versus-solved-data trust bug, the Plotly bundle-budget problem, and the removed `events` polyfill regression were caught.
- Direct pushes to protected `main` fail with the GitHub protected-branch code (GH006); the correct flow is branch, pull request, required checks, merge, then resync local `main`.

**In foil.cfd code:**

- `src/components/ModelUploader.tsx` already accepts stereolithography (STL), Wavefront object (OBJ), Graphics Library Transmission Format (glTF) and its binary form (GLB), Polygon File Format (PLY), Filmbox (FBX), COLLADA (DAE), 3D Manufacturing Format (3MF), and Virtual Reality Modeling Language (WRL); `src/lib/sceneVtp.ts` converts meshes to VTK PolyData (VTP). The viewer is already mostly geometry-agnostic.
- `src/components/CfdVtkViewer.tsx` loads any VTP with point fields, probes pressure, velocity, and temperature, and exports VTP, comma-separated values (CSV), and probe JSON.
- `src/lib/cp.ts` and `src/sections/CfdLab.tsx` are airfoil-specific: chordwise x/c and upper/lower splitting. They must not be reused for buildings, tents, or trees without a new force and provenance model.
- `backend/main.py` copies a case from `backend/cases/naca0012` for the default solve; the new `backend/cases/building/` adds `snappyHexMesh`, the `forces`/`forceCoeffs` objects, and `backend/forces_reader.py` parses both files. It is verified (`docs/evidence/external-case-building.json`); broader solar, tent, and vegetation cases remain.
- The UI already has `GeometryKind`, `Provenance`, `referenceArea`, the Screening card, and the Solver forces card. The remaining UI unit is a case selector and broader provenance wiring, not the force card.

### Verification

- Current product status: PR #19 merged at `707e352`; PR #18 at `065aa54`; the Pages deploy `47553934347` is green. The live `CfdLab-BJnKIFNO.js` chunk contains `Solver forces` and `forceCoeffs`; the main asset contains `Watertight` and `/api/geometry/inspect`.
- Host tests: the Python suite is 39 passed; the 25 live Playwright and 40 offline (1 expected skip) counts are the operator host run.
- One external-aero case is verified (Cd 1.148, Cl -0.0187). No paying customer and no code-compliance claim may appear in the send copy.

### Abbreviations

- 2D / 3D — two-dimensional / three-dimensional.
- API — Application Programming Interface.
- ASCE/SEI — American Society of Civil Engineers / Structural Engineering Institute.
- CAD — Computer-Aided Design.
- CFD — Computational Fluid Dynamics.
- CI — continuous integration.
- Cp — pressure coefficient.
- CSV — comma-separated values.
- glTF / GLB — Graphics Library Transmission Format / binary form.
- GTM — go-to-market.
- GPU — graphics processing unit.
- JEF — Jev Engineering Framework.
- OpenFOAM — Open Field Operation and Manipulation, the open-source CFD toolbox.
- PLY — Polygon File Format.
- PR — pull request.
- RANS — Reynolds-averaged Navier–Stokes.
- SaaS — software as a service.
- STL — stereolithography mesh file format.
- UI — user interface.
- VTP — VTK PolyData.
- VTK — Visualization Toolkit.
