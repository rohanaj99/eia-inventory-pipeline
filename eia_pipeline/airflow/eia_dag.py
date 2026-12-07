"""Airflow version of the same pipeline (Airflow 2.x).  Not run on this PC - Windows uses Task Scheduler.

Copy this file + the project folder to an Airflow `dags/` folder and set EIA_API_KEY in the worker environment.
fetch -> validate -> store are separate tasks, so the Airflow UI shows which stage failed and retries only that one.
Data passes between tasks as a parquet file (XCom is for small values, not data frames).
"""
from datetime import timedelta
from pathlib import Path
import sys

import pendulum
from airflow.decorators import dag, task

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

STAGE = PROJECT / "data" / "staging.parquet"


@dag(
    dag_id="eia_weekly_inventories",
    schedule="0 16 * * 3,4",                     # cron: 16:00 Wednesday and Thursday
    start_date=pendulum.datetime(2026, 12, 1, tz="Europe/London"),
    catchup=False,                               # don't back-run missed weeks; the fetch overlaps anyway
    default_args={"retries": 2, "retry_delay": timedelta(minutes=10)},
    tags=["eia", "inventories"],
)
def eia_weekly_inventories():

    @task
    def fetch_task() -> str:
        import store
        from fetch import fetch
        con = store.connect()
        start = store.fetch_start(con)
        con.close()
        df, _ = fetch(start)
        df.to_parquet(STAGE)
        return start

    @task
    def validate_task(start: str) -> str:
        import pandas as pd
        import store
        from validate import validate
        new = pd.read_parquet(STAGE)
        new["week"] = pd.to_datetime(new["week"]).dt.date
        con = store.connect()
        validate(store.merged_view(con, new))      # raises -> task fails -> store never runs
        con.close()
        return start

    @task
    def store_task(start: str) -> None:
        import pandas as pd
        import store
        new = pd.read_parquet(STAGE)
        new["week"] = pd.to_datetime(new["week"]).dt.date
        con = store.connect()
        con.begin()
        n_new, n_rev = store.upsert(con, new)
        store.log_run(con, fetch_from=start, rows_fetched=len(new), rows_new=n_new,
                      rows_revised=n_rev, latest_week=max(new["week"]), status="OK")
        con.commit()
        con.close()

    store_task(validate_task(fetch_task()))


eia_weekly_inventories()
