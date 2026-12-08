"""Tests for the brief parser, the quote engine, the rules and the exports."""

import base64
import datetime
import unittest

from printquote.brief import parse_brief
from printquote.engine import PROFILES, build_quote
from printquote.exporters import (
    cost_lines_csv,
    findings_csv,
    job_card,
    price_ladder_csv,
    to_json,
    to_markdown,
)
from printquote.samples import get_sample, sample_list
from printquote.stl import Mesh


def sample_quote(sample_id, profile="general", today=None):
    data = get_sample(sample_id, today=today)
    mesh = Mesh.from_bytes(base64.b64decode(data["stl_base64"]), name=data["title"])
    return build_quote(data["brief"], mesh=mesh, profile=profile, today=today)


class TestBrief(unittest.TestCase):
    def test_sections_and_aliases(self):
        brief = parse_brief(
            "[Meta]\nJob name | Widget\nQty | 12\nMaterial | PETG\n\n"
            "[Machine]\nRate per hour | 9.5\nBuild volume mm | 250,210,220\n\n"
            "[Costs]\nMargin pct | 40\n"
        )
        self.assertEqual(brief.text_value("job_name"), "Widget")
        self.assertEqual(brief.number("quantity"), 12)
        self.assertEqual(brief.text_value("material"), "PETG")
        self.assertEqual(brief.number("hourly_rate"), 9.5)
        self.assertEqual(brief.build_volume(), (250.0, 210.0, 220.0))
        self.assertEqual(brief.number("margin_pct"), 40)

    def test_defaults_when_missing(self):
        brief = parse_brief("[Meta]\nJob name | Widget\n")
        self.assertEqual(brief.value("quantity"), 1)
        self.assertEqual(brief.value("margin_pct"), 35.0)
        self.assertFalse(brief.has("material"))

    def test_due_date_parsing(self):
        brief = parse_brief("[Meta]\nDue date | 2026-12-24\n")
        self.assertEqual(brief.due_date_value(), datetime.date(2026, 12, 24))

    def test_pipe_colon_and_equals_all_work(self):
        brief = parse_brief("[Meta]\nJob name | a\nQuantity: 4\nMaterial = PLA\n")
        self.assertEqual(brief.number("quantity"), 4)
        self.assertEqual(brief.text_value("material"), "PLA")


class TestSamples(unittest.TestCase):
    def test_every_sample_quotes(self):
        self.assertEqual(len(sample_list()), 6)
        for sample in sample_list():
            quote = sample_quote(sample["id"])
            data = quote.as_dict()
            self.assertGreater(data["score"], 0)
            self.assertIn(data["verdict"], (
                "ready_to_quote", "quote_with_notes", "revise_the_quote", "not_ready"
            ))

    def test_clean_sample_scores_full_marks(self):
        data = sample_quote("bracket_batch").as_dict()
        self.assertEqual(data["findings"], [])
        self.assertEqual(data["score"], 100.0)
        self.assertEqual(data["verdict"], "ready_to_quote")
        self.assertGreater(data["costs"]["unit_price"], data["costs"]["unit_cost"])

    def test_scale_error_is_critical(self):
        data = sample_quote("metre_export").as_dict()
        ids = [finding["id"] for finding in data["findings"]]
        self.assertIn("MESH-014", ids)
        self.assertEqual(data["verdict"], "not_ready")
        self.assertLessEqual(data["score"], 30)

    def test_open_mesh_is_critical(self):
        data = sample_quote("open_shell").as_dict()
        severities = dict((f["id"], f["severity"]) for f in data["findings"])
        self.assertEqual(severities.get("MESH-002"), "critical")
        self.assertEqual(severities.get("COST-001"), "critical")
        self.assertLessEqual(data["score"], 45)

    def test_heavy_overhang_is_flagged(self):
        data = sample_quote("hook_run").as_dict()
        ids = [finding["id"] for finding in data["findings"]]
        self.assertIn("MESH-010", ids)

    def test_rush_job_is_late(self):
        data = sample_quote("rush_prototype").as_dict()
        self.assertGreater(data["capacity"]["days_late"], 0)
        ids = [finding["id"] for finding in data["findings"]]
        self.assertIn("CAP-003", ids)


