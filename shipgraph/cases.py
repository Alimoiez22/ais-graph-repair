"""Turn violations into 90 cases that a rule, an LLM and a person can all answer.

A case is a question, a list of facts and a fixed list of repairs in shuffled order. All three
repairers get exactly this. `build/cases.json` says nothing about which cases are injected; that is
in `build/truth.csv`, which the review page never reads.
"""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd

from shipgraph import inject, rules
from shipgraph.rules import LEISURE, PARAMS, as_list, distance_m

# Natural violations to sample per rule. Rules 1 and 2 have only 1 and 3 in the whole day.
NATURAL = {1: 1, 2: 3, 3: 15, 7: 13, 8: 13}
SEED = 20261223
CANNOT_TELL = "cannot_tell"
TYPES = [*inject.TYPES, "Other"]


def option(id_, text, valid=True):
    """A repair. `valid` says whether it removes the violation, right or not."""
    return {"id": id_, "text": text, "valid": valid}


def plural(n, word):
    return f"{n:,} {word}" + ("" if n == 1 else "s")


class CaseMaker:
    def __init__(self, tables):
        self.vessel = tables["vessel"].set_index("mmsi")
        self.visits = rules.visits_with_ports(tables)
        self.met = tables["met"].set_index(["mmsi_a", "mmsi_b"])
        trips = tables["trip"].groupby("mmsi")
        self.km, self.trips = trips["distance_km"].sum(), trips.size()

    def harbour(self, v):
        kind = "marina" if v.port_kind == "marina" else "harbour"
        return f"{v.port_name} ({kind})" if isinstance(v.port_name, str) else f"an unnamed {kind}"

    def ship_facts(self, mmsi, skip=()):
        """What is known about a ship. Leisure boats stay without a name; the MMSI is never shown."""
        v = self.vessel.loc[mmsi]
        types, names = as_list(v.ship_types), as_list(v.names)
        facts = []
        if "type" not in skip:
            facts.append("Reported ship type: " + (", ".join(types) if types else "none"))
        if "name" not in skip:
            hidden = bool(set(types) & set(LEISURE))
            facts.append("Reported name: " + ("hidden (leisure boat)" if hidden else ", ".join(names) or "none"))
        if "size" not in skip:
            size = [f"{as_list(x)[0]:g} m" if as_list(x) else "not reported" for x in (v.length_ms, v.width_ms)]
            facts.append(f"Reported length: {size[0]}; width: {size[1]}")
        facts.append(f"Transponder: {v.transponder} (Class A is required on larger ships, Class B is the simpler kind)")
        if pd.notna(v.fast_kn):
            facts.append(f"Fast speed when moving: {v.fast_kn:g} knots (95% of its moving reports are slower)")
        facts.append(
            f"Distance sailed that day: {self.km.get(mmsi, 0):.1f} km in {plural(self.trips.get(mmsi, 0), 'trip')}"
        )
        if v.fishing_reports:
            facts.append(
                f'It reported the status "Engaged in fishing" in {v.fishing_reports:,} of {v.reports:,} reports'
            )
        return facts

    def visit_facts(self, mmsi, limit=8):
        own = self.visits[self.visits["mmsi"] == mmsi].head(limit)
        return ["Harbour visits that day: " + ("; ".join(
            f"{self.harbour(v)} {v.arrival:%H:%M}-{v.departure:%H:%M}" for v in own.itertuples()
        ) or "none found (many commercial ports are missing from our harbour list)")]  # fmt: skip

    def points(self, mmsi):
        own = self.visits[self.visits["mmsi"] == mmsi].drop_duplicates("port_id")
        return [{"lat": v.lat, "lon": v.lon, "label": self.harbour(v)} for v in own.itertuples()]

    def two_values(self, mmsi, column, word):
        v = self.vessel.loc[mmsi]
        values, counts = as_list(v[column + "s"]), as_list(v[column + "_reports"])
        facts = [f"{word.capitalize()} {x!r}: {plural(int(n), 'report')}" for x, n in zip(values, counts, strict=True)]
        options = [option(f"value_{i + 1}", f"The {word} is {x!r}; remove the other") for i, x in enumerate(values)]
        return facts, [*options, option("keep", "Both are right; change nothing", False)]

    def rule_1(self, key):
        facts, options = self.two_values(int(key), "ship_type", "ship type")
        return "This ship reported two ship types on one day. Which repair is right?", (
            facts + self.ship_facts(int(key), ["type"]) + self.visit_facts(int(key))
        ), options, self.points(int(key))  # fmt: skip

    def rule_2(self, key):
        facts, options = self.two_values(int(key), "name", "name")
        return "This ship reported two names on one day. Which repair is right?", (
            facts + self.ship_facts(int(key), ["name"]) + self.visit_facts(int(key))
        ), options, self.points(int(key))  # fmt: skip

    def rule_3(self, key):
        mmsi = int(key)
        facts = self.ship_facts(mmsi) + self.visit_facts(mmsi)
        v = self.vessel.loc[mmsi]
        if not as_list(v.ship_types):
            question = "This ship reported no ship type. Which repair is right?"
            options = [option(f"set:{t}", f"Set the ship type to {t}") for t in TYPES]
            options.append(option("keep", "Leave the ship type empty", False))
        else:
            question = "The reported size of this ship is outside the limits of our rule. Which repair is right?"
            length, width = (next(iter(as_list(x)), None) for x in (v.length_ms, v.width_ms))
            options = [option("remove", "The size is wrong and the real one is unknown; remove it", False)]
            if width is not None and width > length:
                options.append(option("swap", f"Length and width are swapped; set {width:g} m long, {length:g} m wide"))
            if length > PARAMS["longest_m"]:
                options.append(option("tenth", f"A decimal point is missing; set the length to {length / 10:g} m"))
            options.append(option("keep", "The size is right for this vessel; change nothing", False))
        return question, facts, options, self.points(mmsi)

    def pair(self, key):
        a, b = key.split("|")
        rows = self.visits.set_index("visit_id")
        return rows.loc[a], rows.loc[b]

    def two_visits(self, key, question, wrong):
        a, b = self.pair(key)
        facts = [
            f"{word} visit: {self.harbour(v)}, {v.arrival:%H:%M}-{v.departure:%H:%M}, "
            f"from {plural(int(v.reports), 'report')}"
            for word, v in (("First", a), ("Second", b))
        ]
        apart = float(distance_m(a.lat, a.lon, b.lat, b.lon)) / 1000
        facts.append(f"The two harbours are {apart:.0f} km apart")
        own = self.visits[(self.visits["mmsi"] == a.mmsi) & ~self.visits["visit_id"].isin(key.split("|"))]
        near = own.assign(wait=(own["arrival"] - a.arrival).abs()).sort_values("wait").head(6).sort_values("arrival")
        for v in near.itertuples():
            d = [float(distance_m(v.lat, v.lon, x.lat, x.lon)) / 1000 for x in (a, b)]
            facts.append(
                f"Other visit: {self.harbour(v)}, {v.arrival:%H:%M}-{v.departure:%H:%M}; "
                f"{d[0]:.0f} km from the first harbour, {d[1]:.0f} km from the second"
            )
        options = [option("drop_first", wrong.format("first")), option("drop_second", wrong.format("second"))]
        options.append(option("keep", "Both visits are right; change nothing", False))
        return question, facts + self.ship_facts(a.mmsi), options, self.points(a.mmsi)

    def rule_4(self, key):
        q = "This ship seems to be in two harbours at the same time. Which repair is right?"
        return self.two_visits(key, q, "The {} visit is false; remove it")

    def rule_5(self, key):
        a, b = self.pair(key)
        gap = (b.arrival - a.departure).total_seconds()
        kn = float(distance_m(a.lat, a.lon, b.lat, b.lon)) / gap * 1.943844
        q = f"To make both visits, this ship would have to sail at {kn:,.0f} knots. Which repair is right?"
        return self.two_visits(key, q, "The {} visit has the wrong harbour; remove its link to the harbour")

    def rule_6(self, key):
        a, b = (int(x) for x in key.split("|"))
        m = self.met.loc[(a, b)]
        apart = float(distance_m(m.lat_a, m.lon_a, m.lat_b, m.lon_b)) / 1000
        say = lambda x: "unknown" if pd.isna(x) else f"{x / 1000:.1f} km"
        facts = [
            f"The meeting is recorded at {m['at']:%H:%M} at a distance of {m.metres:.0f} m",
            f"The positions behind it are {apart:.1f} km apart",
            f"Distance between the two ships one minute before: {say(m.metres_before)}; "
            f"one minute after: {say(m.metres_after)}",
        ]
        for word, x in (("A", a), ("B", b)):
            facts += [f"Ship {word}: {f}" for f in self.ship_facts(x)[:3]]
        options = [
            option("delete", "The ships did not meet; remove the meeting"),
            option("fix_position", "They did meet, but one position was wrong for that minute; correct the position"),
            option("keep", "Meeting and positions are right; change nothing", False),
        ]
        points = [
            {"lat": m.lat_a, "lon": m.lon_a, "label": "Ship A"},
            {"lat": m.lat_b, "lon": m.lon_b, "label": "Ship B"},
        ]
        return "Two ships are recorded as meeting, but their positions are far apart. Which repair is right?", (
            facts
        ), options, points  # fmt: skip

    def rule_7(self, key):
        mmsi = int(key)
        v = self.vessel.loc[mmsi]
        facts = [
            f'Reports with status "Moored" or "At anchor": {v.fixed_reports:,}; '
            f"{v.fixed_moving_reports:,} of them at 3 knots or faster",
            f"All reports that day: {v.reports:,}",
        ]
        options = [
            option("status", "The status is out of date; mark the moving reports as under way"),
            option("speed", "The ship was still; ignore the speeds in those reports"),
            option("keep", "Status and speed are both right; change nothing", False),
        ]
        q = 'This ship reported "Moored" or "At anchor" while it was moving. Which repair is right?'
        return q, facts + self.ship_facts(mmsi) + self.visit_facts(mmsi), options, self.points(mmsi)

    def rule_8(self, key):
        mmsi = int(key)
        v = self.vessel.loc[mmsi]
        facts = [
            f'Reports with status "Under way using engine": {v.underway_reports:,}, '
            f"over {v.underway_span_h:.1f} hours; {v.underway_still_reports:,} of them below 0.5 knots",
            f"All reports that day: {v.reports:,}",
        ]
        options = [
            option("moored", "The status is wrong; set it to Moored (tied up in a harbour)"),
            option("anchored", "The status is wrong; set it to At anchor (lying at sea)"),
            option("keep", "The ship really was under way without moving; change nothing", False),
        ]
        q = 'This ship reported "Under way using engine" all day but stood still. Which repair is right?'
        return q, facts + self.ship_facts(mmsi) + self.visit_facts(mmsi), options, self.points(mmsi)

    def make(self, rule, key):
        question, facts, options, points = getattr(self, f"rule_{rule}")(key)
        return {"rule": rule, "question": question, "facts": facts, "options": options, "points": points}


