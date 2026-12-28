# Who should fix ship data?

**Two of the three planned parts are done: the automatic rule and the LLM. No person has judged the cases yet.**
The Docker setup is untested; Neo4j was run without it (see below).

One day of cleaned ship-tracking (AIS) data from Danish waters, stored as a graph. The goal is to
write rules the graph must obey, then compare ways of fixing the violations: an automatic
rule, an LLM and, later, a person. It builds on the user-centric graph repair work of Pachera, Bonifati and
Mauri; [notes/PRIOR_WORK.md](notes/PRIOR_WORK.md) says what is reused and what is different.

- Plan: [PLAN.md](PLAN.md)
- Decisions, and who made them: [docs/DECISIONS.md](docs/DECISIONS.md)
- The rules and their limits: [docs/RULES.md](docs/RULES.md)
- What this cannot show: [docs/LIMITATIONS.md](docs/LIMITATIONS.md)
- Report: [report/report.md](report/report.md)
- Data sources and licences: [data/README.md](data/README.md)

## Run it

Needs [uv](https://docs.astral.sh/uv/), Docker, Make, and
[ais-mobility-warehouse](https://github.com/Alimoiez22/ais-mobility-warehouse) next to this folder with
its raw file downloaded.

```
make all        # tables, graph in Neo4j, violations, cases, automatic and LLM repairs, analysis
make review     # the page where a person repairs the same cases
make analysis   # again, once the person has finished
make test
```

`make all` also needs [Ollama](https://ollama.com) with the model: `ollama pull qwen2.5:7b`.

Without Docker, start any Neo4j 5.26 with authentication off, then:

```
uv run python -m shipgraph.load
make rules cases llm analysis
```

## The graph

| Node | Meaning | Edge | From, to |
|---|---|---|---|
| Vessel | One ship (MMSI), with every type, name and size it reported | MADE | Vessel to Trip |
| Trip | Reports without a silence over 30 minutes | STOPPED_AT | Trip to Visit |
| Visit | A stop of 15 minutes or more in a harbour | AT | Visit to Port |
| Port | A harbour area from OpenStreetMap | MET | Vessel to Vessel |

Node and edge counts are in [results/graph_counts.csv](results/graph_counts.csv).

## Results so far

On 45 cases with a known answer, the LLM was right in 26 and the automatic rule in 21. That difference is too small
to call one better, and the rule's score mostly follows from how the test was made. On 45 real violations they chose
the same repair in 9. If you may still judge the cases yourself, do that before opening `results/`.

- Violations in the real data, per rule: [results/violations_natural.csv](results/violations_natural.csv)
- Everything the analysis has: [results/summary.md](results/summary.md)

## How this was made

An AI coding assistant (Claude Code) wrote most of this code. Parts checked by Ali Moiez: **none yet**.

Harbour data © OpenStreetMap contributors, ODbL. Ship data: Danish Maritime Authority.
