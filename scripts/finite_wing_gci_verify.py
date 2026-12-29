#!/usr/bin/env python3
"""Verify and export a finite-wing GCI run without mutating canonical files.

Reads ``evaluation.json``, ``gci.json``, ``events.jsonl`` and ``errors.json``,
checks their hashes and event/error counts, writes derived artifacts
(``evaluation-summary.json``, ``gci_errors.json`` and
``telemetry-once.jsonl``), and prints the verbatim telemetry records emitted
by ``finite_wing_telemetry.py``.

The canonical ``evaluation.json`` is never overwritten: it already contains the
full gates, metrics, events and artifact hashes produced by the pipeline.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import finite_wing_telemetry as fwt  # noqa: E402

SUMMARY_SCHEMA = "foil-cfd.gci.summary.v1"


def _now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT.resolve()))
    except ValueError:
        return str(path)


def _sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_json(path: Path, failures: list[str]) -> Any:
    if not path.is_file():
        failures.append(f"missing required file: {_rel(path)}")
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except ValueError as exc:
        failures.append(f"invalid JSON in {_rel(path)}: {exc}")
        return None


def _load_events(path: Path, failures: list[str]) -> list[dict[str, Any]]:
    if not path.is_file():
        failures.append(f"missing required file: {_rel(path)}")
        return []
    rows: list[dict[str, Any]] = []
    for number, raw in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except ValueError as exc:
            failures.append(f"invalid JSON line {number} in {_rel(path)}: {exc}")
            continue
        if not isinstance(row, dict):
            failures.append(f"event line {number} in {_rel(path)} is not an object")
            continue
        rows.append(row)
    return rows


def _resolve_root(value: str | None) -> Path | None:
    if value:
        candidate = Path(value)
        if candidate.is_dir():
            return candidate.resolve()
        job_candidate = REPO_ROOT / "backend" / "jobs" / value
        if job_candidate.is_dir():
            return job_candidate.resolve()
        return None
    newest = fwt._newest_root()
    return newest.resolve() if newest is not None else None


def _artifact_paths(evaluation: dict[str, Any], root: Path) -> dict[str, Path]:
    artifacts = evaluation.get("artifacts")
    if not isinstance(artifacts, dict):
        artifacts = {}
    result: dict[str, Path] = {}
    for key in (
        "root", "evaluation_json", "events_jsonl", "errors_json",
        "gci_json", "evidence", "attempt_evidence",
    ):
        value = artifacts.get(key)
        if isinstance(value, str) and value:
            candidate = Path(value)
            result[key] = candidate if candidate.is_absolute() else (REPO_ROOT / candidate)
        elif key in ("evaluation_json", "events_jsonl", "errors_json", "gci_json"):
            result[key] = root / {
                "evaluation_json": "evaluation.json",
                "events_jsonl": "events.jsonl",
                "errors_json": "errors.json",
                "gci_json": "gci.json",
            }[key]
    return result


def _summary_payload(
    evaluation: dict[str, Any],
    gci: dict[str, Any] | None,
    errors: list[dict[str, Any]],
    root: Path,
    derived: dict[str, str],
    warnings: list[str],
) -> dict[str, Any]:
    metrics = evaluation.get("metrics") if isinstance(evaluation.get("metrics"), dict) else {}
    gates = evaluation.get("gates") if isinstance(evaluation.get("gates"), dict) else {}
    levels_source = (
        (gci or {}).get("levels")
        if isinstance((gci or {}).get("levels"), list)
        else metrics.get("levels")
    )
    levels: list[dict[str, Any]] = []
    if isinstance(levels_source, list):
        for row in levels_source:
            if not isinstance(row, dict):
                continue
            y_plus = row.get("y_plus") if isinstance(row.get("y_plus"), dict) else {}
            tip = y_plus.get("wing_tip") if isinstance(y_plus.get("wing_tip"), dict) else {}
            checkmesh = row.get("checkmesh") if isinstance(row.get("checkmesh"), dict) else {}
            standard = checkmesh.get("standard") if isinstance(checkmesh.get("standard"), dict) else {}
            levels.append({
                "level": row.get("level"),
                "cells": row.get("cells"),
                "h_m": row.get("h_m"),
                "cd": row.get("cd"),
                "cl": row.get("cl"),
                "mesh_ok": row.get("mesh_ok"),
                "checkmesh_standard_ok": standard.get("mesh_ok"),
                "strict_advisory": checkmesh.get("strict_advisory"),
                "wing_yplus_max": y_plus.get("body_max"),
                "wing_yplus_avg": y_plus.get("body_avg"),
                "wing_tip_yplus_max": tip.get("body_max"),
                "elapsed_s": row.get("elapsed_s"),
            })
    gci_metrics = metrics.get("gci") if isinstance(metrics.get("gci"), dict) else (
        (gci or {}).get("gci") if isinstance((gci or {}).get("gci"), dict) else {}
    )
    gci_errors = [
        {
            "error_id": row.get("error_id"),
            "code": row.get("code") or row.get("error_code"),
            "severity": row.get("severity"),
            "message": row.get("message"),
        }
        for row in errors
        if (row.get("code") or row.get("error_code")) == "GCI_GATE_FAILED"
    ]
    return {
        "schema_version": SUMMARY_SCHEMA,
        "generated_utc": _now_utc(),
        "root": _rel(root),
        "run_id": evaluation.get("run_id"),
        "status": evaluation.get("status"),
        "mode": evaluation.get("mode"),
        "started_utc": evaluation.get("started_utc"),
        "finished_utc": evaluation.get("finished_utc"),
        "duration_s": evaluation.get("duration_s"),
        "parameters": evaluation.get("parameters"),
        "gate_failures": evaluation.get("gate_failures"),
        "gates": {
            name: {
                "passed": bool(
                    info.get("passed", info.get("ok"))
                    if isinstance(info, dict) else info
                ),
                "advisory": info.get("advisory") if isinstance(info, dict) else None,
                "policy": info.get("policy") if isinstance(info, dict) else None,
            }
            for name, info in gates.items()
            if name != "levels"
        },
        "gci": {
            key: {
                "status": row.get("status"),
                "warning": row.get("warning"),
                "monotonic": row.get("monotonic"),
            }
            for key, row in gci_metrics.items()
            if isinstance(row, dict)
        } if isinstance(gci_metrics, dict) else {},
        "levels": levels,
        "counts": {
            "events": evaluation.get("event_count"),
            "errors": evaluation.get("error_count"),
            "warnings": evaluation.get("warning_count"),
            "fatal_errors": evaluation.get("fatal_error_count"),
        },
        "gci_errors": gci_errors,
        "artifacts": {
            "evaluation_json": _rel(root / "evaluation.json"),
            "events_jsonl": _rel(root / "events.jsonl"),
            "errors_json": _rel(root / "errors.json"),
            "gci_json": _rel(root / "gci.json"),
            "attempt_evidence": (
                (evaluation.get("artifacts") or {}).get("attempt_evidence")
                if isinstance(evaluation.get("artifacts"), dict) else None
            ),
            "evidence": (
                (evaluation.get("artifacts") or {}).get("evidence")
                if isinstance(evaluation.get("artifacts"), dict) else None
            ),
        },
        "derived": derived,
        "hashes": {
            "evaluation.json": _sha256(root / "evaluation.json"),
            "events.jsonl": _sha256(root / "events.jsonl"),
            "errors.json": _sha256(root / "errors.json"),
            "gci.json": _sha256(root / "gci.json"),
        },
        "warnings": warnings,
    }


def _verify(
    root: Path,
    evaluation: dict[str, Any],
    gci: dict[str, Any] | None,
    events: list[dict[str, Any]],
    errors: list[dict[str, Any]],
    failures: list[str],
    warnings: list[str],
) -> None:
    events_path = root / "events.jsonl"
    errors_path = root / "errors.json"
    artifacts = evaluation.get("artifacts") if isinstance(evaluation.get("artifacts"), dict) else {}
    paths = _artifact_paths(evaluation, root)

    if _sha256(events_path) != evaluation.get("events_sha256"):
        failures.append("evaluation.json events_sha256 does not match events.jsonl")
    if _sha256(errors_path) != evaluation.get("errors_sha256"):
        failures.append("evaluation.json errors_sha256 does not match errors.json")
    if evaluation.get("event_count") != len(events):
        failures.append(
            f"evaluation.json event_count={evaluation.get('event_count')} != events.jsonl rows={len(events)}"
        )
    if evaluation.get("error_count") != len(errors):
        failures.append(
            f"evaluation.json error_count={evaluation.get('error_count')} != errors.json rows={len(errors)}"
        )

    event_error_ids = sorted(
        str(row.get("error_id")) for row in events
        if row.get("kind") == "error" and row.get("error_id") is not None
    )
    file_error_ids = sorted(
        str(row.get("error_id")) for row in errors
        if isinstance(row, dict) and row.get("error_id") is not None
    )
    if event_error_ids != file_error_ids:
        failures.append(
            f"event error ids {event_error_ids} != errors.json ids {file_error_ids}"
        )

    root_value = evaluation.get("root")
    if isinstance(root_value, str) and root_value:
        reported = Path(root_value)
        reported_path = reported if reported.is_absolute() else (REPO_ROOT / reported)
        if reported_path.resolve() != root.resolve():
            failures.append(
                f"evaluation.json root={root_value} does not resolve to {_rel(root)}"
            )

    for key in ("evaluation_json", "events_jsonl", "errors_json", "gci_json"):
        candidate = paths.get(key)
        if candidate is not None and not candidate.is_file():
            failures.append(f"artifact {key} missing: {_rel(candidate)}")

    if gci is not None:
        if gci.get("status") != evaluation.get("status"):
            failures.append(
                f"gci.json status={gci.get('status')!r} != evaluation.json status={evaluation.get('status')!r}"
            )
        if gci.get("run_id") not in (None, evaluation.get("run_id")):
            warnings.append(
                f"gci.json run_id={gci.get('run_id')!r} differs from evaluation run_id={evaluation.get('run_id')!r}"
            )

    status = evaluation.get("status")
    gate_failures = evaluation.get("gate_failures") or []
    if status == "completed" and gate_failures:
        failures.append("completed status has non-empty gate_failures")
    attempt = paths.get("attempt_evidence")
    evidence = paths.get("evidence")
    if status == "completed":
        if evidence is not None and not evidence.is_file():
            failures.append(f"completed run missing primary evidence: {_rel(evidence)}")
    else:
        if attempt is not None and not attempt.is_file():
            failures.append(f"non-completed run missing attempt evidence: {_rel(attempt)}")
        if evidence is not None and evidence.is_file():
            warnings.append(
                f"primary evidence exists beside a {status!r} run: {_rel(evidence)}"
            )

    for key in ("root", "events_jsonl", "errors_json", "evaluation_json", "gci_json"):
        if key in artifacts and key not in paths:
            warnings.append(f"artifact key {key} not declared in evaluation.json artifacts")


def _run_telemetry(root: Path, app_lines: int, failures: list[str]) -> tuple[str, dict[str, int]]:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        rc = fwt.monitor(root, interval=0.0, once=True, app_lines=app_lines)
    text = buffer.getvalue()
    counts = {
        label: sum(1 for line in text.splitlines() if line.startswith(label + " "))
        for label in ("EVENT", "ERROR", "SYSTEM", "APP")
    }
    for label in ("EVENT", "SYSTEM"):
        if counts[label] < 1:
            failures.append(f"telemetry missing {label} records")
    if rc != 0:
        failures.append(f"finite_wing_telemetry.py returned rc={rc}")
    return text, counts


def _run_ui(repo_root: Path) -> int:
    import subprocess

    script = repo_root / "scripts" / "record-finite-wing-evidence.sh"
    if not script.is_file():
        print(f"FAIL: missing {_rel(script)}", file=sys.stderr)
        return 3
    print("== recording finite-wing UI evidence ==", flush=True)
    proc = subprocess.Popen(["bash", str(script)], cwd=str(repo_root))
    return proc.wait()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", default=None, help="finite-wing-gci root or job id")
    parser.add_argument("--app-lines", type=int, default=24)
    parser.add_argument("--require-pass", action="store_true")
    parser.add_argument("--ui", action="store_true", help="also run record-finite-wing-evidence.sh")
    args = parser.parse_args(argv)

    root = _resolve_root(args.root or os.environ.get("FOIL_GCI_ROOT"))
    if root is None or not root.is_dir():
        print("FAIL: no finite-wing-gci-* root found", file=sys.stderr)
        return 2

    failures: list[str] = []
    warnings: list[str] = []
    evaluation = _load_json(root / "evaluation.json", failures)
    gci = _load_json(root / "gci.json", failures)
    errors = _load_json(root / "errors.json", failures)
    events = _load_events(root / "events.jsonl", failures)

    if not isinstance(evaluation, dict):
        if evaluation is not None:
            failures.append("evaluation.json is not an object")
        evaluation = {}
    if gci is not None and not isinstance(gci, dict):
        failures.append("gci.json is not an object")
        gci = None
    if not isinstance(errors, list):
        if errors is not None:
            failures.append("errors.json is not a list")
        errors = []
    errors = [row for row in errors if isinstance(row, dict)]

    if evaluation:
        _verify(root, evaluation, gci, events, errors, failures, warnings)

    gci_errors_path = root / "gci_errors.json"
    gci_errors = [
        row for row in errors
        if (row.get("code") or row.get("error_code")) == "GCI_GATE_FAILED"
    ]
    gci_errors_path.write_text(
        json.dumps(gci_errors, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    telemetry_text, telemetry_counts = _run_telemetry(root, args.app_lines, failures)
    telemetry_path = root / "telemetry-once.jsonl"
    telemetry_path.write_text(telemetry_text, encoding="utf-8")

    derived = {
        "evaluation_summary_json": _rel(root / "evaluation-summary.json"),
        "gci_errors_json": _rel(gci_errors_path),
        "telemetry_once_jsonl": _rel(telemetry_path),
    }
    summary = _summary_payload(evaluation, gci, errors, root, derived, warnings)
    summary["telemetry_counts"] = telemetry_counts
    summary["verification"] = {
        "passed": not failures,
        "failures": failures,
        "warnings": warnings,
    }
    summary_path = root / "evaluation-summary.json"
    summary_path.write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    print(telemetry_text, end="")
    print(f"SUMMARY {json.dumps(summary, sort_keys=True)}", flush=True)

    ui_rc = 0
    if args.ui:
        ui_rc = _run_ui(REPO_ROOT)
        if ui_rc != 0:
            failures.append(f"UI evidence recorder returned rc={ui_rc}")

    if args.require_pass and evaluation.get("status") != "completed":
        failures.append(
            f"run status={evaluation.get('status')!r} is not completed (--require-pass)"
        )

    if failures:
        for item in failures:
            print(f"FAIL: {item}", file=sys.stderr)
        return 1

    print(
        "VERIFY PASS "
        f"root={_rel(root)} status={evaluation.get('status')} "
        f"events={len(events)} errors={len(errors)} gci_errors={len(gci_errors)} "
        f"telemetry_events={telemetry_counts['EVENT']} "
        f"summary={_rel(summary_path)} gci_errors_file={_rel(gci_errors_path)} "
        f"telemetry_file={_rel(telemetry_path)} ui_rc={ui_rc}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BrokenPipeError:
        raise SystemExit(0)
