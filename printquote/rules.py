"""Audit rules for a 3D print quote.

Every rule returns the evidence that triggered it, why it matters and a
concrete fix, so the shop can act on the review instead of just reading a
number.
"""

from __future__ import annotations

RULES = []


def rule(rule_id, title, axis, severity, why):
    def decorate(function):
        RULES.append(
            {
                "id": rule_id,
                "title": title,
                "axis": axis,
                "severity": severity,
                "why": why,
                "check": function,
            }
        )
        return function

    return decorate


def _dims(context):
    geometry = context.get("geometry") or {}
    return (geometry.get("bbox") or {}).get("dims") or [0.0, 0.0, 0.0]


def _fmt(value, digits=1):
    try:
        return ("%." + str(digits) + "f") % float(value)
    except (TypeError, ValueError):
        return str(value)


# ---------------------------------------------------------------- geometry


@rule("MESH-001", "No geometry to price", "printability", "critical",
      "A quote without a model or dimensions is a guess dressed up as a price.")
def mesh_missing(context):
    if context.get("geometry"):
        return None
    return (
        "Neither an STL file nor part dimensions were supplied",
        "Load the STL, or give Width, Depth and Height in the [Part] block",
    )


@rule("MESH-002", "The model is not watertight", "printability", "critical",
      "Open edges make the slicer repair or drop geometry, and the repaired "
      "part is not the part the customer wanted.")
def mesh_open(context):
    mesh = context.get("mesh")
    if mesh is None:
        return None
    metrics = mesh.analyze()
    if metrics["boundary_edges"] <= 0:
        return None
    return (
        "%d edges are used by only one triangle" % metrics["boundary_edges"],
        "Repair the mesh in the slicer (or repair it in CAD) and re-export before quoting",
    )


@rule("MESH-003", "Non-manifold edges in the model", "printability", "high",
      "Non-manifold edges are where slicers disagree with each other and where "
      "the physical result diverges from the file.")
def mesh_nonmanifold(context):
    mesh = context.get("mesh")
    if mesh is None:
        return None
    metrics = mesh.analyze()
    if metrics["nonmanifold_edges"] <= 0:
        return None
    return (
        "%d edges are shared by more than two triangles" % metrics["nonmanifold_edges"],
        "Run a mesh repair and export again; quote the repaired file",
    )


@rule("MESH-004", "Triangle winding is inconsistent", "printability", "high",
      "Inconsistent winding makes the slicer read the inside of the solid as "
      "the outside, which flips the normals and breaks the shell.")
def mesh_winding(context):
    mesh = context.get("mesh")
    if mesh is None:
        return None
    metrics = mesh.analyze()
    if metrics["inconsistent_edges"] <= 0:
        return None
    if metrics["boundary_edges"] > 0:
        return None
    return (
        "%d edges have matching neighbours that wind the same way" % metrics["inconsistent_edges"],
        "Recalculate normals outward in your CAD tool and re-export",
    )


@rule("MESH-005", "The model is inside out", "printability", "medium",
      "Inverted normals make the slicer treat the outer skin as the inside of "
      "the part, which changes the wall count and the time estimate.")
def mesh_inverted(context):
    mesh = context.get("mesh")
    if mesh is None:
        return None
    metrics = mesh.analyze()
    if metrics["signed_volume_mm3"] >= 0:
        return None
    return (
        "The signed volume is negative, so the faces point inward",
        "Flip the orientation (reverse winding) and re-export the STL",
    )


@rule("MESH-006", "Degenerate triangles in the model", "printability", "medium",
      "Zero area triangles confuse the slicer and can show up as stray blobs "
      "or holes in the print.")
def mesh_degenerate(context):
    mesh = context.get("mesh")
    if mesh is None:
        return None
    metrics = mesh.analyze()
    if metrics["degenerate_triangles"] <= 0:
        return None
    return (
        "%d of %d triangles have no area" % (metrics["degenerate_triangles"], metrics["triangle_count"]),
        "Remove the duplicate points in the source model and re-export",
    )


