"""Harbour areas from OpenStreetMap, and the harbour nearest to each stop."""

import json

import numpy as np
import pandas as pd
import shapely
from pyproj import Transformer
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize, unary_union

# ETRS89 / UTM zone 32N, the metric system ais-mobility-warehouse uses for its grid
TO_METRES = Transformer.from_crs(4326, 25832, always_xy=True).transform


TO_DEGREES = Transformer.from_crs(25832, 4326, always_xy=True).transform


def outline(element):
    """The area of one OpenStreetMap way or multipolygon relation in metres, or None if it has none."""
    ring = lambda g: [TO_METRES(p["lon"], p["lat"]) for p in g if p]
    if element["type"] == "way":
        pts = ring(element["geometry"])
        area = Polygon(pts) if len(pts) >= 4 and pts[0] == pts[-1] else None
    elif element["type"] == "relation":
        parts = {"outer": [], "inner": []}
        for m in element["members"]:
            if m["type"] == "way" and m.get("role") in parts and len(ring(m.get("geometry", []))) >= 2:
                parts[m["role"]].append(LineString(ring(m["geometry"])))
        area = unary_union(list(polygonize(unary_union(parts["outer"])))) if parts["outer"] else None
        if area is not None and parts["inner"]:
            area = area.difference(unary_union(list(polygonize(unary_union(parts["inner"])))))
    else:  # a node is a point without an area
        area = None
    if area is None:
        return None
    area = area.buffer(0)
    return None if area.is_empty else area


def load_ports(path):
    """One row per harbour: port_id, name (None if unnamed), kind and its area in metres."""
    with open(path, encoding="utf-8") as f:
        elements = json.load(f)["elements"]
    rows = []
    for e in elements:
        area = outline(e)
        if area is None:
            continue
        tags = e.get("tags", {})
        kind = "marina" if tags.get("leisure") == "marina" else "harbour"
        rows.append((f"{e['type']}/{e['id']}", tags.get("name"), kind, area))
    return pd.DataFrame(rows, columns=["port_id", "name", "kind", "area"])


def table(ports):
    """The harbours as plain columns: the area is replaced by its centre in degrees."""
    centres = [TO_DEGREES(a.centroid.x, a.centroid.y) for a in ports["area"]]
    return ports.drop(columns="area").assign(lat=[c[1] for c in centres], lon=[c[0] for c in centres])


def nearest_port(ports, lon, lat, margin_m):
    """Index of the harbour nearest to each point within margin_m, or -1.

    Inside overlapping harbours the distance is 0 for each; the smallest area wins, because a
    small outline inside a large one is the more exact place.
    """
    x, y = TO_METRES(np.asarray(lon), np.asarray(lat))
    pts = shapely.points(x, y)
    areas = ports["area"].to_numpy()
    p, a = shapely.STRtree(areas).query(pts, predicate="dwithin", distance=margin_m)
    hits = pd.DataFrame({"p": p, "a": a, "d": shapely.distance(pts[p], areas[a]), "size": shapely.area(areas[a])})
    best = hits.sort_values(["p", "d", "size", "a"]).drop_duplicates("p")
    out = np.full(len(pts), -1)
    out[best["p"]] = best["a"]
    return out
