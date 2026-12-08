"""Print Quote Forge engine: print plan, cost model, capacity and scoring."""

from __future__ import annotations

import datetime
import math

from .brief import parse_brief
from .catalog import MATERIALS, material_for
from .rules import run_rules
from .stl import Mesh, MeshError

AXES = [
    ("printability", "Printability of the model"),
    ("cost_integrity", "Cost integrity of the quote"),
    ("capacity", "Capacity and lead time"),
    ("material_finish", "Material and finish"),
    ("brief_quality", "Quality of the job brief"),
]
AXIS_LABELS = dict(AXES)

PROFILES = {
    "general": {
        "printability": 30,
        "cost_integrity": 25,
        "capacity": 20,
        "material_finish": 15,
        "brief_quality": 10,
    },
    "production_run": {
        "printability": 20,
        "cost_integrity": 30,
        "capacity": 25,
        "material_finish": 15,
        "brief_quality": 10,
    },
    "rush_job": {
        "printability": 25,
        "cost_integrity": 20,
        "capacity": 35,
        "material_finish": 10,
        "brief_quality": 10,
    },
    "prototype": {
        "printability": 30,
        "cost_integrity": 20,
        "capacity": 15,
        "material_finish": 25,
        "brief_quality": 10,
    },
    "cost_floor": {
        "printability": 25,
        "cost_integrity": 35,
        "capacity": 20,
        "material_finish": 15,
        "brief_quality": 5,
    },
    "quality_finish": {
        "printability": 35,
        "cost_integrity": 20,
        "capacity": 15,
        "material_finish": 25,
        "brief_quality": 5,
    },
}

PROFILE_LABELS = {
    "general": "General quote",
    "production_run": "Production run",
    "rush_job": "Rush job",
    "prototype": "Prototype",
    "cost_floor": "Cost floor",
    "quality_finish": "Quality finish",
}

SEVERITY_ORDER = ["critical", "high", "medium", "low"]
SEVERITY_POINTS = {"critical": 25, "high": 15, "medium": 8, "low": 4}

VERDICTS = [
    (90, "ready_to_quote", "Ready to quote"),
    (75, "quote_with_notes", "Quote with notes"),
    (60, "revise_the_quote", "Revise the quote"),
    (0, "not_ready", "Not ready to quote"),
]

TRAVEL_SPEED_MM_S = 120.0
LAYER_OVERHEAD_S = 2.0
FIRST_LAYER_FACTOR = 2.5
COOLDOWN_S = 60.0
PURGE_GRAMS = 2.0
SUPPORT_THICKNESS_MM = 0.8
SUPPORT_FACTOR = 1.25
DEFAULT_SOLID_LAYERS = 6


def _round(value, digits=2):
    return round(float(value) + 0.0, digits)


def _plan_from_samples(samples, layers, layer_height, nozzle, perimeters, infill, speed):
    """Turn cross sections into a print time and a material volume."""
    shell_volume = 0.0
    infill_volume = 0.0
    total_length = 0.0
    total_time = 0.0
    total_area = 0.0
    total_perimeter = 0.0
    for area, perimeter in samples:
        shell_area = min(area, perimeter * nozzle * perimeters)
        infill_area = max(0.0, area - shell_area) * (infill / 100.0)
        length = (shell_area + infill_area) / nozzle
        travel = (perimeter * perimeters) / TRAVEL_SPEED_MM_S
        total_length += length
        total_time += length / speed + LAYER_OVERHEAD_S + travel
        total_area += area
        total_perimeter += perimeter
        shell_volume += shell_area * layer_height
        infill_volume += infill_area * layer_height
    count = max(1, len(samples))
    scale = float(layers) / float(count)
    shell_volume *= scale
    infill_volume *= scale
    avg_area = total_area / count
    avg_perimeter = total_perimeter / count
    avg_length = total_length / count
    avg_seconds = total_time / count
    first_layer = avg_seconds * FIRST_LAYER_FACTOR
    print_seconds = first_layer + max(0, layers - 1) * avg_seconds + COOLDOWN_S
    solid_volume = avg_area * layer_height * DEFAULT_SOLID_LAYERS
    return {
        "avg_layer_seconds": avg_seconds,
        "avg_area_mm2": avg_area,
        "avg_perimeter_mm": avg_perimeter,
        "extrusion_length_mm": avg_length * layers,
        "shell_volume_mm3": shell_volume,
        "infill_volume_mm3": infill_volume,
        "solid_volume_mm3": solid_volume,
        "part_volume_mm3": shell_volume + infill_volume + solid_volume,
        "print_seconds": print_seconds,
    }


