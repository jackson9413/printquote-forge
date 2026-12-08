"""Print Quote Forge - Flask app and REST API."""

from __future__ import annotations

import base64
import json
import os

from flask import Flask, jsonify, request, send_from_directory

from printquote.catalog import MACHINE_LABELS, MATERIALS, MATERIAL_LABELS
from printquote.engine import AXES, PROFILE_LABELS, PROFILES, build_quote
from printquote.exporters import (
    cost_lines_csv,
    findings_csv,
    job_card,
    price_ladder_csv,
    to_json,
    to_markdown,
)
from printquote.samples import get_sample, sample_list
from printquote.stl import Mesh, MeshError
from printquote.store import Store

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

app = Flask(__name__, static_folder=None)
store = Store()


@app.after_request
def add_headers(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.route("/static/<path:filename>")
def static_files(filename):
    return send_from_directory(STATIC_DIR, filename)


@app.route("/api/health")
def health():
    return jsonify({"status": "ok", "app": "printquote-forge", "version": "1.0.0"})


@app.route("/api/profiles")
def profiles():
    return jsonify(
        [{"key": key, "label": PROFILE_LABELS[key], "weights": PROFILES[key]} for key in sorted(PROFILES)]
    )


@app.route("/api/axes")
def axes():
    return jsonify([{"key": key, "label": label} for key, label in AXES])


@app.route("/api/materials")
def materials():
    return jsonify(
        [
            {
                "key": key,
                "label": data["label"],
                "density_g_cm3": data["density_g_cm3"],
                "price_per_kg": data["price_per_kg"],
                "price_per_l": data["price_per_l"],
                "min_layer_mm": data["min_layer_mm"],
                "note": data["note"],
            }
            for key, data in sorted(MATERIALS.items())
        ]
    )


@app.route("/api/machines")
def machines():
    from printquote.catalog import MACHINES

    return jsonify(
        [
            {
                "key": key,
                "label": data["label"],
                "build": list(data["build"]),
                "hourly_rate": data["hourly_rate"],
                "setup_minutes": data["setup_minutes"],
                "note": data["note"],
            }
            for key, data in sorted(MACHINES.items())
        ]
    )


@app.route("/api/samples")
def samples():
    return jsonify(sample_list())


@app.route("/api/samples/<sample_id>")
def sample(sample_id):
    found = get_sample(sample_id)
    if not found:
        return jsonify({"error": "unknown sample"}), 404
    return jsonify(found)


def _payload():
    data = request.get_json(silent=True) or {}
    brief = data.get("brief") or ""
    profile = data.get("profile") or "general"
    if profile not in PROFILES:
        profile = "general"
    mesh = None
    encoded = data.get("stl_base64")
    if encoded:
        try:
            raw = base64.b64decode(encoded)
            mesh = Mesh.from_bytes(raw, name=data.get("stl_name") or "model")
        except (MeshError, ValueError) as error:
            return None, None, None, str(error)
    return brief, profile, mesh, None


@app.route("/api/mesh", methods=["POST"])
def api_mesh():
    data = request.get_json(silent=True) or {}
    encoded = data.get("stl_base64")
    if not encoded:
        return jsonify({"error": "an STL file is required"}), 400
    try:
        raw = base64.b64decode(encoded)
        mesh = Mesh.from_bytes(raw, name=data.get("stl_name") or "model")
    except (MeshError, ValueError) as error:
        return jsonify({"error": str(error)}), 400
    return jsonify(mesh.summary())


@app.route("/api/quote", methods=["POST"])
def api_quote():
    brief, profile, mesh, error = _payload()
    if error:
        return jsonify({"error": error}), 400
    if not brief.strip():
        return jsonify({"error": "a job brief is required"}), 400
    quote = build_quote(brief, mesh=mesh, profile=profile)
    return jsonify(quote.as_dict())


@app.route("/api/export", methods=["GET", "POST"])
def api_export():
    fmt = "md"
    if request.method == "POST":
        brief, profile, mesh, error = _payload()
        fmt = (request.get_json(silent=True) or {}).get("format") or "md"
    else:
        brief = request.args.get("brief") or ""
        profile = request.args.get("profile") or "general"
        mesh = None
        error = None
        fmt = request.args.get("format") or "md"
    if profile not in PROFILES:
        profile = "general"
    if error:
        return jsonify({"error": error}), 400
    if not brief.strip():
        return jsonify({"error": "a job brief is required"}), 400
    quote = build_quote(brief, mesh=mesh, profile=profile)
    if fmt == "json":
        body = to_json(quote)
        mimetype = "application/json"
    elif fmt == "findings_csv":
        body = findings_csv(quote)
        mimetype = "text/csv"
    elif fmt == "cost_csv":
        body = cost_lines_csv(quote)
        mimetype = "text/csv"
    elif fmt == "ladder_csv":
        body = price_ladder_csv(quote)
        mimetype = "text/csv"
    elif fmt == "card":
        body = job_card(quote)
        mimetype = "text/plain"
    else:
        body = to_markdown(quote)
        mimetype = "text/markdown"
    return app.response_class(body, mimetype=mimetype)


@app.route("/api/quotes", methods=["GET", "POST"])
def quotes():
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        brief = data.get("brief") or ""
        profile = data.get("profile") or "general"
        if profile not in PROFILES:
            profile = "general"
        mesh = None
        if data.get("stl_base64"):
            try:
                mesh = Mesh.from_bytes(base64.b64decode(data["stl_base64"]), name="model")
            except (MeshError, ValueError):
                mesh = None
        if not brief.strip():
            return jsonify({"error": "a job brief is required"}), 400
        quote = build_quote(brief, mesh=mesh, profile=profile)
        quote_id = store.save_quote(
            quote, brief, rating=data.get("rating"), notes=data.get("notes", "")
        )
        return jsonify(
            {"id": quote_id, "score": quote.score, "verdict": quote.verdict}
        ), 201
    return jsonify(store.list_quotes())


@app.route("/api/quotes/<int:quote_id>", methods=["GET", "DELETE"])
def quote_detail(quote_id):
    if request.method == "DELETE":
        if store.delete_quote(quote_id):
            return jsonify({"deleted": quote_id})
        return jsonify({"error": "quote not found"}), 404
    found = store.get_quote(quote_id)
    if not found:
        return jsonify({"error": "quote not found"}), 404
    found["payload"] = json.loads(found["payload"])
    return jsonify(found)


@app.route("/api/quotes/<int:quote_id>/rating", methods=["POST"])
def rate_quote(quote_id):
    payload = request.get_json(silent=True) or {}
    rating = payload.get("rating")
    if rating is not None:
        try:
            rating = int(rating)
        except (TypeError, ValueError):
            rating = None
    if rating is None or rating < 1 or rating > 5:
        return jsonify({"error": "rating must be 1-5"}), 400
    if not store.get_quote(quote_id):
        return jsonify({"error": "quote not found"}), 404
    store.rate_quote(quote_id, rating, payload.get("notes", ""))
    return jsonify({"id": quote_id, "rating": rating})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5000")), debug=False)
