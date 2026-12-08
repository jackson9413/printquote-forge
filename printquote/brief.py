"""Brief parsing for Print Quote Forge.

A job brief is a plain text block with bracketed sections and pipe separated
key/value lines:

    [Meta]
    Job name | Widget bracket
    Quantity | 25
    Material | PLA

The parser is deliberately forgiving: keys are matched case-insensitively
against a list of aliases, and anything the brief does not say falls back to a
documented default that is flagged as assumed so the review can call it out.
"""

from __future__ import annotations

import datetime

SECTIONS = ("Meta", "Machine", "Costs", "Part", "Finishing")

ALIASES = {
    "job_name": ("job name", "name", "part name", "title", "job"),
    "customer": ("customer", "client", "buyer", "account"),
    "quantity": ("quantity", "qty", "parts", "pieces", "units", "order qty"),
    "material": ("material", "filament", "resin", "material type"),
    "color": ("color", "colour", "filament color"),
    "infill_pct": ("infill", "infill pct", "infill percent", "fill density", "infill %"),
    "layer_height_mm": ("layer height", "layer height mm", "layer", "layer h"),
    "nozzle_width_mm": ("nozzle width", "nozzle", "line width", "extrusion width"),
    "print_speed_mm_s": ("print speed", "speed", "print speed mm/s", "wall speed"),
    "perimeters": ("perimeters", "walls", "perimeter count", "wall count"),
    "due_date": ("due date", "due", "deadline", "needed by", "ship by", "promised date"),
    "machine": ("machine", "printer", "machine name", "printer name"),
    "hourly_rate": (
        "hourly rate",
        "machine rate",
        "machine hourly rate",
        "rate per hour",
        "machine cost per hour",
        "machine hour",
    ),
    "build_volume_mm": (
        "build volume",
        "build volume mm",
        "bed size",
        "max build",
        "machine volume",
        "build area",
    ),
    "setup_minutes": ("setup minutes", "setup", "changeover minutes", "setup time"),
    "available_hours_per_day": (
        "available hours per day",
        "hours per day",
        "machine hours per day",
        "capacity hours",
        "daily machine hours",
    ),
    "queue_hours_ahead": ("queue hours ahead", "queue", "backlog hours", "queue hours"),
    "max_active_jobs": ("max active jobs", "concurrent jobs", "jobs in parallel"),
    "material_price_per_kg": (
        "material price per kg",
        "material price",
        "filament price",
        "price per kg",
        "material cost per kg",
        "filament price per kg",
        "material price per kg usd",
    ),
    "labor_hourly": ("labor hourly", "labour hourly", "labor rate", "hourly labor", "labour rate"),
    "packaging_each": ("packaging each", "packaging", "packaging cost", "packaging per unit"),
    "shipping_each": ("shipping each", "shipping", "postage", "shipping cost", "shipping per unit"),
    "margin_pct": ("margin pct", "margin", "margin percent", "markup"),
    "payment_fee_pct": (
        "payment fee pct",
        "payment fee",
        "processing fee",
        "card fee",
        "transaction fee",
    ),
    "min_order_value": ("min order value", "minimum order", "min order", "order minimum"),
    "waste_pct": ("waste pct", "waste", "scrap pct", "waste percent"),
    "postprocess_minutes_each": (
        "postprocess minutes each",
        "postprocess minutes",
        "post processing minutes",
        "finishing minutes",
        "labour minutes",
        "labor minutes",
    ),
    "postprocess_days": (
        "postprocess days",
        "post processing days",
        "finishing days",
        "finishing lead time",
    ),
    "shipping_days": ("shipping days", "transit days", "delivery days", "shipping lead time"),
    "width_mm": ("width mm", "width", "x mm", "x size", "length mm"),
    "depth_mm": ("depth mm", "depth", "y mm", "y size", "width y"),
    "height_mm": ("height mm", "height", "z mm", "z size"),
    "weight_g": ("weight g", "weight", "part weight", "grams"),
    "volume_cm3": ("volume cm3", "volume", "part volume"),
    "bed_adhesion": ("bed adhesion", "adhesion", "brim", "raft"),
    "supports": ("supports", "support", "support strategy"),
    "color_change": ("color change", "colour change", "multi color", "multicolor"),
    "notes": ("notes", "note", "comments"),
}