def build_plan(brief, mesh, material_data):
    """The print plan: time, material and geometry for one part."""
    layer_height = float(brief.value("layer_height_mm"))
    nozzle = float(brief.value("nozzle_width_mm"))
    speed = float(brief.value("print_speed_mm_s"))
    perimeters = int(brief.value("perimeters"))
    infill = float(brief.value("infill_pct"))
    if layer_height <= 0:
        layer_height = 0.2
    if nozzle <= 0:
        nozzle = 0.4
    if speed <= 0:
        speed = 120.0
    if perimeters < 1:
        perimeters = 3

    overhang_area = 0.0
    if mesh is not None:
        metrics = mesh.analyze()
        height = metrics["bbox"]["dims"][2]
        footprint = metrics["bbox"]["dims"][0] * metrics["bbox"]["dims"][1]
        overhang_area = metrics["overhang_area_mm2"]
        layers = max(1, int(math.ceil(height / layer_height)))
        profile = mesh.layer_profile(40)
        samples = [(item["area_mm2"], item["perimeter_mm"]) for item in profile["layers"]]
        if not samples:
            samples = [(0.0, 0.0)]
        plan = _plan_from_samples(
            samples, layers, layer_height, nozzle, perimeters, infill, speed
        )
        source = "mesh"
    else:
        width = float(brief.value("width_mm") or 0.0)
        depth = float(brief.value("depth_mm") or 0.0)
        height = float(brief.value("height_mm") or 0.0)
        footprint = width * depth
        perimeter = 2.0 * (width + depth) * 0.95
        volume_cm3 = brief.number("volume_cm3")
        weight_g = brief.number("weight_g")
        density = material_data["density_g_cm3"] if material_data else 1.24
        if volume_cm3:
            solid_cm3 = volume_cm3
        elif weight_g:
            solid_cm3 = weight_g / density
        else:
            solid_cm3 = footprint * height / 1000.0 * 0.4
        solid_volume = solid_cm3 * 1000.0
        layers = max(1, int(math.ceil(height / layer_height))) if height > 0 else 1
        shell_area = min(footprint, perimeter * nozzle * perimeters)
        infill_area = max(0.0, footprint - shell_area) * (infill / 100.0)
        length = (shell_area + infill_area) / nozzle
        seconds = length / speed + LAYER_OVERHEAD_S + (perimeter * perimeters) / TRAVEL_SPEED_MM_S
        plan = {
            "avg_layer_seconds": seconds,
            "avg_area_mm2": footprint,
            "avg_perimeter_mm": perimeter,
            "extrusion_length_mm": length * layers,
            "shell_volume_mm3": shell_area * layer_height * layers,
            "infill_volume_mm3": infill_area * layer_height * layers,
            "solid_volume_mm3": solid_volume,
            "part_volume_mm3": solid_volume,
            "print_seconds": seconds * FIRST_LAYER_FACTOR
            + max(0, layers - 1) * seconds
            + COOLDOWN_S,
        }
        source = "manual"

    support_volume = overhang_area * SUPPORT_THICKNESS_MM * SUPPORT_FACTOR
    density = material_data["density_g_cm3"] if material_data else 1.24
    part_cm3 = plan["part_volume_mm3"] / 1000.0
    part_g = part_cm3 * density
    support_g = support_volume / 1000.0 * density
    total_g = part_g + support_g + PURGE_GRAMS

    setup_minutes = float(brief.value("setup_minutes"))
    print_minutes = plan["print_seconds"] / 60.0
    machine_minutes = print_minutes + setup_minutes

    return {
        "source": source,
        "layers": layers,
        "layer_height_mm": layer_height,
        "nozzle_width_mm": nozzle,
        "print_speed_mm_s": speed,
        "perimeters": perimeters,
        "infill_pct": infill,
        "height_mm": _round(height, 2),
        "footprint_mm2": _round(footprint, 2),
        "avg_layer_seconds": _round(plan["avg_layer_seconds"], 2),
        "avg_area_mm2": _round(plan["avg_area_mm2"], 2),
        "avg_perimeter_mm": _round(plan["avg_perimeter_mm"], 2),
        "extrusion_length_mm": _round(plan["extrusion_length_mm"], 1),
        "print_minutes": _round(print_minutes, 1),
        "print_hours": _round(print_minutes / 60.0, 3),
        "machine_minutes": _round(machine_minutes, 1),
        "machine_hours": _round(machine_minutes / 60.0, 3),
        "part_volume_cm3": _round(part_cm3, 2),
        "material_g": _round(part_g, 1),
        "support_g": _round(support_g, 1),
        "total_material_g": _round(total_g, 1),
        "overhang_area_mm2": _round(overhang_area, 1),
        "setup_minutes": _round(setup_minutes, 1),
    }


