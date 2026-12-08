"""STL parsing, mesh analysis and cross-section slicing.

Standard library only. The mesh maths (signed volume, surface area, manifold
checks, overhang detection and plane slicing) lives here so the quote engine
works from real geometry instead of a guess.

Units are millimetres throughout: an STL file carries no unit, and every
consumer printer in the hobby and service market treats one STL unit as one
millimetre. The engine flags meshes that look like they were exported in
metres or centimetres.
"""

from __future__ import annotations

import math
import struct

# A face whose normal points more than 45 degrees below horizontal needs
# support. normal.z == -sin(angle above horizontal), so -sin(45) is the cut.
OVERHANG_NORMAL_Z = -math.sin(math.radians(45.0))

# Vertices closer than this (in mm) are treated as the same point.
WELD_TOLERANCE_MM = 1e-3

# Faces closer to the bed than this are resting on it, not overhanging.
BED_CLEARANCE_MM = 1.0


class MeshError(ValueError):
    """Raised when a byte string cannot be read as an STL file."""


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _length(a):
    return math.sqrt(_dot(a, a))


def _key(point):
    """Quantised vertex key so welded vertices share an identity."""
    return (
        int(round(point[0] / WELD_TOLERANCE_MM)),
        int(round(point[1] / WELD_TOLERANCE_MM)),
        int(round(point[2] / WELD_TOLERANCE_MM)),
    )


