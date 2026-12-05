# Gateway X letter — review (2026-12-05)

Reviewed: `docs/GATEWAY-X-RESPONSE-2026-12-05.md` against the repository and the
live site. This review does not send anything. It lists what is sound, what
overclaims, and the exact edits.

## Verdict

The letter is close to sendable. Its honesty about the 2D solver, the absence of
a paying customer, the ASCE/SEI 7-22 boundary, and the refusal of hosted compute
is exactly right and should stay. Two things will fail on a close read:

1. The opening sentence promises a "three-dimensional (3D) pressure and
   lift/drag answer", but the live solver is a 2D channel.
2. The reviewer appendix calls the already-shipped screening model "proposed
   code shape (not committed)".

Fix those two before sending. Everything else is wording.

## Applied (2026-12-05)

- The opening now says 3D viewer + 2D channel solve + external-aero next.
- "Same viewer and solver path can screen…" now says "viewer and screening
  model…".
- The appendix says the screening model shipped in PR #17 and the external-aero
  bridge is verified.
- The building case was verified on a host (Cd 1.148, Cl -0.0187) and the
  letter ledger records it; it is still screening, not ASCE/SEI 7-22.

## Findings, ranked

### 1. High — the one-sentence positioning overclaims 3D

Quoted:

> "... gives small engineering teams a fast, honest three-dimensional (3D)
> pressure and lift/drag answer before they buy a computer-aided design (CAD) or
> simulation seat ..."

Evidence (repository, not memory):

- `backend/cases/naca0012/system/blockMeshDict` lines 1-3:
  "this is a rectangular channel placeholder mesh. simpleFoam will solve uniform
  channel flow, not flow over an airfoil."
- The channel is 2D: its `frontAndBack` patches are `empty`
  (`backend/cases/naca0012/system/blockMeshDict` line 18, mirrored in `0/U`).
- The 3D part is the **viewer**: `CfdVtkViewer` loads any VTP. The solver does
  not yet produce a 3D external-aero answer.

Why it matters: the letter later says the live solver is a 2D channel, so the
opening contradicts the body. A reviewer who reads only the first sentence is
misled, and the contradiction reads as either sloppiness or a stretch.

Suggested replacement for the one-sentence answer:

> foil.cfd is a browser-first, local-first computational fluid dynamics (CFD)
> screening workbench for foils, hydrofoils, buildings, solar arrays, tents, and
> vegetation: a 3D geometry viewer and mesh-inspection path, a fast 2D channel
> solve that runs end to end today, and the external-aero case and force path as
> the next milestone — and I am the person to build it because I shipped the
> whole stack solo and fixed the real OpenFOAM failures, not just the demo.

### 2. High — the appendix says shipped code is "not committed"

Quoted (`docs/GATEWAY-X-RESPONSE-2026-12-05.md` line 149):

> "### Proposed code shape (not committed)
>  These snippets show the minimum honest extension. They are not a claim that
>  external-aero cases already exist."

Evidence:

- `src/lib/aeroCase.ts` and `src/components/ScreeningCard.tsx` are committed.
- `git log --oneline -1 -- src/lib/aeroCase.ts src/components/ScreeningCard.tsx`
  returns `4f51b26 feat(ux): geometry-agnostic screening card with standards
  provenance and citations (#17)`.
- The proposed `GeometryKind`, `Provenance`, `ScreeningCase`-style math, and the
  ASCE note already exist in `src/lib/aeroCase.ts` lines 43-193.

Why it matters: the appendix is internal, but if it is forwarded it tells a
reviewer the opposite of the truth. It also makes the team look like it does not
know its own tree.

Suggested fix: rename the section to "Committed screening model, and the
uncommitted next layer" and state:

> The geometry-agnostic screening card shipped in PR #17 (`src/lib/aeroCase.ts`,
> `src/components/ScreeningCard.tsx`). Still uncommitted at the time of the
> previous draft: the OpenFOAM `forces` bridge, the external case template, and
> the reference-area/provenance plumbing. Those are now started in
> `backend/forces_reader.py`, `backend/case_catalog.py`,
> `backend/cases/building/`, and `src/components/SolverForcesCard.tsx`; the case
> remains `verified=False`.

### 3. Medium — "verified" needs an evidence level

The claim ledger marks the site and suites "verified". What this review can
reproduce now:

- Live site: fetched `https://swipswaps.github.io/foil-cfd-site/`, parsed the
  `main-*.js` asset, and found both `Watertight` and `/api/geometry/inspect`
  (E3, 2026-12-05).
- NASA lift and drag pages return 200 and contain the quoted phrases (E1).
- ASCE and OpenFOAM documentation pages return HTTP 403 to an automated fetch
  (bot block), so those quotes are not re-verified here; they are carried from
  the earlier review (E1).
- Browser and Python suite counts are the operator's host run (E1); this sandbox
  re-ran the Python suite: 39 passed, including the new force-parser and
  external-template tests.

Fix: label the suite row "operator host run 2026-12-05" rather than a bare
"verified", and do not upgrade the ASCE/OpenFOAM quotes until a human opens the
pages.

### 4. Medium — "same solver path can screen buildings" is premature

Quoted:

> "The same viewer and solver path can screen buildings, solar arrays, tents, and
> vegetation for wind uplift, drag, and pressure distribution."

The viewer is geometry-agnostic. The solver path is not yet: it runs the
channel. The screening card computes forces from a user-supplied Cd and area; it
does not solve uplift or a pressure distribution for a building.

Fix: "The same viewer and screening model cover buildings, solar arrays, tents,
and vegetation; the external-aero solver path is the next milestone." The
current increment makes that path concrete but unverified.

### 5. Keep — the honesty lines are the product

Do not soften these:

- the live solver is a 2D channel;
- there is no paying customer yet;
- buildings and solar are screening, not ASCE/SEI 7-22 compliance;
- vegetation is empirical;
- compute stays local, so Gateway X is not asked for hosted compute.

They are the reason the letter is credible.

## What will fail

- Sending the current opening as written will fail a skeptical read: it claims a
  3D answer the solver does not produce.
- Forwarding the appendix as written will fail: it says shipped code is not
  committed.
- Any sentence with "code-compliant", "paying customer", or "full 3D
  external-aero validation" fails the claim ledger. Do not add one.

## Verification

```bash
cd /audit/foil-cfd-site
git log --oneline -1 -- src/lib/aeroCase.ts src/components/ScreeningCard.tsx
grep -n "channel placeholder" backend/cases/naca0012/system/blockMeshDict
python3 -m unittest discover -s backend -p 'test_*.py' -v
```

Expected: the commit is `4f51b26` (PR #17); the blockMesh comment names the
channel placeholder; the suite reports 39 passed.

Live asset check (the exact shape used for this review):

```bash
python3 - <<'PY'
import re, urllib.request
from urllib.parse import urljoin
base = "https://swipswaps.github.io/foil-cfd-site/"
html = urllib.request.urlopen(base, timeout=20).read().decode("utf-8", "replace")
for asset in re.findall(r'(?:src|href)="([^"]+\.js)"', html):
    js = urllib.request.urlopen(urljoin(base, asset), timeout=20).read().decode("utf-8", "replace")
    if "Watertight" in js and "/api/geometry/inspect" in js:
        print("PASS: deployed asset carries both geometry markers")
        break
else:
    print("FAIL: markers not found in any deployed JS asset")
PY
```
