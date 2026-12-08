"""Tests for the STL parser and the mesh maths."""

import math
import unittest

from printquote.samples import box, bracket_mesh, hook_mesh, open_box_mesh, ring_circle, loft
from printquote.stl import Mesh, MeshError


class TestParsing(unittest.TestCase):
    def test_binary_round_trip(self):
        triangles = box(0.0, 0.0, 0.0, 10.0, 20.0, 30.0)
        mesh = Mesh(triangles)
        data = mesh.to_binary_stl()
        again = Mesh.from_bytes(data, name="round trip")
        self.assertEqual(again.triangles, mesh.triangles)
        self.assertEqual(again.format, "binary")

    def test_ascii_stl(self):
        text = (
            "solid test\n"
            "facet normal 0 0 1\n"
            "outer loop\n"
            "vertex 0 0 0\n"
            "vertex 10 0 0\n"
            "vertex 0 10 0\n"
            "endloop\n"
            "endfacet\n"
            "endsolid test\n"
        )
        mesh = Mesh.from_bytes(text.encode("utf-8"))
        self.assertEqual(len(mesh.triangles), 1)
        self.assertEqual(mesh.format, "ascii")

    def test_empty_and_short_files(self):
        with self.assertRaises(MeshError):
            Mesh.from_bytes(b"")
        with self.assertRaises(MeshError):
            Mesh.from_bytes(b"not an stl")

    def test_ascii_without_triangles(self):
        with self.assertRaises(MeshError):
            Mesh.from_bytes(b"solid nothing here\nendsolid\n")


class TestMetrics(unittest.TestCase):
    def test_box_volume_and_area(self):
        mesh = Mesh(box(0.0, 0.0, 0.0, 10.0, 20.0, 30.0))
        metrics = mesh.analyze()
        self.assertAlmostEqual(metrics["volume_mm3"], 10 * 20 * 30, places=3)
        self.assertAlmostEqual(metrics["surface_area_mm2"], 2 * (10 * 20 + 10 * 30 + 20 * 30), places=3)
        self.assertEqual(metrics["triangle_count"], 12)
        self.assertTrue(metrics["watertight"])
        self.assertEqual(metrics["boundary_edges"], 0)
        self.assertEqual(metrics["shells"], 1)

    def test_open_box_is_not_watertight(self):
        mesh = Mesh(open_box_mesh())
        metrics = mesh.analyze()
        self.assertFalse(metrics["watertight"])
        self.assertEqual(metrics["boundary_edges"], 4)

    def test_bbox(self):
        mesh = Mesh(box(0.0, 0.0, 0.0, 10.0, 20.0, 30.0))
        dims = mesh.analyze()["bbox"]["dims"]
        self.assertEqual([round(d, 3) for d in dims], [10.0, 20.0, 30.0])

    def test_hook_has_overhang(self):
        mesh = Mesh(hook_mesh())
        metrics = mesh.analyze()
        self.assertTrue(metrics["watertight"])
        self.assertGreater(metrics["overhang_ratio"], 0.2)

    def test_bracket_volume(self):
        mesh = Mesh(bracket_mesh())
        metrics = mesh.analyze()
        expected = (80 * 6 + 6 * 54) * 60
        self.assertAlmostEqual(metrics["volume_mm3"], expected, places=2)


class TestSlicing(unittest.TestCase):
    def test_slice_of_a_box(self):
        mesh = Mesh(box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0))
        section = mesh.slice_at(5.0)
        self.assertAlmostEqual(section["area_mm2"], 100.0, places=3)
        self.assertAlmostEqual(section["perimeter_mm"], 40.0, places=3)

    def test_slice_outside_the_solid(self):
        mesh = Mesh(box(0.0, 0.0, 0.0, 10.0, 10.0, 10.0))
        section = mesh.slice_at(50.0)
        self.assertAlmostEqual(section["area_mm2"], 0.0, places=3)

    def test_layer_profile_samples(self):
        mesh = Mesh(box(0.0, 0.0, 0.0, 10.0, 10.0, 20.0))
        profile = mesh.layer_profile(10)
        self.assertEqual(len(profile["layers"]), 10)
        self.assertAlmostEqual(profile["avg_area_mm2"], 100.0, places=2)
        self.assertAlmostEqual(profile["avg_perimeter_mm"], 40.0, places=2)

    def test_profile_of_a_flat_solid(self):
        mesh = Mesh(box(0.0, 0.0, 0.0, 10.0, 10.0, 0.0))
        profile = mesh.layer_profile(8)
        self.assertEqual(profile["layers"], [])


class TestGenerators(unittest.TestCase):
    def test_loft_closes_the_solid(self):
        rings = [(0.0, ring_circle(10.0, 12)), (10.0, ring_circle(10.0, 12))]
        mesh = Mesh(loft(rings))
        self.assertTrue(mesh.analyze()["watertight"])

    def test_generated_samples_are_watertight(self):
        for builder in (bracket_mesh, hook_mesh):
            mesh = Mesh(builder())
            self.assertTrue(mesh.analyze()["watertight"], builder.__name__)
