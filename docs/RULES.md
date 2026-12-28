# The eight rules

Each rule is one Cypher query in `rules/`. `shipgraph/rules.py` holds the limits and a second,
independent version in table code; `make rules` stops if the two find different violations. Counts for
the real data are in [results/violations_natural.csv](../results/violations_natural.csv).

| # | A violation is | Limit | Why this limit |
|---|---|---|---|
| 1 | a ship with two or more ship types in a day | 1 type | a ship does not change type in a day |
| 2 | a ship with two or more names; leisure boats left out | 1 name | leisure boat names can point to a person |
| 3 | a ship with no type, length or width, or an impossible size | wider than long; over 460 m; under 4 m | the longest ship ever built was about 458 m; under 4 m is smaller than a dinghy |
| 4 | two visits of one ship that overlap in time | any overlap; touching is allowed | a ship is in one place |
| 5 | two visits in a row that need too high a speed | over 45 knots, in a straight line between harbour centres | fast ferries reach about 40 knots |
| 6 | a meeting whose two positions are too far apart | over 510 m | meetings are built at 500 m; Neo4j uses a slightly larger Earth radius |
| 7 | a ship "Moored" or "At anchor" in 10 or more reports at 3 knots or faster | 10 reports | fewer can be a status changed a little late |
| 8 | a ship "Under way using engine" that is still in over 95% of those reports | below 0.5 knots, across more than 6 hours | long enough to rule out waiting |

Limits in rules 3, 5, 7 and 8 are judgement calls; the ship length and ferry speed are from general
knowledge and still need a source (TODO: verify).

Rules 4, 5 and 6 find nothing in the real data. That is how the graph is built, not proof that the
data is good: one ship's visits come from one ordered track, and meetings come from the same positions
that rule 6 checks. They only become useful once errors are injected.