class Mesh(object):
    """A triangle soup with lazily computed metrics."""

    def __init__(self, triangles, name="mesh", source_bytes=0, fmt="binary"):
        self.triangles = triangles
        self.name = name
        self.source_bytes = source_bytes
        self.format = fmt
        self._metrics = None
        self._profile = None

    # -- parsing ---------------------------------------------------------

    @classmethod
    def from_bytes(cls, data, name="mesh"):
        if not data:
            raise MeshError("the file is empty")
        if len(data) < 84:
            raise MeshError(
                "the file is too short to be an STL (%d bytes, 84 minimum)" % len(data)
            )
        count = struct.unpack("<I", data[80:84])[0]
        expected = 84 + count * 50
        if count and abs(len(data) - expected) <= 8:
            triangles = []
            offset = 84
            for _ in range(count):
                values = struct.unpack("<12fH", data[offset : offset + 50])
                triangles.append(
                    (
                        (values[3], values[4], values[5]),
                        (values[6], values[7], values[8]),
                        (values[9], values[10], values[11]),
                    )
                )
                offset += 50
            return cls(triangles, name=name, source_bytes=len(data), fmt="binary")
        try:
            text = data.decode("utf-8", "replace")
        except Exception:
            raise MeshError("the file is not readable as text STL")
        return cls.from_ascii(text, name=name, source_bytes=len(data))

    @classmethod
    def from_ascii(cls, text, name="mesh", source_bytes=0):
        triangles = []
        current = []
        for raw in text.splitlines():
            line = raw.strip()
            if not line:
                continue
            lowered = line.lower()
            if lowered.startswith("vertex"):
                parts = line.split()
                if len(parts) < 4:
                    raise MeshError("a vertex line has too few numbers")
                current.append((float(parts[1]), float(parts[2]), float(parts[3])))
                if len(current) == 3:
                    triangles.append(tuple(current))
                    current = []
            elif lowered.startswith("facet") or lowered.startswith("endsolid"):
                current = []
        if not triangles:
            raise MeshError("no triangles found in the STL data")
        return cls(triangles, name=name, source_bytes=source_bytes, fmt="ascii")

    def to_binary_stl(self, header=b"Print Quote Forge sample mesh"):
        out = bytearray()
        out.extend(header[:80].ljust(80, b" "))
        out.extend(struct.pack("<I", len(self.triangles)))
        for tri in self.triangles:
            normal = _cross(_sub(tri[1], tri[0]), _sub(tri[2], tri[0]))
            magnitude = _length(normal)
            if magnitude:
                normal = (normal[0] / magnitude, normal[1] / magnitude, normal[2] / magnitude)
            else:
                normal = (0.0, 0.0, 0.0)
            out.extend(struct.pack("<3f", *normal))
            for vertex in tri:
                out.extend(struct.pack("<3f", *vertex))
            out.extend(struct.pack("<H", 0))
        return bytes(out)

    # -- metrics ---------------------------------------------------------

    def analyze(self):
        """Compute (and cache) the geometry metrics used by the quote engine."""
        if self._metrics is not None:
            return self._metrics
        triangles = self.triangles
        volume = 0.0
        area = 0.0
        degenerate = 0
        tiny_faces = 0
        min_edge = None
        max_edge = 0.0
        overhang_area = 0.0
        overhang_faces = 0
        edge_counts = {}
        directed = {}
        vertex_seen = {}
        parent = {}

        def find(node):
            while parent.get(node, node) != node:
                parent[node] = parent.get(parent[node], parent[node])
                node = parent[node]
            return node

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb

        for tri in triangles:
            a, b, c = tri
            edge_ab = _sub(b, a)
            edge_ac = _sub(c, a)
            normal = _cross(edge_ab, edge_ac)
            magnitude = _length(normal)
            face_area = magnitude / 2.0
            area += face_area
            volume += _dot(a, _cross(b, c)) / 6.0
            if face_area < 1e-7:
                degenerate += 1
            if face_area < 0.5:
                tiny_faces += 1

            keys = (_key(a), _key(b), _key(c))
            for key in keys:
                if key not in parent:
                    parent[key] = key
                vertex_seen[key] = True
            union(keys[0], keys[1])
            union(keys[1], keys[2])

            for first, second in ((keys[0], keys[1]), (keys[1], keys[2]), (keys[2], keys[0])):
                undirected = (first, second) if first <= second else (second, first)
                edge_counts[undirected] = edge_counts.get(undirected, 0) + 1
                directed[(first, second)] = directed.get((first, second), 0) + 1
            for point, other in ((a, b), (b, c), (c, a)):
                span = _length(_sub(other, point))
                if min_edge is None or span < min_edge:
                    min_edge = span
                if span > max_edge:
                    max_edge = span

            if magnitude:
                nz = normal[2] / magnitude
                if nz < OVERHANG_NORMAL_Z:
                    lowest = min(a[2], b[2], c[2])
                    if lowest > BED_CLEARANCE_MM:
                        overhang_area += face_area
                        overhang_faces += 1

        boundary_edges = 0
        nonmanifold_edges = 0
        inconsistent_edges = 0
        for undirected, count in edge_counts.items():
            if count == 1:
                boundary_edges += 1
            elif count > 2:
                nonmanifold_edges += 1
            first, second = undirected
            forward = directed.get((first, second), 0)
            backward = directed.get((second, first), 0)
            if forward != backward:
                inconsistent_edges += 1

        shells = len(set(find(key) for key in vertex_seen))

        if triangles:
            xs = [v[0] for tri in triangles for v in tri]
            ys = [v[1] for tri in triangles for v in tri]
            zs = [v[2] for tri in triangles for v in tri]
            bbox = {
                "min": [min(xs), min(ys), min(zs)],
                "max": [max(xs), max(ys), max(zs)],
                "dims": [max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)],
            }
        else:
            bbox = {
                "min": [0.0, 0.0, 0.0],
                "max": [0.0, 0.0, 0.0],
                "dims": [0.0, 0.0, 0.0],
            }

        self._metrics = {
            "triangle_count": len(triangles),
            "volume_mm3": abs(volume),
            "signed_volume_mm3": volume,
            "surface_area_mm2": area,
            "bbox": bbox,
            "watertight": boundary_edges == 0 and nonmanifold_edges == 0,
            "boundary_edges": boundary_edges,
            "nonmanifold_edges": nonmanifold_edges,
            "inconsistent_edges": inconsistent_edges,
            "degenerate_triangles": degenerate,
            "tiny_faces": tiny_faces,
            "min_edge_mm": min_edge or 0.0,
            "max_edge_mm": max_edge,
            "shells": shells,
            "overhang_area_mm2": overhang_area,
            "overhang_faces": overhang_faces,
            "overhang_ratio": (overhang_area / area) if area else 0.0,
        }
        return self._metrics

    # -- slicing ---------------------------------------------------------

    def slice_at(self, z):
        """Cross-section at height z.

        Returns the section area (mm2), the perimeter (mm) and the number of
        intersection segments. Area is accumulated with the signed shoelace
        sum over directed segments, so holes subtract correctly when the mesh
        is wound consistently.
        """
        segments = 0
        double_area = 0.0
        perimeter = 0.0
        for tri in self.triangles:
            points = []
            for first, second in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
                d1 = first[2] - z
                d2 = second[2] - z
                if abs(d1) < 1e-9 and abs(d2) < 1e-9:
                    continue
                if abs(d1) < 1e-9:
                    points.append(first)
                    continue
                if abs(d2) < 1e-9:
                    points.append(second)
                    continue
                if (d1 > 0) == (d2 > 0):
                    continue
                ratio = d1 / (d1 - d2)
                points.append(
                    (
                        first[0] + ratio * (second[0] - first[0]),
                        first[1] + ratio * (second[1] - first[1]),
                        z,
                    )
                )
            unique = []
            for point in points:
                if not any(
                    abs(point[0] - kept[0]) < 1e-7 and abs(point[1] - kept[1]) < 1e-7
                    for kept in unique
                ):
                    unique.append(point)
            if len(unique) < 2:
                continue
            start, end = unique[0], unique[1]
            segments += 1
            double_area += start[0] * end[1] - end[0] * start[1]
            perimeter += math.hypot(end[0] - start[0], end[1] - start[1])
        return {
            "z": z,
            "area_mm2": abs(double_area) / 2.0,
            "perimeter_mm": perimeter,
            "segments": segments,
        }

    def layer_profile(self, samples=40):
        """Sample the model at a number of heights.

        Returns the per-layer sections plus the summary values the print-time
        model needs.
        """
        if self._profile is not None:
            return self._profile
        metrics = self.analyze()
        height = metrics["bbox"]["dims"][2]
        if height <= 0:
            self._profile = {
                "layers": [],
                "samples": 0,
                "avg_area_mm2": 0.0,
                "avg_perimeter_mm": 0.0,
                "max_area_mm2": 0.0,
                "min_area_mm2": 0.0,
            }
            return self._profile
        count = max(4, min(int(samples), 60))
        layers = []
        for index in range(count):
            z = (index + 0.5) * (height / count)
            section = self.slice_at(z)
            layers.append(
                {
                    "z": round(z, 3),
                    "area_mm2": round(section["area_mm2"], 3),
                    "perimeter_mm": round(section["perimeter_mm"], 3),
                }
            )
        areas = [layer["area_mm2"] for layer in layers]
        perimeters = [layer["perimeter_mm"] for layer in layers]
        self._profile = {
            "layers": layers,
            "samples": count,
            "avg_area_mm2": sum(areas) / count,
            "avg_perimeter_mm": sum(perimeters) / count,
            "max_area_mm2": max(areas),
            "min_area_mm2": min(areas),
        }
        return self._profile

    def summary(self):
        metrics = self.analyze()
        return {
            "name": self.name,
            "source": "mesh",
            "format": self.format,
            "source_bytes": self.source_bytes,
            "triangle_count": metrics["triangle_count"],
            "volume_mm3": round(metrics["volume_mm3"], 3),
            "volume_cm3": round(metrics["volume_mm3"] / 1000.0, 3),
            "surface_area_cm2": round(metrics["surface_area_mm2"] / 100.0, 3),
            "bbox": {
                "min": [round(v, 3) for v in metrics["bbox"]["min"]],
                "max": [round(v, 3) for v in metrics["bbox"]["max"]],
                "dims": [round(v, 3) for v in metrics["bbox"]["dims"]],
            },
            "watertight": metrics["watertight"],
            "boundary_edges": metrics["boundary_edges"],
            "nonmanifold_edges": metrics["nonmanifold_edges"],
            "degenerate_triangles": metrics["degenerate_triangles"],
            "shells": metrics["shells"],
            "overhang_area_mm2": round(metrics["overhang_area_mm2"], 2),
            "overhang_ratio": round(metrics["overhang_ratio"], 4),
        }
