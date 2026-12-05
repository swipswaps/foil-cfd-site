"""Structural and honesty gates for the external-aero case template.

These do not run OpenFOAM. They fail when the template is missing a required
dictionary, when the body STL is not a closed mesh, or when an external case is
marked verified without a committed evidence file.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import case_catalog
from case_catalog import CASE_CATALOG, verification_problem, verification_problems
from geometry_adapter import inspect_mesh_bytes

CASE = Path(__file__).with_name("cases") / "building"
REQUIRED = [
    "README.txt",
    "0/U",
    "0/p",
    "0/k",
    "0/epsilon",
    "0/nut",
    "constant/transportProperties",
    "constant/turbulenceProperties",
    "constant/triSurface/body.stl",
    "system/blockMeshDict",
    "system/snappyHexMeshDict",
    "system/controlDict",
    "system/fvSchemes",
    "system/fvSolution",
]
FIELD_FILES = ["0/U", "0/p", "0/k", "0/epsilon", "0/nut"]


class BuildingCaseTest(unittest.TestCase):
    def test_required_files_exist_and_are_not_empty(self):
        for relative in REQUIRED:
            path = CASE / relative
            self.assertTrue(path.is_file(), f"missing {relative}")
            self.assertGreater(path.stat().st_size, 0, f"empty {relative}")

    def test_body_stl_is_closed_and_sized(self):
        manifest = inspect_mesh_bytes(
            (CASE / "constant/triSurface/body.stl").read_bytes(), "body.stl"
        )
        self.assertTrue(manifest["watertight"])
        self.assertEqual(manifest["triangles"], 12)
        self.assertEqual(manifest["boundary_edges"], 0)
        self.assertAlmostEqual(manifest["volume"], 2.0, places=6)
        self.assertEqual(manifest["dimensions"], [1.0, 1.0, 2.0])

    def test_control_dict_writes_forces(self):
        text = (CASE / "system/controlDict").read_text(encoding="utf-8")
        self.assertIn("forces", text)
        self.assertIn("forceCoeffs", text)
        self.assertIn("Aref", text)
        self.assertIn("rhoInf", text)
        self.assertIn("patches         (body)", text)
        # forces/forceCoeffs are not built into simpleFoam. Without libs the
        # solve completes with "Unknown function type" and writes no forces.
        self.assertEqual(
            text.count('libs            ("libforces.so")'),
            2,
            'forces and forceCoeffs each need libs ("libforces.so")',
        )

    def test_snappy_dict_carves_the_body(self):
        text = (CASE / "system/snappyHexMeshDict").read_text(encoding="utf-8")
        self.assertIn("body.stl", text)
        self.assertIn("locationInMesh", text)
        self.assertIn("castellatedMesh true", text)
        self.assertIn("snap            true", text)

    def test_every_field_has_a_body_patch(self):
        for relative in FIELD_FILES:
            text = (CASE / relative).read_text(encoding="utf-8")
            self.assertIn("body", text, f"{relative} has no body patch entry")

    def test_catalog_marks_building_verified_with_evidence(self):
        info = CASE_CATALOG["building"]
        self.assertTrue(info["external_aero"])
        self.assertTrue(info["verified"])
        self.assertEqual(verification_problems(), {})
        evidence = json.loads(case_catalog.evidence_path("building").read_text())
        self.assertTrue(evidence["forces_present"])
        self.assertAlmostEqual(evidence["drag_coefficient"], 1.1479716, places=4)

    def test_false_verification_claim_is_flagged(self):
        original_verified = CASE_CATALOG["building"]["verified"]
        original_dir = case_catalog.EVIDENCE_DIR
        CASE_CATALOG["building"]["verified"] = True
        with tempfile.TemporaryDirectory() as tmp:
            case_catalog.EVIDENCE_DIR = Path(tmp)
            try:
                problem = verification_problem("building")
            finally:
                case_catalog.EVIDENCE_DIR = original_dir
                CASE_CATALOG["building"]["verified"] = original_verified
        self.assertIsNotNone(problem)
        self.assertIn("verified but", problem)

    def test_channel_case_is_exempt(self):
        self.assertIsNone(verification_problem("naca0012"))

    def test_unknown_case_is_flagged(self):
        self.assertIn("unknown case", verification_problem("unknown-case"))


if __name__ == "__main__":
    unittest.main()
