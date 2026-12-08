"""Runs the real front end script against a DOM stub in Node, when Node exists."""

import base64
import json
import os
import shutil
import subprocess
import unittest

from printquote.engine import build_quote
from printquote.samples import get_sample
from printquote.stl import Mesh

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(ROOT, "tests", "fixture_quote.json")
SCRIPT = os.path.join(ROOT, "tests", "frontend_dom_test.js")


class TestFrontendRuntime(unittest.TestCase):
    def setUp(self):
        if not shutil.which("node"):
            self.skipTest("node is not installed")
        sample = get_sample("bracket_batch")
        mesh = Mesh.from_bytes(base64.b64decode(sample["stl_base64"]))
        data = build_quote(sample["brief"], mesh=mesh).as_dict()
        with open(FIXTURE, "w") as handle:
            json.dump(data, handle)

    def test_the_page_renders_a_quote(self):
        result = subprocess.run(
            ["node", SCRIPT], cwd=ROOT, capture_output=True, text=True, timeout=60
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OK", result.stdout)
