"""Export helpers: Markdown quote, JSON, CSV tables and a bench job card."""

from __future__ import annotations

import csv
import io
import json

from .engine import AXIS_LABELS, SEVERITY_ORDER


def to_json(quote, indent=2):
    return json.dumps(quote.as_dict(), indent=indent)


def _table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        out.append("| " + " | ".join(str(cell).replace("|", "/") for cell in row) + " |")
    return out


def to_markdown(quote):
    data = quote.as_dict()
    job = data["job"]
    plan = data["plan"]
    costs = data["costs"]
    capacity = data["capacity"]
    geometry = data["geometry"] or {}

    lines = []
    lines.append("# Print quote: %s" % job["name"])
    lines.append("")
    lines.append("**Score %s/100 - %s**  " % (data["score"], data["verdict_label"]))
    lines.append(
        "Customer: %s | Profile: %s | Quantity: %s | Material: %s"
        % (
            job["customer"] or "not stated",
            job["profile_label"],
            job["quantity"],
            job["material_label"],
        )
    )
    lines.append("")

    lines.append("## Quote summary")
    lines.append("")
    rows = [
        ["Unit price", "$%.2f" % costs["unit_price"]],
        ["Order total", "$%.2f" % costs["order_total"]],
        ["Unit cost", "$%.2f" % costs["unit_cost"]],
        ["Margin per unit", "%.1f%%" % costs["margin_per_unit_pct"]],
        ["Print time per part", "%.1f minutes" % plan["print_minutes"]],
        ["Material per part", "%.1f g" % plan["total_material_g"]],
        ["Ship date", capacity["ship_date"]],
        ["Due date", capacity["due_date"] or "not stated"],
    ]
    lines.extend(_table(["Line", "Value"], rows))
    lines.append("")

    lines.append("## Scorecard")
    lines.append("")
    rows = []
    for axis in data["axes"]:
        rows.append(
            [
                axis["label"],
                "%s%%" % axis["weight"],
                axis["score"],
                axis["cap_reason"] or "-",
            ]
        )
    lines.extend(_table(["Axis", "Weight", "Score", "Cap applied"], rows))
    lines.append("")
    if data["caps_applied"]:
        lines.append("### Structural caps")
        lines.append("")
        for cap in data["caps_applied"]:
            lines.append("- %s (cap %s): %s" % (cap["axis"], cap["cap"], cap["reason"]))
        lines.append("")

    if geometry:
        lines.append("## Model")
        lines.append("")
        dims = (geometry.get("bbox") or {}).get("dims") or []
        rows = [
            ["Source", geometry.get("source", "mesh")],
            ["Size (mm)", " x ".join(str(round(d, 1)) for d in dims)],
            ["Triangles", geometry.get("triangle_count", 0)],
            ["Volume (cm3)", geometry.get("volume_cm3", "-")],
            ["Watertight", "yes" if geometry.get("watertight") else "no"],
            ["Open edges", geometry.get("boundary_edges", "-")],
            ["Overhang area (mm2)", geometry.get("overhang_area_mm2", "-")],
        ]
        lines.extend(_table(["Fact", "Value"], rows))
        lines.append("")

    lines.append("## Print plan")
    lines.append("")
    rows = [
        ["Layers", plan["layers"]],
        ["Layer height", "%s mm" % plan["layer_height_mm"]],
        ["Nozzle width", "%s mm" % plan["nozzle_width_mm"]],
        ["Perimeters", plan["perimeters"]],
        ["Infill", "%s%%" % plan["infill_pct"]],
        ["Print speed", "%s mm/s" % plan["print_speed_mm_s"]],
        ["Print time", "%.1f minutes" % plan["print_minutes"]],
        ["Setup", "%.1f minutes" % plan["setup_minutes"]],
        ["Part volume", "%.2f cm3" % plan["part_volume_cm3"]],
        ["Material", "%.1f g" % plan["total_material_g"]],
        ["Supports", "%.1f g" % plan["support_g"]],
    ]
    lines.extend(_table(["Setting", "Value"], rows))
    lines.append("")

    lines.append("## Cost breakdown")
    lines.append("")
    rows = [
        ["Material", "$%.2f" % costs["material_cost"]],
        ["Machine time", "$%.2f" % costs["machine_cost"]],
        ["Setup (amortised over %s)" % costs["quantity"], "$%.2f" % costs["setup_per_unit"]],
        ["Finishing labour", "$%.2f" % costs["labor_cost"]],
        ["Packaging", "$%.2f" % costs["packaging_cost"]],
        ["Shipping", "$%.2f" % costs["shipping_cost"]],
        ["Waste and failures", "$%.2f" % costs["waste_cost"]],
        ["Unit cost", "$%.2f" % costs["unit_cost"]],
        ["Payment fee", "$%.2f" % costs["payment_fee_amount"]],
        ["Margin", "$%.2f" % costs["margin_amount"]],
        ["Unit price", "$%.2f" % costs["unit_price"]],
    ]
    lines.extend(_table(["Line", "Per unit"], rows))
    lines.append("")

    lines.append("## Price ladder")
    lines.append("")
    rows = []
    for row in data["ladder"]:
        rows.append(
            [
                row["quantity"],
                "$%.2f" % row["unit_price"],
                "$%.2f" % row["order_total"],
                "%.1f%%" % row["discount_pct"],
            ]
        )
    lines.extend(_table(["Quantity", "Unit price", "Order total", "Discount"], rows))
    lines.append("")

    lines.append("## Capacity and lead time")
    lines.append("")
    rows = [
        ["Machine hours needed", capacity["machine_hours_needed"]],
        ["Queue ahead", "%s hours" % capacity["queue_hours"]],
        ["Hours available a day", capacity["available_hours_per_day"]],
        ["Days of machine time", capacity["days_of_machine_time"]],
        ["Finishing days", capacity["postprocess_days"]],
        ["Transit days", capacity["shipping_days"]],
        ["Ship date", capacity["ship_date"]],
        ["Due date", capacity["due_date"] or "not stated"],
        ["Days late", capacity["days_late"] if capacity["days_late"] is not None else "unknown"],
        ["Parts per build", capacity["parts_per_build"]],
        ["Builds needed", capacity["prints_needed"]],
    ]
    lines.extend(_table(["Line", "Value"], rows))
    lines.append("")

    lines.append("## Checklist")
    lines.append("")
    rows = []
    for check in data["coverage"]:
        rows.append([check["check"], check["status"], check["detail"]])
    lines.extend(_table(["Check", "Status", "Detail"], rows))
    lines.append("")

    lines.append("## Findings")
    lines.append("")
    if not data["findings"]:
        lines.append("No findings: this quote is ready to send.")
        lines.append("")
    else:
        for severity in SEVERITY_ORDER:
            group = [f for f in data["findings"] if f["severity"] == severity]
            if not group:
                continue
            lines.append("### %s (%d)" % (severity.capitalize(), len(group)))
            lines.append("")
            for finding in group:
                lines.append("**%s - %s**" % (finding["id"], finding["title"]))
                lines.append("")
                lines.append("- Axis: %s" % AXIS_LABELS.get(finding["axis"], finding["axis"]))
                lines.append("- Evidence: %s" % finding["evidence"])
                lines.append("- Why it matters: %s" % finding["why"])
                lines.append("- Fix: %s" % finding["fix"])
                lines.append("")
    return "\n".join(lines)


