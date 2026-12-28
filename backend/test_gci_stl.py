"""Tests for the arbitrary STL/OBJ 3D GCI source contract and case builder."""
from __future__ import annotations

import hashlib
import json
import math
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import geometry_adapter
import gci_stl
from geometry_adapter import GeometryError

CUBE_FACES = [
    ((0, 0, 0), (0, 1, 0), (1, 1, 0)),
    ((0, 0, 0), (1, 1, 0), (1, 0, 0)),
    ((0, 0, 1), (1, 0, 1), (1, 1, 1)),
    ((0, 0, 1), (1, 1, 1), (0, 1, 1)),
    ((0, 0, 0), (1, 0, 0), (1, 0, 1)),
    ((0, 0, 0), (1, 0, 1), (0, 0, 1)),
    ((1, 0, 0), (1, 1, 0), (1, 1, 1)),
    ((1, 0, 0), (1, 1, 1), (1, 0, 1)),
    ((1, 1, 0), (0, 1, 0), (0, 1, 1)),
    ((1, 1, 0), (0, 1, 1), (1, 1, 1)),
    ((0, 1, 0), (0, 0, 0), (0, 0, 1)),
    ((0, 1, 0), (0, 0, 1), (0, 1, 1)),
]

FIXTURE = Path(__file__).with_name("fixtures") / "gci-sphere.stl"
FIXTURE_MANIFEST = Path(__file__).with_name("fixtures") / "gci-sphere.manifest.json"
BOX_FIXTURE = Path(__file__).with_name("fixtures") / "gci-bluff-box.stl"
BOX_MANIFEST = Path(__file__).with_name("fixtures") / "gci-bluff-box.manifest.json"
ELLIPSOID_FIXTURE = Path(__file__).with_name("fixtures") / "gci-ellipsoid.stl"
ELLIPSOID_MANIFEST = Path(__file__).with_name("fixtures") / "gci-ellipsoid.manifest.json"


def ascii_stl(faces, name="test"):
    lines = [f"solid {name}"]
    for a, b, c in faces:
        lines.append("facet normal 0 0 0")
        lines.append("  outer loop")
        for point in (a, b, c):
            lines.append(f"    vertex {point[0]} {point[1]} {point[2]}")
        lines.append("  endloop")
        lines.append("endfacet")
    lines.append(f"endsolid {name}")
    return ("\n".join(lines) + "\n").encode("ascii")


def binary_stl(faces):
    chunks = [b"binary test".ljust(80, b" "), struct.pack("<I", len(faces))]
    for a, b, c in faces:
        chunks.append(struct.pack("<12fH", 0, 0, 0, *a, *b, *c, 0))
    return b"".join(chunks)