def automatic(maker, rule, key):
    """The rule-based repair: the value with most reports wins, else the least-supported fact goes."""
    v = maker.vessel.loc[int(key)] if "|" not in key else None
    if rule in (1, 2):
        return "value_1"  # the lists are in order of reports
    if rule == 3:  # nothing supports another value, so an impossible size is removed and a gap stays a gap
        return "remove" if as_list(v.ship_types) else "keep"
    if rule in (4, 5):
        a, b = maker.pair(key)
        return "drop_first" if a.reports < b.reports else "drop_second"
    if rule == 6:  # one recorded meeting against the positions of two ships
        return "delete"
    if rule == 7:
        return "status" if v.fixed_moving_reports > v.fixed_reports / 2 else "speed"
    return "moored" if (maker.visits["mmsi"] == int(key)).any() else "anchored"


def answer(maker, rule, key, right):
    """The option that undoes an injected error."""
    action, _, value = right.partition(":")
    if action == "keep":
        column = {1: "ship_types", 2: "names"}[rule]
        return f"value_{as_list(maker.vessel.loc[int(key)][column]).index(value) + 1}"
    if action == "drop":
        return "drop_first" if key.split("|")[0] == value else "drop_second"
    return action


def sample_natural(tables, rng):
    """Real violations, chosen at random within each rule."""
    found = rules.from_tables(tables)
    vessel = tables["vessel"].set_index("mmsi")
    size = lambda k, c: next(iter(as_list(vessel.loc[int(k)][c])), None)
    typed = lambda k: bool(as_list(vessel.loc[int(k)].ship_types))
    # A missing size has no possible repair, so rule 3 is asked only about impossible sizes and
    # about missing types of ships whose length is known
    odd = [k for k in found[3] if typed(k) and size(k, "length_ms") is not None and size(k, "width_ms") is not None]
    odd = [k for k in odd if size(k, "length_ms") > PARAMS["longest_m"] or size(k, "width_ms") > size(k, "length_ms")]
    untyped = [k for k in found[3] if not typed(k) and size(k, "length_ms") is not None]
    out = []
    for rule, n in NATURAL.items():
        if rule == 3:
            out += [(3, k) for k in odd] + [(3, str(k)) for k in rng.permutation(untyped)[: n - len(odd)]]
        else:
            out += [(rule, str(k)) for k in rng.permutation(found[rule])[:n]]
    return out


