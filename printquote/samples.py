"""Built-in samples: job briefs plus the STL models they quote.

The meshes are generated in code so the repository stays small and every
sample is reproducible.
"""

from __future__ import annotations

import base64
import math

from .stl import Mesh


# --------------------------------------------------------------- geometry


def _signed_volume(triangles):
    total = 0.0
    for a, b, c in triangles:
        cross = (
            b[1] * c[2] - b[2] * c[1],
            b[2] * c[0] - b[0] * c[2],
            b[0] * c[1] - b[1] * c[0],
        )
        total += a[0] * cross[0] + a[1] * cross[1] + a[2] * cross[2]
    return total / 6.0


def orient(triangles):
    """Make sure the faces wind outwards."""
    if _signed_volume(triangles) >= 0:
        return triangles
    return [(a, c, b) for a, b, c in triangles]


def loft(rings):
    """Stitch a stack of rings into a closed solid.

    Each ring is a (z, [(x, y), ...]) pair and every ring has the same
    number of points.
    """
    triangles = []
    for index in range(len(rings) - 1):
        z0, lower = rings[index]
        z1, upper = rings[index + 1]
        for point in range(len(lower)):
            nxt = (point + 1) % len(lower)
            a = (lower[point][0], lower[point][1], z0)
            b = (upper[point][0], upper[point][1], z1)
            c = (upper[nxt][0], upper[nxt][1], z1)
            d = (lower[nxt][0], lower[nxt][1], z0)
            triangles.append((a, b, c))
            triangles.append((a, c, d))
    z0, first = rings[0]
    z1, last = rings[-1]
    for point in range(1, len(first) - 1):
        a = (first[0][0], first[0][1], z0)
        b = (first[point][0], first[point][1], z0)
        c = (first[point + 1][0], first[point + 1][1], z0)
        triangles.append((a, b, c))
    for point in range(1, len(last) - 1):
        a = (last[0][0], last[0][1], z1)
        b = (last[point][0], last[point][1], z1)
        c = (last[point + 1][0], last[point + 1][1], z1)
        triangles.append((a, c, b))
    return orient(triangles)


def prism(polygon, z0, z1):
    """Extrude a simple polygon between two heights."""
    points = [(float(x), float(y)) for x, y in polygon]
    return loft([(z0, points), (z1, points)])


def box(x0, y0, z0, x1, y1, z1):
    polygon = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return prism(polygon, z0, z1)


def ring_circle(radius, count):
    return [
        (
            radius * math.cos(2.0 * math.pi * i / count),
            radius * math.sin(2.0 * math.pi * i / count),
        )
        for i in range(count)
    ]


def bracket_mesh():
    """An L bracket: two plates at a right angle."""
    profile = [(0.0, 0.0), (80.0, 0.0), (80.0, 6.0), (6.0, 6.0), (6.0, 60.0), (0.0, 60.0)]
    return prism(profile, 0.0, 60.0)


def open_box_mesh():
    """A box with the top face missing, so the mesh is not watertight."""
    triangles = box(0.0, 0.0, 0.0, 40.0, 40.0, 30.0)
    top = []
    for tri in triangles:
        if all(abs(vertex[2] - 30.0) < 1e-6 for vertex in tri):
            top.append(tri)
    return [tri for tri in triangles if tri not in top]


def vase_mesh():
    """A flared vase: tall, thin and full of overhang."""
    rings = []
    profile = [
        (0.0, 26.0),
        (10.0, 22.0),
        (25.0, 20.0),
        (45.0, 24.0),
        (70.0, 34.0),
        (95.0, 46.0),
        (120.0, 52.0),
    ]
    for z, radius in profile:
        rings.append((z, ring_circle(radius, 32)))
    return loft(rings)


def gear_mesh():
    """A spur gear: 12 teeth, 10 mm tall."""
    count = 12 * 4
    polygon = []
    for index in range(count):
        angle = 2.0 * math.pi * index / count
        radius = 40.0 if (index % 4) in (0, 1) else 32.0
        polygon.append((radius * math.cos(angle), radius * math.sin(angle)))
    return prism(polygon, 0.0, 10.0)


