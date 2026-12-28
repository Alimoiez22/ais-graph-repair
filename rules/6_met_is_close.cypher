// Two ships that met were close: the positions behind the meeting lie within the stated distance.
MATCH (a:Vessel)-[m:MET]->(b:Vessel)
WHERE point.distance(point({latitude: m.lat_a, longitude: m.lon_a}),
                     point({latitude: m.lat_b, longitude: m.lon_b})) > $met_m
RETURN toString(a.mmsi) + '|' + toString(b.mmsi) AS key