@rule("MESH-007", "The part is larger than the build volume", "printability", "critical",
      "A part that does not fit the machine cannot be printed on that machine, "
      "whatever the quote says.")
def part_too_large(context):
    dims = _dims(context)
    build = context.get("build_volume") or []
    if not dims or not build or max(dims) <= 0:
        return None
    if dims[0] <= build[0] and dims[1] <= build[1] and dims[2] <= build[2]:
        return None
    return (
        "The part is %s mm and the build volume is %s mm"
        % (
            " x ".join(_fmt(d) for d in dims),
            " x ".join(_fmt(b) for b in build),
        ),
        "Split the part, scale it to fit, or quote it on a larger machine",
    )


@rule("MESH-008", "A feature is thinner than the nozzle", "printability", "high",
      "Anything thinner than the nozzle width cannot be printed as a solid "
      "wall, so the part comes out weaker than the model implies.")
def feature_too_thin(context):
    dims = _dims(context)
    nozzle = context["plan"]["nozzle_width_mm"]
    if not dims or max(dims) <= 0:
        return None
    smallest = min(dims)
    if smallest >= nozzle:
        return None
    return (
        "The smallest dimension is %s mm against a %s mm nozzle" % (_fmt(smallest, 2), _fmt(nozzle, 2)),
        "Thicken the feature to at least twice the nozzle width, or quote it as a visual part",
    )


@rule("MESH-009", "Tall and thin part", "printability", "medium",
      "A tall narrow part wobbles, needs a brim and often needs more perimeters "
      "than the default, all of which cost time you have not priced.")
def tall_thin(context):
    dims = _dims(context)
    if not dims or max(dims) <= 0:
        return None
    footprint = min(dims[0], dims[1])
    if footprint <= 0:
        return None
    ratio = dims[2] / footprint
    if ratio < 5:
        return None
    return (
        "The height is %sx the width of the base" % _fmt(ratio, 1),
        "Add a brim, raise the perimeters to 4 and note the extra time in the quote",
    )


@rule("MESH-010", "Heavy overhangs", "printability", "high",
      "Overhangs past 45 degrees need supports, and supports are material, "
      "machine time and removal labour that have to be priced in.")
def overhang_heavy(context):
    plan = context["plan"]
    ratio = context.get("geometry", {}).get("overhang_ratio") if context.get("geometry") else None
    if ratio is None:
        return None
    if ratio < 0.25:
        return None
    return (
        "%s%% of the surface needs support (%s mm2 of overhang)"
        % (_fmt(ratio * 100), _fmt(plan["overhang_area_mm2"])),
        "Price the supports and the removal time, or redesign to self support",
    )


@rule("MESH-011", "Some overhangs will need support", "printability", "medium",
      "Even a small amount of overhang adds supports and a removal step to "
      "every part in the order.")
def overhang_some(context):
    ratio = context.get("geometry", {}).get("overhang_ratio") if context.get("geometry") else None
    if ratio is None:
        return None
    if ratio < 0.05 or ratio >= 0.25:
        return None
    return (
        "%s%% of the surface is overhang" % _fmt(ratio * 100),
        "Turn on auto supports and add the removal minutes to the post processing time",
    )


@rule("MESH-012", "Small footprint on the bed", "printability", "medium",
      "A small base area lets the corners lift as the plastic cools, which is "
      "how a whole batch fails at once.")
def small_footprint(context):
    dims = _dims(context)
    if not dims or max(dims) <= 0:
        return None
    footprint = dims[0] * dims[1]
    if footprint >= 150.0:
        return None
    return (
        "The base is %s mm2" % _fmt(footprint),
        "Use a brim or a raft and raise the bed temperature for the first layer",
    )


@rule("MESH-013", "Several separate shells in one file", "printability", "medium",
      "Separate shells mean separate parts, so the print time is not one "
      "part's print time.")
