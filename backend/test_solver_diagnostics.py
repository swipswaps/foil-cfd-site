"""Tests for the solver failure diagnostics."""
from __future__ import annotations

import unittest

from solver_diagnostics import tail, tool_failure


class SolverDiagnosticsTest(unittest.TestCase):
    def test_tail_keeps_the_last_lines(self):
        text = "\n".join(f"line {i}" for i in range(50))
        self.assertEqual(tail(text, 3), "line 47\nline 48\nline 49")

    def test_empty_tail(self):
        self.assertEqual(tail(""), "")
        self.assertEqual(tail(None), "")

    def test_tool_failure_includes_stdout_and_stderr_tail(self):
        text = tool_failure("checkMesh", 1, "checking\nmesh failed badly", "more detail")
        self.assertIn("checkMesh failed (rc=1)", text)
        self.assertIn("mesh failed badly", text)
        self.assertIn("more detail", text)

    def test_tool_failure_without_output_is_one_line(self):
        self.assertEqual(tool_failure("blockMesh", 2, "", ""), "blockMesh failed (rc=2)")


if __name__ == "__main__":
    unittest.main()
