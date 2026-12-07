"""Print what is in the database: run history and a summary of `stocks`.  Usage: py -3.14 inspect_db.py"""
import store

con = store.connect()
print("load_log (one row per run):")
print(con.execute("""
    SELECT run_id, strftime(run_at, '%Y-%m-%d %H:%M:%S') AS run_at, fetch_from, rows_fetched,
           rows_new, rows_revised, latest_week, status
    FROM load_log ORDER BY run_id
""").df().to_string(index=False))
print("\nstocks:")
print(con.execute("""
    SELECT product, count(*) AS weeks, min(week) AS first, max(week) AS last,
           arg_max(value_kb, week) AS latest_kb
    FROM stocks GROUP BY product ORDER BY product
""").df().to_string(index=False))
con.close()