def material_cost_for(plan, material_data, price_per_kg):
    """Material cost for one part, including supports and purge."""
    grams = plan["total_material_g"]
    density = material_data["density_g_cm3"] if material_data else 1.24
    if material_data and material_data.get("price_per_l"):
        litres = (grams / density) / 1000.0
        return litres * material_data["price_per_l"]
    price = price_per_kg
    if not price and material_data:
        price = material_data["price_per_kg"]
    return (grams / 1000.0) * price


def build_costs(brief, plan, material_data):
    """Unit economics for the job."""
    quantity = int(brief.value("quantity"))
    hourly_rate = float(brief.value("hourly_rate"))
    labor_hourly = float(brief.value("labor_hourly"))
    price_per_kg = float(brief.value("material_price_per_kg"))
    packaging = float(brief.value("packaging_each"))
    shipping = float(brief.value("shipping_each"))
    waste_pct = float(brief.value("waste_pct"))
    margin_pct = float(brief.value("margin_pct"))
    fee_pct = float(brief.value("payment_fee_pct"))
    post_minutes = float(brief.value("postprocess_minutes_each"))

    material_cost = material_cost_for(plan, material_data, price_per_kg)
    machine_cost = plan["print_hours"] * hourly_rate
    setup_cost_total = (plan["setup_minutes"] / 60.0) * hourly_rate
    setup_per_unit = setup_cost_total / quantity if quantity else setup_cost_total
    labor_cost = (post_minutes / 60.0) * labor_hourly if labor_hourly else 0.0
    waste_cost = (material_cost + machine_cost) * (waste_pct / 100.0)

    fixed = material_cost + machine_cost + labor_cost + packaging + shipping + waste_cost
    subtotal = fixed + setup_per_unit
    denominator = 1.0 - ((margin_pct + fee_pct) / 100.0)
    if denominator < 0.05:
        denominator = 0.05
    unit_price = _round(subtotal / denominator, 2)
    fee_amount = unit_price * (fee_pct / 100.0)
    net_revenue = unit_price - fee_amount
    margin_amount = net_revenue - subtotal

    return {
        "quantity": quantity,
        "material_cost": _round(material_cost, 4),
        "machine_cost": _round(machine_cost, 4),
        "setup_cost_total": _round(setup_cost_total, 4),
        "setup_per_unit": _round(setup_per_unit, 4),
        "labor_cost": _round(labor_cost, 4),
        "packaging_cost": _round(packaging, 4),
        "shipping_cost": _round(shipping, 4),
        "waste_cost": _round(waste_cost, 4),
        "unit_cost": _round(subtotal, 4),
        "unit_price": unit_price,
        "order_total": _round(unit_price * quantity, 2),
        "margin_pct": margin_pct,
        "margin_amount": _round(margin_amount, 2),
        "payment_fee_pct": fee_pct,
        "payment_fee_amount": _round(fee_amount, 2),
        "net_revenue": _round(net_revenue, 2),
        "margin_per_unit_pct": _round((margin_amount / unit_price * 100.0) if unit_price else 0.0, 1),
        "hourly_rate": hourly_rate,
        "labor_hourly": labor_hourly,
        "material_price_per_kg": price_per_kg,
    }


