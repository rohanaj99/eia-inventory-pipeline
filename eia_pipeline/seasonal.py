"""Step 5 - read the 5-year comparison view.  Usage: py -3.14 seasonal.py [weeks]   (default: latest 4 weeks)"""
import sys

import store

n = int(sys.argv[1]) if len(sys.argv) > 1 else 4
con = store.connect()
df = con.execute("""
    SELECT week, product,
           round(value_kb / 1000, 1)       AS stocks_mb,
           round(chg_kb / 1000, 1)         AS chg_mb,
           round(avg5_kb / 1000, 1)        AS avg5_mb,
           round(min5_kb / 1000, 1)        AS min5_mb,
           round(max5_kb / 1000, 1)        AS max5_mb,
           vs_avg5_pct,
           range_pos_pct,
           round(avg5_chg_kb / 1000, 1)    AS avg5_chg_mb,
           round(seasonal_surprise_kb / 1000, 1) AS surprise_mb,
           round(vs_year_ago_kb / 1000, 1) AS vs_yr_ago_mb
    FROM stocks_vs_5y
    WHERE week > (SELECT max(week) FROM stocks) - INTERVAL (7 * ?) DAY
    ORDER BY product, week
""", [n]).df()
print(df.to_string(index=False))
con.close()