def multiple_shells(context):
    mesh = context.get("mesh")
    if mesh is None:
        return None
    metrics = mesh.analyze()
    if metrics["shells"] <= 1:
        return None
    return (
        "The file contains %d disconnected shells" % metrics["shells"],
        "Quote each shell separately or confirm they belong to one part",
    )


@rule("MESH-014", "The model looks like it is in metres", "printability", "high",
      "STL files carry no units. A model this size was almost certainly "
      "exported in metres or scaled up by 1000.")
def units_metres(context):
    dims = _dims(context)
    if not dims or max(dims) <= 0:
        return None
    if max(dims) <= 1500:
        return None
    return (
        "The model measures %s mm" % " x ".join(_fmt(d) for d in dims),
        "Check the export scale, or scale the model by 1/1000 before quoting",
    )


@rule("MESH-015", "The model may be in centimetres", "printability", "medium",
      "A model exported in centimetres comes in ten times too large, which "
      "quietly changes the price and the machine it needs.")
def units_centimetres(context):
    dims = _dims(context)
    if not dims or max(dims) <= 0:
        return None
    if max(dims) <= 600 or max(dims) >= 1500:
        return None
    if min(dims) < 5:
        return None
    return (
        "The model measures %s mm" % " x ".join(_fmt(d) for d in dims),
        "Confirm the export unit; a centimetre export would be 10 times too big",
    )


@rule("PRINT-001", "Layer height below what the material supports", "printability", "high",
      "Layers thinner than the material can bond reliably delaminate inside "
      "the part.")
def layer_too_fine(context):
    material = context.get("material")
    if not material:
        return None
    minimum = material.get("min_layer_mm") or 0.0
    layer = context["plan"]["layer_height_mm"]
    if minimum <= 0 or layer >= minimum:
        return None
    return (
        "%s mm layers on %s, which wants at least %s mm" % (_fmt(layer, 3), material["label"], _fmt(minimum, 3)),
        "Raise the layer height to %s mm or switch material" % _fmt(minimum, 2),
    )


@rule("PRINT-002", "Coarse layers for a finished part", "printability", "medium",
      "A thick layer height shows on every curved surface and on the fit of a "
      "part that has to mate with something else.")
def layer_coarse(context):
    layer = context["plan"]["layer_height_mm"]
    if layer <= 0.3:
        return None
    finish = context["brief"].text_value("notes").lower()
    if "rough" in finish or "draft" in finish or "prototype" in finish:
        return None
    return (
        "%s mm layers on a part with no finish requirement stated" % _fmt(layer, 2),
        "Drop to 0.15 mm for a visible finish and price the extra machine time",
    )


@rule("PRINT-003", "No infill on a production order", "printability", "high",
      "Zero infill means a hollow shell that will flex and split at the first "
      "load, whatever the customer does with it.")
def no_infill(context):
    infill = context["plan"]["infill_pct"]
    quantity = context["quantity"]
    if infill > 0 or quantity <= 0:
        return None
    if context["profile"] == "prototype":
        return None
    return (
        "Infill is set to %s%%" % _fmt(infill),
        "Set the infill the part needs, usually 20-40%%, and re-run the quote",
    )


@rule("PRINT-004", "Very high infill", "printability", "medium",
      "Above 80 percent infill the cost per part climbs for strength that a "
      "solid wall already gives.")
def huge_infill(context):
    infill = context["plan"]["infill_pct"]
    if infill <= 80:
        return None
    return (
        "Infill is set to %s%%" % _fmt(infill),
        "Drop the infill to 30-40%% and use more perimeters for the same strength",
    )


@rule("PRINT-005", "Too few perimeters", "printability", "medium",
      "One or two perimeters make a part that splits along the layers as soon "
      "as it is loaded or heated.")
def few_perimeters(context):
    perimeters = context["plan"]["perimeters"]
    if perimeters >= 3:
        return None
    return (
        "Only %s perimeters" % _fmt(perimeters, 0),
        "Use at least 3 perimeters, and 4 or more for parts that carry a load",
    )


# ------------------------------------------------------------------- cost


