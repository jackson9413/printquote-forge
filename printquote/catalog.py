"""Material and machine reference data.

Prices are typical US retail for 1 kg spools and are meant as a starting
point, not a quote from any supplier: every brief can override them. The
point of shipping the table is that a quote computed from scratch is missing
the two numbers that decide the price - what the filament costs per kilo and
what the machine costs per hour.
"""

from __future__ import annotations

MATERIALS = {
    "pla": {
        "label": "PLA",
        "density_g_cm3": 1.24,
        "price_per_kg": 22.0,
        "price_per_l": None,
        "nozzle_temp_c": 210,
        "bed_temp_c": 60,
        "min_layer_mm": 0.12,
        "support": "PLA",
        "shrinkage_pct": 0.3,
        "note": "stiff and easy to print, but heat sensitive and brittle in long term outdoor use",
    },
    "pla_plus": {
        "label": "PLA+",
        "density_g_cm3": 1.24,
        "price_per_kg": 26.0,
        "price_per_l": None,
        "nozzle_temp_c": 215,
        "bed_temp_c": 60,
        "min_layer_mm": 0.12,
        "support": "PLA",
        "shrinkage_pct": 0.3,
        "note": "tougher than plain PLA, still heat sensitive",
    },
    "petg": {
        "label": "PETG",
        "density_g_cm3": 1.27,
        "price_per_kg": 24.0,
        "price_per_l": None,
        "nozzle_temp_c": 240,
        "bed_temp_c": 80,
        "min_layer_mm": 0.12,
        "support": "PETG",
        "shrinkage_pct": 0.3,
        "note": "tougher and heat resistant, stringy and needs slower first layers",
    },
    "abs": {
        "label": "ABS",
        "density_g_cm3": 1.04,
        "price_per_kg": 26.0,
        "price_per_l": None,
        "nozzle_temp_c": 245,
        "bed_temp_c": 100,
        "min_layer_mm": 0.16,
        "support": "ABS",
        "shrinkage_pct": 0.6,
        "note": "warps without an enclosure, needs 5+ perimeters and a brim",
    },
    "asa": {
        "label": "ASA",
        "density_g_cm3": 1.07,
        "price_per_kg": 30.0,
        "price_per_l": None,
        "nozzle_temp_c": 245,
        "bed_temp_c": 100,
        "min_layer_mm": 0.16,
        "support": "ASA",
        "shrinkage_pct": 0.6,
        "note": "ABS with UV resistance, the default for outdoor parts",
    },
    "tpu": {
        "label": "TPU",
        "density_g_cm3": 1.21,
        "price_per_kg": 32.0,
        "price_per_l": None,
        "nozzle_temp_c": 230,
        "bed_temp_c": 50,
        "min_layer_mm": 0.2,
        "support": "PLA",
        "shrinkage_pct": 0.8,
        "note": "flexible, slow to print, needs a direct drive extruder",
    },
    "nylon": {
        "label": "Nylon",
        "density_g_cm3": 1.14,
        "price_per_kg": 42.0,
        "price_per_l": None,
        "nozzle_temp_c": 260,
        "bed_temp_c": 80,
        "min_layer_mm": 0.2,
        "support": "Nylon",
        "shrinkage_pct": 1.0,
        "note": "absorbs moisture, needs drying and an enclosure",
    },
    "pc": {
        "label": "Polycarbonate",
        "density_g_cm3": 1.20,
        "price_per_kg": 55.0,
        "price_per_l": None,
        "nozzle_temp_c": 280,
        "bed_temp_c": 110,
        "min_layer_mm": 0.16,
        "support": "PC",
        "shrinkage_pct": 0.6,
        "note": "the toughest common filament, but needs the highest temperatures",
    },
    "resin": {
        "label": "MSLA resin",
        "density_g_cm3": 1.18,
        "price_per_kg": 38.0,
        "price_per_l": 45.0,
        "nozzle_temp_c": 0,
        "bed_temp_c": 0,
        "min_layer_mm": 0.05,
        "support": "resin",
        "shrinkage_pct": 0.5,
        "note": "sliced by exposure, not extrusion, so the machine rate is the resin printer rate",
    },
}

MATERIAL_LABELS = dict((key, value["label"]) for key, value in MATERIALS.items())

MACHINES = {
    "bambu_x1c": {
        "label": "Bambu Lab X1C",
        "build": (256.0, 256.0, 256.0),
        "hourly_rate": 12.0,
        "setup_minutes": 8,
        "max_speed_mm_s": 300,
        "note": "high throughput, AMS multi material",
    },
    "prusa_mk4": {
        "label": "Prusa MK4",
        "build": (250.0, 210.0, 220.0),
        "hourly_rate": 9.0,
        "setup_minutes": 10,
        "max_speed_mm_s": 200,
        "note": "open front, slower on multi colour",
    },
    "ender_3": {
        "label": "Creality Ender 3",
        "build": (220.0, 220.0, 250.0),
        "hourly_rate": 4.0,
        "setup_minutes": 12,
        "max_speed_mm_s": 120,
        "note": "cheap machine hour, slow, manual colour changes",
    },
    "resin_mars_4": {
        "label": "Anycubic Mars 4",
        "build": (153.0, 77.0, 165.0),
        "hourly_rate": 6.0,
        "setup_minutes": 15,
        "max_speed_mm_s": 0,
        "note": "resin printer, smaller build volume and post processing time",
    },
}

MACHINE_LABELS = dict((key, value["label"]) for key, value in MACHINES.items())


def material_for(name):
    key = str(name or "").strip().lower().replace(" ", "_")
    if key in MATERIALS:
        return key, MATERIALS[key]
    for candidate, data in MATERIALS.items():
        if data["label"].lower() == key:
            return candidate, data
    return None, None
