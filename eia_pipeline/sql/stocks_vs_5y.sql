-- Step 5: each week's stocks against the same week of the previous 5 years.
-- A VIEW = a saved query; it reruns on the current `stocks` table every time you select from it.
CREATE OR REPLACE VIEW stocks_vs_5y AS
WITH base AS (
    SELECT
        week,
        product,
        value_kb,
        isoyear(week)                    AS yr,
        least(weekofyear(week), 52)      AS wk,      -- ISO week; week 53 is compared with week 52
        value_kb - lag(value_kb) OVER (PARTITION BY product ORDER BY week) AS chg_kb
    FROM stocks
),
hist AS (                                -- the same week in each of the 5 previous years
    SELECT
        b.week,
        b.product,
        avg(h.value_kb)        AS avg5_kb,
        min(h.value_kb)        AS min5_kb,
        max(h.value_kb)        AS max5_kb,
        avg(h.chg_kb)          AS avg5_chg_kb,
        count(DISTINCT h.yr)   AS years_used
    FROM base b
    JOIN base h
      ON h.product = b.product
     AND h.wk = b.wk
     AND h.yr BETWEEN b.yr - 5 AND b.yr - 1
    GROUP BY b.week, b.product
)
SELECT
    b.week,
    b.product,
    b.value_kb,
    b.chg_kb,
    round(h.avg5_kb)                                              AS avg5_kb,
    h.min5_kb,
    h.max5_kb,
    round(b.value_kb - h.avg5_kb)                                 AS vs_avg5_kb,
    round(100 * (b.value_kb - h.avg5_kb) / h.avg5_kb, 1)          AS vs_avg5_pct,
    round(100 * (b.value_kb - h.min5_kb) / nullif(h.max5_kb - h.min5_kb, 0), 0) AS range_pos_pct,
    round(h.avg5_chg_kb)                                          AS avg5_chg_kb,
    round(b.chg_kb - h.avg5_chg_kb)                               AS seasonal_surprise_kb,
    ya.value_kb                                                   AS year_ago_kb,
    b.value_kb - ya.value_kb                                      AS vs_year_ago_kb,
    h.years_used
FROM base b
JOIN hist h USING (week, product)
LEFT JOIN base ya
  ON ya.product = b.product
 AND ya.week = b.week - INTERVAL 364 DAY;                        -- 52 weeks earlier, also a Friday
