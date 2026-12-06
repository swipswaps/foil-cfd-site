"""Tests for the live job progress and stall snapshot."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from job_telemetry import (
    force_file,
    log_tail,
    newest_time_dir,
    signature,
    snapshot,
    stall_event,
)


class JobTelemetryTest(unittest.TestCase):
    def _case(self, tmp: str) -> Path:
        case = Path(tmp)
        coeff = case / "postProcessing" / "forceCoeffs" / "0"
        coeff.mkdir(parents=True)
        (coeff / "coefficient.dat").write_text(
            "# Time\tCd\tCl\n"
            "0\t0\t0\n"
            "10\t0.90\t0.01\n"
            "20\t0.95\t0.02\n",
            encoding="utf-8",
        )
        (case / "log.simpleFoam").write_text(
            "\n".join(f"solver line {i}" for i in range(40)),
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

    def test_stall_event_carries_the_tail(self):
        state = snapshot(self._case(tempfile.mkdtemp()), "simpleFoam")
        event = stall_event(state, 75.4)
        self.assertEqual(event["kind"], "stall")
        self.assertEqual(event["idle_s"], 75)
        self.assertIn("solver line 39", event["log_tail"])


if __name__ == "__main__":
    unittest.main()
