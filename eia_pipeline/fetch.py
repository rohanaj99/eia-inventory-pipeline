"""Step 2 - pull weekly US crude, gasoline and distillate stocks from the EIA API v2.

Usage:  py -3.14 fetch.py [start_date]      (default start = config.START)
Output: a pandas DataFrame (week, product, series, value_kb) and a raw copy in data/raw_<date>.json
"""
import json
import sys
import time
from datetime import date

import pandas as pd
import requests

import config

PAGE = 5000          # EIA returns at most 5,000 rows per request


def get_page(start, offset):
    """One HTTP GET to the EIA API. Returns the parsed JSON."""
    params = {
        "api_key": config.API_KEY,
        "frequency": "weekly",
        "data[0]": "value",                       # which number column we want
        "facets[series][]": list(config.SERIES),  # filter: only our 3 series
        "start": start,                           # first week to return
        "sort[0][column]": "period",              # oldest week first
        "sort[0][direction]": "asc",
        "offset": offset,                         # skip this many rows (paging)
        "length": PAGE,                           # rows per page
    }
    for attempt in range(3):                      # retry on network hiccups
        try:
            r = requests.get(config.API_URL, params=params, timeout=60)
            r.raise_for_status()                  # 4xx / 5xx -> exception
            return r.json()
        except requests.RequestException as e:
            if attempt == 2:
                # never print the URL: it contains the key
                raise RuntimeError(f"EIA request failed: {type(e).__name__}") from None
            time.sleep(5 * (attempt + 1))


def fetch(start=config.START):
    if not config.API_KEY:
        raise SystemExit("EIA_API_KEY is not set (see config.py)")
    rows, offset = [], 0
    while True:
        body = get_page(start, offset)["response"]
        total = int(body["total"])                # rows that match, over all pages
        rows += body["data"]
        offset += PAGE
        if offset >= total:
            break

    config.DATA.mkdir(exist_ok=True)
    raw = config.DATA / f"raw_{date.today():%Y%m%d}.json"
    raw.write_text(json.dumps(rows))              # keep exactly what the API sent

    df = pd.DataFrame(rows)
    df = df.rename(columns={"period": "week", "value": "value_kb"})
    df["week"] = pd.to_datetime(df["week"]).dt.date
    df["value_kb"] = pd.to_numeric(df["value_kb"], errors="coerce")
    df["product"] = df["series"].map(config.SERIES)
    return df[["week", "product", "series", "value_kb", "units"]], total


if __name__ == "__main__":
    start = sys.argv[1] if len(sys.argv) > 1 else config.START
    df, total = fetch(start)
    print(f"rows from API: {total}")
    print(df.groupby("product").agg(first=("week", "min"), last=("week", "max"),
                                    weeks=("week", "count")))
    print("\nlatest 2 weeks:")
    print(df.sort_values("week").groupby("product").tail(2).to_string(index=False))
