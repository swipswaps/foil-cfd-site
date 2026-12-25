"""Unit tests for parametric hydrofoil case generation and GCI math."""
from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

import hydrofoil_study as hs
from geometry_adapter import inspect_mesh_bytes

TEMPLATE = Path(__file__).with_name("cases") / "hydrofoil"


class ParametricCaseTest(unittest.TestCase):
    def test_normalize_spec_clamps_validation_ranges(self):
        spec = hs.normalize_spec({"span_m": 1.1, "chord_m": 0.18, "aoa_deg": 3.2, "mesh_level": 2})
        self.assertEqual(spec["span_m"], 1.1)
        self.assertEqual(spec["mesh_level"], 2)
        for bad in ({"span_m": 0.1}, {"chord_m": 99}, {"mesh_level": 4}, {"iterations": 5}):
            with self.assertRaises(ValueError):
                hs.normalize_spec(bad)

    def test_parametric_stl_is_watertight_and_scaled(self):
        stl = hs.render_naca0012_stl(span_m=0.92, chord_m=0.14, aoa_deg=4.5)
        manifest = inspect_mesh_bytes(stl.encode("ascii"), "body.stl", "m")
        self.assertTrue(manifest["watertight"])
        self.assertEqual(manifest["orientation"], "positive")
        self.assertAlmostEqual(manifest["dimensions"][1], 0.92, places=2)
        self.assertGreater(manifest["dimensions"][0], 0.13)
        self.assertGreater(manifest["dimensions"][2], 0.016)

    def test_build_case_writes_geometry_numerics_and_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "case"
            meta = hs.build_hydrofoil_case(
                dest,
                {
                    "span_m": 0.92,
                    "chord_m": 0.14,
                    "aoa_deg": 4.5,
                    "speed_ms": 10.29,
                    "depth_m": 0.65,
                    "water_temp_c": 18,
                    "salinity_psu": 35,
                    "mesh_level": 2,
                    "iterations": 120,
                },
                TEMPLATE,
            )
            self.assertAlmostEqual(meta["area_m2"], 0.92 * 0.14)
            self.assertGreater(meta["rho_kg_m3"], 1020)
            self.assertLess(meta["nu_m2_s"], 1.2e-6)
            stl = (dest / "constant" / "triSurface" / "body.stl").read_bytes()
            manifest = inspect_mesh_bytes(stl, "body.stl", "m")
            self.assertTrue(manifest["watertight"])
            self.assertAlmostEqual(manifest["dimensions"][1], 0.92, places=2)
            control = (dest / "system" / "controlDict").read_text(encoding="utf-8")
            self.assertIn("endTime         120;", control)
            self.assertIn("magUInf         10.29;", control)
            self.assertIn("lRef            0.14;", control)
            self.assertIn("Aref            0.1288;", control)
            self.assertIn(f"rhoInf          {meta['rho_kg_m3']:.6f};", control)
            self.assertIn("CofR            (0.07 0 0);", control)
            block = (dest / "system" / "blockMeshDict").read_text(encoding="utf-8")
            self.assertIn("(48 32 32)", block)
            self.assertIn("(-0.56", block)
            snappy = (dest / "system" / "snappyHexMeshDict").read_text(encoding="utf-8")
            self.assertIn("locationInMesh", snappy)
            velocity = (dest / "0" / "U").read_text(encoding="utf-8")
            self.assertIn("uniform (10.29 0 0)", velocity)
            transport = (dest / "constant" / "transportProperties").read_text(encoding="utf-8")
            self.assertIn("nu", transport)
            self.assertTrue((dest / "study.json").is_file())

    def test_compact_gci_domains_and_block_counts_differ_by_level(self):
        spec = hs.normalize_spec({"span_m": 0.92, "chord_m": 0.14})
        normal = hs.domain_for(spec, compact=False)
        compact = hs.domain_for(spec, compact=True)
        self.assertLess(compact["x1"] - compact["x0"], normal["x1"] - normal["x0"])
        self.assertEqual(hs.GCI_BLOCKS[1][0], 48)
        self.assertEqual(hs.GCI_BLOCKS[2][0], 56)
        self.assertEqual(hs.NORMAL_BLOCKS[2], (48, 32, 32))
        with tempfile.TemporaryDirectory() as tmp:
            for level in (1, 3):
                meta = hs.build_hydrofoil_case(
                    Path(tmp) / f"L{level}",
                    {**spec, "mesh_level": level, "iterations": 80},
                    TEMPLATE,
                    compact=True,
                    level=level,
                )
                self.assertEqual(meta["blocks"], list(hs.GCI_BLOCKS[level]))
                self.assertEqual(meta["mesh_level"], level)


class GciMathTest(unittest.TestCase):
    def test_second_order_richardson_sequence_recovers_order(self):
        volumes = 8.0
        hs_vals = [0.64, 0.8, 1.0]
        cells = [int(volumes / h ** 3) for h in hs_vals]
        values = [2.0 + 0.5 * h ** 2 for h in hs_vals]
        samples = [
            {"level": 3 - i, "cells": cells[i], "h_m": hs_vals[i], "cd": values[i]}
            for i in range(3)
        ]
        result = hs.compute_gci(samples, "cd")
        self.assertEqual(result["status"], "ok")
        self.assertAlmostEqual(result["order"], 2.0, places=2)
        self.assertAlmostEqual(result["extrapolated"], 2.0, places=4)
        self.assertGreater(result["gci_fine_percent"], 0)
        self.assertTrue(result["monotonic"])
        self.assertTrue(result["converged"])

    def test_oscillatory_or_constant_sequence_is_inconclusive(self):
        samples = [
            {"level": 1, "cells": 1000, "h_m": 1.0, "cd": 0.030},
            {"level": 2, "cells": 2000, "h_m": 0.8, "cd": 0.034},
            {"level": 3, "cells": 4000, "h_m": 0.64, "cd": 0.028},
        ]
        result = hs.compute_gci(samples, "cd")
        self.assertEqual(result["status"], "inconclusive")
        self.assertIn("oscillatory", result["warning"])
        flat = [
            {"level": 1, "cells": 1000, "h_m": 1.0, "cd": 0.03},
            {"level": 2, "cells": 2000, "h_m": 0.8, "cd": 0.03},
            {"level": 3, "cells": 4000, "h_m": 0.64, "cd": 0.03},
        ]
        self.assertEqual(hs.compute_gci(flat, "cd")["status"], "inconclusive")

    def test_synthetic_gci_preview_is_honestly_labelled(self):
        result = hs.synthetic_gci_response({"span_m": 0.92, "chord_m": 0.14, "aoa_deg": 4.5})
        self.assertTrue(result["synthetic"])
        self.assertEqual(result["method"], "synthetic-preview")
        self.assertIn("not mesh-convergence evidence", result["note"])
        self.assertEqual(len(result["levels"]), 3)
        self.assertEqual(result["levels"][0]["level"], 1)
        self.assertIn(result["status"], ("completed", "inconclusive"))
        self.assertIn("cd", result["gci"])
        self.assertIn("cl", result["gci"])


if __name__ == "__main__":
    unittest.main()