def metre_mesh():
    """A two metre bracket exported at the wrong scale."""
    profile = [
        (0.0, 0.0),
        (2000.0, 0.0),
        (2000.0, 6.0),
        (6.0, 6.0),
        (6.0, 60.0),
        (0.0, 60.0),
    ]
    return prism(profile, 0.0, 60.0)


def sphere_mesh():
    """A 56 mm ball with flat poles: lots of overhang, no degenerate faces."""
    rings = []
    segments = 28
    steps = 12
    for index in range(steps + 1):
        theta = math.pi * index / steps
        z = 28.0 * math.cos(theta)
        radius = 28.0 * math.sin(theta)
        if radius < 8.0:
            radius = 8.0
        rings.append((28.0 + z, ring_circle(radius, segments)))
    return loft(rings)


def hook_mesh():
    """A hook cap: a narrow stem with a wide flat flange on top.

    The flange is a genuine horizontal overhang, so the part needs supports
    and the support material has to be priced in.
    """
    rings = [
        (0.0, ring_circle(18.0, 28)),
        (40.0, ring_circle(18.0, 28)),
        (40.0, ring_circle(70.0, 28)),
        (48.0, ring_circle(70.0, 28)),
    ]
    return loft(rings)


# ---------------------------------------------------------------- samples


BRACKET_BRIEF = """[Meta]
Job name | L bracket 80mm
Customer | Northline Fabrication
Quantity | 25
Material | PLA
Color | black
Infill pct | 25
Layer height mm | 0.2
Due date | {due:+13}

[Machine]
Machine | Bambu X1C
Hourly rate | 12
Build volume mm | 256,256,256
Setup minutes | 8
Available hours per day | 16
Queue hours ahead | 6

[Costs]
Material price per kg | 22
Labor hourly | 28
Packaging each | 0.80
Shipping each | 4.50
Margin pct | 35
Payment fee pct | 3
Waste pct | 6
Postprocess minutes each | 5
Postprocess days | 1
Shipping days | 3

[Part]
Notes | Black PLA bracket, 6mm walls, mates with a 12mm plate
"""

PROTOTYPE_BRIEF = """[Meta]
Job name | Fit check sphere 60mm
Quantity | 1
Material | PLA
Infill pct | 15
Layer height mm | 0.15
Due date | {due:+2}

[Machine]
Machine | Bambu X1C
Hourly rate | 12
Build volume mm | 256,256,256
Setup minutes | 8
Available hours per day | 6
Queue hours ahead | 30

[Costs]
Material price per kg | 22
Labor hourly | 28
Packaging each | 0.80
Shipping each | 4.50
Margin pct | 20
Payment fee pct | 3
Waste pct | 5
Postprocess minutes each | 10
Postprocess days | 1
Shipping days | 3
"""

HOOK_BRIEF = """[Meta]
Job name | Hook cap 140mm
Customer | Merchandise order
Quantity | 60
Material | PETG
Color | amber
Infill pct | 15
Layer height mm | 0.2
Due date | {due:+20}

[Machine]
Machine | Bambu X1C
Hourly rate | 12
Build volume mm | 256,256,256
Setup minutes | 8
Available hours per day | 14
Queue hours ahead | 10

[Costs]
Material price per kg | 24
Labor hourly | 26
Packaging each | 1.40
Shipping each | 6.00
Margin pct | 30
Payment fee pct | 3
Waste pct | 6
Postprocess minutes each | 8
Postprocess days | 2
Shipping days | 4

[Finishing]
Supports | none
Bed adhesion | brim
"""

METRE_BRIEF = """[Meta]
Job name | Long shelf bracket 2m
Customer | Field site install
Quantity | 8
Material | ASA
Infill pct | 30
Layer height mm | 0.24
Due date | {due:+25}

[Machine]
Machine | Bambu X1C
Hourly rate | 12
Build volume mm | 256,256,256
Setup minutes | 8
Available hours per day | 14
Queue hours ahead | 4

[Costs]
Material price per kg | 30
Labor hourly | 30
Packaging each | 3.00
Shipping each | 22.00
Margin pct | 35
Payment fee pct | 3
Waste pct | 8
Postprocess minutes each | 20
Postprocess days | 2
Shipping days | 5

[Part]
Notes | Two metre bracket, the CAD file was drawn in metres
"""

