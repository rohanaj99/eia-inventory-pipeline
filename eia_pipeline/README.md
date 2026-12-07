# EIA inventory data pipeline

Automated weekly pipeline that pulls US crude oil, gasoline and distillate inventories from the
U.S. Energy Information Administration (EIA) API, checks the data, stores it in a SQL database and
compares every week with the same week of the previous five years.

**Stack:** Python (requests, pandas) · SQL (DuckDB) · Windows Task Scheduler (cron) / Apache Airflow DAG · HTML report

```
 Task Scheduler / Airflow  (Wed + Thu 16:00 London)
            │
            ▼
   fetch.py ──► validate.py ──► store.py (DuckDB) ──► sql/stocks_vs_5y.sql ──► report.py
   EIA API v2    6 data checks    upsert + run log       5-year range view        report/index.html
```

## What it does

| Stage | File | How |
|---|---|---|
| Settings | `config.py` | API route, 3 EIA series, paths. API key read from env var `EIA_API_KEY`, never stored in code |
| Fetch | `fetch.py` | `GET /v2/petroleum/stoc/wstk/data/` with filters, paged 5,000 rows at a time, 3 retries; raw JSON kept in `data/` |
| Validate | `validate.py` | 6 checks (below); any FAIL stops the run before the database is touched |
| Store | `store.py` | DuckDB tables `stocks` and `load_log`; upsert in one transaction; incremental fetch |
| Compare | `sql/stocks_vs_5y.sql` | SQL view: 5-year avg / min / max for the same ISO week, range position, seasonal surprise, year-ago |
| Report | `report.py` | One self-contained HTML page with seasonal charts, rebuilt after every good run |
| Orchestrate | `pipeline.py` | fetch → validate → store → log → report; exit code 0 / 1 for the scheduler |
| Schedule | `run_pipeline.bat`, `airflow/eia_dag.py` | Windows task "EIA inventory pipeline"; the same flow as a 3-task Airflow DAG |

Series: `WCESTUS1` commercial crude excluding SPR, `WGTSTUS1` total motor gasoline, `WDISTUS1` distillate fuel oil.
Units: thousand barrels, week ending Friday. History from January 2010.

## Database design

```sql
stocks   (week DATE, product VARCHAR, series VARCHAR, value_kb BIGINT, loaded_at TIMESTAMP,
          PRIMARY KEY (week, product))
load_log (run_id, run_at, fetch_from, rows_fetched, rows_new, rows_revised, latest_week, status, checks JSON)
```

- **Primary key (week, product):** the database itself refuses duplicates.
- **Upsert:** `INSERT ... ON CONFLICT (week, product) DO UPDATE ... WHERE value changed`, so new weeks are
  added, EIA revisions overwrite the old value (and move `loaded_at`), unchanged rows are left alone.
- **Incremental fetch:** first run loads all history; later runs fetch from the last stored week minus 4
  weeks, which picks up revisions with a ~15-row request.
- **Transaction:** the upsert and the log row are committed together or rolled back together.
- **Idempotent:** running twice changes nothing, which is why the scheduler can safely run Wednesday
  and again Thursday (US holiday weeks release on Thursday).

## Data checks

| Check | Fails when |
|---|---|
| Schema | a column is missing or a value is not a number |
| Completeness | a week lacks one of the 3 products |
| Duplicates | the same week + product appears twice |
| Dates | a week does not end on a Friday, weeks are not 7 days apart, or the latest week is > 14 days old |
| Range | a value is outside wide sane bounds (catches unit mistakes) |
| Jumps | weekly change > 6 standard deviations: **warning only**, real shocks (Texas freeze Feb 2021) exist |

Checks run on the table as it will look after the load (stored rows + incoming rows).
`py -3.14 validate.py --demo` breaks copies of the data on purpose and shows each check catching it.

## 5-year comparison (view `stocks_vs_5y`)

For each week and product: 5-year average, min and max of the same ISO week in the previous 5 years,
gap to the average (barrels and %), position inside the 5-year range (0% = low, 100% = high, outside
= beyond the range), the usual change for that week and the **seasonal surprise** (actual change minus
usual change), and the value 52 weeks earlier. Full 5-year history from December 2014.

## Run it

```powershell
setx EIA_API_KEY "<your key>"      # free key: https://www.eia.gov/opendata/register.php
py -3.14 -m pip install -r requirements.txt
py -3.14 pipeline.py               # fetch, check, store, build report
py -3.14 seasonal.py               # latest 4 weeks vs the 5-year range
py -3.14 inspect_db.py             # run history and table summary
```

## Limits

- Task Scheduler runs only while the PC is on and the user is logged in (missed runs start when it is back).
- ISO-week matching can sit up to 6 days off the calendar date in some years; the 53-week year 2020
  counts twice in week 52.
- The Airflow DAG is syntax-checked, not run (Airflow does not run natively on Windows).
- The weekly report covers US totals only; regional (PADD) stocks would be extra series in `config.py`.
