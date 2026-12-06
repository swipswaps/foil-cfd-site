"""Turn a failed OpenFOAM tool run into a short, actionable job error.

A bare "snappyHexMesh exited with code 1" is not diagnosable. The job error now
carries the tail of the tool output, so the UI can show the actual mesh/solver
line that failed. Dependency-free and unit-tested.
"""
from __future__ import annotations


def tail(text: str, lines: int = 20) -> str:
    rows = (text or "").splitlines()
    return "\n".join(rows[-lines:]) if rows else ""


def tool_failure(tool: str, rc: int, stdout: str, stderr: str, lines: int = 20) -> str:
    detail = tail((stdout or "") + (stderr or ""), lines)
    head = f"{tool} failed (rc={rc})"
    return f"{head}\n{detail}" if detail else head
