"""Tests for the Flask API."""

import base64
import os
import tempfile
import unittest

os.environ.setdefault("PRINTQUOTE_DB", os.path.join(tempfile.gettempdir(), "printquote-test.db"))

from app import app  # noqa: E402
from printquote.samples import get_sample  # noqa: E402

app.config["TESTING"] = True
client = app.test_client()


class TestMeta(unittest.TestCase):
    def test_health(self):
        response = client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "ok")

    def test_profiles(self):
        data = client.get("/api/profiles").get_json()
        self.assertTrue(data)
        self.assertIn("general", [row["key"] for row in data])

    def test_axes(self):
        data = client.get("/api/axes").get_json()
        self.assertEqual(len(data), 5)

    def test_materials(self):
        data = client.get("/api/materials").get_json()
        keys = [row["key"] for row in data]
        self.assertIn("pla", keys)
        self.assertIn("petg", keys)

    def test_samples_list_and_detail(self):
        listing = client.get("/api/samples").get_json()
        self.assertEqual(len(listing), 6)
        detail = client.get("/api/samples/bracket_batch").get_json()
        self.assertIn("[Meta]", detail["brief"])
        self.assertTrue(detail["stl_base64"])
        self.assertEqual(client.get("/api/samples/nope").status_code, 404)


class TestQuote(unittest.TestCase):
    def test_quote_from_a_brief(self):
        brief = (
            "[Meta]\nJob name | Test\nQuantity | 2\nMaterial | PLA\n"
            "[Machine]\nHourly rate | 10\nBuild volume mm | 256,256,256\n"
            "[Costs]\nMargin pct | 35\nMaterial price per kg | 22\n"
            "[Part]\nWidth mm | 40\nDepth mm | 30\nHeight mm | 15\n"
        )
        response = client.post("/api/quote", json={"brief": brief})
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertIn("score", data)
        self.assertGreater(data["costs"]["unit_price"], 0)
        self.assertEqual(len(data["axes"]), 5)

    def test_quote_with_a_model(self):
        sample = get_sample("bracket_batch")
        response = client.post(
            "/api/quote",
            json={"brief": sample["brief"], "stl_base64": sample["stl_base64"]},
        )
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["geometry"]["source"], "mesh")
        self.assertGreater(data["plan"]["print_minutes"], 0)

    def test_empty_brief_is_rejected(self):
        response = client.post("/api/quote", json={"brief": "   "})
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.get_json())

    def test_broken_model_is_rejected(self):
        response = client.post(
            "/api/quote",
            json={"brief": "[Meta]\nJob name | x\n", "stl_base64": base64.b64encode(b"junk").decode()},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.get_json())

    def test_mesh_endpoint(self):
        sample = get_sample("hook_run")
        response = client.post("/api/mesh", json={"stl_base64": sample["stl_base64"]})
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertGreater(data["triangle_count"], 0)
        self.assertTrue(data["watertight"])

    def test_mesh_endpoint_needs_a_file(self):
        self.assertEqual(client.post("/api/mesh", json={}).status_code, 400)


class TestExports(unittest.TestCase):
    def setUp(self):
        self.sample = get_sample("bracket_batch")

    def test_markdown(self):
        response = client.post(
            "/api/export",
            json={"brief": self.sample["brief"], "stl_base64": self.sample["stl_base64"], "format": "md"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("# Print quote:", response.get_data(as_text=True))

    def test_json(self):
        response = client.post(
            "/api/export", json={"brief": self.sample["brief"], "format": "json"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('"score"', response.get_data(as_text=True))

    def test_csv_and_card(self):
        for fmt, marker in (
            ("findings_csv", "id,severity,axis"),
            ("cost_csv", "line,per_unit_usd"),
            ("ladder_csv", "quantity,unit_price_usd"),
            ("card", "JOB CARD"),
        ):
            response = client.post(
                "/api/export", json={"brief": self.sample["brief"], "format": fmt}
            )
            self.assertEqual(response.status_code, 200, fmt)
            self.assertIn(marker, response.get_data(as_text=True))

    def test_export_needs_a_brief(self):
        self.assertEqual(client.post("/api/export", json={"brief": ""}).status_code, 400)


class TestSavedQuotes(unittest.TestCase):
    def test_save_list_and_rate(self):
        response = client.post(
            "/api/quotes", json={"brief": "[Meta]\nJob name | Saved\nQuantity | 1\n"}
        )
        self.assertEqual(response.status_code, 201)
        quote_id = response.get_json()["id"]
        listing = client.get("/api/quotes").get_json()
        self.assertTrue(any(row["id"] == quote_id for row in listing))
        rated = client.post("/api/quotes/%d/rating" % quote_id, json={"rating": 4})
        self.assertEqual(rated.status_code, 200)
        detail = client.get("/api/quotes/%d" % quote_id).get_json()
        self.assertEqual(detail["rating"], 4)
        self.assertEqual(detail["payload"]["job"]["name"], "Saved")
        self.assertEqual(client.delete("/api/quotes/%d" % quote_id).status_code, 200)
        self.assertEqual(client.get("/api/quotes/%d" % quote_id).status_code, 404)

    def test_bad_rating(self):
        response = client.post("/api/quotes", json={"brief": "[Meta]\nJob name | Saved\n"})
        quote_id = response.get_json()["id"]
        self.assertEqual(
            client.post("/api/quotes/%d/rating" % quote_id, json={"rating": 9}).status_code, 400
        )


class TestFrontend(unittest.TestCase):
    def test_index_page(self):
        response = client.get("/")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("Print Quote Forge", body)
        self.assertIn('id="brief"', body)

    def test_static_files(self):
        self.assertEqual(client.get("/static/app.js").status_code, 200)
        self.assertEqual(client.get("/static/styles.css").status_code, 200)
