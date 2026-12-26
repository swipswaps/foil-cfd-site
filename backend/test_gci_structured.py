"""Tests for structured 2D NACA 0012 GCI verification case builder."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import gci_structured as gs
import hydrofoil_study as hs
from geometry_adapter import inspect_mesh_bytes


class StructuredCaseTest(unittest.TestCase):
    def test_build_structured_case_writes_c_grid_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "structured"
            meta = gs.build_structured_case(
                dest,
                {
                    "span_m": 0.92,
                    "chord_m": 0.14,
                    "aoa_deg": 4.5,
                    "speed_ms": 10.29,
                    "water_temp_c": 18,
                    "salinity_psu": 35,
                },
                level=1,
                iterations=1200,
            )
            self.assertEqual(meta["mode"], "structured2d")
            self.assertAlmostEqual(meta["verification_speed_ms"], 10.29 * 0.14, places=4)
            self.assertGreater(meta["reynolds"], 1.2e6)
            self.assertAlmostEqual(meta["angle_of_attack_deg"], 4.5)
            for relative in (
                "system/blockMeshDict",
                "system/extrudeMeshDict",
                "system/controlDict",
                "system/fvSchemes",
                "system/fvSolution",
                "constant/transportProperties",
                "constant/turbulenceProperties",
                "constant/geometry/NACA0012.stl",
                "0/U",
                "0/p",
                "0/k",
                "0/omega",
                "0/nut",
            ):
                self.assertTrue((dest / relative).is_file(), relative)
            block = (dest / "system" / "blockMeshDict").read_text()
            self.assertIn("zCells  40;", block)
            self.assertIn("xUCells 15;", block)
            self.assertIn("file   \"NACA0012.stl\";", block)
            control = (dest / "system" / "controlDict").read_text()
            self.assertIn("endTime 1200;", control)
            self.assertIn("liftDir (-0.078459096 0 0.99691733);", control)
            self.assertIn("dragDir (0.99691733 0 0.078459096);", control)
            self.assertIn("Aref 0.1;", control)
            self.assertIn("magUInf 1.4406;", control)
            velocity = (dest / "0" / "U").read_text()
            self.assertIn("freestreamVelocity", velocity)
            self.assertIn("(1.4361591 0 0.11302817)", velocity)
            stl = (dest / "constant" / "geometry" / "NACA0012.stl").read_bytes()
            manifest = inspect_mesh_bytes(stl, "NACA0012.stl", "m")
            self.assertTrue(manifest["watertight"])
            self.assertAlmostEqual(manifest["dimensions"][0], 1.0, places=2)

    def test_structured_reference_sequence_passes_both_gcis(self):
        samples = [
            {"level": 1, "cells": 4000, "h_m": (1.0 / 4000) ** (1 / 3), "cd": 0.023033386477833324, "cl": 0.38578503923499974},
            {"level": 2, "cells": 10240, "h_m": (1.0 / 10240) ** (1 / 3), "cd": 0.0214443351, "cl": 0.389947202},
            {"level": 3, "cells": 25200, "h_m": (1.0 / 25200) ** (1 / 3), "cd": 0.0210289722, "cl": 0.391466621},
        ]
        cd = hs.compute_gci(samples, "cd")
        cl = hs.compute_gci(samples, "cl")
        self.assertEqual(cd["status"], "ok")
        self.assertTrue(cd["converged"])
        self.assertGreater(cd["order"], 3.0)
        self.assertLess(cd["gci_fine_percent"], 2.0)
        self.assertGreater(cd["asymptotic_ratio"], 0.9)
        self.assertLess(cd["asymptotic_ratio"], 1.1)
        self.assertEqual(cl["status"], "ok")
        self.assertTrue(cl["converged"])
        self.assertGreater(cl["order"], 2.5)
        self.assertLess(cl["gci_fine_percent"], 1.0)
        self.assertGreater(cl["asymptotic_ratio"], 0.9)
        self.assertLess(cl["asymptotic_ratio"], 1.1)

    def test_evidence_file_recomputes_passing_gcis(self):
        evidence = Path(__file__).resolve().parent.parent / "docs" / "evidence" / "hydrofoil-gci-structured-2d.json"
        data = json.loads(evidence.read_text())
        self.assertEqual(data["mesh_mode"], "structured2d")
        self.assertFalse(data["synthetic"])
        self.assertEqual(data["status"], "completed")
        samples = [
            {"level": row["level"], "cells": row["cells"], "cd": row["cd"], "cl": row["cl"]}
            for row in data["levels"]
        ]
        for field in ("cd", "cl"):
            gci = hs.compute_gci(samples, field)
            self.assertEqual(gci["status"], "ok", field)
            self.assertTrue(gci["converged"], field)
            self.assertAlmostEqual(gci["order"], data["gci"][field]["order"], delta=0.02)
            self.assertAlmostEqual(gci["gci_fine_percent"], data["gci"][field]["gci_fine_percent"], delta=0.02)
            self.assertAlmostEqual(gci["asymptotic_ratio"], data["gci"][field]["asymptotic_ratio"], delta=0.02)

    def test_invalid_level_and_iterations_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                gs.build_structured_case(Path(tmp) / "bad", {}, level=4)
            with self.assertRaises(ValueError):
                gs.build_structured_case(Path(tmp) / "bad2", {}, iterations=20)


if __name__ == "__main__":
    unittest.main()