@rule("COST-001", "No machine hourly rate", "cost_integrity", "critical",
      "Machine time is usually the biggest line in a print quote. Without a "
      "rate the price has no floor under it.")
def no_machine_rate(context):
    if context.get("machine_rate_set"):
        return None
    return (
        "No machine hourly rate in the brief",
        "Add Hourly rate to the [Machine] block, usually 8 to 15 dollars an hour for a machine you own",
    )


@rule("COST-002", "No material named", "cost_integrity", "high",
      "Material changes the filament cost, the temperature, the supports and "
      "the price the customer will accept.")
def no_material(context):
    if context.get("material_known"):
        return None
    return (
        "The brief does not name a material",
        "Add Material to the [Meta] block so the filament and the print settings are real",
    )


@rule("COST-003", "Filament price is the reference price, not your price", "cost_integrity", "medium",
      "Filament prices move. A quote built on the built-in table silently "
      "drifts away from what you pay.")
def default_material_price(context):
    if context.get("material_price_set"):
        return None
    return (
        "Using the reference price for %s" % (context.get("material") or {}).get("label", "the material"),
        "Add Material price per kg to the [Costs] block using your own spool cost",
    )


@rule("COST-004", "The price does not cover the cost", "cost_integrity", "critical",
      "Selling below cost is not a discount strategy, it is a mistake with a "
      "friendly name.")
def price_below_cost(context):
    costs = context["costs"]
    if costs["unit_price"] <= 0:
        return None
    if costs["unit_price"] > costs["unit_cost"]:
        return None
    return (
        "Unit price %s against a unit cost of %s" % (costs["unit_price"], costs["unit_cost"]),
        "Raise the price above the cost or find the line that is wrong",
    )


@rule("COST-005", "Thin margin", "cost_integrity", "medium",
      "A margin under 20 percent leaves nothing for the failed print, the "
      "reprint, or the customer who wants it in a different colour.")
def thin_margin(context):
    costs = context["costs"]
    if costs["unit_price"] <= 0:
        return None
    margin = costs["margin_per_unit_pct"]
    if margin >= 20 or margin <= 0:
        return None
    return (
        "Margin works out at %s%% after the payment fee" % _fmt(margin),
        "Raise the margin to at least 25 percent, or explain the exception in the quote",
    )


@rule("COST-006", "Very high margin", "cost_integrity", "low",
      "A margin far above the market reads as a padded quote and costs you the "
      "next order.")
def huge_margin(context):
    margin = context["costs"]["margin_per_unit_pct"]
    if margin <= 70:
        return None
    return (
        "Margin works out at %s%%" % _fmt(margin),
        "Check the price against the market and drop the excess",
    )


@rule("COST-007", "Shipping dominates the price", "cost_integrity", "medium",
      "When shipping is most of the unit price, the customer is buying postage "
      "and the margin is noise.")
def shipping_dominant(context):
    costs = context["costs"]
    if costs["unit_price"] <= 0:
        return None
    share = costs["shipping_cost"] / costs["unit_price"]
    if share < 0.4:
        return None
    return (
        "Shipping is %s%% of the unit price" % _fmt(share * 100),
        "Price the shipping separately or bundle more parts per shipment",
    )


@rule("COST-008", "Post processing minutes are missing", "cost_integrity", "high",
      "Removing supports, sanding, priming and packing take real minutes per "
      "part and they are the minutes a customer never sees.")
def unpaid_labour(context):
    costs = context["costs"]
    if costs["labor_hourly"] <= 0:
        return None
    if costs["labor_hourly"] > 0 and context["brief"].number("postprocess_minutes_each"):
        return None
    return (
        "No post processing minutes in the brief",
        "Add Postprocess minutes each, usually 5 to 15 minutes per part",
    )


@rule("COST-009", "Labour rate is missing", "cost_integrity", "high",
      "Without a labour rate the finishing work is either unpaid or silently "
      "baked into a guess.")
