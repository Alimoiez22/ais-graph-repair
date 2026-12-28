# Plan: who should fix ship data?

Status: **approved by Ali on 22 December 2026.**

## Question

When ship-tracking data stored as a graph breaks a rule, how often do an automatic rule, an LLM and
a person choose the same repair, and which of them is right when the answer is known?

## What the data contains

Measured on 22 December 2026 on the cleaned day (26 October 2026: 9,145,393 reports, 2,944 ships).
These are planning figures from throwaway queries. Stage 2 recomputes them with tested code, and
only those results may go in the README.

| Rule in the original brief | Violations found | Problem |
|---|---:|---|
| 1. One ship type per day | **1** ship | Too few to sample |
| 2. One name per vessel | **4** ships | Too few to sample |
| 3. Length and width present and plausible | 336 ships with no length, 333 with no width; about 11 with odd values | Usable |
| 4. Port visits do not overlap | **0** of 3,761 consecutive stop pairs | One ship's stops come from one ordered track, so they cannot overlap |
| 5. Plausible speed between visits | **0** above 40 kn, 1 above 30 kn | The cleaning already removed isolated position jumps |
| 6. MET edge backed by positions | **0** by construction | We would create the edges from those same positions |

**So the original design does not work on this data.** Rules 1, 2, 4, 5 and 6 give about five
natural violations together, not 60 to 100. Loading reports from before the cleaning does not help:
it gives 1 type conflict and 5 name conflicts.

Two other rules do find real problems:

| Proposed rule | Violations found |
|---|---:|
| 7. A ship reporting "Moored" or "At anchor" is not moving (10 or more reports at 3 kn or faster) | 51 ships |
| 8. A ship reporting "Under way using engine" is not still all day (over 95% of those reports below 0.5 kn, across more than 6 hours) | 198 ships |

A missing ship type (265 ships) can also count under rule 3.

## Proposed design: two sets of cases

| Set | Rules | Cases | What it tells us |
|---|---|---:|---|
| **Natural**: errors really in the data | 1, 2, 3, 7, 8 | about 45 | Agreement only. Nobody knows the true answer |
| **Injected**: correct facts we changed on purpose | 1, 2, 4, 5, 6 | about 45, 9 per rule | Agreement and accuracy, because we know what we changed |

This follows the group's own method. The two sets are always reported apart, and every injected
case is labelled as injected in the results.

## Data

| Input | Source | Licence |
|---|---|---|
| Ship reports | Danish Maritime Authority, `aisdk-2026-10-26.zip`, SHA-256 `b4fb3ecb...a7e19`, through `ais-mobility-warehouse` | DMA's own conditions, including not making people identifiable |
| Harbour areas | OpenStreetMap through Overpass: 477 areas, 424 named, 396 of them marinas | ODbL: credit OpenStreetMap; a published database derived from it must stay under ODbL |

- **Harbour margin.** With exact outlines, 1,178 stops fall in a harbour and 7 match two. With a
  margin of about 200 to 330 m it is 2,144 stops, but 625 match two or more. Proposal: use a small
  margin and assign each stop to the nearest harbour.
- **Large ports are missing.** Checked in stage 1 with multi-part outlines included; see
  [docs/LIMITATIONS.md](docs/LIMITATIONS.md) and decision 11.
- **Privacy.** Leisure boats are usually privately owned. Their names and MMSIs are replaced with
  codes on the review page, in LLM prompts and in published files. Rule 2 cases need the name, so
  leisure boats are left out of rule 2.

## Method

1. **Graph.** Nodes: Vessel, Port, Trip, Visit. Edges: MADE, STOPPED_AT, AT, MET. Conflicting type
   and name reports are kept, each with its number of reports.
2. **Rules.** Each rule is one Cypher query, tested on a tiny hand-made graph.
3. **Sample.** Stratified by rule, fixed random seed, natural and injected cases mixed.
4. **Three repairers, same facts, same list of actions.**
   - *Automatic:* the value with most reports wins; otherwise the least-supported fact is dropped.
   - *LLM:* one action and a reason. Model, version, prompt and settings are recorded.
   - *Person:* a Streamlit page that stores the choice, a note and the seconds taken.
5. **Fairness.** Options are shuffled. The person does not see whether a case is injected or what
   the others chose, and finishes before the LLM results are opened. "Cannot tell" is allowed.
6. **Analysis.** Agreement per pair as a percentage and Cohen's kappa with a bootstrap interval;
   accuracy and validity on injected cases; types of LLM error; seconds per human decision.

## What counts as success

- `make all` rebuilds the graph and all results from the warehouse export.
- Every violation count is reproduced by a tested query.
- All sampled cases have an answer from each repairer.
- The report answers the question with intervals, **whatever the answer is**. An LLM that does badly
  is a result, not a failure.

## What could make the result wrong

- **Ali is not a neutral judge.** He knows the rules and that some cases are injected. One or two
  volunteers would help. With so few people this is a pilot, not a user study.
- **Small numbers.** With about 90 cases the kappa interval will be wide, around plus or minus 0.15.
  Nine cases per rule cannot support a claim about one rule.
- **Injected errors may be easier** than real ones.
- **The automatic rule may win by design.** If we inject a value with few reports, "most reports
  wins" is always right. Some injected errors must therefore have the larger count.
- **One day, one region.**

## Stages

| Stage | Output | Needs |
|---|---|---|
| 1 | Graph loaded, with node and edge counts | Neo4j, so Docker or decision 4 |
| 2 | Rules, tests and violation counts | Stage 1 |
| 3 | Fixed sample | Stage 2 |
| 4 | Automatic and LLM repairs, review page | Decision 3 |
| 5 | Human repairs, then the analysis | **Ali, about 45 to 75 minutes** |
| 6 | Report, limitations, README | Stage 5 |

## Decisions

Decisions 1 to 6 in [docs/DECISIONS.md](docs/DECISIONS.md) were accepted with this plan. Later ones stay "proposed by Claude" until he decides.
