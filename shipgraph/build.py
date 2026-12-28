"""Turn the cleaned reports into the tables of the graph.

Nodes: vessel, port, trip, visit. Edges: made, stopped_at, at, met.
"""

import argparse
import csv
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from pyproj import Geod

from shipgraph import clean, ports

GAP_MIN = 30  # a longer silence starts a new trip, as in the warehouse
STOP_KN = 0.5  # slower than this is standing still
STOP_MIN = 15  # a stop lasts at least this long
PORT_MARGIN_M = 100  # a stop belongs to the nearest harbour within this distance
MET_M = 500  # two ships met if they were this close, in the same minute, both moving
MET_KN = 1
SAME_PLACE_KN = 3  # "Moored" or "At anchor" at this speed or faster counts as moving
MAX_SOG_KN = 102.2  # the highest speed AIS can report; above it the field is not a speed


def vessels(con):
    """One row per ship. Every reported type, name, length and width is kept with its number of reports."""
    con.execute(
        """CREATE OR REPLACE TEMP TABLE claims AS
        SELECT mmsi, ship_type, name, length_m, width_m, count(*) AS n FROM reports GROUP BY ALL"""
    )
    out = con.execute(
        f"""SELECT mmsi, count(*) AS reports, mode(cls) AS transponder,
          count(*) FILTER (nav IN ('Moored','At anchor')) AS fixed_reports,
          count(*) FILTER (nav IN ('Moored','At anchor') AND sog BETWEEN {SAME_PLACE_KN} AND {MAX_SOG_KN})
            AS fixed_moving_reports,
          count(*) FILTER (nav='Under way using engine') AS underway_reports,
          count(*) FILTER (nav='Under way using engine' AND sog < {STOP_KN}) AS underway_still_reports,
          coalesce(epoch(max(t) FILTER (nav='Under way using engine')
            - min(t) FILTER (nav='Under way using engine'))/3600, 0) AS underway_span_h,
          count(*) FILTER (nav='Engaged in fishing') AS fishing_reports,
          round(quantile_cont(sog, 0.95) FILTER (sog BETWEEN {MET_KN} AND {MAX_SOG_KN}), 1) AS fast_kn
        FROM reports GROUP BY mmsi ORDER BY mmsi"""
    ).df()
    for c in ("ship_type", "name", "length_m", "width_m"):
        values = con.execute(
            f"""SELECT mmsi, list(v ORDER BY n DESC, v) AS {c}s, list(n ORDER BY n DESC, v) AS {c}_reports
            FROM (SELECT mmsi, {c} AS v, sum(n)::BIGINT AS n FROM claims WHERE {c} IS NOT NULL GROUP BY ALL)
            GROUP BY mmsi"""
        ).df()
        out = out.merge(values, on="mmsi", how="left")
    return out


def trips(con):
    """Runs of reports without a silence over GAP_MIN minutes; one report alone is not a trip."""
    d = con.execute(
        f"""SELECT mmsi, epoch(t) AS t, lat, lon,
        coalesce(t-lag(t) OVER (PARTITION BY mmsi ORDER BY t) > INTERVAL {GAP_MIN} MINUTE, true) AS first
        FROM reports ORDER BY mmsi, t"""
    ).fetchnumpy()
    start = np.flatnonzero(d["first"])
    end = np.r_[start[1:], len(d["t"])]
    leg = np.zeros(len(d["t"]))
    leg[1:] = Geod(ellps="WGS84").inv(d["lon"][:-1], d["lat"][:-1], d["lon"][1:], d["lat"][1:])[2]
    leg[start] = 0
    out = pd.DataFrame(
        {
            "mmsi": d["mmsi"][start],
            "start": pd.to_datetime(d["t"][start], unit="s"),
            "end": pd.to_datetime(d["t"][end - 1], unit="s"),
            "points": end - start,
            "distance_km": (np.add.reduceat(leg, start) / 1000).round(3),
        }
    )
    out = out[out["points"] >= 2].reset_index(drop=True)
    out.insert(0, "trip_id", out["mmsi"].astype(str) + "-t" + (out.groupby("mmsi").cumcount() + 1).astype(str))
    return out


def stops(con):
    """Runs of reports below STOP_KN that last at least STOP_MIN minutes, at their median position."""
    return con.execute(
        f"""WITH a AS (
          SELECT mmsi, t, lat, lon, sog < {STOP_KN} AS still,
                 lag(sog < {STOP_KN}) OVER w AS was_still, lag(t) OVER w AS before
          FROM reports WHERE sog IS NOT NULL WINDOW w AS (PARTITION BY mmsi ORDER BY t)),
        b AS (
          SELECT *, sum(CASE WHEN still IS DISTINCT FROM was_still OR t-before > INTERVAL {GAP_MIN} MINUTE
                        THEN 1 ELSE 0 END) OVER (PARTITION BY mmsi ORDER BY t ROWS UNBOUNDED PRECEDING) AS run FROM a)
        SELECT mmsi, min(t) AS arrival, max(t) AS departure, median(lat) AS lat, median(lon) AS lon,
               count(*) AS reports
        FROM b WHERE still GROUP BY mmsi, run
        HAVING max(t)-min(t) >= INTERVAL {STOP_MIN} MINUTE ORDER BY mmsi, arrival"""
    ).df()