def no_labour_rate(context):
    brief = context["brief"]
    if brief.number("labor_hourly"):
        return None
    if not brief.number("postprocess_minutes_each"):
        return None
    return (
        "Post processing time is set but there is no labour rate",
        "Add Labor hourly to the [Costs] block",
    )


@rule("COST-010", "Machine time is underpriced", "cost_integrity", "medium",
      "A machine hour that ignores power, consumables, maintenance and "
      "depreciation is a machine hour the shop pays for out of margin.")
def machine_rate_low(context):
    rate = context["costs"]["hourly_rate"]
    if rate <= 0 or rate >= 5:
        return None
    return (
        "Machine rate is %s per hour" % _fmt(rate, 2),
        "Use a rate that covers power, wear and the time the machine is idle",
    )


@rule("COST-011", "Filament is underpriced", "cost_integrity", "medium",
      "Cheap filament prices usually come with a reprint rate that is higher "
      "than the saving.")
def material_price_low(context):
    price = context["costs"]["material_price_per_kg"]
    if price <= 0 or price >= 15:
        return None
    return (
        "Filament is priced at %s per kilo" % _fmt(price, 2),
        "Price the filament you actually buy, including any shipping on the spool",
    )


@rule("COST-012", "The order is below the shop minimum", "cost_integrity", "high",
      "A small order that passes the shop minimum still pays for the same "
      "setup, packing and shipping.")
def below_min_order(context):
    minimum = context.get("min_order_value") or 0
    costs = context["costs"]
    if minimum <= 0 or costs["order_total"] >= minimum:
        return None
    return (
        "Order total %s against a %s minimum" % (costs["order_total"], _fmt(minimum)),
        "Either raise the order size or ask the shop to waive the minimum in writing",
    )


@rule("COST-013", "No waste allowance", "cost_integrity", "low",
      "Every job has a failed first layer, a clogged nozzle or a part that "
      "comes off the bed wrong.")
def no_waste(context):
    waste = context["brief"].number("waste_pct")
    if waste is None or waste > 0:
        return None
    return (
        "Waste allowance is set to %s%%" % _fmt(waste or 0),
        "Set a waste allowance of 5 to 10 percent",
    )


@rule("COST-014", "A volume discount is left on the table", "cost_integrity", "low",
      "The setup cost is paid once, so a bigger order drops the unit price "
      "without the customer needing to be persuaded to pay more.")
def volume_discount_available(context):
    ladder = context.get("ladder") or []
    if len(ladder) < 2:
        return None
    base = ladder[0]
    best = min(ladder, key=lambda row: row["unit_price"])
    if base["unit_price"] <= 0 or best["discount_pct"] < 8:
        return None
    if context["quantity"] >= best["quantity"]:
        return None
    return (
        "At %s parts the unit price is %s, %s%% below the single part price"
        % (best["quantity"], best["unit_price"], _fmt(best["discount_pct"])),
        "Offer the %s part price as the break point for a larger order" % best["quantity"],
    )


@rule("COST-015", "Single part order", "cost_integrity", "low",
      "On a single part the setup, the packing and the shipping are all "
      "carried by that one part.")
def single_part_order(context):
    if context["quantity"] != 1:
        return None
    costs = context["costs"]
    if costs["setup_per_unit"] <= 0:
        return None
    share = costs["setup_per_unit"] / costs["unit_cost"] if costs["unit_cost"] else 0
    if share < 0.15:
        return None
    return (
        "Setup is %s%% of the unit cost on a single part" % _fmt(share * 100),
        "Quote the setup as a line item, or offer a volume price to move the order",
    )


@rule("COST-016", "Quantity was not stated", "cost_integrity", "medium",
      "A quote with no quantity is a quote with no price per part.")
def quantity_not_stated(context):
    if context["brief"].has("quantity"):
        return None
    return (
        "No quantity in the brief, so one part was assumed",
        "Add Quantity to the [Meta] block and re-run the quote",
    )


# --------------------------------------------------------------- capacity


@rule("CAP-001", "No due date", "capacity", "medium",
      "A promise date is the thing the customer is really buying, and it is "
      "the only way to check the queue.")
