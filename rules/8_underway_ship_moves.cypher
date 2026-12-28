// A ship that reports "Under way using engine" is not still all day.
MATCH (v:Vessel)
WHERE v.underway_still_reports > $still_share * v.underway_reports AND v.underway_span_h > $still_hours
RETURN toString(v.mmsi) AS key
