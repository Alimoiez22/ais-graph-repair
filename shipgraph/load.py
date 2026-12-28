"""Load the tables in build/ into Neo4j, then check that every count arrived."""

import argparse
import os
from pathlib import Path

import pandas as pd
from neo4j import GraphDatabase

KEYS = {"Vessel": "mmsi", "Port": "port_id", "Trip": "trip_id", "Visit": "visit_id"}
NODES = {"Vessel": "vessel", "Port": "port", "Trip": "trip", "Visit": "visit"}
EDGES = {
    "MADE": (
        "trip",
        "MATCH (a:Vessel {mmsi: r.mmsi}), (b:Trip {trip_id: r.trip_id}) CREATE (a)-[:MADE]->(b)",
    ),
    "STOPPED_AT": (
        "stopped_at",
        "MATCH (a:Trip {trip_id: r.trip_id}), (b:Visit {visit_id: r.visit_id}) CREATE (a)-[:STOPPED_AT]->(b)",
    ),
    "AT": (
        "visit",
        "MATCH (a:Visit {visit_id: r.visit_id}), (b:Port {port_id: r.port_id}) CREATE (a)-[:AT]->(b)",
    ),
    "MET": (
        "met",
        "MATCH (a:Vessel {mmsi: r.mmsi_a}), (b:Vessel {mmsi: r.mmsi_b}) "
        "CREATE (a)-[m:MET]->(b) SET m = r REMOVE m.mmsi_a, m.mmsi_b",
    ),
}
BATCH = 5000


def records(table):
    """Plain Python rows for the driver: arrays become lists, timestamps datetimes, missing values None."""

    def plain(v):
        if hasattr(v, "tolist") and getattr(v, "ndim", 0):
            return v.tolist()
        if v is None or (not isinstance(v, list) and pd.isna(v)):
            return None
        if isinstance(v, pd.Timestamp):
            return v.to_pydatetime()
        return v.item() if hasattr(v, "item") else v

    return [{k: plain(v) for k, v in row.items()} for row in table.to_dict("records")]


def load(driver, tables):
    """Replace the whole graph. Return the number of nodes per label and edges per type, read back."""
    run = lambda q, **p: driver.execute_query(q, **p).records

    def batches(name, query):
        rows = records(tables[name])
        for i in range(0, len(rows), BATCH):
            run("UNWIND $rows AS r " + query, rows=rows[i : i + BATCH])

    with driver.session() as s:
        s.run("MATCH (n) CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 5000 ROWS").consume()
    for label, key in KEYS.items():
        run(f"CREATE CONSTRAINT {label.lower()}_key IF NOT EXISTS FOR (n:{label}) REQUIRE n.{key} IS UNIQUE")
    for label, name in NODES.items():
        batches(name, f"CREATE (n:{label}) SET n = r")
    for name, query in EDGES.values():
        batches(name, query)
    # The visit rows carried their harbour only to build the AT edges
    run("MATCH (v:Visit) REMOVE v.port_id")
    counts = {x: run(f"MATCH (n:{x}) RETURN count(n) AS n")[0]["n"] for x in NODES}
    return counts | {x: run(f"MATCH ()-[e:{x}]->() RETURN count(e) AS n")[0]["n"] for x in EDGES}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build", type=Path, default=Path("build"))
    args = ap.parse_args()
    names = sorted(set(NODES.values()) | {name for name, _ in EDGES.values()})
    tables = {n: pd.read_parquet(args.build / f"{n}.parquet") for n in names}
    with GraphDatabase.driver(os.environ.get("NEO4J_URI", "bolt://localhost:7687")) as driver:
        got = load(driver, tables)
    want = {x: len(tables[name]) for x, name in NODES.items()} | {x: len(tables[n]) for x, (n, _) in EDGES.items()}
    for k in want:
        print(f"{k}: {got[k]} in Neo4j, {want[k]} expected")
    if got != want:
        raise SystemExit("the graph in Neo4j does not match the tables")


if __name__ == "__main__":
    main()