class TestQuoteMath(unittest.TestCase):
    def test_price_ladder_falls_with_volume(self):
        data = sample_quote("bracket_batch").as_dict()
        prices = [row["unit_price"] for row in data["ladder"]]
        self.assertEqual(prices, sorted(prices, reverse=True))
        self.assertGreater(data["ladder"][-1]["discount_pct"], 0)

    def test_price_covers_cost_and_margin(self):
        data = sample_quote("volume_batch").as_dict()
        costs = data["costs"]
        self.assertGreater(costs["unit_price"], costs["unit_cost"])
        self.assertAlmostEqual(costs["unit_price"] * costs["quantity"], costs["order_total"], places=1)

    def test_capital_and_ship_date_are_derived(self):
        data = sample_quote("bracket_batch").as_dict()
        self.assertGreater(data["capacity"]["machine_hours_needed"], 0)
        self.assertTrue(data["capacity"]["ship_date"])
        self.assertGreater(data["capacity"]["parts_per_build"], 0)

    def test_manual_mode_without_a_model(self):
        brief = (
            "[Meta]\nJob name | Plain block\nQuantity | 3\nMaterial | PLA\n"
            "[Machine]\nHourly rate | 10\nBuild volume mm | 256,256,256\n"
            "[Costs]\nMargin pct | 35\nMaterial price per kg | 22\n"
            "[Part]\nWidth mm | 50\nDepth mm | 40\nHeight mm | 20\n"
        )
        data = build_quote(brief).as_dict()
        self.assertEqual(data["plan"]["source"], "manual")
        self.assertGreater(data["costs"]["unit_price"], 0)
        self.assertGreater(data["plan"]["print_minutes"], 0)

    def test_missing_geometry_is_capped(self):
        data = build_quote("[Meta]\nJob name | Nothing\n").as_dict()
        ids = [finding["id"] for finding in data["findings"]]
        self.assertIn("MESH-001", ids)
        self.assertLessEqual(data["score"], 30)

    def test_profile_changes_the_weighting(self):
        general = sample_quote("hook_run", profile="general").as_dict()
        rush = sample_quote("hook_run", profile="rush_job").as_dict()
        self.assertNotEqual(general["score"], rush["score"])
        self.assertEqual(general["axes"][0]["key"], "printability")
        weights_general = dict((axis["key"], axis["weight"]) for axis in general["axes"])
        weights_rush = dict((axis["key"], axis["weight"]) for axis in rush["axes"])
        self.assertNotEqual(weights_general, weights_rush)
        self.assertEqual(rush["profile_label"], "Rush job")
        self.assertIn("rush_job", PROFILES)

    def test_unknown_profile_falls_back(self):
        data = build_quote("[Meta]\nJob name | x\n", profile="nope").as_dict()
        self.assertEqual(data["profile"], "general")


class TestRules(unittest.TestCase):
    def test_missing_rates_fire(self):
        data = build_quote("[Meta]\nJob name | Bare\nQuantity | 2\n").as_dict()
        ids = [finding["id"] for finding in data["findings"]]
        self.assertIn("COST-001", ids)
        self.assertIn("COST-002", ids)
        self.assertIn("BRIEF-003", ids)

    def test_findings_carry_evidence_why_and_fix(self):
        data = sample_quote("open_shell").as_dict()
        for finding in data["findings"]:
            self.assertTrue(finding["evidence"])
            self.assertTrue(finding["why"])
            self.assertTrue(finding["fix"])
            self.assertIn(finding["severity"], ("critical", "high", "medium", "low"))

    def test_caps_are_reported(self):
        data = sample_quote("metre_export").as_dict()
        self.assertTrue(data["caps_applied"])
        for cap in data["caps_applied"]:
            self.assertIn(cap["axis"], (
                "printability", "cost_integrity", "capacity", "material_finish",
                "brief_quality", "overall"
            ))


class TestExports(unittest.TestCase):
    def setUp(self):
        self.quote = sample_quote("bracket_batch")

    def test_markdown_sections(self):
        text = to_markdown(self.quote)
        for heading in ("# Print quote:", "## Scorecard", "## Cost breakdown",
                        "## Price ladder", "## Capacity and lead time", "## Findings"):
            self.assertIn(heading, text)

    def test_json_round_trip(self):
        import json

        data = json.loads(to_json(self.quote))
        self.assertEqual(data["job"]["name"], "L bracket 80mm")

    def test_csv_headers(self):
        self.assertTrue(cost_lines_csv(self.quote).startswith("line,per_unit_usd"))
        self.assertTrue(price_ladder_csv(self.quote).startswith("quantity,unit_price_usd"))
        self.assertTrue(findings_csv(self.quote).startswith("id,severity,axis"))

    def test_job_card(self):
        card = job_card(self.quote)
        self.assertIn("JOB CARD", card)
        self.assertIn("L bracket 80mm", card)