def no_due_date(context):
    if context.get("due_date") is not None:
        return None
    return (
        "The brief has no due date",
        "Add Due date to the [Meta] block so the lead time can be checked",
    )


@rule("CAP-002", "The due date has already passed", "capacity", "critical",
      "A date in the past is either a typo or a job that will be late before "
      "it starts.")
def due_in_past(context):
    due = context.get("due_date")
    if due is None:
        return None
    import datetime

    today = datetime.date.today()
    if due >= today:
        return None
    return (
        "The due date %s is %d days in the past" % (due.isoformat(), (today - due).days),
        "Correct the date or agree a new one with the customer in writing",
    )


@rule("CAP-003", "The job cannot be delivered on time", "capacity", "high",
      "The queue, the machine hours and the transit add up to more days than "
      "the customer allowed for.")
def late_job(context):
    late = context["capacity"]["days_late"]
    if late is None or late <= 0:
        return None
    severity_words = "a week late" if late > 7 else "%d days late" % late
    return (
        "The parts ship on %s, %s" % (context["capacity"]["ship_date"], severity_words),
        "Add machine hours, ship in batches, or move the date and tell the customer now",
    )


@rule("CAP-004", "Machine capacity is not stated", "capacity", "medium",
      "Without the hours the machine is available each day, the lead time is "
      "a guess dressed as a date.")
def capacity_unknown(context):
    available = context["capacity"]["available_hours_per_day"]
    if available > 0:
        return None
    return (
        "No available hours per day in the brief",
        "Add Available hours per day to the [Machine] block",
    )


@rule("CAP-005", "The order needs more than a week of machine time", "capacity", "medium",
      "A week of machine time is a week of risk. One failed print at the end "
      "of a long run has nowhere to go.")
def long_run(context):
    capacity = context["capacity"]
    available = capacity["available_hours_per_day"]
    if available <= 0:
        return None
    if capacity["machine_hours_needed"] <= available * 7:
        return None
    return (
        "%s machine hours against %s hours a day" % (_fmt(capacity["machine_hours_needed"]), _fmt(available)),
        "Split the order into weekly batches, or add the hours to the quote",
    )


@rule("CAP-006", "The queue is not counted", "capacity", "low",
      "Jobs already on the machine push this one back, even when the machine "
      "is fast.")
def queue_missing(context):
    if context["brief"].number("queue_hours_ahead"):
        return None
    if context["capacity"]["queue_hours"] > 0:
        return None
    return (
        "No queue time in the brief",
        "Add Queue hours ahead to the [Machine] block so the real start date is known",
    )


@rule("CAP-007", "Copies could be printed in one build", "capacity", "medium",
      "Printing four copies in one build pays the setup once and keeps the "
      "machine busy with one job instead of four.")
def batching_available(context):
    capacity = context["capacity"]
    if capacity["parts_per_build"] <= 1:
        return None
    if context["quantity"] <= capacity["parts_per_build"]:
        return None
    return (
        "%s copies fit in one build" % capacity["parts_per_build"],
        "Nest %s copies per build so the setup is paid once" % capacity["parts_per_build"],
    )


@rule("CAP-008", "Transit time is not in the lead time", "capacity", "low",
      "The ship date that reaches the customer is the day the part leaves the "
      "shop plus the days it spends in transit.")
def transit_missing(context):
    if context["brief"].number("shipping_days"):
        return None
    return (
        "No shipping days in the brief",
        "Add Shipping days to the [Costs] block so the promised date reaches the customer",
    )


@rule("CAP-009", "The job finishes with no slack", "capacity", "low",
      "A job that finishes exactly on the due date has no room for a failed "
      "first layer.")
def no_slack(context):
    late = context["capacity"]["days_late"]
    if late is None or late != 0:
        return None
    return (
        "The ship date is the same day as the due date",
        "Build a day of slack into the plan, or promise the date with a buffer",
    )


# --------------------------------------------------------- material, finish


