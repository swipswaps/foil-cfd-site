"""Tests for the dependency-free CAD export adapter.

These are the hidden, no-user layer of the geometry test matrix. They prove
that STL/OBJ exports from any CAD tool normalize to the same manifest before
the backend sees them.
"""
from __future__ import annotations

import math
import struct
import unittest
from pathlib import Path
from unittest import mock

import geometry_adapter
from geometry_adapter import GeometryError, inspect_mesh_bytes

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


def ascii_stl(faces):
    lines = ["solid test"]
    for a, b, c in faces:
        lines.append("facet normal 0 0 0")
        lines.append("  outer loop")
        for point in (a, b, c):
            lines.append(f"    vertex {point[0]} {point[1]} {point[2]}")
        lines.append("  endloop")
        lines.append("endfacet")
    lines.append("endsolid test")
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


class GeometryAdapterTest(unittest.TestCase):
    def assert_cube(self, manifest, fmt="stl"):
        self.assertEqual(manifest["format"], fmt)
        self.assertEqual(manifest["vertices"], 8)
        self.assertEqual(manifest["triangles"], 12)
        self.assertTrue(manifest["watertight"])
        self.assertEqual(manifest["boundary_edges"], 0)
        self.assertEqual(manifest["nonmanifold_edges"], 0)
        self.assertEqual(manifest["inconsistent_edges"], 0)
        self.assertEqual(manifest["degenerate_triangles"], 0)
        self.assertEqual(manifest["components"], 1)
        self.assertAlmostEqual(manifest["volume"], 1.0, places=6)
        self.assertAlmostEqual(manifest["surface_area"], 6.0, places=6)
        self.assertEqual(manifest["dimensions"], [1.0, 1.0, 1.0])
        self.assertEqual(manifest["orientation"], "positive")

    def test_ascii_stl_cube(self):
        manifest = inspect_mesh_bytes(ascii_stl(CUBE_FACES), "cube.stl")
        self.assert_cube(manifest)
        self.assertEqual(len(manifest["source"]["sha256"]), 64)
        self.assertEqual(manifest["source"]["bytes"], len(ascii_stl(CUBE_FACES)))

    def test_binary_stl_cube(self):
        manifest = inspect_mesh_bytes(binary_stl(CUBE_FACES), "cube.stl")
        self.assert_cube(manifest)

    def test_obj_cube_quads_are_triangulated(self):
        manifest = inspect_mesh_bytes(obj_cube(), "cube.obj")
        self.assert_cube(manifest, "obj")

    def test_units_convert_to_metres(self):
        manifest = inspect_mesh_bytes(ascii_stl(CUBE_FACES), "cube.stl", "mm")
        self.assertEqual(manifest["scale_to_m"], 0.001)
        for value in manifest["dimensions_m"]:
            self.assertAlmostEqual(value, 0.001, places=12)
        self.assertAlmostEqual(manifest["volume_m3"], 1e-9, places=18)
        self.assertAlmostEqual(manifest["surface_area_m2"], 6e-6, places=15)
        self.assertEqual(manifest["warnings"], [])

    def test_open_mesh_is_not_watertight(self):
        triangle = [((0, 0, 0), (1, 0, 0), (0, 1, 0))]
        manifest = inspect_mesh_bytes(ascii_stl(triangle), "open.stl")
        self.assertFalse(manifest["watertight"])
        self.assertEqual(manifest["boundary_edges"], 3)
        self.assertIn("mesh is not closed/manifold; CFD meshing may leak", manifest["warnings"])
        self.assertAlmostEqual(manifest["volume"], 0.0, places=12)

    def test_unknown_units_are_explicit(self):
        manifest = inspect_mesh_bytes(ascii_stl(CUBE_FACES), "cube.stl")
        self.assertIsNone(manifest["scale_to_m"])
        self.assertIsNone(manifest["dimensions_m"])
        self.assertIn("units unknown; dimensions are in source units", manifest["warnings"])

    def test_rejects_unsupported_and_invalid_input(self):
        with self.assertRaises(GeometryError):
            inspect_mesh_bytes(b"solid empty\nendsolid empty\n", "empty.stl")
        with self.assertRaises(GeometryError):
            inspect_mesh_bytes(b"not a mesh", "design.step")
        with self.assertRaises(GeometryError):
            inspect_mesh_bytes(b"", "empty.stl")

    def test_committed_cube_fixture(self):
        fixture = Path(__file__).with_name("fixtures") / "cube.stl"
        manifest = inspect_mesh_bytes(fixture.read_bytes(), fixture.name, "mm")
        self.assert_cube(manifest)
        self.assertAlmostEqual(manifest["volume_m3"], 1e-9, places=18)

    def test_committed_gci_sphere_fixture(self):
        fixture = Path(__file__).with_name("fixtures") / "gci-sphere.stl"
        manifest = inspect_mesh_bytes(fixture.read_bytes(), fixture.name, "m")
        self.assertEqual(manifest["vertices"], 162)
        self.assertEqual(manifest["triangles"], 320)
        self.assertTrue(manifest["watertight"])
        self.assertEqual(manifest["components"], 1)
        self.assertEqual(manifest["orientation"], "positive")
        self.assertAlmostEqual(manifest["dimensions"][0], 0.1, places=6)
        self.assertAlmostEqual(manifest["volume_m3"], 4.0 / 3.0 * math.pi * 0.05 ** 3, delta=2e-5)

    def test_manifest_is_deterministic(self):
        data = ascii_stl(CUBE_FACES)
        first = inspect_mesh_bytes(data, "cube.stl")
        second = inspect_mesh_bytes(data, "cube.stl")
        self.assertEqual(first, second)
        self.assertFalse(math.isnan(first["volume"]))

    def test_disconnected_closed_shells_report_two_components(self):
        shifted = []
        for a, b, c in CUBE_FACES:
            shifted.append((a, b, c))
            shifted.append(tuple((x + 3, y, z) for x, y, z in (a, b, c)))
        manifest = inspect_mesh_bytes(ascii_stl(shifted), "two-cubes.stl")
        self.assertTrue(manifest["watertight"])
        self.assertEqual(manifest["components"], 2)
        self.assertEqual(manifest["orientation"], "positive")

    def test_negative_orientation_is_reported(self):
        flipped = [(a, c, b) for a, b, c in CUBE_FACES]
        manifest = inspect_mesh_bytes(ascii_stl(flipped), "flipped.stl")
        self.assertTrue(manifest["watertight"])
        self.assertEqual(manifest["components"], 1)
        self.assertEqual(manifest["orientation"], "negative")

    def test_non_finite_coordinates_rejected(self):
        data = ascii_stl(CUBE_FACES).replace(
            b"vertex 0 0 0", b"vertex nan 0 0", 1
        )
        with self.assertRaises(GeometryError):
            inspect_mesh_bytes(data, "nan.stl")
        data_inf = ascii_stl(CUBE_FACES).replace(
            b"vertex 0 0 0", b"vertex inf 0 0", 1
        )
        with self.assertRaises(GeometryError):
            inspect_mesh_bytes(data_inf, "inf.stl")

    def test_oversize_input_rejected_with_patched_limit(self):
        data = ascii_stl(CUBE_FACES)
        with mock.patch.object(geometry_adapter, "MAX_BYTES", len(data) - 1):
            with self.assertRaises(GeometryError):
                inspect_mesh_bytes(data, "cube.stl")


if __name__ == "__main__":
    unittest.main()
