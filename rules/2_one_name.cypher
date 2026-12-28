// A vessel reports one name. Leisure boats are left out, because their names can point to a person.
MATCH (v:Vessel)
WHERE size(v.names) > 1 AND NOT any(t IN coalesce(v.ship_types, []) WHERE t IN $leisure)
RETURN toString(v.mmsi) AS key
