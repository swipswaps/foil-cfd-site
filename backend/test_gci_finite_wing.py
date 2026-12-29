"""Tests for the deterministic half-wing blockMesh generator (finite-span 3D GCI).

These tests run without OpenFOAM: they validate the generated ``blockMeshDict``
structure, determinism, patch inventory, cell counts and refinement ratios.
The blockMesh/checkMesh acceptance gate runs on the OpenFOAM host (M0).
"""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import gci_finite_wing as gfw


def _load(dest: Path) -> str:
    return (dest / "system" / "blockMeshDict").read_text(encoding="utf-8")


def _balanced(text: str) -> bool:
    """Crude check that parentheses and braces are balanced (OpenFOAM dict syntax)."""
    pairs = {"(": ")", "{": "}", "[": "]"}
    stack: list[str] = []
    for ch in text:
        if ch in pairs:
            stack.append(pairs[ch])
        elif ch in (")", "}", "]"):
            if not stack or stack.pop() != ch:
                return False
    return not stack


class FiniteWingCaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gci_finite_wing_"))

    def _build(self, level: int, **kw) -> Path:
        dest = self.tmp / f"level-{level}"
        spec = gfw.default_spec(level=level, **kw)
        gfw.write_case(dest, spec)
        return dest

    def test_block_mesh_dict_syntax_balanced(self):
        for level in (1, 2, 3):
            text = _load(self._build(level))
            self.assertTrue(_balanced(text), f"level {level} unbalanced")
            self.assertIn("object      blockMeshDict;", text)
            self.assertIn("scale 1;", text)
            self.assertIn("vertices", text)
            self.assertIn("blocks", text)
            self.assertIn("boundary", text)

    def test_vertex_indices_referenced_exist(self):
        text = _load(self._build(2))
        m = re.search(r"vertices\s*\n\((.*?)\n\);", text, re.S)
        self.assertIsNotNone(m)
        vertex_lines = [line for line in m.group(1).splitlines() if line.strip()]
        n_vertices = len(vertex_lines)
        hexes = re.findall(r"hex\s*\(([^)]*)\)", text)
        for h in hexes:
            for idx in h.split():
                self.assertLess(int(idx), n_vertices, f"index {idx} out of range")

    def test_deterministic_two_runs_identical(self):
        dest_a = self._build(2)
        dest_b = self.tmp / "level-2b"
        spec = gfw.default_spec(level=2)
        gfw.write_case(dest_b, spec)
        text_a = _load(dest_a)
        text_b = _load(dest_b)
        self.assertEqual(text_a, text_b)
        man_a = json.loads((dest_a / "manifest.json").read_text())
        man_b = json.loads((dest_b / "manifest.json").read_text())
        self.assertEqual(man_a["mesh_sha256"], man_b["mesh_sha256"])

    def test_changed_count_produces_different_hash(self):
        dest_a = self._build(2)
        dest_b = self._build(3)
        man_a = json.loads((dest_a / "manifest.json").read_text())
        man_b = json.loads((dest_b / "manifest.json").read_text())
        self.assertNotEqual(man_a["mesh_sha256"], man_b["mesh_sha256"])
        self.assertGreater(man_b["estimated_cells"], man_a["estimated_cells"])

    def test_patch_inventory_present(self):
        text = _load(self._build(2))
        for patch in ("wing", "wingTip", "root", "inlet", "outlet"):
            self.assertIn(f"    {patch}\n    {{", text, f"missing patch {patch}")
        for patch in ("farfield_top", "farfield_bottom", "farfield_back"):
            self.assertIn(f"    {patch}\n    {{", text, f"missing patch {patch}")

    def test_root_is_symmetry_plane_wing_is_wall(self):
        text = _load(self._build(2))
        self.assertIn("type symmetry;", text)
        self.assertIn("type wall;", text)
        self.assertEqual(text.count("type symmetry;"), 1)
        self.assertEqual(text.count("type wall;"), 2)  # wing + wingTip

    def test_no_empty_direction(self):
        text = _load(self._build(2))
        for match in re.finditer(r"hex\s*\([^)]*\)\s*\(([^)]*)\)\s*simpleGrading", text):
            counts = [int(v) for v in match.group(1).split()]
            self.assertEqual(len(counts), 3)
            for c in counts:
                self.assertGreaterEqual(c, 1, "empty mesh direction")

    def test_h_ratios_match_refinement_ratio(self):
        hs = []
        for level in (1, 2, 3):
            man = json.loads((self._build(level) / "manifest.json").read_text())
            hs.append(man["h_m"])
        ratios = []
        for i in range(1, len(hs)):
            ratio = hs[i - 1] / hs[i]
            ratios.append(ratio)
            self.assertGreaterEqual(ratio, 1.25, f"h-ratio {ratio} below r")
            self.assertLessEqual(ratio, 1.45, f"h-ratio {ratio} above r")
        self.assertEqual(len(ratios), 2)

    def test_estimated_cells_scale_approximately_by_r_cubed(self):
        cells = []
        for level in (1, 2, 3):
            man = json.loads((self._build(level) / "manifest.json").read_text())
            cells.append(man["estimated_cells"])
        for i in range(1, len(cells)):
            ratio = cells[i] / cells[i - 1]
            self.assertGreater(ratio, 1.6)
            self.assertLess(ratio, 2.9)

    def test_wing_surface_edges_present(self):
        text = _load(self._build(2))
        blocks_start = text.index("blocks")
        blocks_end = text.index("edges", blocks_start)
        edges_section = text[text.index("edges"):]
        self.assertIn("spline", edges_section)
        self.assertGreater(edges_section.count("spline"), 0)
        self.assertNotIn("spline", text[blocks_start:blocks_end])

    def test_case_has_control_dict_and_transport_properties(self):
        dest = self._build(2)
        self.assertTrue((dest / "system" / "controlDict").is_file())
        self.assertTrue((dest / "constant" / "transportProperties").is_file())
        control = (dest / "system" / "controlDict").read_text()
        self.assertIn("application     simpleFoam;", control)
        transport = (dest / "constant" / "transportProperties").read_text()
        self.assertIn("transportModel  Newtonian;", transport)

    def test_naca_thickness_zero_at_le_te(self):
        self.assertAlmostEqual(gfw.naca0012_thickness(0.0), 0.0, places=6)
        self.assertAlmostEqual(gfw.naca0012_thickness(1.0), 0.0, places=6)

    def test_spec_half_span_over_chord_matches_study(self):
        spec = gfw.default_spec(level=2)
        # Half-span in chord lengths = (0.92 / 2) / 0.14 = 3.2857 at chord 1.
        self.assertAlmostEqual(spec.half_span_m, 0.92 / 2.0 / 0.14, places=6)
        self.assertAlmostEqual(spec.half_span_m / spec.chord_m, 0.92 / 2.0 / 0.14, places=4)

    def test_naca0012_true_thickness_ratio(self):
        # Standard NACA 0012 max half-thickness is ~0.06c near 30% chord.
        self.assertAlmostEqual(gfw.naca0012_thickness(0.3), 0.06, delta=0.002)
        self.assertGreater(gfw.naca0012_thickness(0.5), 0.04)

    def test_truncated_section_is_non_degenerate_for_tip_cap(self):
        self.assertLess(gfw.SECTION_LE_FRACTION, 0.02)
        self.assertGreaterEqual(gfw.SECTION_TE_FRACTION, 0.9)
        self.assertGreater(
            gfw.naca0012_thickness(gfw.SECTION_LE_FRACTION * gfw.CHORD),
            0.0,
        )
        self.assertGreater(
            gfw.naca0012_thickness(gfw.SECTION_TE_FRACTION * gfw.CHORD),
            0.0,
        )

    def test_conformal_hgrid_block_and_patch_inventory(self):
        dest = self._build(2)
        man = json.loads((dest / "manifest.json").read_text())
        text = _load(dest)
        counts = man["counts"]
        # 14 wing-region blocks and 15 tip-region blocks per span interval
        # (upper/lower wall strips added around the 8/9-block H-grid base).
        self.assertEqual(
            len(re.findall(r"^\s*hex\s*\(", text, re.M)),
            14 * counts["n_span"] + 15 * counts["n_tip_span"],
        )
        for patch in (
            "inlet", "outlet", "wing", "wingTip", "root",
            "farfield_top", "farfield_bottom", "farfield_tip",
            "farfield_back", "farfield_inlet", "farfield_outlet",
        ):
            self.assertIn(f"    {patch}\n    {{", text, f"missing patch {patch}")
        self.assertNotIn("defaultFaces", text)

    def test_manifest_required_keys(self):
        man = json.loads((self._build(2) / "manifest.json").read_text())
        required = (
            "mode", "level", "r", "counts", "estimated_cells", "h_m",
            "mesh_sha256", "spec", "topology", "patches",
            "wall_normal_grading",
        )
        for key in required:
            self.assertIn(key, man, f"missing manifest key {key}")
        self.assertEqual(man["mode"], "structuredX3d")
        wg = man["wall_normal_grading"]
        self.assertTrue(wg["enabled"])
        self.assertAlmostEqual(wg["grading"], 1.2)
        self.assertEqual(wg["wall_layers"], 5)
        self.assertGreater(wg["first_cell_m"], 0.0)
        self.assertGreater(wg["layer_thickness_m"], wg["first_cell_m"])

    def test_preselected_wall_grading_parameters(self):
        spec_l1 = gfw.default_spec(level=1)
        spec_l2 = gfw.default_spec(level=2)
        self.assertAlmostEqual(spec_l1.wall_grading, 1.2)
        self.assertEqual(spec_l1.wall_layers, 4)
        self.assertAlmostEqual(spec_l1.target_yplus, 200.0)
        l1 = gfw.wall_normal_layout(spec_l1, gfw.counts_for(spec_l1))
        l2 = gfw.wall_normal_layout(spec_l2, gfw.counts_for(spec_l2))
        self.assertEqual(l1["n_layers"], 4)
        self.assertEqual(l2["n_layers"], 5)
        self.assertGreater(l1["first_cell_m"], 0.001)
        self.assertLess(l1["first_cell_m"], 0.01)
        self.assertGreaterEqual(l1["outer_grading"], 1.0)
        self.assertGreaterEqual(l2["outer_grading"], 1.0)
        # The wall strip + outer cells must equal the original upper count.
        counts = gfw.counts_for(spec_l1)
        zc = gfw._zone_counts(counts)
        self.assertEqual(l1["n_layers"] + l1["n_outer"], zc["nz_upper"])

    def test_wall_strip_grading_directions(self):
        text = _load(self._build(1))
        gradings = [
            tuple(float(v) for v in match.group(1).split())
            for match in re.finditer(r"simpleGrading \(([^)]*)\)", text)
        ]
        # Wall strip is a subset; ensure non-unit wall grading exists in z and
        # paired upper/lower signs are reciprocal.
        gz_values = {round(g[2], 6) for g in gradings}
        self.assertIn(1.2, gz_values)
        self.assertIn(round(1.0 / 1.2, 6), gz_values)

    def test_flow_case_honors_iterations_and_rho_dictionary(self):
        dest = self.tmp / "flow-case"
        spec = gfw.default_spec(level=2, iterations=250)
        self.assertEqual(spec.iterations, 250)
        gfw.write_flow_case(dest, spec)
        control = (dest / "system" / "controlDict").read_text(encoding="utf-8")
        self.assertIn("endTime         250;", control)
        self.assertIn("writeInterval   250;", control)
        self.assertRegex(control, r"rho\s+rhoInf;")
        self.assertIn(f"rhoInf          {spec.rho_kg_m3:.8g};", control)
        self.assertNotRegex(control, rf"rho\s+{re.escape(f'{spec.rho_kg_m3:.8g}')};")
        self.assertTrue(_balanced(control), "controlDict unbalanced")
        for field_name in ("U", "p", "k", "omega", "nut"):
            field_text = (dest / "0" / field_name).read_text(encoding="utf-8")
            self.assertTrue(_balanced(field_text), f"0/{field_name} unbalanced")
            for patch in (
                "inlet", "outlet", "wing", "wingTip", "root",
                "farfield_top", "farfield_bottom", "farfield_tip",
                "farfield_back", "farfield_inlet", "farfield_outlet",
            ):
                self.assertIn(f"    {patch}\n    {{", field_text, f"{field_name} missing {patch}")
        for name in ("fvSchemes", "fvSolution"):
            text = (dest / "system" / name).read_text(encoding="utf-8")
            self.assertTrue(_balanced(text), f"{name} unbalanced")
        self.assertIn(
            "div((nuEff*dev2(T(grad(U))))) Gauss linear;",
            (dest / "system" / "fvSchemes").read_text(encoding="utf-8"),
        )

    def test_cli_runs(self):
        import sys

        out = self.tmp / "cli-out"
        proc = subprocess.Popen(
            [sys.executable, "-m", "gci_finite_wing", "--level", "2", "--out", str(out)],
            cwd=str(Path(__file__).resolve().parent),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        _out, err = proc.communicate()
        self.assertEqual(proc.returncode, 0, err)
        self.assertTrue((out / "system" / "blockMeshDict").is_file())
        self.assertTrue((out / "manifest.json").is_file())


if __name__ == "__main__":
    unittest.main()
