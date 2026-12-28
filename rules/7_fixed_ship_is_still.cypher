// A ship that reports "Moored" or "At anchor" is not moving.
MATCH (v:Vessel) WHERE v.fixed_moving_reports >= $min_moving_reports
RETURN toString(v.mmsi) AS key
