#!/usr/bin/env python3
"""Reusable finite-span 3D structured GCI pipeline with evaluation telemetry.

Generates the deterministic half-wing blockMesh family, runs OpenFOAM
(host tools or the pinned Docker image), verifies wall-normal grading and
force-coefficient convergence, finalizes the three-grid GCI, and writes:

* ``<out>/events.jsonl``  one JSON object per event (schema-stable fields)
* ``<out>/errors.json``   error records with category/code/remediation
* ``<out>/evaluation.json`` evaluation summary, gates, metrics and artifacts
* ``<out>/gci.json``      full backend-compatible GCI result
* ``docs/evidence/hydrofoil-gci-finite-wing.json`` only after all gates pass
* ``docs/evidence/hydrofoil-gci-finite-wing-attempt.json`` otherwise

The script never suppresses stderr: every tool run writes stdout and stderr
to a per-tool log, whose SHA-256 is recorded in the event and error records.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND = REPO_ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import gci_finite_wing as gfw  # noqa: E402
import gci_stl  # noqa: E402
import finite_wing_telemetry as fwt  # noqa: E402
from forces_reader import summarize_force_coefficients  # noqa: E402
from hydrofoil_study import (  # noqa: E402
    finalize_gci,
    normalize_spec,
    parse_y_plus_log,
)

EVENT_SCHEMA = "foil-cfd.gci.event.v1"
ERROR_SCHEMA = "foil-cfd.gci.error.v1"
EVALUATION_SCHEMA = "foil-cfd.gci.evaluation.v1"
OPENFOAM_TOOLS = ("blockMesh", "checkMesh", "simpleFoam")
# Integer-rounded linear counts give h ratios of ~1.295 at r=1.30; the unit
# test accepts 1.25-1.45, and the GCI gate uses the same lower bound.
MIN_H_RATIO = 1.25
DEFAULT_EVIDENCE = REPO_ROOT / "docs" / "evidence" / "hydrofoil-gci-finite-wing.json"
DEFAULT_ATTEMPT = REPO_ROOT / "docs" / "evidence" / "hydrofoil-gci-finite-wing-attempt.json"


def _now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _rel(path: Path | str | None) -> str | None:
    if path is None:
        return None
    try:
        return str(Path(path).resolve().relative_to(REPO_ROOT.resolve()))
    except ValueError:
        return str(path)


def _capture(command: list[str], timeout: float = 30.0) -> tuple[int, str, str]:
    import subprocess

    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
        return proc.returncode, stdout, stderr
    except subprocess.TimeoutExpired:
        proc.kill()
        stdout, stderr = proc.communicate()
        return 124, stdout, stderr


def _docker_image_present(image: str) -> bool:
    if shutil.which("docker") is None:
        return False
    rc, out, err = _capture(["docker", "image", "inspect", image], timeout=30)
    if rc != 0:
        print(f"docker image inspect failed for {image}: {err.strip()}", file=sys.stderr)
        return False
    return bool(out.strip())


def _wait_with_progress(
    proc: "subprocess.Popen[bytes]",
    log_path: Path,
    tool: str,
    level: int | None,
    phase: str,
    case_dir: Path,
    timeout: float,
) -> int:
    """Wait for a tool subprocess while emitting verbatim SYSTEM/APP records."""
    started = time.time()
    next_report = started + 15.0
    while True:
        elapsed = time.time() - started
        remaining = timeout - elapsed
        if remaining <= 0:
            proc.kill()
            proc.wait()
            return 124
        try:
            return proc.wait(timeout=min(5.0, remaining))
        except Exception as exc:  # TimeoutExpired; keep polling
            if proc.poll() is not None:
                return proc.returncode
            if exc.__class__.__name__ != "TimeoutExpired":
                raise
        now = time.time()
        if now >= next_report:
            next_report = now + 15.0
            fwt.emit(
                "SYSTEM",
                fwt.system_snapshot(
                    root=case_dir,
                    level=level,
                    tool=tool,
                    log_path=log_path,
                    extra={
                        "phase": phase,
                        "status": "running",
                        "elapsed_s": round(elapsed, 3),
                        "timeout_s": timeout,
                        "timeout_remaining_s": round(max(0.0, timeout - elapsed), 3),
                        "tool_pid": proc.pid,
                    },
                ),
            )
            if log_path.is_file():
                fwt.emit(
                    "APP",
                    fwt.application_tail(
                        log_path,
                        level=level,
                        tool=tool,
                        max_lines=24,
                    ),
                )


class HostRunner:
    mode = "host"

    def describe(self) -> dict[str, Any]:
        return {"mode": "host", "tools": {tool: shutil.which(tool) for tool in OPENFOAM_TOOLS}}

    def run_tool(
        self, tool: str, args: list[str], case_dir: Path, log_path: Path, timeout: float,
        *, level: int | None = None, phase: str = "run",
    ) -> int:
        import subprocess

        command = [tool, "-case", str(case_dir.resolve()), *args]
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("wb") as sink:
            proc = subprocess.Popen(command, stdout=sink, stderr=subprocess.STDOUT)
            return _wait_with_progress(
                proc, log_path, tool, level, phase, case_dir, timeout
            )


class DockerRunner:
    mode = "docker"

    def __init__(self, image: str):
        self.image = image

    def describe(self) -> dict[str, Any]:
        return {
            "mode": "docker",
            "image": self.image,
            "docker": shutil.which("docker"),
            "user": f"{os.getuid()}:{os.getgid()}",
        }

    def run_tool(
        self, tool: str, args: list[str], case_dir: Path, log_path: Path, timeout: float,
        *, level: int | None = None, phase: str = "run",
    ) -> int:
        import subprocess

        command = [
            "docker",
            "run",
            "--rm",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "-v",
            f"{case_dir.resolve()}:/case",
            "-w",
            "/case",
            "--entrypoint",
            "bash",
            self.image,
            "-lc",
            'if [ -f /openfoam/profile.rc ]; then . /openfoam/profile.rc ""; fi; exec "$@"',
            "_",
            tool,
            "-case",
            "/case",
            *args,
        ]
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("wb") as sink:
            proc = subprocess.Popen(command, stdout=sink, stderr=subprocess.STDOUT)
            return _wait_with_progress(
                proc, log_path, tool, level, phase, case_dir, timeout
            )


class Recorder:
    """Persist structured event and error records with stable field names."""

    def __init__(self, run_id: str, root: Path):
        self.run_id = run_id
        self.root = root
        self.events_file = root / "events.jsonl"
        self.errors_file = root / "errors.json"
        self.events_file.parent.mkdir(parents=True, exist_ok=True)
        self.events_file.write_text("", encoding="utf-8")
        self.events: list[dict[str, Any]] = []
        self.errors: list[dict[str, Any]] = []
        self.event_count = 0
        self.error_count = 0

    def event(
        self,
        *,
        kind: str,
        phase: str,
        message: str,
        level: int | None = None,
        tool: str | None = None,
        status: str = "ok",
        severity: str = "info",
        rc: int | None = None,
        elapsed_s: float | None = None,
        timeout_s: float | None = None,
        log_path: Path | None = None,
        error_id: str | None = None,
        error_code: str | None = None,
        error_category: str | None = None,
        details: dict[str, Any] | None = None,
        emit_record: bool = True,
    ) -> dict[str, Any]:
        self.event_count += 1
        row = {
            "schema_version": EVENT_SCHEMA,
            "run_id": self.run_id,
            "event_id": f"evt-{self.event_count:05d}",
            "timestamp_utc": _now_utc(),
            "kind": kind,
            "phase": phase,
            "level": level,
            "tool": tool,
            "status": status,
            "severity": severity,
            "rc": rc,
            "elapsed_s": elapsed_s,
            "timeout_s": timeout_s,
            "log_path": _rel(log_path),
            "log_sha256": _sha256(log_path) if log_path else None,
            "error_id": error_id,
            "error_code": error_code,
            "error_category": error_category,
            "message": message,
            "details": details or {},
        }
        self.events.append(row)
        line = json.dumps(row, sort_keys=True)
        with self.events_file.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
        if emit_record:
            print(f"EVENT {line}", flush=True)
        return row

    def error(
        self,
        *,
        category: str,
        code: str,
        message: str,
        remediation: str,
        phase: str,
        level: int | None = None,
        tool: str | None = None,
        severity: str = "error",
        fatal: bool = False,
        rc: int | None = None,
        elapsed_s: float | None = None,
        timeout_s: float | None = None,
        log_path: Path | None = None,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.error_count += 1
        error_id = f"err-{self.error_count:05d}"
        row = {
            "schema_version": ERROR_SCHEMA,
            "run_id": self.run_id,
            "error_id": error_id,
            "timestamp_utc": _now_utc(),
            "severity": severity,
            "category": category,
            "code": code,
            "phase": phase,
            "level": level,
            "tool": tool,
            "rc": rc,
            "elapsed_s": elapsed_s,
            "timeout_s": timeout_s,
            "message": message,
            "remediation": remediation,
            "log_path": _rel(log_path),
            "log_sha256": _sha256(log_path) if log_path else None,
            "fatal": bool(fatal),
            "details": details or {},
        }
        self.errors.append(row)
        self.errors_file.write_text(
            json.dumps(self.errors, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        print(f"ERROR {json.dumps(row, sort_keys=True)}", flush=True)
        self.event(
            kind="error",
            phase=phase,
            level=level,
            tool=tool,
            status="failed",
            severity=severity,
            rc=rc,
            elapsed_s=elapsed_s,
            timeout_s=timeout_s,
            log_path=log_path,
            error_id=error_id,
            error_code=code,
            error_category=category,
            message=message,
            details={"fatal": bool(fatal), "remediation": remediation, **(details or {})},
            emit_record=False,
        )
        return row


class StepFailed(RuntimeError):
    pass


def _run_step(
    rec: Recorder,
    runner: HostRunner | DockerRunner,
    *,
    level: int,
    phase: str,
    tool: str,
    args: list[str],
    case_dir: Path,
    log_name: str,
    timeout: float,
    fatal: bool = True,
) -> tuple[int, float, Path]:
    log_path = case_dir / log_name
    rec.event(
        kind="tool_start",
        phase=phase,
        level=level,
        tool=tool,
        status="started",
        timeout_s=timeout,
        log_path=log_path,
        message=f"level {level} {phase}: starting {tool}",
    )
    started = time.time()
    rc = runner.run_tool(
        tool, args, case_dir, log_path, timeout, level=level, phase=phase
    )
    elapsed = round(time.time() - started, 3)
    if rc == 0:
        rec.event(
            kind="tool_finish",
            phase=phase,
            level=level,
            tool=tool,
            status="ok",
            rc=rc,
            elapsed_s=elapsed,
            timeout_s=timeout,
            log_path=log_path,
            message=f"level {level} {phase}: {tool} completed rc=0",
        )
        return rc, elapsed, log_path
    if rc == 124:
        rec.error(
            category="timeout",
            code="TOOL_TIMEOUT",
            message=f"level {level} {phase}: {tool} timed out after {timeout}s",
            remediation="Inspect the tool log; increase the matching timeout or reduce cost with --levels.",
            phase=phase,
            level=level,
            tool=tool,
            severity="error",
            fatal=fatal,
            rc=rc,
            elapsed_s=elapsed,
            timeout_s=timeout,
            log_path=log_path,
            details={"tool": tool, "level": level, "timeout_s": timeout},
        )
    else:
        rec.error(
            category="tool_failure",
            code="TOOL_NONZERO",
            message=f"level {level} {phase}: {tool} exited rc={rc}",
            remediation="Read the tool log, correct the case or environment, then rerun with --resume.",
            phase=phase,
            level=level,
            tool=tool,
            severity="error",
            fatal=fatal,
            rc=rc,
            elapsed_s=elapsed,
            timeout_s=timeout,
            log_path=log_path,
            details={"tool": tool, "level": level},
        )
    if fatal:
        raise StepFailed(f"{tool} failed rc={rc}")
    return rc, elapsed, log_path


def _latest_time(case_dir: Path, fallback: int) -> str:
    candidates = [
        p.name for p in case_dir.iterdir() if p.is_dir() and p.name.replace(".", "", 1).isdigit()
    ]
    if not candidates:
        return str(fallback)
    return max(candidates, key=float)


def _latest_coefficient_file(case_dir: Path) -> Path | None:
    root = case_dir / "postProcessing" / "forceCoeffs"
    if not root.is_dir():
        return None
    candidates = list(root.glob("*/coefficient.dat"))
    if not candidates:
        candidates = [p for p in root.rglob("*.dat") if p.is_file()]
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def _resolve_runner(mode: str, image: str) -> HostRunner | DockerRunner | None:
    host_missing = [tool for tool in OPENFOAM_TOOLS if shutil.which(tool) is None]
    if mode in ("auto", "host") and not host_missing:
        return HostRunner()
    if mode == "host":
        print(f"FAIL: host OpenFOAM missing tools: {', '.join(host_missing)}", file=sys.stderr)
        return None
    if mode in ("auto", "docker") and _docker_image_present(image):
        return DockerRunner(image)
    if mode == "docker":
        print(f"FAIL: Docker image not available: {image}", file=sys.stderr)
    return None


def _level_case_dir(root: Path, level: int) -> Path:
    return root / f"level-{level}"


def _level_spec(args: argparse.Namespace, level: int) -> Any:
    return gfw.default_spec(
        level=level,
        r=args.r,
        span_m=args.span_m,
        chord_m=args.chord_m,
        aoa_deg=args.aoa_deg,
        speed_ms=args.speed_ms,
        water_temp_c=args.water_temp_c,
        salinity_psu=args.salinity_psu,
        iterations=args.iterations,
        wall_grading=args.wall_grading,
        wall_layers=args.wall_layers,
        target_yplus=args.target_yplus,
    )


def _run_level(
    args: argparse.Namespace,
    rec: Recorder,
    runner: HostRunner | DockerRunner,
    root: Path,
    level: int,
) -> dict[str, Any]:
    case_dir = _level_case_dir(root, level)
    if case_dir.is_dir() and any(case_dir.iterdir()):
        rec.event(
            kind="level_restart",
            phase="resume",
            level=level,
            status="warning",
            severity="warning",
            message=(
                f"level {level}: removing incomplete case directory for a clean restart"
            ),
            details={"path": _rel(case_dir)},
        )
        shutil.rmtree(case_dir)
    case_dir.mkdir(parents=True, exist_ok=True)
    spec = _level_spec(args, level)
    started = time.time()
    spec_label = {
        "level": level,
        "iterations": args.iterations,
        "wall_grading": args.wall_grading,
        "wall_layers": args.wall_layers,
        "target_yplus": args.target_yplus,
        "r": args.r,
    }
    rec.event(
        kind="level_start",
        phase="generate",
        level=level,
        message=f"level {level}: generating deterministic half-wing flow case",
        details=spec_label,
    )
    try:
        man = gfw.write_flow_case(case_dir, spec)
    except Exception as exc:  # noqa: BLE001 - record the exact generator failure
        rec.error(
            category="case_generation",
            code="GENERATE_FAILED",
            message=f"level {level}: case generation failed: {exc}",
            remediation="Fix backend/gci_finite_wing.py and rerun the pipeline.",
            phase="generate",
            level=level,
            fatal=True,
            details={"spec": spec_label},
        )
        raise StepFailed(str(exc)) from exc
    rec.event(
        kind="mesh_generated",
        phase="generate",
        level=level,
        status="ok",
        message=f"level {level}: generated {man.get('estimated_cells')} planned cells",
        log_path=case_dir / "manifest.json",
        details={
            "planned_cells": man.get("estimated_cells"),
            "counts": man.get("counts"),
            "h_m": man.get("h_m"),
            "wall_normal_grading": man.get("wall_normal_grading"),
            "mesh_sha256": man.get("mesh_sha256"),
        },
    )

    # --- blockMesh ---
    rc, _, _ = _run_step(
        rec, runner, level=level, phase="mesh", tool="blockMesh", args=[],
        case_dir=case_dir, log_name="log.blockMesh", timeout=args.blockmesh_timeout,
    )
    # --- standard checkMesh (primary gate) ---
    rc, _, std_log = _run_step(
        rec, runner, level=level, phase="mesh", tool="checkMesh", args=[],
        case_dir=case_dir, log_name="log.checkMesh", timeout=args.checkmesh_timeout,
    )
    std_text = std_log.read_text(encoding="utf-8", errors="replace")
    std_check = gci_stl.parse_checkmesh_log(std_text)
    mesh_ok = bool(std_check.get("mesh_ok")) and int(std_check.get("cells", 0)) > 0
    if not mesh_ok:
        rec.error(
            category="mesh_gate",
            code="CHECKMESH_PRIMARY_FAILED",
            message=(
                f"level {level}: standard checkMesh failed "
                f"(mesh_ok={std_check.get('mesh_ok')}, cells={std_check.get('cells')})"
            ),
            remediation="Inspect log.checkMesh and the wall grading parameters.",
            phase="mesh",
            level=level,
            tool="checkMesh",
            fatal=True,
            log_path=std_log,
            details=std_check,
        )
        raise StepFailed("standard checkMesh failed")
    # --- strict allGeometry/allTopology run (advisory for wall-resolved meshes) ---
    strict_rc, _, strict_log = _run_step(
        rec, runner, level=level, phase="mesh",
        tool="checkMesh", args=["-allGeometry", "-allTopology"],
        case_dir=case_dir, log_name="log.checkMeshAll",
        timeout=args.checkmesh_timeout, fatal=False,
    )
    strict_text = strict_log.read_text(encoding="utf-8", errors="replace")
    strict_check = gci_stl.parse_checkmesh_log(strict_text)
    strict_ok = strict_rc == 0 and bool(strict_check.get("mesh_ok"))
    if not strict_ok:
        rec.error(
            category="mesh_advisory",
            code="CHECKMESH_STRICT_FAILED",
            message=(
                f"level {level}: checkMesh -allGeometry -allTopology is advisory-red "
                f"(wall-resolved high-aspect cells); primary standard checkMesh is Mesh OK"
            ),
            remediation=(
                "Keep standard checkMesh as the primary gate or refine tangential directions to "
                "recover determinant > 0.001; record the strict result in evaluation."
            ),
            phase="mesh",
            level=level,
            tool="checkMesh",
            severity="warning",
            fatal=False,
            rc=strict_rc,
            log_path=strict_log,
            details=strict_check,
        )

    actual_cells = int(std_check.get("cells", 0))
    domain_volume = float(man.get("domain_volume_m3", 0.0) or 0.0)
    h_actual = (
        (domain_volume / actual_cells) ** (1.0 / 3.0)
        if domain_volume > 0 and actual_cells > 0
        else float(man.get("h_m", 0.0) or 0.0)
    )

    level_row: dict[str, Any] = {
        "level": level,
        "cells": actual_cells,
        "planned_cells": man.get("estimated_cells"),
        "h_m": h_actual,
        "h_basis": "actual_checkMesh_cells_and_blockMesh_domain_volume",
        "domain_volume_m3": domain_volume,
        "wall_normal_grading": man.get("wall_normal_grading"),
        "checkmesh": {
            "standard": std_check,
            "all_geometry": strict_check,
            "strict_advisory": not strict_ok,
        },
        "mesh_ok": mesh_ok,
    }

    if args.mesh_only:
        elapsed = round(time.time() - started, 1)
        level_row.update({
            "iterations": 0,
            "cd": None,
            "cl": None,
            "elapsed_s": elapsed,
            "y_plus": None,
        })
        (case_dir / "level-result.json").write_text(
            json.dumps(level_row, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        rec.event(
            kind="level_complete",
            phase="mesh",
            level=level,
            status="ok" if mesh_ok else "failed",
            elapsed_s=elapsed,
            message=f"level {level}: mesh-only gate {'PASS' if mesh_ok else 'FAIL'}",
            details={"cells": actual_cells, "strict_advisory": not strict_ok},
        )
        return level_row

    # --- simpleFoam ---
    _run_step(
        rec, runner, level=level, phase="solve", tool="simpleFoam", args=[],
        case_dir=case_dir, log_name="log.simpleFoam", timeout=args.solver_timeout,
    )
    last_time = _latest_time(case_dir, args.iterations)
    yp_rc, _, yp_log = _run_step(
        rec, runner, level=level, phase="yplus", tool="simpleFoam",
        args=["-postProcess", "-time", last_time, "-func", "yPlus"],
        case_dir=case_dir, log_name="log.yPlus", timeout=args.yplus_timeout,
        fatal=False,
    )
    yp_text = yp_log.read_text(encoding="utf-8", errors="replace")
    wing_yplus = parse_y_plus_log(yp_text, patch="wing") if yp_rc == 0 else None
    tip_yplus = parse_y_plus_log(yp_text, patch="wingTip") if yp_rc == 0 else None
    if wing_yplus is None or tip_yplus is None:
        rec.error(
            category="solver_failure",
            code="YPLUS_MISSING",
            message=f"level {level}: yPlus output missing for wing or wingTip (rc={yp_rc})",
            remediation="Inspect log.yPlus and ensure the final time directory exists.",
            phase="yplus",
            level=level,
            tool="simpleFoam",
            severity="error",
            fatal=False,
            rc=yp_rc,
            log_path=yp_log,
            details={"wing": wing_yplus, "wingTip": tip_yplus, "time": last_time},
        )
    y_plus = None
    if wing_yplus is not None:
        y_plus = {"patch": "wing", **wing_yplus}
        if tip_yplus is not None:
            y_plus["wing_tip"] = {"patch": "wingTip", **tip_yplus}

    coeffs = summarize_force_coefficients(case_dir) or {}
    cd = coeffs.get("Cd")
    cl = coeffs.get("Cl")
    if cd is None or cl is None:
        rec.error(
            category="solver_failure",
            code="FORCE_COEFFICIENTS_MISSING",
            message=f"level {level}: forceCoeffs produced no Cd/Cl",
            remediation="Inspect postProcessing/forceCoeffs and log.simpleFoam.",
            phase="forces",
            level=level,
            tool="forceCoeffs",
            fatal=True,
            log_path=case_dir / "log.simpleFoam",
            details={"coefficients": coeffs},
        )
        raise StepFailed("missing force coefficients")

    coeff_file = _latest_coefficient_file(case_dir)
    drift = gci_stl.coefficient_drift(coeff_file) if coeff_file else {}
    residuals = gci_stl.parse_residual_history(
        (case_dir / "log.simpleFoam").read_text(encoding="utf-8", errors="replace")
    )
    log_hashes = {
        name: _sha256(case_dir / name)
        for name in (
            "log.blockMesh", "log.checkMesh", "log.checkMeshAll",
            "log.simpleFoam", "log.yPlus",
        )
        if (case_dir / name).is_file()
    }
    elapsed = round(time.time() - started, 1)
    level_row.update({
        "cd": float(cd),
        "cl": float(cl),
        "mesh_ok": mesh_ok,
        "iterations": args.iterations,
        "elapsed_s": elapsed,
        "y_plus": y_plus,
        "coefficient_drift": drift,
        "residuals": residuals,
        "log_hashes": log_hashes,
    })
    (case_dir / "level-result.json").write_text(
        json.dumps(level_row, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    rec.event(
        kind="level_complete",
        phase="verify",
        level=level,
        status="ok",
        elapsed_s=elapsed,
        message=(
            f"level {level}: cells={actual_cells} Cd={float(cd):.6g} "
            f"Cl={float(cl):.6g} wing_y+max={(wing_yplus or {}).get('body_max')}"
        ),
        details={
            "cells": actual_cells,
            "cd": float(cd),
            "cl": float(cl),
            "y_plus": y_plus,
            "coefficient_drift": drift,
            "residual_summary": {
                key: value.get("orders_decrease")
                for key, value in residuals.items()
                if isinstance(value, dict)
            },
        },
    )
    return level_row


def _h_ratios(levels: list[dict[str, Any]]) -> dict[str, Any]:
    ordered = sorted(levels, key=lambda row: float(row.get("h_m") or 0.0))
    if len(ordered) != 3:
        return {"ok": False, "reason": f"expected three levels, got {len(ordered)}"}
    h1, h2, h3 = (float(row["h_m"]) for row in ordered)
    r21 = h2 / h1 if h1 else 0.0
    r32 = h3 / h2 if h2 else 0.0
    return {
        "ok": r21 >= MIN_H_RATIO and r32 >= MIN_H_RATIO,
        "min_required": MIN_H_RATIO,
        "r21": r21,
        "r32": r32,
        "h_fine_m": h1,
        "h_medium_m": h2,
        "h_coarse_m": h3,
    }


def _write_outputs(
    args: argparse.Namespace,
    rec: Recorder,
    root: Path,
    levels: list[dict[str, Any]],
    result: dict[str, Any],
    evaluation: dict[str, Any],
    status: str,
    gate_failures: list[str],
) -> None:
    result["status"] = status
    result["evaluation"] = evaluation
    result["errors"] = rec.errors
    result["events_file"] = _rel(rec.events_file)
    result["errors_file"] = _rel(rec.errors_file)
    (root / "gci.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    evaluation["events"] = rec.events
    evaluation["errors"] = rec.errors
    (root / "evaluation.json").write_text(
        json.dumps(evaluation, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    if args.mesh_only:
        return
    evidence_payload = dict(result)
    evidence_payload.pop("evaluation", None)
    evidence_payload["evaluation"] = {
        key: evaluation[key]
        for key in (
            "schema_version", "run_id", "status", "mode", "parameters",
            "gates", "gate_failures", "event_count", "error_count",
            "warning_count", "fatal_error_count", "events_file",
            "events_sha256", "errors_file", "errors_sha256", "artifacts",
        )
        if key in evaluation
    }
    evidence_payload["evaluation_file"] = _rel(root / "evaluation.json")
    evidence_payload["events_file"] = _rel(rec.events_file)
    evidence_payload["errors_file"] = _rel(rec.errors_file)
    if status == "completed" and not gate_failures:
        args.evidence.parent.mkdir(parents=True, exist_ok=True)
        args.evidence.write_text(
            json.dumps(evidence_payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        args.attempt_evidence.unlink(missing_ok=True)
    else:
        attempt_payload = dict(evidence_payload)
        attempt_payload["attempt_file"] = _rel(args.attempt_evidence)
        attempt_payload["evidence_file"] = None
        attempt_payload["note"] = (
            (attempt_payload.get("note") or "")
            + " INCONCLUSIVE ATTEMPT: primary evidence file was not written."
        ).strip()
        args.attempt_evidence.parent.mkdir(parents=True, exist_ok=True)
        args.attempt_evidence.write_text(
            json.dumps(attempt_payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )


def _other_pipeline_pids() -> list[int]:
    """Return other finite_wing_gci_e2e.py PIDs visible in /proc."""
    pids: list[int] = []
    try:
        entries = os.listdir("/proc")
    except OSError:
        return pids
    for entry in entries:
        if not entry.isdigit() or int(entry) == os.getpid():
            continue
        try:
            raw = Path(f"/proc/{entry}/cmdline").read_bytes()
        except OSError:
            continue
        cmd = raw.replace(b"\x00", b" ").decode("utf-8", errors="replace")
        if "finite_wing_gci_e2e.py" in cmd:
            pids.append(int(entry))
    return pids


def _acquire_root_lock(root: Path) -> Any:
    """Hold an advisory exclusive lock on <root>/.run.lock; return handle/None."""
    import fcntl

    lock_path = root / ".run.lock"
    handle = lock_path.open("a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.seek(0)
        print(f"FAIL: root is locked by another pipeline: {root} {handle.read().strip()}", file=sys.stderr)
        handle.close()
        return None
    handle.seek(0)
    handle.truncate()
    handle.write(json.dumps({"pid": os.getpid(), "started_utc": _now_utc()}, sort_keys=True) + "\n")
    handle.flush()
    return handle


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--levels", nargs="+", type=int, default=[1, 2, 3])
    parser.add_argument("--iterations", type=int, default=1200)
    parser.add_argument("--r", type=float, default=gfw.R)
    parser.add_argument("--wall-grading", type=float, default=gfw.DEFAULT_WALL_GRADING)
    parser.add_argument("--wall-layers", type=int, default=gfw.DEFAULT_WALL_LAYERS)
    parser.add_argument("--target-yplus", type=float, default=gfw.DEFAULT_TARGET_YPLUS)
    parser.add_argument("--yplus-gate", type=float, default=300.0)
    parser.add_argument("--span-m", type=float, default=0.92)
    parser.add_argument("--chord-m", type=float, default=0.14)
    parser.add_argument("--aoa-deg", type=float, default=4.5)
    parser.add_argument("--speed-ms", type=float, default=10.29)
    parser.add_argument("--water-temp-c", type=float, default=18.0)
    parser.add_argument("--salinity-psu", type=float, default=35.0)
    parser.add_argument("--out", default=None)
    parser.add_argument("--evidence", type=Path, default=DEFAULT_EVIDENCE)
    parser.add_argument("--attempt-evidence", type=Path, default=DEFAULT_ATTEMPT)
    parser.add_argument("--openfoam-mode", choices=["auto", "host", "docker"], default="auto")
    parser.add_argument("--openfoam-image", default="foil-cfd-site-backend:openfoam")
    parser.add_argument("--blockmesh-timeout", type=float, default=300.0)
    parser.add_argument("--checkmesh-timeout", type=float, default=180.0)
    parser.add_argument("--solver-timeout", type=float, default=7200.0)
    parser.add_argument("--yplus-timeout", type=float, default=120.0)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--mesh-only", action="store_true")
    args = parser.parse_args(argv)

    started = time.time()
    started_utc = _now_utc()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"fwgci-{stamp}-{os.getpid()}"
    if args.resume and not args.out:
        others = _other_pipeline_pids()
        if others:
            print(
                "FAIL: another finite-wing pipeline is already running (pids: "
                + ", ".join(str(pid) for pid in others)
                + "). Monitor it with: bash scripts/watch-finite-wing-gci.sh",
                file=sys.stderr,
            )
            return 2
    if args.out:
        root = Path(args.out)
    elif args.resume:
        existing = sorted(
            (p for p in (REPO_ROOT / "backend" / "jobs").glob("finite-wing-gci-*") if p.is_dir()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if existing:
            incomplete = [p for p in existing if not (p / "evaluation.json").is_file()]
            root = (incomplete or existing)[0]
        else:
            root = REPO_ROOT / "backend" / "jobs" / f"finite-wing-gci-{stamp}"
    else:
        root = REPO_ROOT / "backend" / "jobs" / f"finite-wing-gci-{stamp}"
    root.mkdir(parents=True, exist_ok=True)
    lock_handle = _acquire_root_lock(root)
    if lock_handle is None:
        return 2
    rec = Recorder(run_id, root)
    fwt.emit(
        "SYSTEM",
        fwt.system_snapshot(
            root=root,
            extra={"status": "starting", "resume": args.resume, "run_id": run_id},
        ),
    )
    runner = _resolve_runner(args.openfoam_mode, args.openfoam_image)
    rec.event(
        kind="run_start",
        phase="init",
        message="finite-wing GCI pipeline starting",
        details={
            "repo_root": str(REPO_ROOT),
            "root": _rel(root),
            "run_id": run_id,
            "host": platform.node(),
            "platform": platform.platform(),
            "python": platform.python_version(),
            "openfoam_runner": runner.describe() if runner else None,
            "parameters": {
                "levels": args.levels,
                "iterations": args.iterations,
                "r": args.r,
                "wall_grading": args.wall_grading,
                "wall_layers": args.wall_layers,
                "target_yplus": args.target_yplus,
                "mesh_only": args.mesh_only,
            },
        },
    )

    if runner is None:
        rec.error(
            category="environment",
            code="OPENFOAM_UNAVAILABLE",
            message="OpenFOAM tools are not on PATH and the pinned Docker image is unavailable.",
            remediation="Run on the host or ensure docker image foil-cfd-site-backend:openfoam exists.",
            phase="init",
            severity="error",
            fatal=True,
        )
        preview = {
            "status": "inconclusive",
            "synthetic": True,
            "mesh_mode": "structuredX3d",
            "method": "synthetic-preview (OpenFOAM unavailable)",
            "note": "OpenFOAM unavailable; no evidence written.",
            "run_id": run_id,
            "root": _rel(root),
            "evaluation": {
                "schema_version": EVALUATION_SCHEMA,
                "run_id": run_id,
                "status": "inconclusive",
                "error_count": rec.error_count,
                "errors_file": _rel(rec.errors_file),
                "events_file": _rel(rec.events_file),
            },
        }
        (root / "gci.json").write_text(
            json.dumps(preview, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        print(json.dumps(preview, indent=2, sort_keys=True), flush=True)
        return 0

    levels: list[dict[str, Any]] = []
    failure: str | None = None
    for level in args.levels:
        case_dir = _level_case_dir(root, level)
        level_file = case_dir / "level-result.json"
        if args.resume and level_file.is_file():
            try:
                cached = json.loads(level_file.read_text(encoding="utf-8"))
            except ValueError:
                cached = None
            grading = (cached or {}).get("wall_normal_grading") or {} if isinstance(cached, dict) else {}
            grading_matches = (
                abs(float(grading.get("grading", -1.0)) - float(args.wall_grading)) < 1e-9
                and abs(float(grading.get("target_yplus", -1.0)) - float(args.target_yplus)) < 1e-9
            )
            result_complete = (
                bool(cached.get("mesh_ok"))
                and cached.get("cd") is not None
                and cached.get("cl") is not None
                and cached.get("y_plus") is not None
                and (case_dir / "log.simpleFoam").is_file()
                and (case_dir / "log.yPlus").is_file()
            ) if isinstance(cached, dict) else False
            iteration_matches = (
                True
                if args.mesh_only
                else (
                    isinstance(cached, dict)
                    and int(cached.get("iterations", -1)) == int(args.iterations)
                )
            )
            if (
                isinstance(cached, dict)
                and iteration_matches
                and grading_matches
                and (result_complete if not args.mesh_only else bool(cached.get("mesh_ok")))
            ):
                levels.append(cached)
                rec.event(
                    kind="level_resumed",
                    phase="resume",
                    level=level,
                    status="ok",
                    message=f"level {level}: resumed cached level-result.json",
                    log_path=level_file,
                    details={"cells": cached.get("cells"), "cd": cached.get("cd"), "cl": cached.get("cl")},
                )
                continue
        try:
            levels.append(_run_level(args, rec, runner, root, level))
        except StepFailed as exc:
            failure = str(exc)
            break
        except Exception as exc:  # noqa: BLE001 - record unexpected failures
            failure = f"unexpected: {exc}"
            rec.error(
                category="unexpected",
                code="PIPELINE_EXCEPTION",
                message=f"level {level}: {exc}",
                remediation="Inspect the traceback in the calling shell and event log.",
                phase="runtime",
                level=level,
                fatal=True,
                details={"exception_type": type(exc).__name__},
            )
            break

    evaluation: dict[str, Any] = {
        "schema_version": EVALUATION_SCHEMA,
        "run_id": run_id,
        "mode": "mesh_only" if args.mesh_only else "full",
        "started_utc": started_utc,
        "finished_utc": _now_utc(),
        "duration_s": round(time.time() - started, 1),
        "root": _rel(root),
        "parameters": {
            "levels": args.levels,
            "iterations": args.iterations,
            "r": args.r,
            "wall_grading": args.wall_grading,
            "wall_layers": args.wall_layers,
            "target_yplus": args.target_yplus,
            "yplus_gate": args.yplus_gate,
            "openfoam_runner": runner.describe(),
            "span_m": args.span_m,
            "chord_m": args.chord_m,
            "aoa_deg": args.aoa_deg,
            "speed_ms": args.speed_ms,
            "water_temp_c": args.water_temp_c,
            "salinity_psu": args.salinity_psu,
        },
        "gates": {},
        "gate_failures": [],
        "artifacts": {
            "root": _rel(root),
            "gci_json": _rel(root / "gci.json"),
            "evaluation_json": _rel(root / "evaluation.json"),
            "events_jsonl": _rel(rec.events_file),
            "errors_json": _rel(rec.errors_file),
            "evidence": _rel(args.evidence),
            "attempt_evidence": _rel(args.attempt_evidence),
        },
    }
    if failure:
        rec.error(
            category="runtime",
            code="LEVEL_PIPELINE_FAILED",
            message=f"pipeline aborted: {failure}",
            remediation="Read the level tool logs listed in events.jsonl / errors.json.",
            phase="runtime",
            fatal=True,
            details={"failure": failure, "completed_levels": len(levels)},
        )
        evaluation["gates"] = {"pipeline": {"passed": False, "failure": failure}}
        evaluation["gate_failures"] = [failure]
        evaluation.update({
            "status": "failed",
            "event_count": rec.event_count,
            "error_count": rec.error_count,
            "warning_count": sum(1 for e in rec.errors if e["severity"] == "warning"),
            "fatal_error_count": sum(1 for e in rec.errors if e["fatal"]),
            "events_sha256": _sha256(rec.events_file),
            "errors_sha256": _sha256(rec.errors_file),
        })
        result = {
            "status": "failed",
            "synthetic": False,
            "mesh_mode": "structuredX3d",
            "method": "OpenFOAM finite-span 3D structured H-grid GCI (kOmegaSST, wall-strip graded)",
            "levels": levels,
            "gci": {},
            "limitations": ["Pipeline aborted before all levels completed."],
        }
        _write_outputs(args, rec, root, levels, result, evaluation, "failed", [failure])
        print(json.dumps(evaluation["gates"], indent=2, sort_keys=True), flush=True)
        return 1

    if args.mesh_only:
        mesh_ok = all(row.get("mesh_ok") for row in levels)
        strict_ok = all(not row.get("checkmesh", {}).get("strict_advisory") for row in levels)
        evaluation["gates"] = {
            "mesh_primary_standard": {
                "passed": mesh_ok,
                "policy": "standard checkMesh Mesh OK",
                "levels": [
                    {
                        "level": row["level"], "cells": row["cells"],
                        "mesh_ok": row["mesh_ok"],
                        "checkmesh": row.get("checkmesh", {}).get("standard"),
                    }
                    for row in levels
                ],
            },
            "mesh_strict_all_geometry": {
                "passed": strict_ok,
                "policy": "advisory with wall-resolved high-aspect wall strips",
                "strict_advisory_levels": [
                    row["level"] for row in levels
                    if row.get("checkmesh", {}).get("strict_advisory")
                ],
            },
        }
        evaluation["gate_failures"] = [] if mesh_ok else ["primary checkMesh failed"]
        evaluation["metrics"] = {
            "levels": [
                {
                    "level": row["level"],
                    "cells": row["cells"],
                    "h_m": row["h_m"],
                    "mesh_ok": row["mesh_ok"],
                    "checkmesh": row.get("checkmesh"),
                    "wall_normal_grading": row.get("wall_normal_grading"),
                }
                for row in levels
            ],
        }
        rec.event(
            kind="run_finish",
            phase="mesh",
            status="ok" if mesh_ok else "failed",
            message=f"mesh-only run finished: status={'mesh_only_pass' if mesh_ok else 'mesh_only_fail'}",
            details={"levels": [row["level"] for row in levels]},
        )
        evaluation.update({
            "status": "mesh_only_pass" if mesh_ok else "mesh_only_fail",
            "event_count": rec.event_count,
            "error_count": rec.error_count,
            "warning_count": sum(1 for e in rec.errors if e["severity"] == "warning"),
            "fatal_error_count": sum(1 for e in rec.errors if e["fatal"]),
            "events_sha256": _sha256(rec.events_file),
            "errors_sha256": _sha256(rec.errors_file),
        })
        result = {
            "status": "mesh_only_pass" if mesh_ok else "mesh_only_fail",
            "synthetic": False,
            "mesh_mode": "structuredX3d",
            "method": "OpenFOAM finite-span 3D structured H-grid mesh-only",
            "levels": levels,
            "gci": {},
        }
        _write_outputs(args, rec, root, levels, result, evaluation, result["status"], [])
        return 0 if mesh_ok else 1

    spec_values = normalize_spec({
        "span_m": args.span_m,
        "chord_m": args.chord_m,
        "aoa_deg": args.aoa_deg,
        "speed_ms": args.speed_ms,
        "water_temp_c": args.water_temp_c,
        "salinity_psu": args.salinity_psu,
        "mesh_level": 2,
        "iterations": args.iterations,
    })
    result = finalize_gci(
        spec_values,
        levels,
        synthetic=False,
        method=(
            "OpenFOAM finite-span 3D structured half-wing H-grid GCI "
            "(kOmegaSST, wall-strip graded, R=1.2, 4->7 layers)"
        ),
        note=(
            "Deterministic conformal half-wing H-grid with wall-normal grading "
            f"(g={args.wall_grading}, base layers={args.wall_layers}, target y+={args.target_yplus}). "
            "Primary mesh gate is standard checkMesh Mesh OK; strict allGeometry/allTopology "
            "is recorded as advisory because wall-resolved high-aspect cells fail the "
            "determinant/interpolation-weight checks at this tangential resolution."
        ),
        iterations=args.iterations,
    )
    result["turbulence_model"] = "kOmegaSST"
    result["wall_layers"] = True
    result["mesh_mode"] = "structuredX3d"
    result["wall_normal_grading"] = {
        "grading": args.wall_grading,
        "base_layers": args.wall_layers,
        "target_yplus": args.target_yplus,
    }
    result["root"] = _rel(root)

    h_ratios = _h_ratios(levels)
    gate_failures: list[str] = []
    rec.event(kind="finalize", phase="gci", status="ok",
              message="finalize_gci completed", details={"status": result.get("status"), "h_ratios": h_ratios})

    if not h_ratios.get("ok"):
        gate_failures.append(
            f"h ratios below {MIN_H_RATIO}: {h_ratios}"
        )
    if result.get("status") != "completed":
        gate_failures.append("Cd/Cl GCI not both ok")
    if result.get("gci", {}).get("cd", {}).get("status") != "ok":
        gate_failures.append("Cd GCI not ok")
    if result.get("gci", {}).get("cl", {}).get("status") != "ok":
        gate_failures.append("Cl GCI not ok")

    yplus_failures: list[str] = []
    mesh_failures: list[str] = []
    residual_failures: list[str] = []
    drift_failures: list[str] = []
    for row in levels:
        level = row["level"]
        if not row.get("mesh_ok"):
            mesh_failures.append(f"level {level} standard checkMesh failed")
        y_plus = row.get("y_plus") or {}
        if not y_plus:
            yplus_failures.append(f"level {level} missing y+")
        else:
            wing_max = y_plus.get("body_max")
            tip = y_plus.get("wing_tip") or {}
            tip_max = tip.get("body_max")
            if wing_max is None or float(wing_max) > float(args.yplus_gate):
                yplus_failures.append(
                    f"level {level} wing y+ max {wing_max} > {args.yplus_gate}"
                )
            if tip_max is None or float(tip_max) > float(args.yplus_gate):
                yplus_failures.append(
                    f"level {level} wingTip y+ max {tip_max} > {args.yplus_gate}"
                )
        residuals = row.get("residuals") or {}
        for field_name in ("Ux", "Uy", "Uz", "p", "k"):
            info = residuals.get(field_name)
            orders = info.get("orders_decrease") if isinstance(info, dict) else None
            if orders is not None and orders < 3.0:
                residual_failures.append(
                    f"level {level} {field_name} residual reduction {orders:.2f} orders < 3"
                )
        drift = row.get("coefficient_drift") or {}
        for key in ("cd_drift_percent", "cl_drift_percent"):
            if key in drift and float(drift[key]) >= 0.5:
                drift_failures.append(
                    f"level {level} {key}={float(drift[key]):.3f}% >= 0.5%"
                )

    for item in mesh_failures:
        rec.error(
            category="mesh_gate", code="CHECKMESH_PRIMARY_FAILED",
            message=item, remediation="Inspect log.checkMesh.",
            phase="mesh", fatal=False,
        )
    for item in yplus_failures:
        rec.error(
            category="yplus_gate", code="YPLUS_MAX_EXCEEDED",
            message=item,
            remediation="Tighten wall-normal grading or target y+; inspect log.yPlus.",
            phase="yplus", fatal=False,
        )
    for item in residual_failures:
        rec.error(
            category="convergence_gate", code="RESIDUAL_REDUCTION_LOW",
            message=item, remediation="Increase iterations or check solver settings.",
            phase="verify", fatal=False,
        )
    for item in drift_failures:
        rec.error(
            category="convergence_gate", code="COEFFICIENT_DRIFT_HIGH",
            message=item, remediation="Increase iterations or tighten relaxation.",
            phase="verify", fatal=False,
        )
    for item in gate_failures:
        rec.error(
            category="gci_gate", code="GCI_GATE_FAILED",
            message=item,
            remediation="Inspect the GCI metrics and level results.",
            phase="gci", fatal=False,
        )
    gate_failures.extend(yplus_failures)
    gate_failures.extend(residual_failures)
    gate_failures.extend(drift_failures)
    gate_failures.extend(mesh_failures)

    strict_failed_levels = [
        row["level"] for row in levels
        if row.get("checkmesh", {}).get("strict_advisory")
    ]
    status = "completed" if not gate_failures else "inconclusive"
    evaluation["gates"] = {
        "mesh_primary_standard": {
            "passed": not mesh_failures,
            "policy": "standard checkMesh Mesh OK",
            "levels": [
                {
                    "level": row["level"],
                    "cells": row["cells"],
                    "mesh_ok": row["mesh_ok"],
                    "max_aspect_ratio": row.get("checkmesh", {}).get("standard", {}).get("max_aspect_ratio"),
                    "max_non_orthogonality": row.get("checkmesh", {}).get("standard", {}).get("max_non_orthogonality"),
                    "max_skewness": row.get("checkmesh", {}).get("standard", {}).get("max_skewness"),
                }
                for row in levels
            ],
        },
        "mesh_strict_all_geometry": {
            "passed": not strict_failed_levels,
            "advisory": bool(strict_failed_levels),
            "policy": "advisory when wall-resolved high-aspect wall strips are present",
            "failed_levels": strict_failed_levels,
            "levels": [
                {
                    "level": row["level"],
                    "mesh_ok": row.get("checkmesh", {}).get("all_geometry", {}).get("mesh_ok"),
                    "concave_cells": row.get("checkmesh", {}).get("all_geometry", {}).get("concave_cells"),
                }
                for row in levels
            ],
        },
        "y_plus": {
            "passed": not yplus_failures,
            "target": args.yplus_gate,
            "patches": ["wing", "wingTip"],
            "levels": [
                {
                    "level": row["level"],
                    "wing": (row.get("y_plus") or {}).get("body_max"),
                    "wing_max": (row.get("y_plus") or {}).get("body_max"),
                    "wing_avg": (row.get("y_plus") or {}).get("body_avg"),
                    "wing_tip_max": ((row.get("y_plus") or {}).get("wing_tip") or {}).get("body_max"),
                }
                for row in levels
            ],
        },
        "residual_reduction": {"passed": not residual_failures, "failures": residual_failures},
        "coefficient_drift": {"passed": not drift_failures, "failures": drift_failures},
        "h_ratios": h_ratios,
        "gci": {
            "passed": result.get("status") == "completed" and not gate_failures,
            "status": result.get("status"),
            "cd": result.get("gci", {}).get("cd"),
            "cl": result.get("gci", {}).get("cl"),
        },
    }
    evaluation["gate_failures"] = gate_failures
    evaluation["metrics"] = {
        "h_ratios": h_ratios,
        "gci": result.get("gci", {}),
        "levels": [
            {
                "level": row["level"],
                "cells": row["cells"],
                "h_m": row["h_m"],
                "cd": row.get("cd"),
                "cl": row.get("cl"),
                "y_plus": row.get("y_plus"),
                "coefficient_drift": row.get("coefficient_drift"),
                "residuals": row.get("residuals"),
                "elapsed_s": row.get("elapsed_s"),
            }
            for row in levels
        ],
    }
    rec.event(
        kind="run_finish",
        phase="gci",
        status="ok" if status == "completed" else "warning",
        message=f"finite-wing GCI finished: status={status}",
        details={"gate_failures": gate_failures, "event_count": rec.event_count, "error_count": rec.error_count},
    )
    evaluation.update({
        "status": status,
        "event_count": rec.event_count,
        "error_count": rec.error_count,
        "warning_count": sum(1 for e in rec.errors if e["severity"] == "warning"),
        "fatal_error_count": sum(1 for e in rec.errors if e["fatal"]),
        "events_sha256": _sha256(rec.events_file),
        "errors_sha256": _sha256(rec.errors_file),
    })
    _write_outputs(args, rec, root, levels, result, evaluation, status, gate_failures)
    print(json.dumps({
        "status": status,
        "run_id": run_id,
        "root": _rel(root),
        "evaluation": _rel(root / "evaluation.json"),
        "events": _rel(rec.events_file),
        "errors": _rel(rec.errors_file),
        "gate_failures": gate_failures,
        "event_count": rec.event_count,
        "error_count": rec.error_count,
    }, indent=2, sort_keys=True), flush=True)
    return 0 if status == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
