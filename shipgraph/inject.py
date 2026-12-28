"""Change a few correct facts on purpose, so that the right repair is known.

This is the "silver standard" of Pachera et al. (SIGMOD 2025): the original data counts as correct.
Nine errors are made for each of rules 1, 2, 4, 5 and 6, each on a different ship. In about half of
them the wrong fact is backed by MORE reports than the right one. Otherwise a repairer that always
believes the majority would be right by design.
"""

import numpy as np
import pandas as pd

from shipgraph.rules import LEISURE, as_list, distance_m, from_tables, visits_with_ports

SEED = 20261224
PER_RULE = 9
TYPES = ["Cargo", "Tanker", "Passenger", "Fishing", "Pleasure", "Sailing", "Tug"]
FAR_KM = 20  # a wrong harbour is at least this far from the right one


def typo(name, rng):
    """The name with one letter dropped, doubled or swapped with its neighbour."""
    while True:
        i = int(rng.integers(1, len(name) - 1))
        new = [
            name[:i] + name[i + 1 :],
            name[:i] + name[i] + name[i:],
            name[:i] + name[i + 1] + name[i] + name[i + 2 :],
        ]
        new = new[int(rng.integers(3))]
        if new != name and name[i].isalpha():
            return new


def split_reports(total, wrong_wins, rng):
    """Reports for the right and the wrong value, together `total`."""
    share = rng.uniform(0.6, 0.9) if wrong_wins else rng.uniform(0.1, 0.4)
    wrong = round(total * share)
    return total - wrong, wrong


def add_value(vessel, i, column, right, wrong, counts):
    """Give ship i a second value, keeping the lists in order of reports."""
    values = sorted([(counts[0], right), (counts[1], wrong)], key=lambda x: -x[0])
    vessel.at[i, column + "s"] = [v for _, v in values]
    vessel.at[i, column + "_reports"] = [int(n) for n, _ in values]