DEFAULTS = {
    "quantity": 1,
    "infill_pct": 20.0,
    "layer_height_mm": 0.2,
    "nozzle_width_mm": 0.4,
    "print_speed_mm_s": 120.0,
    "perimeters": 3,
    "hourly_rate": 0.0,
    "build_volume_mm": (256.0, 256.0, 256.0),
    "setup_minutes": 10.0,
    "available_hours_per_day": 12.0,
    "queue_hours_ahead": 0.0,
    "max_active_jobs": 1,
    "material_price_per_kg": 0.0,
    "labor_hourly": 0.0,
    "packaging_each": 0.0,
    "shipping_each": 0.0,
    "margin_pct": 35.0,
    "payment_fee_pct": 3.0,
    "min_order_value": 0.0,
    "waste_pct": 5.0,
    "postprocess_minutes_each": 0.0,
    "postprocess_days": 0,
    "shipping_days": 3,
    "bed_adhesion": "brim",
    "supports": "auto",
    "color_change": "no",
}

NUMERIC = (
    "quantity",
    "infill_pct",
    "layer_height_mm",
    "nozzle_width_mm",
    "print_speed_mm_s",
    "perimeters",
    "hourly_rate",
    "setup_minutes",
    "available_hours_per_day",
    "queue_hours_ahead",
    "max_active_jobs",
    "material_price_per_kg",
    "labor_hourly",
    "packaging_each",
    "shipping_each",
    "margin_pct",
    "payment_fee_pct",
    "min_order_value",
    "waste_pct",
    "postprocess_minutes_each",
    "postprocess_days",
    "shipping_days",
    "width_mm",
    "depth_mm",
    "height_mm",
    "weight_g",
    "volume_cm3",
)


def _norm(text):
    return " ".join(str(text).strip().lower().replace("_", " ").split())


def _to_number(value):
    raw = str(value).strip().replace(",", "").replace("$", "").replace("%", "")
    raw = raw.split(" ")[0]
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


class Brief(object):
    """A parsed job brief."""

    def __init__(self, text=""):
        self.text = text or ""
        self.sections = {}
        self.raw = {}
        self._parse()

    def _parse(self):
        current = "Meta"
        self.sections.setdefault(current, {})
        for raw_line in self.text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or line.startswith("//"):
                continue
            if line.startswith("[") and line.endswith("]"):
                current = line[1:-1].strip().title() or "Meta"
                self.sections.setdefault(current, {})
                continue
            if "|" in line:
                key, _, value = line.partition("|")
            elif ":" in line:
                key, _, value = line.partition(":")
            elif "=" in line:
                key, _, value = line.partition("=")
            else:
                continue
            key = _norm(key)
            value = str(value).strip()
            if not key:
                continue
            self.sections[current][key] = value
            self.raw.setdefault(current, {})[key] = value

    # -- lookups ---------------------------------------------------------

    def find(self, field):
        """Return the raw string for a field or None."""
        aliases = ALIASES.get(field, (field,))
        for section in self.sections.values():
            for alias in aliases:
                key = _norm(alias)
                if key in section:
                    return section[key]
        return None

    def number(self, field, default=None):
        aliases = ALIASES.get(field, (field,))
        for section in self.sections.values():
            for alias in aliases:
                key = _norm(alias)
                if key in section:
                    parsed = _to_number(section[key])
                    if parsed is not None:
                        return parsed
        return default

    def text_value(self, field, default=""):
        found = self.find(field)
        if found is None:
            return default
        return str(found).strip()

    def has(self, field):
        return self.find(field) is not None

    def value(self, field, default=None):
        """Numeric field with the documented default as a fallback."""
        if field in NUMERIC:
            parsed = self.number(field)
            if parsed is None:
                return DEFAULTS.get(field, default)
            return parsed
        found = self.find(field)
        if found is None:
            if default is not None:
                return default
            return DEFAULTS.get(field, default)
        return str(found).strip()

    def assumed_fields(self):
        """Which defaults the engine had to fill in."""
        missing = []
        for field in (
            "quantity",
            "material",
            "hourly_rate",
            "build_volume_mm",
            "material_price_per_kg",
            "labor_hourly",
            "shipping_each",
            "due_date",
            "available_hours_per_day",
            "postprocess_minutes_each",
        ):
            if not self.has(field):
                missing.append(field)
        return missing

    def build_volume(self):
        raw = self.find("build_volume_mm")
        if raw:
            parts = [p for p in str(raw).replace("x", ",").replace("*", ",").split(",") if p.strip()]
            values = [_to_number(p) for p in parts]
            values = [v for v in values if v is not None]
            if len(values) == 3:
                return tuple(values)
            if len(values) == 2:
                return (values[0], values[1], values[0])
        default = DEFAULTS["build_volume_mm"]
        return tuple(default)

    def due_date_value(self):
        raw = self.text_value("due_date")
        if not raw:
            return None
        cleaned = raw.strip()
        for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%d %B %Y", "%B %d, %Y", "%d %b %Y"):
            try:
                return datetime.datetime.strptime(cleaned, fmt).date()
            except ValueError:
                continue
        return None


def parse_brief(text):
    return Brief(text)