def price_ladder(brief, plan, material_data, quantities=(1, 5, 10, 25, 50, 100, 250)):
    """Unit price at a range of order sizes."""
    quantity = int(brief.value("quantity"))
    hourly_rate = float(brief.value("hourly_rate"))
    labor_hourly = float(brief.value("labor_hourly"))
    price_per_kg = float(brief.value("material_price_per_kg"))
    packaging = float(brief.value("packaging_each"))
    shipping = float(brief.value("shipping_each"))
    waste_pct = float(brief.value("waste_pct"))
    margin_pct = float(brief.value("margin_pct"))
    fee_pct = float(brief.value("payment_fee_pct"))
    post_minutes = float(brief.value("postprocess_minutes_each"))

    material_cost = material_cost_for(plan, material_data, price_per_kg)
    machine_cost = plan["print_hours"] * hourly_rate
    setup_cost_total = (plan["setup_minutes"] / 60.0) * hourly_rate
    labor_cost = (post_minutes / 60.0) * labor_hourly if labor_hourly else 0.0
    waste_cost = (material_cost + machine_cost) * (waste_pct / 100.0)
    fixed = material_cost + machine_cost + labor_cost + packaging + shipping + waste_cost
    denominator = 1.0 - ((margin_pct + fee_pct) / 100.0)
    if denominator < 0.05:
        denominator = 0.05

    rows = []
    for size in quantities:
        setup_per_unit = setup_cost_total / float(size)
        unit_price = (fixed + setup_per_unit) / denominator
        rows.append(
            {
                "quantity": size,
                "unit_price": _round(unit_price, 2),
                "order_total": _round(unit_price * size, 2),
                "unit_cost": _round(fixed + setup_per_unit, 4),
            }
        )
    base = rows[0]["unit_price"] if rows else 0.0
    for row in rows:
        row["discount_pct"] = _round(((base - row["unit_price"]) / base * 100.0) if base else 0.0, 1)
        row["current"] = row["quantity"] == quantity
    return rows


