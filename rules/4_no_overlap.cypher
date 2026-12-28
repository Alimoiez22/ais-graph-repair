// Two port visits of one vessel do not overlap in time.
// Two MATCH clauses, because one clause never uses an edge twice and both visits can be on one trip.
MATCH (v:Vessel)-[:MADE]->(:Trip)-[:STOPPED_AT]->(a:Visit)
MATCH (v)-[:MADE]->(:Trip)-[:STOPPED_AT]->(b:Visit)
WHERE (a.arrival < b.arrival OR (a.arrival = b.arrival AND a.visit_id < b.visit_id))
  AND b.arrival < a.departure
RETURN a.visit_id + '|' + b.visit_id AS key