def visits(all_stops, all_trips, all_ports, margin_m=PORT_MARGIN_M):
    """The stops made in a harbour, each with its harbour and the trip it happened in."""
    v = all_stops.copy()
    v["port"] = ports.nearest_port(all_ports, v["lon"], v["lat"], margin_m)
    v = v[v["port"] >= 0].reset_index(drop=True)
    v["port_id"] = all_ports["port_id"].to_numpy()[v.pop("port")]
    v.insert(0, "visit_id", v["mmsi"].astype(str) + "-v" + (v.groupby("mmsi").cumcount() + 1).astype(str))
    pairs = v[["visit_id", "mmsi", "arrival", "departure"]].merge(all_trips, on="mmsi")
    inside = pairs[(pairs["start"] <= pairs["arrival"]) & (pairs["departure"] <= pairs["end"])]
    return v, inside[["trip_id", "visit_id"]].reset_index(drop=True)


def meetings(con):
    """Pairs of moving ships within MET_M metres in the same minute; one row per pair, at its closest minute."""
    clean.haversine(con)
    # Cells are a little larger than MET_M everywhere south of 59 N, so close ships are in touching cells
    return con.execute(
        f"""WITH m AS (
          SELECT mmsi, date_trunc('minute', t) AS minute, arg_min(lat, t) AS lat, arg_min(lon, t) AS lon
          FROM reports WHERE sog BETWEEN {MET_KN} AND {MAX_SOG_KN} GROUP BY ALL),
        c AS (SELECT *, floor(lat/0.005)::INT AS y, floor(lon/0.01)::INT AS x FROM m),
        n AS (SELECT c.*, y+dy AS ny, x+dx AS nx FROM c, (VALUES (-1),(0),(1)) a(dy), (VALUES (-1),(0),(1)) b(dx)),
        p AS (SELECT n.mmsi AS mmsi_a, c.mmsi AS mmsi_b, n.minute, hav(n.lat, n.lon, c.lat, c.lon) AS metres
          FROM n JOIN c ON c.minute=n.minute AND c.y=n.ny AND c.x=n.nx AND n.mmsi < c.mmsi),
        e AS (SELECT mmsi_a, mmsi_b, arg_min(minute, metres) AS "at", round(min(metres), 1) AS metres,
               count(*) AS minutes
          FROM p WHERE metres <= {MET_M} GROUP BY ALL)
        SELECT e.*, a.lat AS lat_a, a.lon AS lon_a, b.lat AS lat_b, b.lon AS lon_b,
               CASE WHEN a0.mmsi=a.mmsi AND b0.mmsi=b.mmsi
                 THEN round(hav(a0.lat, a0.lon, b0.lat, b0.lon)) END AS metres_before,
               CASE WHEN a1.mmsi=a.mmsi AND b1.mmsi=b.mmsi
                 THEN round(hav(a1.lat, a1.lon, b1.lat, b1.lon)) END AS metres_after
        FROM e JOIN m a ON a.mmsi=mmsi_a AND a.minute=e."at" JOIN m b ON b.mmsi=mmsi_b AND b.minute=e."at"
        LEFT JOIN m a0 ON a0.mmsi=mmsi_a AND a0.minute=e."at"-INTERVAL 1 MINUTE
        LEFT JOIN m b0 ON b0.mmsi=mmsi_b AND b0.minute=e."at"-INTERVAL 1 MINUTE
        LEFT JOIN m a1 ON a1.mmsi=mmsi_a AND a1.minute=e."at"+INTERVAL 1 MINUTE
        LEFT JOIN m b1 ON b1.mmsi=mmsi_b AND b1.minute=e."at"+INTERVAL 1 MINUTE
        ORDER BY mmsi_a, mmsi_b"""
    ).df()


def write_counts(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("raw_csv", type=Path)
    ap.add_argument("cleaning_csv", type=Path, help="results/cleaning.csv of ais-mobility-warehouse")
    ap.add_argument("--osm", type=Path, default=Path("data/osm_harbours_2026-12-21.json"))
    ap.add_argument("--out", type=Path, default=Path("build"))
    ap.add_argument("--reuse", action="store_true", help="skip the cleaning if build/reports.duckdb is there")
    args = ap.parse_args()
    args.out.mkdir(exist_ok=True)
    db = args.out / "reports.duckdb"
    reuse = args.reuse and db.exists()
    if not reuse:
        db.unlink(missing_ok=True)
    con = duckdb.connect(str(db))
    con.execute(f"SET memory_limit='3GB'; SET temp_directory='{(args.out / 'tmp').as_posix()}'")
    if not reuse:
        clean.load_raw(con, args.raw_csv.as_posix())
        clean.check_against_warehouse(clean.clean(con), args.cleaning_csv)
        con.execute("DROP TABLE raw")
        print("cleaning: every step matches ais-mobility-warehouse")

    port = ports.load_ports(args.osm)
    trip, stop = trips(con), stops(con)
    visit, stopped_at = visits(stop, trip, port)
    tables = {
        "vessel": vessels(con),
        "port": ports.table(port),
        "trip": trip,
        "visit": visit.drop(columns=["lat", "lon"]),
        "stopped_at": stopped_at,
        "met": meetings(con),
    }
    for name, table in tables.items():
        table.to_parquet(args.out / f"{name}.parquet", index=False)
    counts = {
        "Vessel": len(tables["vessel"]),
        "Port": len(port),
        "Trip": len(trip),
        "Visit": len(visit),
        "MADE": len(trip),
        "STOPPED_AT": len(stopped_at),
        "AT": len(visit),
        "MET": len(tables["met"]),
    }
    write_counts("results/graph_counts.csv", ["element", "count"], counts.items())
    margins = []
    for m in (0, 50, 100, 200, 300):
        v, _ = visits(stop, trip, port, m)
        margins.append((m, len(stop), len(v), v["mmsi"].nunique(), v["port_id"].nunique()))
    write_counts("results/harbour_margin.csv", ["margin_m", "stops", "in_harbour", "ships", "harbours"], margins)
    print(json.dumps(counts, indent=1))


if __name__ == "__main__":
    main()
