"""Clean one day of DMA ship reports with the six rules of ais-mobility-warehouse.

The rules, their order and their limits are the ones in that project's sql/20 to sql/26.
They are repeated here in DuckDB so that this project needs only the raw file, not a running
PostgreSQL warehouse. `check_against_warehouse` stops the build unless every rule removes
exactly the number of rows the warehouse published.
"""

import csv

COLUMNS = (
    "ts type_of_mobile mmsi latitude longitude nav_status rot sog cog heading imo callsign name ship_type "
    "cargo_type width length pos_fixing_device draught destination eta data_source_type dim_a dim_b dim_c dim_d"
).split()
MAX_KN = 60
MPS_TO_KN = 1.943844


def load_raw(con, path):
    """Read the raw CSV as text, one row per report, keeping the file's order."""
    types = ",".join(f"'{c}':'VARCHAR'" for c in COLUMNS)
    con.execute(
        f"""CREATE OR REPLACE TABLE raw AS SELECT * FROM read_csv('{path}', header=true, delim=',',
        quote='"', escape='"', auto_detect=false, columns={{{types}}})"""
    )


def clean(con):
    """Create `reports` from `raw`. Return the rows left after each step, starting with the raw count."""
    fingerprint = "md5(" + "||'|'||".join(f"coalesce('v'||{c},'N')" for c in COLUMNS) + ")"
    # The first of each group of identical rows. Grouping the fingerprints alone is much faster
    # than sorting whole rows.
    con.execute(f"CREATE OR REPLACE TEMP TABLE first_copy AS SELECT min(rowid) AS rid FROM raw GROUP BY {fingerprint}")
    con.execute(
        """CREATE OR REPLACE TEMP TABLE step1 AS
        SELECT rowid AS rid, strptime(ts,'%d/%m/%Y %H:%M:%S') AS t, type_of_mobile AS cls,
               mmsi::BIGINT AS mmsi, latitude::DOUBLE AS lat, longitude::DOUBLE AS lon, sog::FLOAT AS sog,
               nullif(nav_status,'Unknown value') AS nav, nullif(ship_type,'Undefined') AS ship_type,
               nullif(trim(name),'') AS name, length::DOUBLE AS length_m, width::DOUBLE AS width_m
        FROM raw WHERE rowid IN (SELECT rid FROM first_copy)"""
    )
    count = lambda sql: con.execute(f"SELECT count(*) FROM {sql}").fetchone()[0]
    left = [count("raw"), count("step1")]
    rules = [
        "cls IN ('Class A','Class B')",
        "mmsi BETWEEN 200000000 AND 799999999",
        "lat BETWEEN 53 AND 59 AND lon BETWEEN 2 AND 17",
    ]
    for n in range(1, 4):
        left.append(count("step1 WHERE " + " AND ".join(rules[:n])))
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE step5 AS SELECT * FROM step1 WHERE rid IN (
        SELECT min(rid) FROM step1 WHERE {" AND ".join(rules)} GROUP BY mmsi, t)"""
    )
    left.append(count("step5"))
    haversine(con)
    con.execute(
        f"""CREATE OR REPLACE TABLE reports AS SELECT * EXCLUDE (kn_in, kn_out, rid) FROM (
        SELECT *, hav(lag(lat) OVER w, lag(lon) OVER w, lat, lon) / epoch(t-lag(t) OVER w) * {MPS_TO_KN} AS kn_in,
                  hav(lat, lon, lead(lat) OVER w, lead(lon) OVER w) / epoch(lead(t) OVER w-t) * {MPS_TO_KN} AS kn_out
        FROM step5 WINDOW w AS (PARTITION BY mmsi ORDER BY t))
        WHERE NOT coalesce(kn_in > {MAX_KN} AND kn_out > {MAX_KN}, false)"""
    )
    left.append(count("reports"))
    con.execute("DROP TABLE first_copy; DROP TABLE step1; DROP TABLE step5")
    return left


def haversine(con):
    con.execute(
        """CREATE OR REPLACE MACRO hav(a,b,c,d) AS 2*6371008.8*asin(least(1,sqrt(pow(sin(radians(c-a)/2),2)
        +cos(radians(a))*cos(radians(c))*pow(sin(radians(d-b)/2),2))))"""
    )


def check_against_warehouse(left, cleaning_csv):
    """Raise if any cleaning step removed a different number of rows than the warehouse did."""
    with open(cleaning_csv, encoding="utf-8") as f:
        published = {int(r["step"]): int(r["rows_after"]) for r in csv.DictReader(f)}
    wrong = [f"step {s}: {left[s]} here, {n} published" for s, n in sorted(published.items()) if left[s] != n]
    if wrong:
        raise ValueError("cleaning differs from ais-mobility-warehouse: " + "; ".join(wrong))