def make_cases(tables, seed=SEED):
    """All cases in random order, with the automatic repair and, for injected ones, the right repair."""
    rng = np.random.default_rng(seed)
    changed, truth = inject.inject(tables)
    maker = CaseMaker(changed)
    todo = [(r, k, None, None) for r, k in sample_natural(tables, rng)]
    todo += [(t.rule, t.key, t.right, t.wrong_has_more_reports) for t in truth.itertuples()]
    cases, answers = [], []
    for n, i in enumerate(rng.permutation(len(todo)), start=1):
        rule, key, right, more = todo[i]
        case = {"case_id": f"c{n:02d}", **maker.make(rule, key)}
        case["options"] = [case["options"][j] for j in rng.permutation(len(case["options"]))]
        case["options"].append(option(CANNOT_TELL, "I cannot tell from these facts", False))
        ids = {o["id"] for o in case["options"]}
        auto, true = automatic(maker, rule, key), right and answer(maker, rule, key, right)
        if auto not in ids or (true and true not in ids):
            raise ValueError(f"{case['case_id']}: {auto} or {true} is not among {ids}")
        cases.append(case)
        answers.append((case["case_id"], rule, "injected" if right else "natural", key, true or "", more, auto))
    return (
        changed,
        cases,
        pd.DataFrame(
            answers, columns=["case_id", "rule", "set", "key", "right", "wrong_has_more_reports", "automatic"]
        ),
    )


def write_choices(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["case_id", "choice", "seconds"])
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build", type=Path, default=Path("build"))
    ap.add_argument("--results", type=Path, default=Path("results"))
    args = ap.parse_args()
    changed, cases, answers = make_cases(rules.read_tables(args.build))
    out = args.build / "injected"
    out.mkdir(exist_ok=True)
    for name, table in changed.items():
        table.to_parquet(out / f"{name}.parquet", index=False)
    (args.build / "cases.json").write_text(json.dumps(cases, indent=1, ensure_ascii=False), encoding="utf-8")
    answers.to_csv(args.build / "truth.csv", index=False)
    # Without keys, names or facts: nothing here points to a ship
    valid = {c["case_id"]: " ".join(o["id"] for o in c["options"] if o["valid"]) for c in cases}
    public = answers[["case_id", "rule", "set", "right", "wrong_has_more_reports"]].assign(
        valid=answers["case_id"].map(valid)
    )
    public.to_csv(args.results / "cases.csv", index=False, lineterminator="\n")
    write_choices(args.results / "choices_automatic.csv", [(a.case_id, a.automatic, "") for a in answers.itertuples()])
    print(answers.groupby(["set", "rule"]).size().to_string())


if __name__ == "__main__":
    main()
