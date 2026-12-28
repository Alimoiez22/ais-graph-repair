"""The eight rules, twice: as Cypher queries for Neo4j, and as plain table code.

`from_tables` is an independent second version. It lets the project run and be tested without a
database, and `main --neo4j` proves that the Cypher queries find exactly the same violations.
"""

import argparse
import csv
import os
from pathlib import Path

import numpy as np
import pandas as pd

LEISURE = ["Pleasure", "Sailing"]
# Limits. Where they come from is in docs/RULES.md.
PARAMS = {
    "leisure": LEISURE,
    "longest_m": 460,
    "shortest_m": 4,
    "max_kn": 45,
    "met_m": 510,  # 500 m, plus 10 m because Neo4j uses a slightly larger Earth radius
    "min_moving_reports": 10,
    "still_share": 0.95,
    "still_hours": 6,
}
FILES = {int(f.name[0]): f for f in sorted((Path(__file__).parent.parent / "rules").glob("*.cypher"))}
NAMES = {n: f.stem[2:] for n, f in FILES.items()}


def distance_m(lat1, lon1, lat2, lon2):
    """Great-circle distance in metres."""
    lat1, lon1, lat2, lon2 = (np.radians(np.asarray(x, dtype=float)) for x in (lat1, lon1, lat2, lon2))
    h = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371008.8 * np.arcsin(np.minimum(1, np.sqrt(h)))


def as_list(v):
    """The values in a list column; an empty list when the ship reported none."""
    return list(v) if hasattr(v, "__len__") and not isinstance(v, str) else []


def visits_with_ports(tables):
    """Every visit with its harbour, in order of arrival within each ship."""
    port = tables["port"].rename(columns={"name": "port_name", "kind": "port_kind"})
    return tables["visit"].merge(port, on="port_id").sort_values(["mmsi", "arrival", "visit_id"], ignore_index=True)


def next_visits(visits):
    """Each visit beside the same ship's next one, with the speed needed to get there in knots."""
    both = visits.join(visits.shift(-1).add_suffix("_next"))
    both = both[both["mmsi"] == both["mmsi_next"]].copy()
    seconds = (both["arrival_next"] - both["departure"]).dt.total_seconds()
    metres = distance_m(both["lat"], both["lon"], both["lat_next"], both["lon_next"])
    both["kn"] = np.where(seconds > 0, metres / np.where(seconds > 0, seconds, 1) * 1.943844, 0)
    return both


def from_tables(tables):
    """The key of every violation, per rule number."""
    p, v = PARAMS, tables["vessel"]
    types, names = v["ship_types"].map(as_list), v["names"].map(as_list)
    first = lambda c: v[c].map(lambda x: next(iter(as_list(x)), np.nan)).astype(float)
    length, width = first("length_ms"), first("width_ms")
    leisure = types.map(lambda t: bool(set(t) & set(p["leisure"])))
    ship = lambda mask: sorted(v["mmsi"][mask].astype(str))

    visits = visits_with_ports(tables)
    pairs = visits.merge(visits, on="mmsi", suffixes=("", "_b"))
    order = (pairs["arrival"] < pairs["arrival_b"]) | (
        (pairs["arrival"] == pairs["arrival_b"]) & (pairs["visit_id"] < pairs["visit_id_b"])
    )
    overlap = pairs[order & (pairs["arrival_b"] < pairs["departure"])]
    nxt = next_visits(visits)
    fast = nxt[nxt["kn"] > p["max_kn"]]
    met = tables["met"]
    far = met[distance_m(met["lat_a"], met["lon_a"], met["lat_b"], met["lon_b"]) > p["met_m"]]
    joined = lambda t, a, b: sorted(t[a].astype(str) + "|" + t[b].astype(str))
    return {
        1: ship(types.map(len) > 1),
        2: ship((names.map(len) > 1) & ~leisure),
        3: ship(
            (types.map(len) == 0)
            | length.isna()
            | width.isna()
            | (width > length)
            | (length > p["longest_m"])
            | (length < p["shortest_m"])
        ),
        4: joined(overlap, "visit_id", "visit_id_b"),
        5: joined(fast, "visit_id", "visit_id_next"),
        6: joined(far, "mmsi_a", "mmsi_b"),
        7: ship(v["fixed_moving_reports"] >= p["min_moving_reports"]),
        8: ship(
            (v["underway_still_reports"] > p["still_share"] * v["underway_reports"])
            & (v["underway_span_h"] > p["still_hours"])
        ),
    }


def from_neo4j(driver):
    """The same, found by the Cypher queries in rules/."""
    found = {}
    for n, f in FILES.items():
        query = f.read_text(encoding="utf-8")
        params = {k: v for k, v in PARAMS.items() if f"${k}" in query}
        found[n] = sorted(r["key"] for r in driver.execute_query(query, params).records)
    return found


def read_tables(folder):
    return {f.stem: pd.read_parquet(f) for f in Path(folder).glob("*.parquet")}


def write_counts(found, tables, path):
    """Violations per rule, and their share of the things the rule checks."""
    checked = {4: "visit", 5: "visit", 6: "met"}
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["rule", "name", "violations", "checked", "elements", "share_percent"])
        for n, keys in found.items():
            what = checked.get(n, "vessel")
            total = len(tables[what])
            w.writerow([n, NAMES[n], len(keys), what, total, round(100 * len(keys) / total, 2)])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--counts", type=Path, help="write the number of violations per rule here")
    ap.add_argument("--neo4j", action="store_true", help="also run the Cypher rules and compare")
    args = ap.parse_args()
    tables = read_tables(args.folder)
    found = from_tables(tables)
    if args.counts:
        write_counts(found, tables, args.counts)
    for n, keys in found.items():
        print(f"rule {n} {NAMES[n]}: {len(keys)}")
    if args.neo4j:
        from neo4j import GraphDatabase

        with GraphDatabase.driver(os.environ.get("NEO4J_URI", "bolt://localhost:7687")) as driver:
            cypher = from_neo4j(driver)
        wrong = [n for n in found if found[n] != cypher[n]]
        if wrong:
            raise SystemExit(f"Cypher and table code disagree on rules {wrong}")
        print("the Cypher rules find exactly the same violations")


if __name__ == "__main__":
    main()