def build_capacity(brief, plan, mesh, today=None):
    """Can the shop actually make this on time, and how many fit per build."""
    quantity = int(brief.value("quantity"))
    available = float(brief.value("available_hours_per_day"))
    queue = float(brief.value("queue_hours_ahead"))
    post_days = int(brief.value("postprocess_days"))
    shipping_days = int(brief.value("shipping_days"))
    build = brief.build_volume()

    machine_hours = quantity * plan["print_hours"] + (plan["setup_minutes"] / 60.0)
    hours_with_queue = machine_hours + queue
    if available > 0:
        days_needed = int(math.ceil(hours_with_queue / available))
    else:
        days_needed = 0
    total_days = days_needed + post_days + shipping_days
    today = today or datetime.date.today()
    ship_date = today + datetime.timedelta(days=total_days)
    due = brief.due_date_value()
    days_late = None
    if due is not None:
        days_late = (ship_date - due).days

    parts_per_build = 0
    if mesh is not None:
        dims = mesh.analyze()["bbox"]["dims"]
        if min(dims) > 0:
            parts_per_build = (
                int(build[0] // dims[0]) * int(build[1] // dims[1]) * int(build[2] // dims[2])
            )
    prints_needed = int(math.ceil(quantity / float(parts_per_build))) if parts_per_build else quantity

    return {
        "machine_hours_needed": _round(machine_hours, 2),
        "queue_hours": _round(queue, 1),
        "available_hours_per_day": available,
        "days_of_machine_time": days_needed,
        "postprocess_days": post_days,
        "shipping_days": shipping_days,
        "total_days": total_days,
        "ship_date": ship_date.isoformat(),
        "due_date": due.isoformat() if due else None,
        "days_late": days_late,
        "on_time": (days_late is not None and days_late <= 0),
        "build_volume_mm": [round(v, 1) for v in build],
        "parts_per_build": parts_per_build,
        "prints_needed": prints_needed,
    }


def score_axes(findings, caps, weights):
    """Deduct rule points per axis, then apply structural caps."""
    scores = dict((key, 100.0) for key, _label in AXES)
    for finding in findings:
        axis = finding["axis"]
        if axis in scores:
            scores[axis] -= SEVERITY_POINTS.get(finding["severity"], 4)
    for key in scores:
        if scores[key] < 0:
            scores[key] = 0.0
    overall_cap = 100.0
    for cap in caps:
        if cap["axis"] == "overall":
            overall_cap = min(overall_cap, cap["cap"])
        elif cap["axis"] in scores:
            scores[cap["axis"]] = min(scores[cap["axis"]], cap["cap"])
    total = 0.0
    for key, weight in weights.items():
        total += scores.get(key, 0.0) * (weight / 100.0)
    total = min(total, overall_cap)
    for key in scores:
        scores[key] = _round(scores[key], 1)
    return scores, _round(total, 1)


def verdict_for(score):
    for threshold, key, label in VERDICTS:
        if score >= threshold:
            return key, label
    return "not_ready", "Not ready to quote"


def compute_caps(context, findings):
    """Structural caps: a quote cannot score well by skipping the hard part."""
    caps = []
    geometry = context["geometry"]
    costs = context["costs"]
    capacity = context["capacity"]

    if not geometry:
        caps.append(
            {
                "axis": "printability",
                "cap": 20,
                "reason": "no geometry: neither a model nor part dimensions were supplied",
            }
        )
        caps.append(
            {"axis": "overall", "cap": 30, "reason": "nothing to price without geometry"}
        )
    else:
        if not geometry.get("watertight", True):
            caps.append(
                {
                    "axis": "printability",
                    "cap": 30,
                    "reason": "the model is not watertight, so the slicer will drop or patch it",
                }
            )
            caps.append(
                {
                    "axis": "overall",
                    "cap": 45,
                    "reason": "a non watertight model cannot be quoted as a production part",
                }
            )
        build = capacity["build_volume_mm"]
        dims = geometry.get("bbox", {}).get("dims") or [0, 0, 0]
        if dims and max(dims) > 0:
            if max(dims) > max(build) or (
                dims[0] > build[0] or dims[1] > build[1] or dims[2] > build[2]
            ):
                caps.append(
                    {
                        "axis": "printability",
                        "cap": 25,
                        "reason": "the part does not fit the build volume",
                    }
                )
                caps.append(
                    {
                        "axis": "overall",
                        "cap": 30,
                        "reason": "the part is larger than the machine can build",
                    }
                )

    if not context["machine_rate_set"]:
        caps.append(
            {
                "axis": "cost_integrity",
                "cap": 30,
                "reason": "no machine hourly rate, so machine time cannot be priced",
            }
        )
        caps.append(
            {
                "axis": "overall",
                "cap": 55,
                "reason": "a quote without a machine rate is a guess",
            }
        )
    if not context["material_price_set"] and not context["material_known"]:
        caps.append(
            {
                "axis": "cost_integrity",
                "cap": 35,
                "reason": "no material and no price per kilo",
            }
        )
        caps.append(
            {"axis": "overall", "cap": 55, "reason": "material cost is unknown"}
        )
    if context["quantity"] < 1:
        caps.append(
            {
                "axis": "brief_quality",
                "cap": 20,
                "reason": "the brief does not say how many parts are wanted",
            }
        )
        caps.append(
            {"axis": "overall", "cap": 40, "reason": "no quantity means no order"}
        )
    if costs["unit_price"] > 0 and costs["unit_price"] <= costs["unit_cost"]:
        caps.append(
            {
                "axis": "cost_integrity",
                "cap": 20,
                "reason": "the price does not cover the cost",
            }
        )
        caps.append(
            {"axis": "overall", "cap": 40, "reason": "the quote sells below cost"}
        )
    if capacity["days_late"] is not None and capacity["days_late"] > 7:
        caps.append(
            {
                "axis": "capacity",
                "cap": 35,
                "reason": "the promised date is more than a week late",
            }
        )
        caps.append(
            {"axis": "overall", "cap": 50, "reason": "the date cannot be met"}
        )
    if context["min_order_value"] > 0 and costs["order_total"] < context["min_order_value"]:
        caps.append(
            {
                "axis": "overall",
                "cap": 55,
                "reason": "the order is below the shop minimum order value",
            }
        )
    if any(finding["severity"] == "critical" for finding in findings):
        caps.append(
            {
                "axis": "overall",
                "cap": 45,
                "reason": "a critical finding is unresolved",
            }
        )
    highs = len([f for f in findings if f["severity"] == "high"])
    if highs >= 3:
        caps.append(
            {
                "axis": "overall",
                "cap": 55,
                "reason": "%d high findings are unresolved" % highs,
            }
        )
    return caps


def build_coverage(context):
    """Checklist of the inputs the quote depends on."""
    brief = context["brief"]
    checks = []

    def add(name, status, detail):
        checks.append({"check": name, "status": status, "detail": detail})

    if context["has_mesh"]:
        add("Model supplied", "present", "an STL was loaded and measured")
    elif context["geometry"]:
        add("Model supplied", "warn", "no STL, dimensions came from the brief")
    else:
        add("Model supplied", "missing", "no STL and no part dimensions")
    if context["material_known"]:
        add("Material specified", "present", context["material"]["label"])
    else:
        add("Material specified", "missing", "no material named in the brief")
    add(
        "Machine rate set",
        "present" if context["machine_rate_set"] else "missing",
        ("%s per hour" % context["costs"]["hourly_rate"])
        if context["machine_rate_set"]
        else "no machine hourly rate in the brief",
    )
    add(
        "Material price set",
        "present" if context["material_price_set"] else "missing",
        ("%s per kilo" % context["costs"]["material_price_per_kg"])
        if context["material_price_set"]
        else "using the reference price for the material",
    )
    add(
        "Quantity stated",
        "present" if brief.has("quantity") else "missing",
        "%s parts" % context["quantity"],
    )
    add(
        "Due date stated",
        "present" if context["due_date"] is not None else "missing",
        context["due_date"].isoformat() if context["due_date"] else "no date promised",
    )
    add(
        "Labour rate set",
        "present" if context["costs"]["labor_hourly"] > 0 else "warn",
        ("%s per hour" % context["costs"]["labor_hourly"])
        if context["costs"]["labor_hourly"] > 0
        else "post processing time is not being paid for",
    )
    add(
        "Shipping cost set",
        "present" if context["costs"]["shipping_cost"] > 0 else "warn",
        ("%s per unit" % context["costs"]["shipping_cost"])
        if context["costs"]["shipping_cost"] > 0
        else "shipping is not in the price",
    )
    if context["has_mesh"]:
        add(
            "Model is watertight",
            "present" if context["geometry"].get("watertight") else "missing",
            "watertight"
            if context["geometry"].get("watertight")
            else "%s open edges" % context["geometry"].get("boundary_edges"),
        )
        dims = context["geometry"].get("bbox", {}).get("dims") or []
        build = context["build_volume"]
        fits = bool(dims) and dims[0] <= build[0] and dims[1] <= build[1] and dims[2] <= build[2]
        add(
            "Fits the build volume",
            "present" if fits else "missing",
            "%s mm against a %s mm volume"
            % (
                " x ".join(str(round(d, 1)) for d in dims),
                " x ".join(str(round(b, 1)) for b in build),
            ),
        )
    return checks


class Quote(object):
    """A computed quote with everything needed to render or export it."""

    def __init__(self, data):
        self.data = data

    @property
    def score(self):
        return self.data["score"]

    @property
    def verdict(self):
        return self.data["verdict"]

    @property
    def profile(self):
        return self.data["profile"]

    def as_dict(self):
        return self.data


def build_quote(brief_text, mesh=None, profile="general", today=None):
    """Run the whole pipeline: plan, costs, capacity, rules, score."""
    if profile not in PROFILES:
        profile = "general"
    brief = parse_brief(brief_text)
    material_key, material_data = material_for(brief.text_value("material"))
    plan = build_plan(brief, mesh, material_data)
    costs = build_costs(brief, plan, material_data)
    ladder = price_ladder(brief, plan, material_data)
    capacity = build_capacity(brief, plan, mesh, today=today)

    if mesh is not None:
        geometry = mesh.summary()
    else:
        width = float(brief.value("width_mm") or 0.0)
        depth = float(brief.value("depth_mm") or 0.0)
        height = float(brief.value("height_mm") or 0.0)
        if width and depth and height:
            geometry = {
                "source": "manual",
                "bbox": {
                    "min": [0.0, 0.0, 0.0],
                    "max": [width, depth, height],
                    "dims": [width, depth, height],
                },
                "volume_cm3": brief.number("volume_cm3"),
                "weight_g": brief.number("weight_g"),
            }
        else:
            geometry = None

    context = {
        "brief": brief,
        "mesh": mesh,
        "plan": plan,
        "costs": costs,
        "ladder": ladder,
        "capacity": capacity,
        "material_key": material_key,
        "material": material_data,
        "geometry": geometry,
        "has_mesh": mesh is not None,
        "quantity": costs["quantity"],
        "machine_rate_set": costs["hourly_rate"] > 0,
        "material_price_set": costs["material_price_per_kg"] > 0,
        "material_known": material_data is not None,
        "min_order_value": float(brief.value("min_order_value")),
        "due_date": brief.due_date_value(),
        "profile": profile,
        "assumed": brief.assumed_fields(),
        "build_volume": capacity["build_volume_mm"],
    }

    findings = run_rules(context)
    caps = compute_caps(context, findings)
    weights = PROFILES[profile]
    scores, total = score_axes(findings, caps, weights)
    verdict_key, verdict_label = verdict_for(total)

    cap_reason = {}
    for cap in caps:
        if cap["axis"] != "overall":
            cap_reason[cap["axis"]] = cap["reason"]
    axes = []
    for key, label in AXES:
        axes.append(
            {
                "key": key,
                "label": label,
                "weight": weights.get(key, 0),
                "score": scores.get(key, 0.0),
                "cap_reason": cap_reason.get(key),
            }
        )

    data = {
        "job": {
            "name": brief.text_value("job_name") or "Untitled job",
            "customer": brief.text_value("customer"),
            "quantity": costs["quantity"],
            "material": brief.text_value("material"),
            "material_label": material_data["label"] if material_data else "not specified",
            "color": brief.text_value("color"),
            "profile": profile,
            "profile_label": PROFILE_LABELS[profile],
        },
        "geometry": geometry,
        "plan": plan,
        "costs": costs,
        "ladder": ladder,
        "capacity": capacity,
        "axes": axes,
        "caps_applied": caps,
        "findings": findings,
        "coverage": build_coverage(context),
        "score": total,
        "verdict": verdict_key,
        "verdict_label": verdict_label,
        "profile": profile,
        "profile_label": PROFILE_LABELS[profile],
        "stats": {
            "triangle_count": geometry.get("triangle_count", 0) if geometry else 0,
            "volume_cm3": plan["part_volume_cm3"],
            "material_g": plan["total_material_g"],
            "print_minutes": plan["print_minutes"],
            "unit_price": costs["unit_price"],
            "order_total": costs["order_total"],
            "margin_per_unit_pct": costs["margin_per_unit_pct"],
            "days_late": capacity["days_late"],
            "ship_date": capacity["ship_date"],
        },
    }
    return Quote(data)
