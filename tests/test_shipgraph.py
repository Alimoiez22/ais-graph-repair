"""A hand-made day with known answers.

Harbour "Alpha" is a square of about 1 km around 56.0 N 10.0 E; "Beta" is a small square inside it.
Ship 1 (219000001) lies in Beta for 20 minutes, sails off, falls silent for an hour, and returns.
Ship 2 (219000002) reports two types and passes ship 1 at sea. Ship 3 says "Moored" while sailing.
"""

import json
import os
from datetime import datetime, timedelta

import duckdb
import pandas as pd
import pytest

from shipgraph import build, clean, load, ports

DAY = datetime(2026, 10, 26)


def square(lon, lat, d):
    pts = [(lon - d, lat - d), (lon + d, lat - d), (lon + d, lat + d), (lon - d, lat + d), (lon - d, lat - d)]
    return [{"lon": x, "lat": y} for x, y in pts]


def report(minute, mmsi, lat, lon, sog, nav="Under way using engine", kind="Cargo", cls="Class A", name="SHIP"):
    row = dict.fromkeys(clean.COLUMNS, "")
    row |= {"ts": (DAY + timedelta(minutes=minute)).strftime("%d/%m/%Y %H:%M:%S"), "type_of_mobile": cls}
    row |= {"mmsi": str(mmsi), "latitude": str(lat), "longitude": str(lon), "sog": str(sog)}
    row |= {"nav_status": nav, "ship_type": kind, "name": name, "length": "100", "width": "20"}
    return ",".join(row[c] for c in clean.COLUMNS)


def day():
    a, b, c = 219000001, 219000002, 219000003
    rows = [report(m, a, 56.0, 10.0, 0, "Moored", name="ANNA") for m in range(0, 21, 5)]
    rows += [report(20 + m, a, 56.0, 10.0 + 0.005 * m, 10, name="ANNA") for m in range(1, 11)]
    rows += [report(120 + m, a, 56.0, 10.0, 0, "Moored", name="ANNA") for m in range(0, 11, 5)]
    # At minute 30 ship 2 is 0.001 degrees of latitude (111 m) from ship 1
    rows += [report(20 + m, b, 56.001, 10.1 - 0.005 * m, 10, name="BERTA") for m in range(1, 11)]
    rows += [report(31, b, 56.001, 10.045, 10, kind="Tanker", name="BERTA")]
    rows += [report(m, c, 57.0, 11.0 + 0.005 * m, 9, "Moored", "Undefined", name="") for m in range(12)]
    rows += [
        rows[0],  # rule 1: exact copy
        report(0, 2190001, 56.5, 10.5, 0, cls="Base Station"),  # rule 2
        report(0, 111219999, 56.5, 10.5, 0),  # rule 3
        report(0, a, 91, 181, 0),  # rule 4
        report(0, a, 56.0, 10.0001, 0),  # rule 5: second report in the same second
        report(6.5, c, 58.0, 11.0, 9, "Moored"),  # rule 6: one jump of 110 km
    ]
    return rows


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    path = tmp_path_factory.mktemp("day") / "day.csv"
    path.write_text("\n".join([",".join(clean.COLUMNS), *day()]) + "\n", encoding="utf-8")
    con = duckdb.connect()
    clean.load_raw(con, path.as_posix())
    yield con, clean.clean(con)


@pytest.fixture(scope="module")
def port(tmp_path_factory):
    path = tmp_path_factory.mktemp("osm") / "osm.json"
    way = lambda i, tags, g: {"type": "way", "id": i, "tags": tags, "geometry": g}
    ring = square(11.0, 57.0, 0.01)
    halves = [{"type": "way", "role": "outer", "geometry": g} for g in (ring[:3], ring[2:])]
    hole = {"type": "way", "role": "inner", "geometry": square(11.0, 57.0, 0.002)}
    elements = [
        way(1, {"harbour": "yes", "name": "Alpha"}, square(10.0, 56.0, 0.01)),
        way(2, {"leisure": "marina", "name": "Beta"}, square(10.0, 56.0, 0.002)),
        way(3, {"harbour": "yes", "name": "open line"}, square(10.5, 56.5, 0.01)[:3]),
        {"type": "node", "id": 4, "tags": {"harbour": "yes"}, "lat": 56.5, "lon": 10.5},
        {"type": "relation", "id": 5, "tags": {"harbour": "yes"}, "members": [*halves, hole]},
    ]
    path.write_text(json.dumps({"elements": elements}), encoding="utf-8")
    return ports.load_ports(path)


