"""Each rule on a tiny hand-made graph with one violation and near misses, then the later steps."""

import json
import os
import threading
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import numpy as np
import pandas as pd
import pytest

from shipgraph import analyse, cases, inject, llm, rules

DAY = datetime(2026, 1, 1)


def ship(mmsi, types=("Cargo",), names=("SEA",), length=100, width=20, moored=0, still=0, hours=0.0, reports=1000):
    row = {"mmsi": mmsi, "reports": reports, "transponder": "Class A", "fixed_reports": moored + 5}
    row |= {"fixed_moving_reports": moored, "underway_reports": 100, "underway_still_reports": still}
    row |= {"underway_span_h": hours, "fishing_reports": 0, "fast_kn": 10.0}
    for column, values in (("ship_type", types), ("name", names), ("length_m", length), ("width_m", width)):
        values = [] if values is None else list(values) if isinstance(values, tuple) else [float(values)]
        row[column + "s"] = values or None
        row[column + "_reports"] = [reports // (i + 1) for i in range(len(values))] or None
    return row


def world(ships, visits=(), meetings=()):
    """The tables of a graph. A visit is (ship, port, first minute, last minute, reports)."""
    port = pd.DataFrame(
        [
            ("p1", "West", "harbour", 56.0, 10.0),
            ("p2", "East", "harbour", 56.0, 12.0),
            ("p3", "Near", "marina", 56.1, 10.0),
        ],
        columns=["port_id", "name", "kind", "lat", "lon"],
    )
    at = lambda m: pd.Timestamp(DAY + timedelta(minutes=m))
    mmsis = [s["mmsi"] for s in ships]
    trip = pd.DataFrame({"trip_id": [f"{m}-t1" for m in mmsis], "mmsi": mmsis, "start": at(0), "end": at(1439)})
    trip = trip.assign(points=10, distance_km=1.0)
    rows, seen = [], {}
    for m, p, a, b, n in visits:
        seen[m] = seen.get(m, 0) + 1
        rows.append((f"{m}-v{seen[m]}", m, at(a), at(b), n, p))
    visit = pd.DataFrame(rows, columns=["visit_id", "mmsi", "arrival", "departure", "reports", "port_id"])
    stopped = pd.DataFrame({"trip_id": [f"{r[1]}-t1" for r in rows], "visit_id": [r[0] for r in rows]})
    met = pd.DataFrame(
        [(a, b, at(5), 100.0, 3, 56.0, 10.0, 56.0 + d, 10.0, 200.0, 200.0) for a, b, d in meetings],
        columns=["mmsi_a", "mmsi_b", "at", "metres", "minutes", "lat_a", "lon_a", "lat_b", "lon_b"]
        + ["metres_before", "metres_after"],
    )
    return {
        "vessel": pd.DataFrame(ships),
        "port": port,
        "trip": trip,
        "visit": visit,
        "stopped_at": stopped,
        "met": met,
    }


@pytest.fixture
def broken():
    ships = [
        ship(1, types=("Cargo", "Tanker")),
        ship(2, names=("SEA", "SAE")),
        ship(3, types=("Sailing",), names=("A", "B")),  # a leisure boat: rule 2 leaves it out
        ship(4, length=None),
        ship(5, length=20, width=30),
        ship(6, moored=10),
        ship(7, moored=9),
        ship(8, still=96, hours=6.1),
        ship(9, still=95, hours=6.1),  # 95% is the limit, not above it
        ship(10, still=100, hours=6.0),
        ship(11),
        ship(12),
        ship(13, types=None),
    ]
    visits = [
        (11, "p1", 0, 60, 5), (11, "p2", 30, 90, 5),  # overlap
        (12, "p1", 0, 60, 5), (12, "p2", 90, 120, 5),  # 124 km in 30 minutes
        (1, "p1", 0, 60, 5), (1, "p3", 60, 90, 5),  # touching is not overlapping
        (2, "p1", 0, 60, 5), (2, "p3", 90, 120, 5),  # 11 km in 30 minutes: 12 knots
    ]  # fmt: skip
    return world(ships, visits, [(1, 2, 0.001), (3, 4, 0.1)])


WANT = {
    1: ["1"],
    2: ["2"],
    3: ["13", "4", "5"],
    4: ["11-v1|11-v2"],
    5: ["12-v1|12-v2"],
    6: ["3|4"],
    7: ["6"],
    8: ["8"],
}


def test_every_rule_finds_only_its_violation(broken):
    assert rules.from_tables(broken) == WANT


@pytest.mark.skipif("NEO4J_URI" not in os.environ, reason="needs a Neo4j it may empty; set NEO4J_URI")
def test_cypher_rules_find_the_same(broken):
    from neo4j import GraphDatabase

    from shipgraph import load

    with GraphDatabase.driver(os.environ["NEO4J_URI"]) as driver:
        load.load(driver, broken)
        assert rules.from_neo4j(driver) == WANT


@pytest.fixture(scope="module")
def clean():
    """80 ships without a violation; 30 of them make three visits to one of two harbours."""
    ships = [ship(219000100 + i, names=(f"VESSEL {chr(65 + i % 26)}{chr(65 + i // 26)}X",)) for i in range(80)]
    visits = []
    for i in range(30):
        n = 10 + 3 * i
        visits += [(219000100 + i, "p1" if i % 2 else "p2", a, a + 40, n + a // 60) for a in (0, 60, 120)]
    met = [(219000100 + i, 219000101 + i, 0.001) for i in range(79)]
    return world(ships, visits, met)


def test_injected_errors_are_found_and_nothing_else_breaks(clean):
    assert not any(rules.from_tables(clean).values())
    before = {k: v.copy() for k, v in clean.items()}
    changed, truth = inject.inject(clean, per_rule=4)
    assert truth.groupby("rule").size().to_dict() == {1: 4, 2: 4, 4: 4, 5: 4, 6: 4}
    # The wrong value has more reports in exactly half of the cases
    assert truth[truth.rule != 6].groupby("rule")["wrong_has_more_reports"].sum().tolist() == [2, 2, 2, 2]
    found = rules.from_tables(changed)
    assert all(t.key in found[t.rule] for t in truth.itertuples())
    assert not found[3] and not found[7] and not found[8]
    for name, table in before.items():
        pd.testing.assert_frame_equal(clean[name], table)  # the original is untouched
    again = inject.inject(clean, per_rule=4)[1]
    pd.testing.assert_frame_equal(truth, again)


def test_cases_hide_what_they_must(clean, monkeypatch):
    monkeypatch.setattr(cases, "NATURAL", {})
    _, made, answers = cases.make_cases(clean)
    assert len(made) == len(answers)
    for case, a in zip(made, answers.itertuples(), strict=True):
        ids = [o["id"] for o in case["options"]]
        assert len(ids) == len(set(ids)) and ids[-1] == cases.CANNOT_TELL
        assert a.right in ids and a.automatic in ids
        assert next(o for o in case["options"] if o["id"] == a.right)["valid"]
        text = json.dumps(case)
        assert "inject" not in text and not any(str(m) in text for m in clean["vessel"].mmsi)
    # The automatic rule follows the reports, so it is right exactly when the right value has more of them
    counted = answers[answers.rule.isin([1, 2, 4, 5])]
    assert ((counted.automatic == counted.right) == ~counted.wrong_has_more_reports.astype(bool)).all()


def test_leisure_names_are_hidden():
    t = world([ship(1, types=("Pleasure",), names=("MY SECRET BOAT",), moored=20)])
    assert "SECRET" not in json.dumps(cases.CaseMaker(t).make(7, "1"))


CASE = {
    "case_id": "c01",
    "question": "q",
    "facts": ["f"],
    "options": [{"id": "x", "text": "X"}, {"id": "y", "text": "Y"}],
}


@pytest.mark.parametrize(
    ("reply", "want"),
    [
        ('{"choice": "B", "reason": "r"}', "y"),
        ('```json\n{"choice": "a."}\n```', "x"),
        ('{"choice": "C"}', llm.INVALID),
        ('{"choice": 1}', llm.INVALID),
        ('{"choice": "AB"}', llm.INVALID),
        ("B", llm.INVALID),
    ],
)
def test_parse(reply, want):
    assert llm.parse(reply, CASE) == want


def test_llm_run_against_a_stand_in_server(tmp_path, monkeypatch):
    """A tiny server in place of Ollama: checks what is sent and what is written, not any model."""
    asked = []

    class Fake(BaseHTTPRequestHandler):
        def answer(self, body):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_GET(self):
            self.answer({"models": [{"name": "m", "digest": "d"}]} if "tags" in self.path else {"version": "v"})

        def do_POST(self):
            asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.answer({"message": {"content": '{"choice": "B"}'}})

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (tmp_path / "cases.json").write_text(json.dumps([CASE]), encoding="utf-8")
    folders = ["--build", str(tmp_path), "--results", str(tmp_path)]
    url = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr("sys.argv", ["llm", *folders, "--model", "m", "--url", url])
    llm.main()
    with open(tmp_path / "llm_replies.jsonl", "a") as f:
        f.write('{"case_id": "c0')  # as if the PC went off while writing
    llm.main()
    server.shutdown()
    assert len(asked) == 1  # the second run used the kept reply
    assert asked[0]["options"]["temperature"] == 0 and "A. X\nB. Y" in asked[0]["messages"][1]["content"]
    assert (tmp_path / "choices_llm.csv").read_text().splitlines()[1].startswith("c01,y,")
    assert json.loads((tmp_path / "llm_model.json").read_text())["digest"] == "d"


def test_kappa_by_hand():
    # 7 of 10 the same; by chance 0.5 * 0.6 + 0.5 * 0.4 = 0.5; (0.7 - 0.5) / 0.5 = 0.4
    a, b = list("xxxxxyyyyy"), list("xxxxyxxyyy")
    assert analyse.kappa(a, b) == pytest.approx(0.4)
    assert analyse.kappa(a, a) == 1
    assert np.isnan(analyse.kappa(["x"], ["x"]))


def test_interval_contains_the_value_and_is_repeatable():
    a, b = np.array(list("xxxxxyyyyy") * 5), np.array(list("xxxxyxxyyy") * 5)
    one = analyse.interval(analyse.kappa, np.zeros(50), a, b, rounds=500)
    assert one[0] < 0.4 < one[1]
    assert one == analyse.interval(analyse.kappa, np.zeros(50), a, b, rounds=500)


def test_accuracy_and_error_kinds():
    table = pd.DataFrame(
        [("a", 1, "injected", "value_1", False, "value_1 value_2"),
         ("b", 1, "injected", "value_2", True, "value_1 value_2"),
         ("c", 6, "injected", "delete", "", "delete"), ("d", 7, "natural", "", "", "status")],
        columns=["case_id", "rule", "set", "right", "wrong_has_more_reports", "valid"],
    ).set_index("case_id")  # fmt: skip
    chosen = pd.DataFrame(
        {"choice": ["value_1", "value_1", "keep", "status"], "seconds": [1, 2, 3, 4]}, index=list("abcd")
    )
    got = analyse.accuracy(table, {"x": chosen}, rounds=50).set_index("cases_of")
    assert got.at["all", "cases"] == 3 and got.at["all", "right"] == 1 and got.at["all", "valid"] == 2
    assert got.at["wrong value has more reports", "right"] == 0
    kinds = analyse.error_kinds(table, {"x": chosen}).set_index("outcome")["cases"].to_dict()
    assert kinds == {"right": 1, "followed the larger number of reports": 1, "accepted the violation": 1}
    assert analyse.times(table, {"x": chosen}).median_s[0] == 2.5


def test_unfinished_answers_are_left_out(tmp_path):
    index = pd.DataFrame(index=pd.Index(["a", "b"], name="case_id"))
    pd.DataFrame({"case_id": ["a"], "choice": "x", "seconds": 1}).to_csv(tmp_path / "answers_half.csv")
    pd.DataFrame({"case_id": ["a", "b"], "choice": "x", "seconds": 1, "note": "n"}).to_csv(
        tmp_path / "answers_full.csv"
    )
    analyse.publish_people(tmp_path, tmp_path, index)
    assert [f.name for f in tmp_path.glob("choices_*")] == ["choices_person_1.csv"]
    assert "note" not in (tmp_path / "choices_person_1.csv").read_text()


def test_review_page(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    page = os.path.abspath("shipgraph/review_app.py")
    (tmp_path / "build").mkdir()
    two = [{**CASE, "points": []}, {**CASE, "case_id": "c02", "points": []}]
    (tmp_path / "build" / "cases.json").write_text(json.dumps(two), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    app = testing.AppTest.from_file(page, default_timeout=30).run()
    app.sidebar.text_input[0].set_value("ali").run()
    save = lambda: next(b for b in app.button if b.label == "Save and go on").click().run()
    save()  # nothing chosen: nothing saved
    assert not (tmp_path / "build" / "answers_ali.csv").exists()
    for _ in two:
        app.radio[0].set_value("y")
        save()
    assert not app.exception and "All cases" in app.success[0].value
    saved = pd.read_csv(tmp_path / "build" / "answers_ali.csv")
    assert list(saved.case_id) == ["c01", "c02"] and list(saved.choice) == ["y", "y"]
