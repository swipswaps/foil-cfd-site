"""Tests for the case catalog provenance flags."""
from __future__ import annotations

import unittest

from case_catalog import get_case, list_cases


class CaseCatalogTest(unittest.TestCase):
    def test_lists_base_and_benchmark_cases(self):
        cases = list_cases()
        ids = {info["case_id"] for info in cases}
        self.assertTrue({"naca0012", "hydrofoil", "building"} <= ids)
        benchmarks = [info for info in cases if info.get("benchmark")]
        self.assertEqual(len(benchmarks), 6)
        self.assertTrue(all(info["external_aero"] for info in benchmarks))
        self.assertTrue(all(not info["verified"] for info in benchmarks))

    def test_hydrofoil_is_external_verified_and_screening(self):
        info = get_case("hydrofoil")
        self.assertTrue(info["external_aero"])
        self.assertTrue(info["verified"])
        self.assertEqual(info["kind"], "foil")
        self.assertEqual(info["reference_area_m2"], 2.0)
        self.assertEqual(info["free_stream_speed_ms"], 11.3)
        self.assertEqual(info["fluid_density_kg_m3"], 1025.0)
        self.assertIn("screening", info["note"].lower())

    def test_building_is_external_verified_and_screening(self):
        info = get_case("building")
        self.assertTrue(info["external_aero"])
        self.assertTrue(info["verified"])
        self.assertEqual(info["kind"], "building")
        self.assertIn("screening", info["note"].lower())
        self.assertIn("ASCE", info["note"])

    def test_naca_channel_is_not_external_aero(self):
        info = get_case("naca0012")
        self.assertFalse(info["external_aero"])
        self.assertIn("channel", info["label"].lower())

    def test_unknown_case_is_none(self):
        self.assertIsNone(get_case("does-not-exist"))

    def test_catalog_is_copied_not_shared(self):
        first = get_case("building")
        first["verified"] = False
        self.assertTrue(get_case("building")["verified"])


if __name__ == "__main__":
    unittest.main()