def test_each_cleaning_rule_removes_its_one_row(con):
    left = con[1]
    assert [a - b for a, b in zip(left, left[1:], strict=False)] == [1] * 6


def test_a_different_cleaning_count_stops_the_build(tmp_path):
    f = tmp_path / "cleaning.csv"
    f.write_text("step,rows_after\n0,10\n1,8\n")
    clean.check_against_warehouse([10, 8], f)
    with pytest.raises(ValueError, match="step 1: 9 here, 8 published"):
        clean.check_against_warehouse([10, 9], f)


def test_harbour_outlines(port):
    assert list(port.port_id) == ["way/1", "way/2", "relation/5"]
    assert list(port.kind) == ["harbour", "marina", "harbour"]
    # The relation is two half outlines joined, less its hole
    assert port.area[2].area == pytest.approx(port.area[2].convex_hull.area * (1 - 0.2**2), rel=1e-3)


def test_nearest_harbour(port):
    # In both Alpha and Beta: the smaller; in Alpha only; 60 m east of Alpha; 600 m east; hole of the relation
    lon, lat = [10.0, 10.005, 10.011, 10.02, 11.0], [56.0, 56.0, 56.0, 56.0, 57.0]
    assert list(ports.nearest_port(port, lon, lat, 100)) == [1, 0, 0, -1, -1]
    assert list(ports.nearest_port(port, lon, lat, 0)) == [1, 0, -1, -1, -1]


def test_trips_split_at_the_silence(con):
    t = build.trips(con[0])
    assert list(t.trip_id) == ["219000001-t1", "219000001-t2", "219000002-t1", "219000003-t1"]
    assert list(t.points) == [15, 3, 11, 12]
    assert t.distance_km[0] == pytest.approx(3.12, abs=0.01)  # 0.05 degrees of longitude at 56 N
    assert t.distance_km[1] == 0


def test_visits_and_their_trips(con, port):
    v, stopped_at = build.visits(build.stops(con[0]), build.trips(con[0]), port)
    # The second stay lasts 10 minutes, less than a stop needs
    assert list(v.port_id) == ["way/2"]
    assert (v.departure - v.arrival)[0] == timedelta(minutes=20)
    assert stopped_at.values.tolist() == [["219000001-t1", "219000001-v1"]]


def test_conflicting_values_are_kept(con):
    v = build.vessels(con[0]).set_index("mmsi")
    assert list(v.ship_types[219000002]) == ["Cargo", "Tanker"]
    assert list(v.ship_type_reports[219000002]) == [10, 1]
    assert list(v.ship_types[219000001]) == ["Cargo"]
    assert v.fixed_moving_reports[219000003] == v.fixed_reports[219000003] == 12
    assert v.fixed_moving_reports[219000001] == 0


def test_meetings(con):
    m = build.meetings(con[0])
    assert m[["mmsi_a", "mmsi_b"]].values.tolist() == [[219000001, 219000002]]
    assert m["at"][0] == DAY + timedelta(minutes=30)
    assert m.metres[0] == pytest.approx(111, abs=1)
    # One minute earlier they were 0.01 degrees of longitude apart; ship 1 has no report a minute later
    assert m.metres_before[0] == pytest.approx(632, abs=5)
    assert pd.isna(m.metres_after[0])


@pytest.mark.skipif("NEO4J_URI" not in os.environ, reason="needs a Neo4j it may empty; set NEO4J_URI")
def test_load_into_neo4j(con, port):
    from neo4j import GraphDatabase

    v, stopped_at = build.visits(build.stops(con[0]), build.trips(con[0]), port)
    tables = {"vessel": build.vessels(con[0]), "port": ports.table(port), "trip": build.trips(con[0])}
    tables |= {"visit": v, "stopped_at": stopped_at, "met": build.meetings(con[0])}
    want = {"Vessel": 3, "Port": 3, "Trip": 4, "Visit": 1, "MADE": 4, "STOPPED_AT": 1, "AT": 1, "MET": 1}
    with GraphDatabase.driver(os.environ["NEO4J_URI"]) as driver:
        assert load.load(driver, tables) == want
        assert load.load(driver, tables) == want  # loading again replaces the graph
        r = driver.execute_query("MATCH (v:Vessel) WHERE size(v.ship_types) > 1 RETURN v.mmsi AS m").records
    assert [x["m"] for x in r] == [219000002]
