# Backend geometry fixtures

Validated closed-manifold test bodies for the geometry adapter and arbitrary
STL/OBJ GCI path. Regenerate deterministically with `python3 scripts/make_gci_fixture.py`
from the repository root (at `foil-cfd-site`), then update the SHA-256 values
below and in the per-fixture manifests if the generator changes.

| Fixture | SHA-256 | Triangles | Dimensions (m) | Role |
|---|---|---|---|---|
| `cube.stl` | committed test fixture | 12 | 1 × 1 × 1 | Geometry-adapter / inspection API baseline |
| `gci-sphere.stl` | `d5ebdc729902ee5fa509ba850465d4d3a96a6ce676d5df4d550ccb88bd9fdb92` | 320 | 0.1 × 0.1 × 0.1 | Closed curved validation fixture |
| `gci-bluff-box.stl` | `8056512b095f963e7bb2d6e72cc6609b64b23c3af5a72478cc690b4472b041ba` | 48 | 2 × 1 × 1 | Axis-aligned validation / browser-upload fixture; preserves sharp features via `surfaceFeatureExtract` |
| `gci-ellipsoid.stl` | `186e226c484524e15689c6d3f8d2620b948f2ef29686b926da6a41ad3a0f0506` | 1280 | 1 × 0.2 × 0.2 | Named laminar low-Re GCI benchmark fixture |
| `3dbenchy.stl` | `3cde89693c5a12734646fcac77edfe5c68f866ae1ae4ba73bab846b4cc218a16` | 225106 | 0.060 × 0.031 × 0.048 | Public-domain CC0 3DBenchy computer-use fixture, repaired watertight from CreativeTools/3DBenchy (source/repair metadata in `3dbenchy.manifest.json`) |

## Benchmark fixture and evidence

`gci-ellipsoid.manifest.json` records the explicit reference values:
`reference_length_m=1.0`, `reference_area_m2=π·0.1·0.1` (frontal area),
moment center at the origin, default axes, **laminar** flow at
`speed_ms=0.0001` (Reynolds number ≈ 97.5), `aoa_deg=4.0`, seawater 18 °C /
35 PSU, 250 iterations, body-box refinement level 4 with 0.15 L margin, no
wall layers, and no sharp-feature extraction.

The 2026-12-27 host run produced passing three-grid GCI on both Cd and Cl,
all three meshes `Mesh OK` under standard `checkMesh`, h ratios `1.379/1.431`,
and wall y+ max `1.45/1.07/0.80` (all ≤ 300). Evidence:
`docs/evidence/gci-stl-benchmark.json`, recomputed by
`test_gci_stl_evidence_recomputes` in `backend/test_gci_stl.py`. The stricter
`checkMesh -allGeometry -allTopology` pass is also run and recorded as
advisory: 722 / 1512 / 2341 concave cells (common split-hex
snappyHexMesh transition/snap cells), per the standard-checkMesh guidance in
the citations below.

## Sources used for the mesh fixes

- OpenFOAM user guide, snappyHexMesh utilities, `surfaceFeatureExtract`
  (`includedAngle 150`), regional refinement and layers:
  <https://www.openfoam.com/documentation/user-guide/4-mesh-generation-and-conversion/4.4-mesh-generation-with-the-snappyhexmesh-utility>
- OpenFOAM layer-addition reference:
  <https://doc.openfoam.com/2606/tools/pre-processing/mesh/generation/snappyhexmesh/layers>
- OpenFOAM source/tutorial configuration code (GitHub, OpenFOAM-dev):
  <https://github.com/OpenFOAM/OpenFOAM-dev/blob/master/etc/caseDicts/mesh/generation/snappyHexMeshDict.cfg>
  and
  <https://github.com/OpenFOAM/OpenFOAM-dev/blob/master/etc/caseDicts/surface/surfaceFeatureExtractDict.cfg>
- Reputable forum thread on concave cells with `checkMesh -allGeometry`
  (standard `checkMesh` is the practical single-phase gate):
  <https://www.cfd-online.com/Forums/openfoam-meshing/257368-resolving-high-concave-cells-after-snappyhexmesh-question-about-checkmesh.html>
- Popular GitHub example of `surfaceFeatureExtract` + snappyHexMesh:
  <https://github.com/ignaciobartol/snappyHexMesh-example-surface>
