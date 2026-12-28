// Type, length and width are present, and the size is possible for a ship.
MATCH (v:Vessel)
WITH v, v.length_ms[0] AS length, v.width_ms[0] AS width
WHERE v.ship_types IS NULL OR length IS NULL OR width IS NULL
   OR width > length OR length > $longest_m OR length < $shortest_m
RETURN toString(v.mmsi) AS key
