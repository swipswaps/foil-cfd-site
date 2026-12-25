"""Structural and honesty gates for the verified 3D hydrofoil case."""
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import case_catalog
from case_catalog import CASE_CATALOG, verification_problem, verification_problems
from geometry_adapter import inspect_mesh_bytes

CASE = Path(__file__).with_name("cases") / "hydrofoil"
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


class HydrofoilCaseTest(unittest.TestCase):
    def test_required_files_exist_and_are_not_empty(self):
        for relative in REQUIRED:
            path = CASE / relative
            self.assertTrue(path.is_file(), f"missing {relative}")
            self.assertGreater(path.stat().st_size, 0, f"empty {relative}")

    def test_body_stl_is_closed_and_sized(self):
        data = (CASE / "constant/triSurface/body.stl").read_bytes()
        manifest = inspect_mesh_bytes(data, "body.stl", "m")
        self.assertTrue(manifest["watertight"])
        self.assertEqual(manifest["triangles"], 248)
        self.assertEqual(manifest["boundary_edges"], 0)
        self.assertEqual(manifest["orientation"], "positive")
        self.assertAlmostEqual(manifest["dimensions"][1], 2.0, places=5)
        self.assertGreater(manifest["dimensions"][0], 0.95)
        self.assertGreater(manifest["dimensions"][2], 0.12)
        self.assertAlmostEqual(manifest["volume"], 0.16313, places=4)

    def test_control_dict_writes_forces_with_seawater_reference(self):
        text = (CASE / "system/controlDict").read_text(encoding="utf-8")
        self.assertIn("forces", text)
        self.assertIn("forceCoeffs", text)
        self.assertIn("Aref            2", text)
        self.assertIn("lRef            1", text)
        self.assertIn("magUInf         11.3", text)
        self.assertIn("rhoInf          1025", text)
        self.assertIn("patches         (body)", text)
        self.assertEqual(text.count('libs            ("libforces.so")'), 2)

    def test_fields_use_seawater_and_wing_patch(self):
        self.assertIn("(11.3 0 0)", (CASE / "0/U").read_text(encoding="utf-8"))
        self.assertIn("1e-06", (CASE / "constant/transportProperties").read_text(encoding="utf-8"))
        for relative in FIELD_FILES:
            text = (CASE / relative).read_text(encoding="utf-8")
            self.assertIn("body", text, f"{relative} has no body patch entry")

    def test_snappy_dict_carves_the_wing(self):
        text = (CASE / "system/snappyHexMeshDict").read_text(encoding="utf-8")
        self.assertIn("body.stl", text)
        self.assertIn("locationInMesh", text)
        self.assertIn("castellatedMesh true", text)
        self.assertIn("snap            true", text)

    def test_catalog_marks_hydrofoil_verified_with_evidence(self):
        info = CASE_CATALOG["hydrofoil"]
        self.assertTrue(info["external_aero"])
        self.assertTrue(info["verified"])
        self.assertEqual(info["kind"], "foil")
        self.assertEqual(verification_problems(), {})
        evidence = json.loads(case_catalog.evidence_path("hydrofoil").read_text())
        self.assertTrue(evidence["forces_present"])
        self.assertTrue(evidence["mesh_ok"])
        self.assertAlmostEqual(evidence["drag_coefficient"], 0.0405377, places=5)
        self.assertAlmostEqual(evidence["lift_coefficient"], 0.2256063, places=5)
        digest = hashlib.sha256(
            (CASE / "constant/triSurface/body.stl").read_bytes()
        ).hexdigest()
        self.assertEqual(evidence["stl_sha256"], digest)

    def test_false_hydrofoil_verification_claim_is_flagged(self):
        original_verified = CASE_CATALOG["hydrofoil"]["verified"]
        original_dir = case_catalog.EVIDENCE_DIR
        with tempfile.TemporaryDirectory() as tmp:
            case_catalog.EVIDENCE_DIR = Path(tmp)
            try:
                problem = verification_problem("hydrofoil")
            finally:
                case_catalog.EVIDENCE_DIR = original_dir
                CASE_CATALOG["hydrofoil"]["verified"] = original_verified
        self.assertIsNotNone(problem)
        self.assertIn("verified but", problem)


if __name__ == "__main__":
    unittest.main()
