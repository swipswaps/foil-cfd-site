"""Tests for the dependency-free OpenFOAM force parser.

These run without OpenFOAM, Docker, NumPy, or PyVista. They pin the two shapes
that matter: the modern six-group ``forces.dat`` row and the older four-group
row without the porous term, plus the reference-area gate on coefficients.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from forces_reader import (
    find_latest_forces_file,
    parse_forces_line,
    summarize_force_coefficients,
    summarize_forces,
    summarize_forces_file,
)

FIXTURE = Path(__file__).with_name("fixtures") / "forces.dat"


class ForcesReaderTest(unittest.TestCase):
    def test_committed_fixture_sums_pressure_viscous_porous(self):
        summary = summarize_forces_file(FIXTURE)
        self.assertEqual(summary["samples"], 4)
        self.assertEqual(summary["time"], 200.0)
        self.assertEqual(summary["pressure_n"], [22.0, 0.0, 2.0])
        self.assertEqual(summary["viscous_n"], [2.5, 0.0, 0.3])
        self.assertEqual(summary["force_n"], [25.0, 0.0, 2.4])
        self.assertEqual(summary["drag_axis"], "x")
        self.assertEqual(summary["lift_axis"], "z")
        self.assertIsNone(summary["drag_coefficient"])
        self.assertIsNone(summary["lift_coefficient"])

    def test_coefficients_need_reference_area_and_free_stream(self):
        summary = summarize_forces_file(
            FIXTURE,
            reference_area_m2=2.0,
            speed_ms=10.0,
            density_kg_m3=1.225,
        )
        self.assertAlmostEqual(summary["dynamic_pressure_pa"], 61.25, places=9)
        self.assertAlmostEqual(summary["drag_coefficient"], 25.0 / 122.5, places=9)
        self.assertAlmostEqual(summary["lift_coefficient"], 2.4 / 122.5, places=9)
        self.assertEqual(summary["reference_area_m2"], 2.0)

    def test_missing_area_leaves_coefficient_none(self):
        summary = summarize_forces_file(FIXTURE, speed_ms=10.0, density_kg_m3=1.225)
        self.assertEqual(summary["dynamic_pressure_pa"], 61.25)
        self.assertIsNone(summary["drag_coefficient"])

    def test_old_four_group_row_without_porous(self):
        sample = parse_forces_line("1.0 ((3 -1 0.5)(0.2 0 0.1)) ((0 0 0)(0 0 0))")
        self.assertIsNotNone(sample)
        self.assertEqual(sample.pressure, (3.0, -1.0, 0.5))
        self.assertEqual(sample.viscous, (0.2, 0.0, 0.1))
        self.assertEqual(sample.porous, (0.0, 0.0, 0.0))
        self.assertEqual(sample.total, (3.2, -1.0, 0.6))
        self.assertEqual(sample.moment, (0.0, 0.0, 0.0))

    def test_axis_sign_is_applied(self):
        sample = parse_forces_line("1 ((3 -1 0.5)(0 0 0)(0 0 0)) ((0 0 0)(0 0 0)(0 0 0))")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "forces.dat"
            path.write_text("1 ((3 -1 0.5)(0 0 0)(0 0 0)) ((0 0 0)(0 0 0)(0 0 0))\n")
            summary = summarize_forces_file(path, drag_axis="-x", lift_axis="y")
        self.assertEqual(sample.total, (3.0, -1.0, 0.5))
        self.assertEqual(summary["drag_n"], -3.0)
        self.assertEqual(summary["lift_n"], -1.0)

    def test_latest_time_directory_is_selected(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            for name in ("0", "100", "200"):
                d = case / "postProcessing" / "forces" / name
                d.mkdir(parents=True)
                (d / "forces.dat").write_text(
                    f"{name} ((1 0 0)(0 0 0)(0 0 0)) ((0 0 0)(0 0 0)(0 0 0))\n"
                )
            latest = find_latest_forces_file(case)
            self.assertIsNotNone(latest)
            self.assertEqual(latest.parent.name, "200")
            summary = summarize_forces(case)
            self.assertEqual(summary["time"], 200.0)

    def test_no_forces_output_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(find_latest_forces_file(Path(tmp)))
            self.assertIsNone(summarize_forces(Path(tmp)))

    def test_v2312_flat_force_dat_row(self):
        # Measured 2026-12-05 from OpenFOAM v2312 postProcessing/forces/0/force.dat.
        line = (
            "2  3.064969e+02 1.434398e+00 -2.098984e+00 "
            "3.049828e+02 1.432985e+00 -2.092574e+00 "
            "1.514090e+00 1.413739e-03 -6.409765e-03"
        )
        sample = parse_forces_line(line)
        self.assertIsNotNone(sample)
        self.assertAlmostEqual(sample.time, 2.0)
        self.assertEqual(sample.pressure, (304.9828, 1.432985, -2.092574))
        self.assertEqual(sample.viscous, (1.51409, 0.001413739, -0.006409765))
        self.assertEqual(sample.porous, (0.0, 0.0, 0.0))
        self.assertAlmostEqual(sample.total[0], 304.9828 + 1.51409, places=9)
        for got, want in zip(sample.total, (306.4969, 1.4343987, -2.0989838)):
            self.assertAlmostEqual(got, want, places=4)

    def test_v2312_flat_file_matches_forcecoeffs_cd(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            d = case / "postProcessing" / "forces" / "2"
            d.mkdir(parents=True)
            (d / "force.dat").write_text(
                "2  3.064969e+02 1.434398e+00 -2.098984e+00 "
                "3.049828e+02 1.432985e+00 -2.092574e+00 "
                "1.514090e+00 1.413739e-03 -6.409765e-03\n"
            )
            summary = summarize_forces(
                case,
                reference_area_m2=2.0,
                speed_ms=10.0,
                density_kg_m3=1.225,
            )
        self.assertAlmostEqual(summary["drag_n"], 306.4969, places=4)
        self.assertAlmostEqual(summary["drag_coefficient"], 2.50202, places=4)

    def test_moment_file_is_not_used_as_forces(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            d = case / "postProcessing" / "forces" / "0"
            d.mkdir(parents=True)
            (d / "force.dat").write_text(
                "0 3 0 0 2 0 0 1 0 0\n"
            )
            (d / "moment.dat").write_text(
                "0 9 9 9 8 8 8 7 7 7\n"
            )
            latest = find_latest_forces_file(case)
        self.assertIsNotNone(latest)
        self.assertEqual(latest.name, "force.dat")

    def test_noncanonical_dat_names_are_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            forces_dir = case / "postProcessing" / "forces" / "0"
            forces_dir.mkdir(parents=True)
            (forces_dir / "body_forces.dat").write_text(
                "1 ((1 0 0)(0 0 0)(0 0 0)) ((0 0 0)(0 0 0)(0 0 0))\n"
            )
            self.assertEqual(summarize_forces(case)["time"], 1.0)
            coeff_dir = case / "postProcessing" / "forceCoeffs" / "0"
            coeff_dir.mkdir(parents=True)
            (coeff_dir / "coeffs.dat").write_text(
                "# Time\tCm\tCd\tCl\n1\t0\t0.5\t0.2\n"
            )
            summary = summarize_force_coefficients(case)
            self.assertAlmostEqual(summary["Cd"], 0.5)
            self.assertAlmostEqual(summary["Cl"], 0.2)

    def test_force_coefficients_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            d = case / "postProcessing" / "forceCoeffs" / "0"
            d.mkdir(parents=True)
            (d / "coefficient.dat").write_text(
                "# Time\tCm\tCd\tCl\tCl(f)\tCl(r)\tCd(f)\tCd(r)\n"
                "0\t0\t0\t0\t0\t0\t0\t0\n"
                "100\t-0.01\t0.42\t0.31\t0.29\t0.02\t0.40\t0.02\n"
            )
            summary = summarize_force_coefficients(case)
        self.assertEqual(summary["source"], "openfoam-forceCoeffs")
        self.assertAlmostEqual(summary["Cd"], 0.42)
        self.assertAlmostEqual(summary["Cl"], 0.31)
        self.assertAlmostEqual(summary["Cm"], -0.01)
        self.assertAlmostEqual(summary["time"], 100.0)


if __name__ == "__main__":
    unittest.main()