def obj_cube():
    vertices = [
        (0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
        (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1),
    ]
    faces = [
        (1, 4, 3, 2), (5, 6, 7, 8), (1, 2, 6, 5),
        (2, 3, 7, 6), (3, 4, 8, 7), (4, 1, 5, 8),
    ]
    lines = [f"v {x} {y} {z}" for x, y, z in vertices]
    lines.extend("f " + " ".join(str(i) for i in face) for face in faces)
    return ("\n".join(lines) + "\n").encode("ascii")


def cube_spec():
    return {
        "reference_length_m": 1.0,
        "reference_area_m2": 1.0,
        "moment_center_m": [0.5, 0.5, 0.5],
        "lift_dir": [0.0, 0.0, 1.0],
        "drag_dir": [1.0, 0.0, 0.0],
        "pitch_axis": [0.0, 1.0, 0.0],
        "speed_ms": 10.0,
        "aoa_deg": 0.0,
        "water_temp_c": 18.0,
        "salinity_psu": 35.0,
        "iterations": 100,
    }


def fixture_spec():
    return json.loads(FIXTURE_MANIFEST.read_text(encoding="utf-8"))["reference_values"]


class SourceContractTest(unittest.TestCase):
    def test_fixture_manifest_sha_matches_source(self):
        data = FIXTURE.read_bytes()
        manifest = json.loads(FIXTURE_MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(manifest["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(manifest["bytes"], len(data))
        source = gci_stl.inspect_source(data, "gci-sphere.stl", "m")
        self.assertEqual(source["sha256"], manifest["sha256"])
        self.assertTrue(source["watertight"])
        self.assertEqual(source["orientation"], "positive")
        self.assertEqual(source["components"], 1)
        self.assertTrue(source["geometry_manifest"]["watertight"])

    def test_benchmark_box_fixture_manifest_and_contract(self):
        data = BOX_FIXTURE.read_bytes()
        manifest = json.loads(BOX_MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(manifest["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(manifest["bytes"], len(data))
        source = gci_stl.inspect_source(data, "gci-bluff-box.stl", "m")
        geometry = source["geometry_manifest"]
        self.assertEqual(geometry["triangles"], 48)
        self.assertEqual(geometry["vertices"], 26)
        self.assertTrue(geometry["watertight"])
        self.assertEqual(geometry["components"], 1)
        self.assertEqual(geometry["orientation"], "positive")
        self.assertEqual(source["dimensions_m"], [2.0, 1.0, 1.0])
        self.assertAlmostEqual(source["volume_m3"], 2.0, places=6)
        reference = gci_stl.normalize_reference_values(
            manifest["reference_values"], source
        )
        self.assertEqual(reference["reference_values_source"], "explicit")
        self.assertEqual(reference["derived_fields"], [])
        self.assertEqual(reference["defaulted_fields"], [])

    def test_benchmark_ellipsoid_fixture_manifest(self):
        data = ELLIPSOID_FIXTURE.read_bytes()
        manifest = json.loads(ELLIPSOID_MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(manifest["sha256"], hashlib.sha256(data).hexdigest())
        source = gci_stl.inspect_source(data, "gci-ellipsoid.stl", "m")
        self.assertEqual(source["dimensions_m"], [1.0, 0.2, 0.2])
        self.assertTrue(source["watertight"])
        reference = gci_stl.normalize_reference_values(
            manifest["reference_values"], source
        )
        self.assertEqual(reference["reference_values_source"], "explicit")
        self.assertEqual(reference["turbulence"], "laminar")
        self.assertEqual(reference["refinement_box_level"], 4)
        self.assertFalse(reference["wall_layers"])

    def test_gci_stl_evidence_recomputes(self):
        manifest = json.loads(ELLIPSOID_MANIFEST.read_text(encoding="utf-8"))
        evidence_path = (
            Path(__file__).resolve().parent.parent / "docs" / "evidence"
            / "gci-stl-benchmark.json"
        )
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        self.assertEqual(evidence["mesh_mode"], "snappyStl3d")
        self.assertFalse(evidence["synthetic"])
        self.assertEqual(evidence["status"], "completed")
        self.assertEqual(evidence["fixture"], "gci-ellipsoid.stl")
        self.assertEqual(evidence["source"]["sha256"], manifest["sha256"])
        self.assertEqual(evidence["gate_failures"], [])
        self.assertEqual(len(evidence["levels"]), 3)
        self.assertTrue(all(level["mesh_ok"] for level in evidence["levels"]))
        self.assertTrue(all(level.get("checkmesh_all_advisory") is not None for level in evidence["levels"]))
        samples = [
            {
                "level": row["level"], "cells": row["cells"], "h_m": row["h_m"],
                "cd": row["cd"], "cl": row["cl"],
            }
            for row in evidence["levels"]
        ]
        for field in ("cd", "cl"):
            gci = gci_stl.compute_gci(samples, field)
            self.assertEqual(gci["status"], "ok", field)
            self.assertTrue(gci["converged"], field)
            stored = evidence["gci"][field]
            self.assertAlmostEqual(gci["order"], stored["order"], delta=0.02)
            self.assertAlmostEqual(gci["gci_fine_percent"], stored["gci_fine_percent"], delta=0.02)
            self.assertAlmostEqual(gci["asymptotic_ratio"], stored["asymptotic_ratio"], delta=0.02)
        # Strict -allGeometry reports concave snappy transition/snap cells as advisory.
        self.assertGreater(
            sum(level["checkmesh_all_advisory"]["concave_cells"] for level in evidence["levels"]),
            0,
        )

    def test_3dbenchy_fixture_manifest_hash(self):
        fixture = Path(__file__).with_name("fixtures") / "3dbenchy.stl"
        manifest = json.loads(
            (Path(__file__).with_name("fixtures") / "3dbenchy.manifest.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(hashlib.sha256(fixture.read_bytes()).hexdigest(), manifest["repaired_sha256"])
        self.assertEqual(manifest["triangles"], 225106)
        self.assertTrue(manifest["watertight"])
        self.assertEqual(manifest["license"], "CC0 1.0 Universal (public domain) per https://3dbenchy.com/3dbenchy")
        refs = manifest["reference_values"]
        self.assertEqual(refs["units"], "mm")
        self.assertEqual(refs["reference_length_m"], 0.02)
        self.assertEqual(refs["refinement_box_level"], 2)
        self.assertEqual(refs["iterations"], 20)
        self.assertEqual(refs["turbulence"], "laminar")
        self.assertFalse(refs["surface_features"])

    def test_accepts_ascii_binary_stl_and_obj(self):
        for data, name in (
            (ascii_stl(CUBE_FACES), "cube.stl"),
            (binary_stl(CUBE_FACES), "cube-binary.stl"),
            (obj_cube(), "cube.obj"),
        ):
            source = gci_stl.inspect_source(data, name, "m")
            self.assertEqual(source["components"], 1)
            self.assertTrue(source["watertight"])
            self.assertEqual(source["orientation"], "positive")
            self.assertAlmostEqual(source["volume_m3"], 1.0, places=6)

    def test_rejects_open_mesh(self):
        triangle = [((0, 0, 0), (1, 0, 0), (0, 1, 0))]
        with self.assertRaisesRegex(GeometryError, "watertight"):
            gci_stl.inspect_source(ascii_stl(triangle), "open.stl", "m")

    def test_rejects_nonmanifold_edges(self):
        shifted = []
        for a, b, c in CUBE_FACES:
            shifted.append((a, b, c))
            shifted.append(tuple((x + 1, y, z) for x, y, z in (a, b, c)))
        with self.assertRaisesRegex(GeometryError, "non-manifold"):
            gci_stl.inspect_source(ascii_stl(shifted), "nonmanifold.stl", "m")

    def test_rejects_inconsistent_normals(self):
        faces = list(CUBE_FACES)
        a, b, c = faces[0]
        faces[0] = (a, c, b)
        with self.assertRaisesRegex(GeometryError, "orientation is inconsistent"):
            gci_stl.inspect_source(ascii_stl(faces), "inconsistent.stl", "m")

    def test_rejects_degenerate_triangle(self):
        faces = list(CUBE_FACES) + [((0, 0, 0), (0, 0, 0), (1, 0, 0))]
        with self.assertRaisesRegex(GeometryError, "degenerate"):
            gci_stl.inspect_source(ascii_stl(faces), "degenerate.stl", "m")

    def test_rejects_disconnected_components(self):
        two = []
        for a, b, c in CUBE_FACES:
            two.append((a, b, c))
            two.append(tuple((x + 3, y, z) for x, y, z in (a, b, c)))
        with self.assertRaisesRegex(GeometryError, "disconnected components"):
            gci_stl.inspect_source(ascii_stl(two), "two.stl", "m")

    def test_rejects_negative_orientation(self):
        flipped = [(a, c, b) for a, b, c in CUBE_FACES]
        with self.assertRaisesRegex(GeometryError, "negative"):
            gci_stl.inspect_source(ascii_stl(flipped), "flipped.stl", "m")

    def test_rejects_unknown_units(self):
        with self.assertRaisesRegex(GeometryError, "units unknown"):
            gci_stl.inspect_source(ascii_stl(CUBE_FACES), "cube.stl", "furlong")
        with self.assertRaisesRegex(GeometryError, "units are required"):
            gci_stl.inspect_source(ascii_stl(CUBE_FACES), "cube.stl", "")

    def test_rejects_oversize_input(self):
        data = ascii_stl(CUBE_FACES)
        with mock.patch.object(geometry_adapter, "MAX_BYTES", len(data) - 1):
            with self.assertRaisesRegex(GeometryError, "exceeds"):
                gci_stl.inspect_source(data, "cube.stl", "m")

    def test_rejects_step_and_empty(self):
        with self.assertRaisesRegex(GeometryError, "unsupported format"):
            gci_stl.inspect_source(b"not a mesh", "design.step", "m")
        with self.assertRaisesRegex(GeometryError, "empty"):
            gci_stl.inspect_source(b"", "empty.stl", "m")

    def test_rejects_non_finite_and_tiny_scale(self):
        bad = ascii_stl(CUBE_FACES).replace(b"vertex 0 0 0", b"vertex nan 0 0", 1)
        with self.assertRaises(GeometryError):
            gci_stl.inspect_source(bad, "nan.stl", "m")
        tiny = gci_stl.inspect_source(ascii_stl(CUBE_FACES), "cube.stl", "mm")
        self.assertAlmostEqual(tiny["dimensions_m"][0], 0.001)
        tiny_bytes = ascii_stl(
            [tuple(tuple(v * 1e-6 for v in p) for p in face) for face in CUBE_FACES]
        )
        with self.assertRaisesRegex(GeometryError, "too small"):
            gci_stl.inspect_source(tiny_bytes, "tiny.stl", "m")


class BuilderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="gci_stl_")
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _build(self, name="L1", level=1, data=None, filename="gci-sphere.stl", units="m", spec=None):
        dest = self.root / name
        if data is None:
            data = FIXTURE.read_bytes()
        if spec is None:
            spec = fixture_spec()
        return dest, gci_stl.build_stl_gci_case(
            dest, data, filename, units, spec, level=level
        )

    def test_required_files_and_reference_values(self):
        dest, man = self._build(level=2)
        required = [
            "source/body.stl",
            "constant/triSurface/body.stl",
            "system/blockMeshDict",
            "system/snappyHexMeshDict",
            "system/controlDict",
            "system/fvSchemes",
            "system/fvSolution",
            "constant/transportProperties",
            "constant/turbulenceProperties",
            "0/U", "0/p", "0/k", "0/omega", "0/nut", "manifest.json",
        ]
        for relative in required:
            self.assertTrue((dest / relative).is_file(), relative)
        self.assertEqual(man["mode"], "snappyStl3d")
        self.assertEqual(man["wall_patch"], "body")
        self.assertEqual(man["source"]["sha256"], hashlib.sha256(FIXTURE.read_bytes()).hexdigest())
        self.assertEqual(
            (dest / "source/body.stl").read_bytes(), FIXTURE.read_bytes()
        )
        self.assertEqual(
            (dest / "constant/triSurface/body.stl").read_bytes(), FIXTURE.read_bytes()
        )
        control = (dest / "system/controlDict").read_text(encoding="utf-8")
        ref = man["reference_values"]
        self.assertEqual(ref["reference_values_source"], "explicit")
        self.assertEqual(ref["derived_fields"], [])
        self.assertIn(f"magUInf         {gci_stl._f(ref['speed_ms'])};", control)
        self.assertIn(f"lRef            {gci_stl._f(ref['reference_length_m'])};", control)
        self.assertIn(f"Aref            {gci_stl._f(ref['reference_area_m2'])};", control)
        self.assertIn("patches         (body);", control)
        self.assertIn(f"endTime         {ref['iterations']};", control)
        self.assertNotIn("NACA", control)
        self.assertNotIn("wing", control)
        snappy = (dest / "system/snappyHexMeshDict").read_text(encoding="utf-8")
        self.assertIn("refinementSurfaces", snappy)
        self.assertIn("name body;", snappy)
        self.assertNotIn("NACA", snappy)
        block = (dest / "system/blockMeshDict").read_text(encoding="utf-8")
        self.assertIn("object      blockMeshDict;", block)
        self.assertIn("inlet", block)
        self.assertIn("outlet", block)
        self.assertIn("farfield", block)

    def test_domain_contains_body_and_location_is_in_fluid(self):
        dest, man = self._build(level=1)
        bounds = man["source"]["bounds_m"]
        box = man["domain"]["box"]
        dims = man["source"]["dimensions_m"]
        length = man["reference_values"]["reference_length_m"]
        self.assertLess(box["x0"], bounds["min"][0])
        self.assertGreater(box["x1"], bounds["max"][0])
        self.assertLessEqual(bounds["min"][0] - box["x0"], 4.0 * length + 1e-9)
        self.assertGreaterEqual(box["x1"] - bounds["max"][0], 8.0 * length - 1e-9)
        location = man["domain"]["location_in_mesh"]
        self.assertLess(location[0], bounds["min"][0])
        self.assertTrue(box["x0"] < location[0] < box["x1"])
        self.assertTrue(box["y0"] < location[1] < box["y1"])
        self.assertTrue(box["z0"] < location[2] < box["z1"])
        expected_volume = (
            (bounds["max"][0] + 8 * length - (bounds["min"][0] - 4 * length))
            * ((bounds["max"][1] + 4 * length) - (bounds["min"][1] - 4 * length))
            * ((bounds["max"][2] + 4 * length) - (bounds["min"][2] - 4 * length))
        )
        self.assertAlmostEqual(man["domain_volume_m3"], expected_volume, places=9)
        self.assertAlmostEqual(max(dims), 0.1, places=9)
        self.assertAlmostEqual(min(dims), 0.1, places=9)

    def test_two_runs_byte_identical(self):
        dest_a, man_a = self._build(name="a", level=2)
        dest_b, man_b = self._build(name="b", level=2)
        self.assertEqual(man_a, man_b)
        files_a = {p.relative_to(dest_a).as_posix(): p.read_bytes() for p in dest_a.rglob("*") if p.is_file()}
        files_b = {p.relative_to(dest_b).as_posix(): p.read_bytes() for p in dest_b.rglob("*") if p.is_file()}
        self.assertEqual(sorted(files_a), sorted(files_b))
        for relative in files_a:
            self.assertEqual(files_a[relative], files_b[relative], relative)

    def test_changed_source_and_level_change_manifest(self):
        dest_a, man_a = self._build(name="a", level=1)
        dest_b, man_b = self._build(name="b", level=2)
        self.assertEqual(man_a["source"]["sha256"], man_b["source"]["sha256"])
        self.assertNotEqual(man_a["level"], man_b["level"])
        self.assertNotEqual(man_a["file_hashes"]["system/blockMeshDict"], man_b["file_hashes"]["system/blockMeshDict"])
        self.assertGreater(man_b["planned_cells"], man_a["planned_cells"])
        changed = FIXTURE.read_bytes().replace(b"solid gci-sphere", b"solid gci-sphere-v2", 1)
        dest_c, man_c = self._build(name="c", level=1, data=changed)
        self.assertNotEqual(man_a["source"]["sha256"], man_c["source"]["sha256"])
        self.assertEqual(man_c["source"]["stored_sha256"], hashlib.sha256(changed).hexdigest())
        self.assertNotEqual(man_a["file_hashes"]["source/body.stl"], man_c["file_hashes"]["source/body.stl"])
        self.assertTrue((dest_c / "source/body.stl").is_file())
        self.assertTrue((dest_a / "manifest.json").is_file())

    def test_mm_source_is_scaled_to_metres_for_openfoam(self):
        original = ascii_stl(CUBE_FACES)
        spec = cube_spec()
        spec["reference_length_m"] = 0.001
        spec["reference_area_m2"] = 1e-6
        spec["moment_center_m"] = [0.0005, 0.0005, 0.0005]
        spec["speed_ms"] = 0.01
        dest, man = self._build(
            name="mmcase", level=1, data=original, filename="cube.stl", units="mm", spec=spec
        )
        self.assertEqual(man["source"]["conversion"], "binary_stl_unit_scale_to_m_v1")
        self.assertTrue(man["source"]["converted"])
        self.assertEqual(man["source"]["sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual((dest / "source/body.stl").read_bytes(), original)
        tri_bytes = (dest / "constant/triSurface/body.stl").read_bytes()
        self.assertEqual(
            hashlib.sha256(tri_bytes).hexdigest(), man["source"]["tri_surface_sha256"]
        )
        self.assertNotEqual(man["source"]["sha256"], man["source"]["tri_surface_sha256"])
        scaled = gci_stl.inspect_source(tri_bytes, "body.stl", "m")
        self.assertEqual(scaled["dimensions_m"], [0.001, 0.001, 0.001])
        self.assertAlmostEqual(scaled["volume_m3"], 1e-9, places=15)

    def test_obj_conversion_records_both_hashes(self):
        data = obj_cube()
        dest, man = self._build(
            name="objcase",
            level=1,
            data=data,
            filename="cube.obj",
            spec=cube_spec(),
        )
        self.assertEqual(man["source"]["conversion"], "obj_to_ascii_stl_v1")
        self.assertTrue(man["source"]["converted"])
        self.assertEqual(man["source"]["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual((dest / "source/body.obj").read_bytes(), data)
        self.assertNotEqual(man["source"]["sha256"], man["source"]["tri_surface_sha256"])
        converted = (dest / "constant/triSurface/body.stl").read_bytes()
        self.assertEqual(
            hashlib.sha256(converted).hexdigest(), man["source"]["tri_surface_sha256"]
        )
        parsed = gci_stl.inspect_source(converted, "body.stl", "m")
        self.assertAlmostEqual(parsed["volume_m3"], 1.0, places=4)
        self.assertIn("0/omega", [p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()])

    def test_derived_reference_values_are_tagged(self):
        spec = {"speed_ms": 10.0, "iterations": 80, "water_temp_c": 18.0, "salinity_psu": 35.0}
        dest, man = self._build(name="derived", level=1, spec=spec)
        ref = man["reference_values"]
        self.assertEqual(ref["reference_values_source"], "derived_from_bounds")
        self.assertIn("reference_length_m", ref["derived_fields"])
        self.assertIn("reference_area_m2", ref["derived_fields"])
        self.assertIn("moment_center_m", ref["derived_fields"])
        self.assertIn("lift_dir", ref["defaulted_fields"])
        self.assertTrue(ref["warnings"])
        self.assertAlmostEqual(ref["reference_length_m"], 0.1, places=9)
        self.assertAlmostEqual(ref["reference_area_m2"], 0.01, places=9)
        self.assertEqual(ref["moment_center_m"], [0.0, 0.0, 0.0])

    def test_angle_of_attack_rotates_velocity_and_axes(self):
        spec = cube_spec()
        spec["aoa_deg"] = 4.5
        dest, man = self._build(
            name="aoa", level=1, data=ascii_stl(CUBE_FACES), filename="cube.stl", spec=spec
        )
        ref = man["reference_values"]
        alpha = math.radians(4.5)
        self.assertAlmostEqual(ref["drag_dir"][0], math.cos(alpha), places=9)
        self.assertAlmostEqual(ref["drag_dir"][2], math.sin(alpha), places=9)
        self.assertAlmostEqual(ref["lift_dir"][0], -math.sin(alpha), places=9)
        self.assertAlmostEqual(ref["lift_dir"][2], math.cos(alpha), places=9)
        self.assertAlmostEqual(ref["u_inf_vector"][0], 10.0 * math.cos(alpha), places=9)
        self.assertAlmostEqual(ref["u_inf_vector"][2], 10.0 * math.sin(alpha), places=9)
        control = (dest / "system/controlDict").read_text(encoding="utf-8")
        self.assertIn("dragDir", control)
        self.assertIn("liftDir", control)
        velocity = (dest / "0/U").read_text(encoding="utf-8")
        self.assertIn("9.96917333733 0 0.784590957278", velocity)

    def test_laminar_box_refinement_and_surface_feature_options(self):
        spec = cube_spec()
        spec.update({
            "refinement_box_level": 2,
            "refinement_box_margin": 0.1,
            "surface_features": False,
            "turbulence": "laminar",
        })
        data = ascii_stl(CUBE_FACES)
        dest, man = self._build(
            name="lamopt",
            level=1,
            data=data,
            filename="cube.stl",
            spec=spec,
        )
        self.assertEqual(man["turbulence_model"], "laminar")
        self.assertEqual(man["refinement_box"]["level"], 2)
        self.assertEqual(man["refinement_box"]["box"]["min"], [-0.1, -0.1, -0.1])
        self.assertEqual(man["refinement_box"]["box"]["max"], [1.1, 1.1, 1.1])
        self.assertFalse(man["surface_features"])
        self.assertTrue((dest / "0/U").is_file())
        self.assertTrue((dest / "0/p").is_file())
        for absent in ("0/k", "0/omega", "0/epsilon", "0/nut"):
            self.assertFalse((dest / absent).exists(), absent)
        self.assertFalse((dest / "system/surfaceFeatureExtractDict").exists())
        turb = (dest / "constant/turbulenceProperties").read_text(encoding="utf-8")
        self.assertIn("simulationType  laminar;", turb)
        snappy = (dest / "system/snappyHexMeshDict").read_text(encoding="utf-8")
        self.assertIn("bodyBox", snappy)
        self.assertIn("levels ((1e15 2));", snappy)
        self.assertIn("features ();", snappy)
        self.assertNotIn("body.eMesh", snappy)

        dest2 = self.root / "featopt"
        spec2 = cube_spec()
        spec2.update({"refinement_box_level": 0, "surface_features": True})
        man2 = gci_stl.build_stl_gci_case(
            dest2, data, "cube.stl", "m", spec2, level=1
        )
        self.assertTrue(man2["surface_features"])
        self.assertIsNone(man2["refinement_box"])
        self.assertTrue((dest2 / "system/surfaceFeatureExtractDict").is_file())
        snappy2 = (dest2 / "system/snappyHexMeshDict").read_text(encoding="utf-8")
        self.assertIn('file "body.eMesh";', snappy2)

    def test_obj_mm_units_are_scaled_in_converted_trisurface(self):
        data = obj_cube()
        spec = cube_spec()
        spec["reference_length_m"] = 0.001
        spec["reference_area_m2"] = 1e-6
        spec["moment_center_m"] = [0.0005, 0.0005, 0.0005]
        spec["speed_ms"] = 0.01
        dest, man = self._build(
            name="objmm", level=1, data=data, filename="cube.obj", units="mm", spec=spec
        )
        self.assertEqual(
            man["source"]["conversion"], "obj_to_ascii_stl_v1+unit_scale_to_m"
        )
        self.assertEqual((dest / "source/body.obj").read_bytes(), data)
        converted = (dest / "constant/triSurface/body.stl").read_bytes()
        scaled = gci_stl.inspect_source(converted, "body.stl", "m")
        self.assertEqual(scaled["dimensions_m"], [0.001, 0.001, 0.001])

    def test_kepsilon_variant_writes_epsilon(self):
        dest, man = self._build(
            name="keps",
            level=1,
            data=ascii_stl(CUBE_FACES),
            filename="cube.stl",
            spec=cube_spec(),
        )
        dest2 = self.root / "keps2"
        man2 = gci_stl.build_stl_gci_case(
            dest2,
            ascii_stl(CUBE_FACES),
            "cube.stl",
            "m",
            cube_spec(),
            level=1,
            turbulence="kEpsilon",
        )
        self.assertEqual(man2["turbulence_model"], "kEpsilon")
        self.assertTrue((dest2 / "0/epsilon").is_file())
        self.assertFalse((dest2 / "0/omega").is_file())
        self.assertIn("kEpsilon", (dest2 / "constant/turbulenceProperties").read_text())
        self.assertEqual(man["turbulence_model"], "kOmegaSST")

    def test_wall_layers_policy_recorded(self):
        dest, man = self._build(name="layers", level=1, data=ascii_stl(CUBE_FACES), filename="cube.stl", spec=cube_spec())
        self.assertFalse(man["wall_layers"])
        self.assertIn("addLayers       false;", (dest / "system/snappyHexMeshDict").read_text())
        dest2 = self.root / "layers2"
        man2 = gci_stl.build_stl_gci_case(
            dest2,
            ascii_stl(CUBE_FACES),
            "cube.stl",
            "m",
            cube_spec(),
            level=1,
            wall_layers=True,
        )
        self.assertTrue(man2["wall_layers"])
        self.assertIn("addLayers       true;", (dest2 / "system/snappyHexMeshDict").read_text())
        self.assertIn("body { nSurfaceLayers 5; }", (dest2 / "system/snappyHexMeshDict").read_text())

    def test_invalid_level_or_iterations_rejected(self):
        with self.assertRaises(ValueError):
            gci_stl.build_stl_gci_case(
                self.root / "bad", FIXTURE.read_bytes(), "gci-sphere.stl", "m",
                fixture_spec(), level=9,
            )
        with self.assertRaises(ValueError):
            gci_stl.build_stl_gci_case(
                self.root / "bad2", FIXTURE.read_bytes(), "gci-sphere.stl", "m",
                fixture_spec(), level=1, iterations=5,
            )

    def test_cli_help_and_build(self):
        proc = subprocess.Popen(
            [sys.executable, "-m", "gci_stl", "--help"],
            cwd=str(Path(__file__).resolve().parent),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        out, err = proc.communicate()
        self.assertEqual(proc.returncode, 0, err)
        self.assertIn("--input", out)
        cli_out = self.root / "cli-out"
        proc2 = subprocess.Popen(
            [
                sys.executable, "-m", "gci_stl",
                "--input", str(FIXTURE),
                "--units", "m",
                "--level", "1",
                "--out", str(cli_out),
                "--reference-length-m", "0.1",
                "--reference-area-m2", "0.0078539816",
                "--moment-center-m", "0", "0", "0",
                "--lift-dir", "0", "0", "1",
                "--drag-dir", "1", "0", "0",
                "--pitch-axis", "0", "1", "0",
                "--speed-ms", "10",
                "--water-temp-c", "18",
                "--salinity-psu", "35",
                "--iterations", "80",
            ],
            cwd=str(Path(__file__).resolve().parent),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        out2, err2 = proc2.communicate()
        self.assertEqual(proc2.returncode, 0, err2)
        self.assertTrue((cli_out / "manifest.json").is_file())
        self.assertTrue((cli_out / "system/blockMeshDict").is_file())
        self.assertTrue(out2)


class FinalizeTest(unittest.TestCase):
    def _source(self):
        return gci_stl.inspect_source(FIXTURE.read_bytes(), "gci-sphere.stl", "m")

    def _reference(self):
        return gci_stl.normalize_reference_values(fixture_spec(), self._source())

    def test_requires_both_cd_and_cl_to_complete(self):
        source = self._source()
        reference = self._reference()
        domain = gci_stl.domain_for_source(source, reference)
        evidence = json.loads(
            (Path(__file__).resolve().parent.parent / "docs" / "evidence"
             / "hydrofoil-gci-structured-2d.json").read_text(encoding="utf-8")
        )
        passing_levels = [
            {"level": row["level"], "cells": row["cells"], "cd": row["cd"], "cl": row["cl"], "mesh_ok": True}
            for row in evidence["levels"]
        ]
        for row in passing_levels:
            row["h_m"] = (domain["volume_m3"] / row["cells"]) ** (1 / 3)
        passing = gci_stl.finalize_stl_gci(
            source, reference, passing_levels, synthetic=False, method="test",
            note="test", iterations=100, domain_volume_m3=domain["volume_m3"],
        )
        self.assertEqual(passing["gci"]["cd"]["status"], "ok")
        self.assertEqual(passing["gci"]["cl"]["status"], "ok")
        self.assertEqual(passing["status"], "completed")
        # Same Cd sequence, but make Cl oscillatory: status must be inconclusive.
        broken_levels = [dict(row) for row in passing_levels]
        broken_levels[0]["cl"] = 0.002
        broken_levels[1]["cl"] = 0.001
        broken_levels[2]["cl"] = 0.0025
        broken = gci_stl.finalize_stl_gci(
            source, reference, broken_levels, synthetic=False, method="test",
            note="test", iterations=100, domain_volume_m3=domain["volume_m3"],
        )
        self.assertEqual(broken["gci"]["cd"]["status"], "ok")
        self.assertNotEqual(broken["gci"]["cl"]["status"], "ok")
        self.assertEqual(broken["status"], "inconclusive")

    def test_parse_checkmesh_boundary_residual_and_drift(self):
        check = gci_stl.parse_checkmesh_log(
            "    cells:            1234\n"
            "    Mesh non-orthogonality Max: 12.5 average: 2.0\n"
            "    Max skewness = 0.75 OK.\nMesh OK.\n"
        )
        self.assertEqual(check["cells"], 1234)
        self.assertTrue(check["mesh_ok"])
        self.assertEqual(check["failed_mesh_checks"], 0)
        self.assertAlmostEqual(check["max_non_orthogonality"], 12.5)
        self.assertAlmostEqual(check["max_skewness"], 0.75)
        bad = gci_stl.parse_checkmesh_log(
            "    cells: 10\n ***Concave cells (using face planes) found, number of cells: 3\n"
            "Failed 1 mesh checks.\n"
        )
        self.assertFalse(bad["mesh_ok"])
        self.assertEqual(bad["failed_mesh_checks"], 1)
        self.assertEqual(bad["concave_cells"], 3)
        boundary = """
        FoamFile
        {
            version 2.0;
        }
        2
        (
            inlet
            {
                type patch;
                nFaces 10;
                startFace 100;
            }
            body
            {
                type wall;
                inGroups 1(wall);
                nFaces 20;
                startFace 110;
            }
        )
        """
        patches = gci_stl.parse_boundary_patches(boundary)
        self.assertEqual(set(patches), {"inlet", "body"})
        self.assertEqual(patches["body"]["type"], "wall")
        self.assertEqual(patches["body"]["n_faces"], 20)
        self.assertEqual(gci_stl.validate_wall_patch(patches, "body"), "body")
        with self.assertRaises(ValueError):
            gci_stl.validate_wall_patch(patches, "inlet")
        with self.assertRaises(ValueError):
            gci_stl.validate_wall_patch(patches, "missing")
        residual_text = (
            "Solving for Ux, Initial residual = 1.0, Final residual = 1\n"
            "Solving for Ux, Initial residual = 0.0005, Final residual = 1e-6\n"
            "Solving for p, Initial residual = 0.9, Final residual = 1\n"
            "Solving for p, Initial residual = 0.0002, Final residual = 1e-6\n"
        )
        residuals = gci_stl.parse_residual_history(residual_text)
        self.assertAlmostEqual(residuals["Ux"]["orders_decrease"], math.log10(2000), places=6)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "coefficient.dat"
            lines = ["# Time Cd Cl"] + [f"{index} 0.500 0.100" for index in range(1, 25)]
            lines.append("25 0.505 0.100")
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            drift = gci_stl.coefficient_drift(path, window=20)
            self.assertEqual(drift["rows"], 25)
            self.assertAlmostEqual(drift["cd_drift_percent"], 0.005 / 0.505 * 100.0, places=6)
            self.assertAlmostEqual(drift["cl_drift_percent"], 0.0, places=9)


if __name__ == "__main__":
    unittest.main()
