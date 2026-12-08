"""Contract tests: the front end and the API must agree."""

import base64
import os
import re
import unittest

from printquote.engine import VERDICTS, build_quote
from printquote.samples import get_sample

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), "r") as handle:
        return handle.read()


class TestMarkup(unittest.TestCase):
    def setUp(self):
        self.html = read("static", "index.html")
        self.js = read("static", "app.js")
        self.css = read("static", "styles.css")

    def test_html_has_the_elements_the_script_uses(self):
        ids = set(re.findall(r'id="([^"]+)"', self.html))
        used = set(re.findall(r'getElementById[(]"([^"]+)"[)]', self.js))
        self.assertTrue(used)
        self.assertEqual(used - ids, set())

    def test_script_calls_the_endpoints_that_exist(self):
        calls = set(re.findall(r'fetch[(]"/api/([a-z]+)', self.js))
        self.assertTrue(calls)
        source = read("app.py")
        for path in calls:
            self.assertIn("/api/" + path, source)

    def test_every_verdict_has_a_style(self):
        for _threshold, key, _label in VERDICTS:
            self.assertIn(".v-" + key, self.css)

    def test_export_formats_match_the_api(self):
        formats = set(re.findall(r'data-format="([^"]+)"', self.html))
        self.assertTrue(formats)
        source = read("printquote", "exporters.py") + read("app.py")
        for fmt in formats:
            self.assertIn('"' + fmt + '"', source)

    def test_stylesheet_is_linked(self):
        self.assertIn("/static/styles.css", self.html)
        self.assertIn("/static/app.js", self.html)


class TestResponseShape(unittest.TestCase):
    def test_fields_the_front_end_reads_are_present(self):
        from printquote.stl import Mesh

        sample = get_sample("bracket_batch")
        mesh = Mesh.from_bytes(base64.b64decode(sample["stl_base64"]))
        data = build_quote(sample["brief"], mesh=mesh).as_dict()
        for key in (
            "score", "verdict", "verdict_label", "profile_label", "axes",
            "caps_applied", "findings", "coverage", "geometry", "plan",
            "costs", "ladder", "capacity", "job",
        ):
            self.assertIn(key, data)
        for key in ("name", "customer", "quantity", "material_label", "color"):
            self.assertIn(key, data["job"])
        for key in (
            "quantity", "unit_price", "unit_cost", "margin_per_unit_pct",
            "order_total", "material_cost", "machine_cost", "setup_per_unit",
            "labor_cost", "packaging_cost", "shipping_cost", "waste_cost",
            "payment_fee_amount", "margin_amount",
        ):
            self.assertIn(key, data["costs"])
        for key in ("print_minutes", "total_material_g", "layers", "print_speed_mm_s",
                    "perimeters", "infill_pct", "layer_height_mm", "nozzle_width_mm"):
            self.assertIn(key, data["plan"])
        for key in ("ship_date", "due_date", "days_late", "machine_hours_needed",
                    "queue_hours", "available_hours_per_day", "days_of_machine_time",
                    "postprocess_days", "shipping_days", "parts_per_build", "prints_needed"):
            self.assertIn(key, data["capacity"])
        for axis in data["axes"]:
            for key in ("key", "label", "weight", "score", "cap_reason"):
                self.assertIn(key, axis)
