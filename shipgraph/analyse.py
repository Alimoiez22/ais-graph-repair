"""Compare the repairers: agreement, accuracy, kinds of LLM error and time per decision.

The repairers are the automatic rule, the LLM and, when there are answers, people.

Natural and injected cases are always reported apart. Accuracy exists only for injected cases, because
only there the right repair is known. A repairer without answers for every case is left out and named.
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from shipgraph.cases import CANNOT_TELL
from shipgraph.llm import INVALID

SEED = 20261225
ROUNDS = 10_000


def kappa(a, b):
    """Cohen's kappa: agreement beyond what two independent repairers would reach by chance.

    Not defined (NaN) when both always give the same single answer.
    """
    a, b = np.asarray(a), np.asarray(b)
    values = np.union1d(a, b)
    observed = (a == b).mean()
    chance = sum((a == v).mean() * (b == v).mean() for v in values)
    return float("nan") if chance == 1 else float((observed - chance) / (1 - chance))


def interval(statistic, strata, *columns, rounds=ROUNDS, seed=SEED):
    """95% bootstrap interval: draw cases again with replacement, within each rule."""
    rng = np.random.default_rng(seed)
    groups = [np.flatnonzero(strata == s) for s in np.unique(strata)]
    values = []
    for _ in range(rounds):
        i = np.concatenate([rng.choice(g, len(g)) for g in groups])
        values.append(statistic(*(c[i] for c in columns)))
    values = np.array(values)[~np.isnan(values)]
    return tuple(np.percentile(values, [2.5, 97.5])) if len(values) else (float("nan"), float("nan"))


def agreement(cases, choices, rounds=ROUNDS):
    rows = []
    names = list(choices)
    for subset, part in cases.groupby("set"):
        for i, one in enumerate(names):
            for two in names[i + 1 :]:
                a, b = (choices[n].loc[part.index, "choice"].to_numpy(dtype=str) for n in (one, two))
                low, high = interval(kappa, part["rule"].to_numpy(), a, b, rounds=rounds)
                same = int((a == b).sum())
                rows.append((subset, one, two, len(part), same, 100 * same / len(part), kappa(a, b), low, high))
    columns = ["set", "repairer_1", "repairer_2", "cases", "same", "same_percent", "kappa", "kappa_low", "kappa_high"]
    return pd.DataFrame(rows, columns=columns).round({"same_percent": 1, "kappa": 2, "kappa_low": 2, "kappa_high": 2})


def accuracy(cases, choices, rounds=ROUNDS):
    """Right answers on injected cases: all, by rule, and by which value had more reports."""
    known = cases[cases["set"] == "injected"]
    more = known["wrong_has_more_reports"].astype(str)
    groups = {"all": known, "wrong value has more reports": known[more == "True"]}
    groups["right value has more reports"] = known[more == "False"]
    groups |= {f"rule {r}": g for r, g in known.groupby("rule")}
    rows = []
    for name, table in choices.items():
        for group, part in groups.items():
            chosen = table.loc[part.index, "choice"]
            right = (chosen == part["right"]).to_numpy(dtype=float)
            valid = np.array([c in v.split() for c, v in zip(chosen, part["valid"], strict=True)])
            low, high = interval(np.mean, part["rule"].to_numpy(), right, rounds=rounds)
            figures = (100 * right.mean(), 100 * low, 100 * high)
            rows.append((name, group, len(part), int(right.sum()), *figures, int(valid.sum())))
    columns = ["repairer", "cases_of", "cases", "right", "right_percent", "low", "high", "valid"]
    return pd.DataFrame(rows, columns=columns).round(1)


def error_kind(choice, right, wrong_has_more, rule):
    """What went wrong in one injected case. The order matters: the first that fits is used."""
    if choice == right:
        return "right"
    if choice == INVALID:
        return "answer not in the asked format"
    if choice == CANNOT_TELL:
        return "said it cannot tell"
    if choice == "keep":
        return "accepted the violation"
    if rule != 6 and str(wrong_has_more) == "True":
        return "followed the larger number of reports"
    if rule != 6:
        return "chose the wrong value although it had fewer reports"
    return "chose the wrong repair for a meeting"


def error_kinds(cases, choices):
    known = cases[cases["set"] == "injected"]
    rows = []
    for name, table in choices.items():
        kinds = [
            error_kind(table.at[c.Index, "choice"], c.right, c.wrong_has_more_reports, c.rule)
            for c in known.itertuples()
        ]
        rows += [(name, kind, n) for kind, n in pd.Series(kinds).value_counts().sort_index().items()]
    return pd.DataFrame(rows, columns=["repairer", "outcome", "cases"])


def times(cases, choices):
    rows = []
    for name, table in choices.items():
        s = pd.to_numeric(table["seconds"])
        if s.notna().all():
            q = s.quantile([0.25, 0.5, 0.75]).tolist()
            rows.append((name, len(s), q[1], q[0], q[2], s.sum() / 60))
    return pd.DataFrame(
        rows, columns=["repairer", "cases", "median_s", "quarter_1_s", "quarter_3_s", "total_min"]
    ).round(1)


def publish_people(build, results, cases):
    """Copy finished answer files to results/ as person_1, person_2, ...: no names and no notes."""
    done = []
    for f in sorted(build.glob("answers_*.csv")):
        table = pd.read_csv(f)
        if set(table["case_id"]) == set(cases.index) and table["case_id"].is_unique:
            done.append(table)
        else:
            print(f"{f.name}: {len(table)} of {len(cases)} cases answered; left out until it is complete")
    for n, table in enumerate(done, start=1):
        columns = ["case_id", "choice", "seconds"]
        table[columns].to_csv(results / f"choices_person_{n}.csv", index=False, lineterminator="\n")


def read_choices(results, cases):
    choices = {}
    for f in sorted(results.glob("choices_*.csv")):
        table = pd.read_csv(f, keep_default_na=False).set_index("case_id")
        if set(table.index) != set(cases.index):
            raise SystemExit(f"{f} does not answer the current cases; run that repairer again")
        choices[f.stem.removeprefix("choices_")] = table
    return choices


def markdown(table):
    lines = ["| " + " | ".join(table.columns) + " |", "|" + "---|" * len(table.columns)]
    return "\n".join(lines + ["| " + " | ".join(str(v) for v in row) + " |" for row in table.itertuples(index=False)])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build", type=Path, default=Path("build"))
    ap.add_argument("--results", type=Path, default=Path("results"))
    args = ap.parse_args()
    cases = pd.read_csv(args.results / "cases.csv", keep_default_na=False).set_index("case_id")
    publish_people(args.build, args.results, cases)
    choices = read_choices(args.results, cases)
    parts = {
        "agreement": agreement(cases, choices),
        "accuracy": accuracy(cases, choices),
        "error_kinds": error_kinds(cases, choices),
        "times": times(cases, choices),
    }
    text = ["# Results", "", "Written by `shipgraph/analyse.py`. Do not edit.", ""]
    if "llm" not in choices:
        text += ["**Not complete: no answers yet from the LLM.**", ""]
    if "person_1" not in choices:
        text += ["**No person has judged these cases.** They compare the automatic rule and the LLM only.", ""]
    for name, table in parts.items():
        table.to_csv(args.results / f"{name}.csv", index=False, lineterminator="\n")
        text += [f"## {name.replace('_', ' ').capitalize()}", "", markdown(table) if len(table) else "Nothing yet.", ""]
    (args.results / "summary.md").write_text("\n".join(text), encoding="utf-8", newline="\n")
    print("\n".join(text))


if __name__ == "__main__":
    main()