def inject(tables, per_rule=PER_RULE, seed=SEED):
    """Return changed copies of the tables, and one row per injected error with the right repair."""
    rng = np.random.default_rng(seed)
    t = {k: v.copy() for k, v in tables.items()}
    vessel, visit, met = t["vessel"], t["visit"], t["met"]
    log = []
    natural = from_tables(tables)
    # Ships that already break a rule are left alone, so every injected case has one cause
    used = {int(k) for n in (1, 2, 3, 7, 8) for k in natural[n]}
    types, names = vessel["ship_types"].map(as_list), vessel["names"].map(as_list)
    majority = lambda k: k % 2 == 0  # every second error has the larger number of reports

    def pick(mask):
        free = vessel.index[mask & ~vessel["mmsi"].isin(used) & (vessel["reports"] >= 200)]
        for i in rng.permutation(free)[:per_rule]:
            used.add(int(vessel.at[i, "mmsi"]))
            yield int(i)

    for k, i in enumerate(pick(types.map(lambda x: len(x) == 1 and x[0] in TYPES))):
        right = types[i][0]
        wrong = str(rng.choice([x for x in TYPES if x != right]))
        add_value(vessel, i, "ship_type", right, wrong, split_reports(vessel.at[i, "reports"], majority(k), rng))
        log.append((1, str(vessel.at[i, "mmsi"]), f"keep:{right}", majority(k)))

    readable = names.map(lambda x: len(x) == 1 and len(x[0]) >= 6 and x[0].replace(" ", "").isalpha())
    public = types.map(lambda x: bool(x) and not set(x) & set(LEISURE))
    for k, i in enumerate(pick(readable & public)):
        right = names[i][0]
        wrong = typo(right, rng)
        add_value(vessel, i, "name", right, wrong, split_reports(vessel.at[i, "reports"], majority(k), rng))
        log.append((2, str(vessel.at[i, "mmsi"]), f"keep:{right}", majority(k)))

    # Rules 4 and 5 need ships with other visits that day, which show where the ship really was
    port = tables["port"].set_index("port_id")
    km = lambda a, b: distance_m(port.lat[a], port.lon[a], port.lat[b], port.lon[b]) / 1000
    known = visits_with_ports(tables)
    by_ship = {m: g for m, g in known.groupby("mmsi") if len(g) >= 3 and m not in used}
    order = list(rng.permutation(sorted(by_ship)))
    ghosts, links = [], []
    done = 0
    for m in order:
        if done == per_rule:
            break
        own = by_ship[m]
        real = own.iloc[int(rng.integers(len(own)))]
        trip = tables["stopped_at"].set_index("visit_id")["trip_id"][real["visit_id"]]
        span = tables["trip"].set_index("trip_id").loc[trip]
        other = known[
            (known["mmsi"] != m)
            & (known["arrival"] < real["departure"])
            & (known["departure"] > real["arrival"])
            & (known["arrival"] >= span["start"])
            & (known["departure"] <= span["end"])
            & ((known["reports"] > real["reports"]) == majority(done))
            & (known["reports"] != real["reports"])
        ]
        rest = own[own["visit_id"] != real["visit_id"]]
        clear = other.apply(
            lambda o, rest=rest: not ((rest["arrival"] < o["departure"]) & (rest["departure"] > o["arrival"])).any(),
            axis=1,
        )
        other = other[clear.astype(bool)] if len(other) else other
        other = other[[km(real["port_id"], p) >= FAR_KM for p in other["port_id"]]]
        if other.empty:
            continue
        ghost = other.iloc[int(rng.integers(len(other)))][visit.columns].copy()
        ghost["visit_id"], ghost["mmsi"] = f"{m}-v{len(own) + 1}", m
        ghosts.append(ghost)
        links.append((trip, ghost["visit_id"]))
        pair = sorted([real, ghost], key=lambda x: (x["arrival"], x["visit_id"]))
        log.append((4, "|".join(x["visit_id"] for x in pair), f"drop:{ghost['visit_id']}", majority(done)))
        used.add(int(m))
        done += 1
    if ghosts:
        t["visit"] = visit = pd.concat([visit, pd.DataFrame(ghosts)], ignore_index=True)
        t["visit"] = visit = visit.astype(tables["visit"].dtypes.to_dict())
        extra = pd.DataFrame(links, columns=["trip_id", "visit_id"])
        t["stopped_at"] = pd.concat([t["stopped_at"], extra], ignore_index=True)

    done = 0
    for m in order:
        if done == per_rule:
            break
        if m in used:
            continue
        own = by_ship[m].reset_index(drop=True)
        found = None
        for i in rng.permutation(len(own)):
            for p in rng.permutation(port.index.to_numpy())[:60]:
                row = visit.index[visit["visit_id"] == own.at[i, "visit_id"]][0]
                before = visit.at[row, "port_id"]
                if km(before, p) < FAR_KM:
                    continue
                visit.at[row, "port_id"] = p
                keys = from_tables({**t, "visit": visit[visit["mmsi"] == m]})[5]
                visit.at[row, "port_id"] = before
                for key in keys:
                    a, b = key.split("|")
                    partner = b if a == own.at[i, "visit_id"] else a
                    count = own.set_index("visit_id")["reports"]
                    if (count[own.at[i, "visit_id"]] > count[partner]) == majority(done):
                        found = (row, p, key)
                        break
                if found:
                    break
            if found:
                break
        if not found:
            continue
        row, p, key = found
        visit.at[row, "port_id"] = p
        log.append((5, key, f"drop:{visit.at[row, 'visit_id']}", majority(done)))
        used.add(int(m))
        done += 1

    # Rule 6: false meetings, and true meetings with one position moved
    clean = met[~met["mmsi_a"].isin(used) & ~met["mmsi_b"].isin(used) & met["metres_before"].notna()]
    clean = clean[clean["metres_after"].notna()]
    chosen = [int(i) for i in rng.permutation(clean.index)[: 2 * per_rule]]
    for k in range(min(per_rule, len(chosen) // 2)):
        i, j = chosen[k], chosen[per_rule + k]
        if k % 2 == 0:  # ship B of this meeting is swapped for a ship that was far away
            for c in ("lat_b", "lon_b"):
                met.at[i, c] = met.at[j, c]
            apart = float(distance_m(met.at[i, "lat_a"], met.at[i, "lon_a"], met.at[i, "lat_b"], met.at[i, "lon_b"]))
            if apart < 5000:
                met.at[i, "lat_b"] += 0.5
                apart = float(
                    distance_m(met.at[i, "lat_a"], met.at[i, "lon_a"], met.at[i, "lat_b"], met.at[i, "lon_b"])
                )
            met.at[i, "metres_before"] = round(apart + rng.uniform(-300, 300))
            met.at[i, "metres_after"] = round(apart + rng.uniform(-300, 300))
            right = "delete"
        else:  # one ship's position is wrong for this one minute
            side = "ab"[int(rng.integers(2))]
            met.at[i, f"lat_{side}"] += float(rng.choice([-1, 1]) * rng.uniform(0.1, 0.5))
            right = "fix_position"
        log.append((6, f"{met.at[i, 'mmsi_a']}|{met.at[i, 'mmsi_b']}", right, None))
    truth = pd.DataFrame(log, columns=["rule", "key", "right", "wrong_has_more_reports"])
    check(t, truth)
    return t, truth


def check(tables, truth):
    """Every injected error must be found by its own rule."""
    found = from_tables(tables)
    missed = [(r.rule, r.key) for r in truth.itertuples() if r.key not in found[r.rule]]
    if missed:
        raise ValueError(f"injected errors that no rule finds: {missed}")