def _csv(rows):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    for row in rows:
        writer.writerow(row)
    return out.getvalue()


def findings_csv(quote):
    data = quote.as_dict()
    rows = [["id", "severity", "axis", "title", "evidence", "fix"]]
    for finding in data["findings"]:
        rows.append(
            [
                finding["id"],
                finding["severity"],
                finding["axis"],
                finding["title"],
                finding["evidence"],
                finding["fix"],
            ]
        )
    return _csv(rows)


def cost_lines_csv(quote):
    data = quote.as_dict()
    costs = data["costs"]
    rows = [["line", "per_unit_usd", "order_usd"]]
    quantity = max(1, costs["quantity"])
    for label, value in (
        ("material", costs["material_cost"]),
        ("machine_time", costs["machine_cost"]),
        ("setup_amortised", costs["setup_per_unit"]),
        ("finishing_labour", costs["labor_cost"]),
        ("packaging", costs["packaging_cost"]),
        ("shipping", costs["shipping_cost"]),
        ("waste", costs["waste_cost"]),
        ("unit_cost", costs["unit_cost"]),
        ("payment_fee", costs["payment_fee_amount"]),
        ("margin", costs["margin_amount"]),
        ("unit_price", costs["unit_price"]),
    ):
        rows.append([label, "%.4f" % value, "%.2f" % (value * quantity)])
    return _csv(rows)


def price_ladder_csv(quote):
    data = quote.as_dict()
    rows = [["quantity", "unit_price_usd", "order_total_usd", "discount_pct"]]
    for row in data["ladder"]:
        rows.append(
            [
                row["quantity"],
                "%.2f" % row["unit_price"],
                "%.2f" % row["order_total"],
                "%.1f" % row["discount_pct"],
            ]
        )
    return _csv(rows)


def job_card(quote):
    """A plain text card for the bench: settings, cost and the date."""
    data = quote.as_dict()
    job = data["job"]
    plan = data["plan"]
    capacity = data["capacity"]
    lines = []
    lines.append("JOB CARD - %s" % job["name"])
    lines.append("=" * (10 + len(job["name"])))
    lines.append("Customer   : %s" % (job["customer"] or "not stated"))
    lines.append("Quantity   : %s" % job["quantity"])
    lines.append("Material   : %s%s" % (job["material_label"], (" / " + job["color"]) if job["color"] else ""))
    lines.append("Layers     : %s at %s mm" % (plan["layers"], plan["layer_height_mm"]))
    lines.append("Perimeters : %s" % plan["perimeters"])
    lines.append("Infill     : %s%%" % plan["infill_pct"])
    lines.append("Nozzle     : %s mm" % plan["nozzle_width_mm"])
    lines.append("Print time : %.1f minutes" % plan["print_minutes"])
    lines.append("Material   : %.1f g per part" % plan["total_material_g"])
    lines.append("Unit price : $%.2f  (order $%.2f)" % (data["costs"]["unit_price"], data["costs"]["order_total"]))
    lines.append("Ship by    : %s (due %s)" % (capacity["ship_date"], capacity["due_date"] or "not stated"))
    lines.append("")
    if data["findings"]:
        lines.append("BEFORE YOU START:")
        for finding in data["findings"]:
            lines.append("  [%s] %s - %s" % (finding["severity"].upper(), finding["id"], finding["title"]))
    else:
        lines.append("No open findings. Print it.")
    return "\n".join(lines)