@rule("MAT-001", "Material needs an enclosure", "material_finish", "medium",
      "ABS, ASA, nylon and polycarbonate lift off the bed and curl unless "
      "they are printed inside an enclosure.")
def needs_enclosure(context):
    material = context.get("material")
    if not material:
        return None
    key = context.get("material_key")
    if key not in ("abs", "asa", "nylon", "pc"):
        return None
    notes = context["brief"].text_value("notes").lower()
    if "enclosure" in notes or "enclosed" in notes:
        return None
    return (
        "%s warps without an enclosure" % material["label"],
        "Print it in an enclosure, or add the enclosure time and risk to the quote",
    )


@rule("MAT-002", "Nozzle temperature below the material", "material_finish", "medium",
      "Printing below the material temperature gives a part that is weak "
      "between the layers and a bed that will not hold.")
def temperature_low(context):
    material = context.get("material")
    if not material:
        return None
    recommended = material.get("nozzle_temp_c") or 0
    if recommended <= 0:
        return None
    notes = context["brief"].text_value("notes").lower()
    stated = None
    for token in notes.replace(",", " ").replace("c", " ").split():
        if token.isdigit() and 120 <= int(token) <= 350:
            stated = int(token)
            break
    if stated is None:
        return None
    if stated >= recommended:
        return None
    return (
        "The brief states %s C and %s wants at least %s C" % (stated, material["label"], recommended),
        "Raise the nozzle temperature to %s C and re-run the quote" % recommended,
    )


@rule("MESH-016", "The model is only a few units across", "printability", "high",
      "A model this small was exported in metres or inches, so the slicer "
      "will print a speck instead of the part.")
def units_tiny(context):
    dims = _dims(context)
    if not dims or max(dims) <= 0:
        return None
    if max(dims) >= 3:
        return None
    return (
        "The model measures %s units across" % " x ".join(_fmt(d, 3) for d in dims),
        "Scale the model by 1000 (metres to millimetres) and re-export",
    )


@rule("MAT-003", "Supports are off but the model needs them", "material_finish", "medium",
      "Printing an overhang with supports disabled produces a part that is "
      "wrong where it matters.")
def supports_off(context):
    brief = context["brief"]
    supports = brief.text_value("supports").lower()
    if supports not in ("none", "no", "off", "disabled"):
        return None
    ratio = context.get("geometry", {}).get("overhang_ratio") if context.get("geometry") else None
    if ratio is None or ratio < 0.1:
        return None
    return (
        "Supports are set to none and %s%% of the surface overhangs" % _fmt(ratio * 100),
        "Turn supports on, and price the support material and the removal time",
    )


@rule("MAT-004", "Resin without wash and cure time", "material_finish", "high",
      "A resin part that is not washed and cured stays toxic and stays tacky. "
      "The time for both is not optional.")
def resin_no_wash(context):
    if context.get("material_key") != "resin":
        return None
    minutes = context["brief"].number("postprocess_minutes_each") or 0
    if minutes >= 10:
        return None
    return (
        "Post processing is %s minutes, which is not enough to wash and cure resin" % _fmt(minutes),
        "Allow 20 to 40 minutes per part for wash and cure, and price it",
    )


@rule("MAT-005", "Small footprint with no brim", "material_finish", "medium",
      "Without a brim a small base lets go of the bed mid print and the part "
      "is scrap.")
def brim_missing(context):
    brief = context["brief"]
    adhesion = brief.text_value("bed_adhesion").lower()
    if adhesion not in ("none", "no", "off"):
        return None
    dims = _dims(context)
    if not dims or max(dims) <= 0:
        return None
    if dims[0] * dims[1] > 150:
        return None
    return (
        "Bed adhesion is off and the base is %s mm2" % _fmt(dims[0] * dims[1]),
        "Add a brim or a raft, and a few minutes of bed prep per part",
    )


@rule("MAT-006", "Colour change is not costed", "material_finish", "low",
      "Every colour change is a manual purge and a restart, which is minutes "
      "of machine time and a lot of waste filament.")
