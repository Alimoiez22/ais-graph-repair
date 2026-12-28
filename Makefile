# make all    rebuild everything a computer can do: tables, graph, violations, cases, repairs, results
# make llm    the LLM's repairs (needs Ollama and the model)
# make review the page for the human repairs; run make analysis afterwards
WAREHOUSE ?= ../ais-mobility-warehouse
RAW ?= $(WAREHOUSE)/data/aisdk-2026-10-26.csv

.PHONY: all tables graph rules cases llm review analysis test down

all: tables graph rules cases llm analysis

## tables: clean the raw day and write the graph's nodes and edges to build/
tables:
	uv run python -m shipgraph.build $(RAW) $(WAREHOUSE)/results/cleaning.csv

## graph: start Neo4j, load the tables, check the counts
graph:
	docker compose up -d --wait
	uv run python -m shipgraph.load

## rules: run the Cypher rules, compare them with the table code, count the violations
rules:
	uv run python -m shipgraph.rules build --counts results/violations_natural.csv --neo4j

## cases: inject the known errors, sample the cases, repair them with the automatic rule
cases:
	uv run python -m shipgraph.cases

## llm: one repair per case from a local model
llm:
	uv run python -m shipgraph.llm

review:
	uv run --group app streamlit run shipgraph/review_app.py

## analysis: agreement, accuracy, kinds of error, time
analysis:
	uv run python -m shipgraph.analyse

## test: every step on tiny hand-made data (the two Neo4j tests need NEO4J_URI)
test:
	uv run ruff check .
	uv run --group app pytest -q

down:
	docker compose down
