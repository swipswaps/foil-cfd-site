"""Tests for live job messages and the stall snapshot."""
from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from job_telemetry import (
    application_messages,
    force_file,
    log_tail,
    newest_time_dir,
    parse_progress,
    signature,
    snapshot,
    stall_event,
    system_info,
)

SOLVER_LOG = """\
Time = 10

smoothSolver:  Solving for Ux, Initial residual = 0.5, Final residual = 0.05, No Iterations 2
smoothSolver:  Solving for Uy, Initial residual = 0.4, Final residual = 0.04, No Iterations 2
GAMG:  Solving for p, Initial residual = 0.001, Final residual = 1e-05, No Iterations 3
time step continuity errors : sum local = 1e-06, global = 1e-08, cumulative = 1e-05
smoothSolver:  Solving for epsilon, Initial residual = 0.002, Final residual = 2e-05, No Iterations 2
bounding epsilon, min: -1.3 max: 156.2 average: 3.04
ExecutionTime = 12 s  ClockTime = 13 s
"""


class JobTelemetryTest(unittest.TestCase):
    def _case(self, tmp: str) -> Path:
        case = Path(tmp)
        coeff = case / "postProcessing" / "forceCoeffs" / "0"
        coeff.mkdir(parents=True)
        # Real OpenFOAM forceCoeffs rows have 13 columns; column 2 is Cd(f),
        # not Cl. The old 3-column fixture hid the column-offset bug.
        (coeff / "coefficient.dat").write_text(
            "# Time\tCd\tCd(f)\tCd(r)\tCl\tCl(f)\tCl(r)\tCmPitch\tCmRoll\tCmYaw\tCs\tCs(f)\tCs(r)\n"
            "0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\n"
            "10\t0.90\t0.45\t0.45\t0.01\t0\t0\t0\t0\t0\t0\t0\t0\n"
            "20\t0.95\t0.50\t0.45\t0.02\t0\t0\t0\t0\t0\t0\t0\t0\n",
            encoding="utf-8",
        )
        (case / "log.simpleFoam").write_text(
            SOLVER_LOG + "\n".join(f"solver line {i}" for i in range(40)) + "\n",
            encoding="utf-8",
        )
        for name in ("0", "50", "100"):
            (case / name).mkdir()
        return case

    def test_snapshot_reads_latest_force_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = self._case(tmp)
            state = snapshot(case, "simpleFoam")
        self.assertEqual(state["time"], 20.0)
        self.assertAlmostEqual(state["cd"], 0.95)
        self.assertAlmostEqual(state["cl"], 0.02)
        self.assertEqual(state["force_rows"], 3)
        self.assertEqual(state["newest_time_dir"], 100.0)
        self.assertGreater(state["log_bytes"], 0)

    def test_log_tail_is_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = self._case(tmp)
            state = snapshot(case, "simpleFoam")
        tail = state["log_tail"].splitlines()
        self.assertEqual(len(tail), 20)
        self.assertEqual(tail[-1], "solver line 39")

    def test_signature_changes_with_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = self._case(tmp)
            first = signature(snapshot(case, "simpleFoam"))
            (case / "log.simpleFoam").write_text(
                (case / "log.simpleFoam").read_text(encoding="utf-8") + "\nmore",
                encoding="utf-8",
            )
            second = signature(snapshot(case, "simpleFoam"))
        self.assertNotEqual(first, second)

    def test_empty_case_is_safe(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            self.assertIsNone(force_file(case))
            self.assertIsNone(newest_time_dir(case))
            self.assertEqual(log_tail(case, None), "")
            state = snapshot(case, None)
        self.assertIsNone(state["time"])
        self.assertEqual(state["force_rows"], 0)

    def test_parse_progress_reads_residuals_and_continuity(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = self._case(tmp)
            progress = parse_progress(case, "simpleFoam")
        self.assertEqual(progress["time"], 10.0)
        self.assertAlmostEqual(progress["residuals"]["Ux"]["initial"], 0.5)
        self.assertAlmostEqual(progress["residuals"]["p"]["final"], 1e-05)
        self.assertAlmostEqual(progress["continuity"]["cumulative"], 1e-05)
        self.assertEqual(progress["execution_time"], 12.0)
        self.assertTrue(progress["warnings"])

    def test_application_messages_keep_relevant_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = self._case(tmp)
            messages = application_messages(case, "simpleFoam")
        text = "\n".join(messages)
        self.assertIn("Time = 10", text)
        self.assertIn("Solving for Ux", text)
        self.assertIn("continuity errors", text)
        self.assertIn("ExecutionTime", text)
        self.assertIn("bounding epsilon", text)

    def test_system_info_reports_budget_and_resources(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = self._case(tmp)
            started = time.time() - 30
            system = system_info(case, started, 900, tool="simpleFoam")
        self.assertGreaterEqual(system["elapsed_s"], 29)
        self.assertGreater(system["timeout_remaining_s"], 800)
        self.assertGreaterEqual(system["log_age_s"], 0)
        self.assertIn("load1", system)
        self.assertIn("mem_available_kb", system)
        self.assertIn("disk_free_gb", system)
        self.assertIsNone(system["pid"])

    def test_stall_event_over_five_seconds_is_verbatim(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = self._case(tmp)
            state = snapshot(case, "simpleFoam")
            state["application"] = application_messages(case, "simpleFoam")
            state["system"] = system_info(case, time.time() - 5, 900, tool="simpleFoam")
            state["stall_threshold_s"] = 5
            event = stall_event(state, 6.4)
        self.assertEqual(event["kind"], "stall")
        self.assertEqual(event["level"], "error")
        self.assertEqual(event["idle_s"], 6)
        self.assertIn("6s", event["error"])
        self.assertIn("threshold 5s", event["error"])
        self.assertIn("not growing", event["event"])
        self.assertIn("solver line 39", event["log_tail"])
        self.assertTrue(event["application"])
        self.assertIn("elapsed_s", event["system"])


if __name__ == "__main__":
    unittest.main()