def colour_change(context):
    brief = context["brief"]
    change = brief.text_value("color_change").lower()
    if change not in ("yes", "y", "true", "multi", "multicolor"):
        return None
    return (
        "The brief asks for a colour change",
        "Add the purge time and the waste filament to the machine time",
    )


@rule("MAT-007", "Flexible material prints slowly", "material_finish", "medium",
      "TPU prints at a fraction of the speed of a rigid filament, so the "
      "default speed in the quote overstates your throughput.")
def tpu_slow(context):
    if context.get("material_key") != "tpu":
        return None
    speed = context["plan"]["print_speed_mm_s"]
    if speed <= 40:
        return None
    return (
        "The quote assumes %s mm/s on TPU" % _fmt(speed, 0),
        "Drop the assumed speed to 25 to 40 mm/s and re-run the quote",
    )


@rule("MAT-008", "No finish requirement stated", "material_finish", "low",
      "Surface finish, tolerance and appearance are what a customer is really "
      "buying, and they are the difference between two quotes.")
def no_finish(context):
    notes = context["brief"].text_value("notes")
    if notes:
        return None
    return (
        "The brief has no notes about finish, tolerance or appearance",
        "Add a Notes line describing the finish the customer expects",
    )


@rule("MAT-009", "Colour not stated on a multi part order", "material_finish", "low",
      "Colour is a line in the quote. Leaving it out means the price and the "
      "part on the bench can disagree.")
def no_colour(context):
    if context["brief"].has("color"):
        return None
    if context["quantity"] < 2:
        return None
    return (
        "No colour for a %s part order" % context["quantity"],
        "Add Color to the [Meta] block",
    )


# ------------------------------------------------------------ brief quality


@rule("BRIEF-001", "The job has no name", "brief_quality", "medium",
      "An unnamed job is impossible to find again in the shop's history.")
def no_job_name(context):
    if context["brief"].text_value("job_name"):
        return None
    return (
        "No job name in the brief",
        "Add Job name to the [Meta] block",
    )


@rule("BRIEF-002", "No customer named", "brief_quality", "low",
      "A quote without a customer on it cannot be chased or re-quoted.")
def no_customer(context):
    if context["brief"].text_value("customer"):
        return None
    return (
        "No customer in the brief",
        "Add Customer to the [Meta] block",
    )


@rule("BRIEF-003", "The cost block is empty", "brief_quality", "medium",
      "An empty cost block means every rate in the quote came from a default.")
def empty_cost_block(context):
    brief = context["brief"]
    cost_keys = [
        "hourly rate",
        "material price per kg",
        "labor hourly",
        "packaging each",
        "shipping each",
        "margin pct",
    ]
    found = any(brief.has(field) for field in cost_keys)
    if found:
        return None
    return (
        "None of the shop rates are in the brief",
        "Fill in the [Costs] block so the quote uses your rates, not the defaults",
    )


@rule("BRIEF-004", "The machine block is empty", "brief_quality", "medium",
      "The machine block decides the build volume, the rate and the queue, and "
      "all three change the price.")
def empty_machine_block(context):
    brief = context["brief"]
    machine_keys = ["machine", "hourly rate", "build volume mm", "available hours per day"]
    found = any(brief.has(field) for field in machine_keys)
    if found:
        return None
    return (
        "No machine settings in the brief",
        "Fill in the [Machine] block with the machine, its rate and its build volume",
    )


# ----------------------------------------------------------------- runner


SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def run_rules(context):
    """Run every rule against the context and collect the findings."""
    findings = []
    for spec in RULES:
        try:
            result = spec["check"](context)
        except Exception:
            result = None
        if not result:
            continue
        evidence, fix = result
        findings.append(
            {
                "id": spec["id"],
                "title": spec["title"],
                "axis": spec["axis"],
                "severity": spec["severity"],
                "why": spec["why"],
                "evidence": evidence,
                "fix": fix,
            }
        )
    findings.sort(key=lambda item: (SEVERITY_ORDER.get(item["severity"], 9), item["id"]))
    return findings
