// A vessel declares one ship type per day.
MATCH (v:Vessel) WHERE size(v.ship_types) > 1
RETURN toString(v.mmsi) AS key
