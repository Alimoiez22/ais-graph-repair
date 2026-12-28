# Prior work

What each source does, what this project reuses, and what is different here.
Read on 22 December 2026. "Read" says how much of each source was actually read.

| Source | Read | What it does | What we reuse |
|---|---|---|---|
| Pachera, Bonifati, Mauri. *User-Centric Property Graph Repairs*. SIGMOD 2025. [doi](https://doi.org/10.1145/3709735), [open copy](https://hal.science/hal-04774464) | Introduction, definitions, start of the framework, error injection, metrics, real-world test, user study. Not the proofs or scalability section | People repair violations of graph denial constraints. A dependency graph stops two people from editing overlapping violations | Constraints as queries; one violation = one matched subgraph; edge deletion and property update as repair actions; injecting errors so the right answer is known |
| Pachera, Bonifati, Mauri. *Grafixer*. SIGMOD 2025 demo. [doi](https://doi.org/10.1145/3722212.3725105), [code](https://github.com/pake97/Grafixer-Enabling-User-Centric-Repairs-for-Property-Graphs) | About two thirds of the paper, and the README. Not run | Web tool for the method above: Flask, React, Neo4j 5.12 with APOC and GDS | The idea of a page that shows the violation and a choice of repairs. No code |
| Terdalkar, Bonifati, Mauri. *Graph Repairs with Large Language Models*. GRADES-NDA 2025. [arXiv](https://arxiv.org/abs/2507.03410) | Nearly all | Six open models repair one kind of violation in synthetic medical data with 165 injected inconsistencies | Three measures: format followed, violation removed (valid), matches the known answer (accurate). Template text as the graph encoding |
| Le, Bonifati, Mauri. *Graph Consistency Rule Mining with LLMs*. EDBT 2025. [open copy](https://hal.science/hal-05323428) | Abstract, introduction, part of related work | LLMs propose the rules a graph should obey | Nothing directly: our rules are written by hand |
| [GNN-Based-Interactive-Property-Graph-Repairs](https://github.com/pake97/GNN-Based-Interactive-Property-Graph-Repairs), code for the group's budgeted repair work | README, file list, start of the LLM script. **The paper itself has not been read** | Chooses which violations deserve a person's limited time | See the warning below |

## Findings that shape this project

1. **Valid is not the same as accurate.** In the LLM study a model could remove the violation
   almost every time and still never pick the correct repair. So we report both measures.
2. **Truth comes from injected errors.** The SIGMOD paper takes the original data as correct and
   injects errors into it (a "silver standard"). It also tests real violations, from ICIJ data.
3. **A person needs roughly half a minute to a minute per repair.** Their user study had 20 people
   and 43 violations, with average repair times of 29 to 50 seconds. At that speed, 90 cases take
   one person about 45 to 75 minutes.

## What is NOT new here

The group's newest repo already asks an LLM to choose one repair from a fixed list, with a hosted
model and a local one, the local one at temperature 0. "An LLM picks from allowed actions" must not
be presented as our idea. The user files in that repo look like simulated users, but this was
judged from file names only.

## What is different here

- **The data:** ship tracking, where facts can be checked against movement (a ship that reports
  "moored" while sailing). Their test data is Star Wars, FAERS, LDBC FinBench, ICIJ and LDBC SNB.
- **Rules about movement and place** next to rules about attributes. Time rules alone are not new:
  their ICIJ constraints already include overlapping dates.
- **The same cases judged by a rule, an LLM and a real person**, with time per human decision.

"Different from the sources above" is the strongest claim we can make. This was not a full
literature review.

## Still to read before any claim of novelty

- *Budgeted Interactive Property Graph Repair with GNN* (the paper behind the repo above)
- The rest of the SIGMOD 2025 paper and its supplementary list of constraints
