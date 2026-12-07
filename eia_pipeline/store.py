"""Step 4 - the DuckDB database: create tables, read what is stored, upsert new weeks, log each run."""
import json
from datetime import datetime, timedelta

import duckdb
import pandas as pd

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS stocks (
    week       DATE    NOT NULL,       -- week ending Friday
    product    VARCHAR NOT NULL,       -- crude / gasoline / distillate
    series     VARCHAR NOT NULL,       -- EIA series id
    value_kb   BIGINT  NOT NULL,       -- thousand barrels
    loaded_at  TIMESTAMP NOT NULL,     -- when this value was written / last revised
    PRIMARY KEY (week, product)        -- one row per week and product
);
CREATE SEQUENCE IF NOT EXISTS load_log_id;
CREATE TABLE IF NOT EXISTS load_log (
    run_id        INTEGER DEFAULT nextval('load_log_id') PRIMARY KEY,
    run_at        TIMESTAMP,
    fetch_from    DATE,
    rows_fetched  INTEGER,
    rows_new      INTEGER,
    rows_revised  INTEGER,
    latest_week   DATE,
    status        VARCHAR,             -- OK / FAILED
    checks        VARCHAR              -- the validation report as JSON
);
"""


def connect():
    config.DATA.mkdir(exist_ok=True)
    con = duckdb.connect(str(config.DB_PATH))
    con.execute(SCHEMA)
    for f in sorted((config.ROOT / "sql").glob("*.sql")):   # views, e.g. stocks_vs_5y
        con.execute(f.read_text(encoding="utf-8"))
    return con


def fetch_start(con, overlap_weeks=4):
    """First run: full history. Later runs: last stored week minus a few weeks (catches revisions)."""
    last = con.execute("SELECT max(week) FROM stocks").fetchone()[0]
    if last is None:
        return config.START
    return (last - timedelta(weeks=overlap_weeks)).isoformat()


def stored(con):
    return con.execute("SELECT week, product, series, value_kb FROM stocks").df()


def merged_view(con, new):
    """What the table WILL look like after this load: stored rows, replaced by any fetched rows."""
    old = stored(con)
    if old.empty:
        return new
    old["week"] = pd.to_datetime(old["week"]).dt.date
    keep = old.merge(new[["week", "product"]], on=["week", "product"], how="left", indicator=True)
    keep = keep[keep["_merge"] == "left_only"].drop(columns="_merge")
    return pd.concat([keep, new[keep.columns]], ignore_index=True)


def upsert(con, new):
    """Insert new weeks, overwrite revised ones, leave unchanged ones alone. Returns (new, revised)."""
    con.register("incoming", new[["week", "product", "series", "value_kb"]])
    n_new, n_rev = con.execute("""
        SELECT count(*) FILTER (WHERE s.week IS NULL),
               count(*) FILTER (WHERE s.week IS NOT NULL AND s.value_kb <> i.value_kb)
        FROM incoming i LEFT JOIN stocks s USING (week, product)
    """).fetchone()
    con.execute("""
        INSERT INTO stocks
        SELECT week, product, series, value_kb, now() FROM incoming
        ON CONFLICT (week, product) DO UPDATE
            SET value_kb = excluded.value_kb, loaded_at = excluded.loaded_at
            WHERE stocks.value_kb <> excluded.value_kb
    """)
    con.unregister("incoming")
    return n_new, n_rev


def log_run(con, **row):
    row.setdefault("run_at", datetime.now())
    row["checks"] = json.dumps(row.get("checks", []))
    cols = ", ".join(row)
    con.execute(f"INSERT INTO load_log ({cols}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