OPEN_SHELL_BRIEF = """[Meta]
Job name | Enclosure shell 40mm
Customer | Halden Instruments
Quantity | 10
Material | PLA
Infill pct | 20
Layer height mm | 0.2
Due date | {due:+9}

[Costs]
Material price per kg | 22
Packaging each | 0.60
Shipping each | 3.80
Margin pct | 30
Payment fee pct | 3
Waste pct | 5
Shipping days | 3
"""

VOLUME_BRIEF = """[Meta]
Job name | Spur gear 80mm
Customer | Halden Instruments
Quantity | 200
Material | PETG
Color | black
Infill pct | 30
Layer height mm | 0.2

[Machine]
Machine | Bambu X1C
Hourly rate | 12
Build volume mm | 256,256,256
Setup minutes | 10
Available hours per day | 10
Queue hours ahead | 12

[Costs]
Material price per kg | 24
Packaging each | 0.80
Shipping each | 7.50
Margin pct | 10
Payment fee pct | 3
Waste pct | 6
Postprocess minutes each | 8
Postprocess days | 1
Shipping days | 3

[Part]
Notes | Production batch of gear blanks for an assembly
"""

SAMPLES = [
    {
        "id": "bracket_batch",
        "title": "Clean L bracket batch",
        "summary": "A complete brief with every rate filled in. The control case.",
        "brief": BRACKET_BRIEF,
        "mesh": bracket_mesh,
    },
    {
        "id": "rush_prototype",
        "title": "Rush prototype",
        "summary": "One part, a long queue and a date two days out.",
        "brief": PROTOTYPE_BRIEF,
        "mesh": sphere_mesh,
    },
    {
        "id": "hook_run",
        "title": "Hook cap with a wide overhang",
        "summary": "Sixty hook caps whose flange hangs over the bed, with supports off.",
        "brief": HOOK_BRIEF,
        "mesh": hook_mesh,
    },
    {
        "id": "metre_export",
        "title": "Model in the wrong units",
        "summary": "A two metre bracket exported at the wrong scale.",
        "brief": METRE_BRIEF,
        "mesh": metre_mesh,
    },
    {
        "id": "open_shell",
        "title": "Open shell, no machine block",
        "summary": "A mesh with a missing face and a brief missing its rates.",
        "brief": OPEN_SHELL_BRIEF,
        "mesh": open_box_mesh,
    },
    {
        "id": "volume_batch",
        "title": "Two hundred gears",
        "summary": "A production batch with a thin margin and shipping in the price.",
        "brief": VOLUME_BRIEF,
        "mesh": gear_mesh,
    },
]


def _render_due(text, today=None):
    import datetime

    today = today or datetime.date.today()
    out = text
    for marker in ("{due:+", "{due:-"):
        index = out.find(marker)
        while index != -1:
            close = out.find("}", index)
            if close == -1:
                break
            days = int(out[index + 6 : close])
            out = (
                out[:index]
                + (today + datetime.timedelta(days=days)).isoformat()
                + out[close + 1 :]
            )
            index = out.find(marker)
    return out


def sample_list():
    return [
        {
            "id": sample["id"],
            "title": sample["title"],
            "summary": sample["summary"],
        }
        for sample in SAMPLES
    ]


def sample_mesh(sample_id, today=None):
    for sample in SAMPLES:
        if sample["id"] == sample_id:
            triangles = sample["mesh"]()
            return Mesh(triangles, name=sample["title"], fmt="generated")
    return None


def get_sample(sample_id, today=None):
    for sample in SAMPLES:
        if sample["id"] != sample_id:
            continue
        mesh = sample_mesh(sample_id, today=today)
        data = mesh.to_binary_stl()
        return {
            "id": sample["id"],
            "title": sample["title"],
            "summary": sample["summary"],
            "brief": _render_due(sample["brief"], today=today),
            "stl_base64": base64.b64encode(data).decode("ascii"),
            "mesh": mesh.summary(),
        }
    return None
