// The speed needed to get from one port visit to the next is below the maximum.
MATCH (v:Vessel)-[:MADE]->(:Trip)-[:STOPPED_AT]->(x:Visit)-[:AT]->(p:Port)
WITH v, x, p ORDER BY x.arrival, x.visit_id
WITH v, collect({id: x.visit_id, arrival: x.arrival, departure: x.departure,
                 place: point({latitude: p.lat, longitude: p.lon})}) AS stops
UNWIND range(0, size(stops) - 2) AS i
WITH stops[i] AS a, stops[i + 1] AS b
WHERE b.arrival > a.departure
  AND point.distance(a.place, b.place) / duration.inSeconds(a.departure, b.arrival).seconds * 1.943844 > $max_kn
RETURN a.id + '|' + b.id AS key
