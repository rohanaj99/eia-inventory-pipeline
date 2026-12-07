"""Step 3 - data checks. Bad data must stop the run BEFORE it reaches the database.

Each check returns (name, status, detail) with status PASS / WARN / FAIL.
validate(df) raises ValidationError if any check FAILs; WARNs are only reported.

Usage:  py -3.14 validate.py          (fetches, then checks)
        py -3.14 validate.py --demo   (also breaks a copy on purpose to show each check catching it)
"""
import sys
from datetime import date, timedelta

import pandas as pd

import config

# Sane bounds per product, thousand barrels. Wide on purpose: they catch unit
# mistakes (barrels vs thousand barrels) and junk, not unusual-but-real weeks.
BOUNDS = {
    "crude": (200_000, 700_000),
    "gasoline": (150_000, 320_000),
    "distillate": (70_000, 200_000),
}
MAX_AGE_DAYS = 14     # latest week may be at most this old
JUMP_SD = 6           # week-on-week change bigger than this many sd -> warning


class ValidationError(Exception):
    pass


def check_schema(df):
    need = {"week", "product", "series", "value_kb"}
    missing = need - set(df.columns)
    if missing:
        return "schema", "FAIL", f"missing columns {sorted(missing)}"
    bad = df["value_kb"].isna().sum()
    if bad:
        return "schema", "FAIL", f"{bad} values are empty or not numbers"
    return "schema", "PASS", "columns present, all values numeric"


def check_complete(df):
    per_week = df.groupby("week")["product"].nunique()
    short = per_week[per_week < len(config.SERIES)]
    if len(short):
        return "completeness", "FAIL", f"{len(short)} weeks missing a product, e.g. {short.index[0]}"
    return "completeness", "PASS", f"all {len(config.SERIES)} products in each of {len(per_week)} weeks"


def check_duplicates(df):
    dup = df.duplicated(["week", "product"]).sum()
    if dup:
        return "duplicates", "FAIL", f"{dup} repeated week+product rows"
    return "duplicates", "PASS", "one row per week and product"


def check_dates(df, today=None):
    today = today or date.today()
    weeks = pd.Series(sorted(df["week"].unique()))
    not_fri = [w for w in weeks if w.weekday() != 4]      # Monday=0 ... Friday=4
    if not_fri:
        return "dates", "FAIL", f"{len(not_fri)} weeks not ending on a Friday, e.g. {not_fri[0]}"
    gaps = weeks.diff().dropna()
    gaps = gaps[gaps != timedelta(days=7)]
    if len(gaps):
        i = gaps.index[0]
        return "dates", "FAIL", f"gap between {weeks[i - 1]} and {weeks[i]}"
    age = (today - weeks.iloc[-1]).days
    if age > MAX_AGE_DAYS:
        return "dates", "FAIL", f"latest week {weeks.iloc[-1]} is {age} days old"
    return "dates", "PASS", f"Fridays, no gaps, latest {weeks.iloc[-1]} ({age} days old)"


def check_range(df):
    out = []
    for prod, (lo, hi) in BOUNDS.items():
        v = df.loc[df["product"] == prod, "value_kb"]
        bad = v[(v < lo) | (v > hi)]
        if len(bad):
            out.append(f"{prod} {len(bad)} rows outside {lo:,}-{hi:,}")
    if out:
        return "range", "FAIL", "; ".join(out)
    return "range", "PASS", "every value inside its product's bounds"


def check_jumps(df):
    out = []
    for prod, g in df.sort_values("week").groupby("product"):
        chg = g["value_kb"].diff()
        z = (chg - chg.mean()) / chg.std()
        big = g.loc[z.abs() > JUMP_SD, "week"]
        if len(big):
            out.append(f"{prod}: {', '.join(str(w) for w in big)}")
    if out:
        return "jumps", "WARN", f"weekly change > {JUMP_SD} sd -> " + " | ".join(out)
    return "jumps", "PASS", f"no weekly change > {JUMP_SD} sd"


CHECKS = [check_schema, check_complete, check_duplicates, check_dates, check_range, check_jumps]


def run_checks(df, today=None):
    report = []
    for chk in CHECKS:
        res = chk(df, today) if chk is check_dates else chk(df)
        report.append(res)
        if res[0] == "schema" and res[1] == "FAIL":
            break                          # later checks need the columns
    return report


def validate(df, today=None):
    report = run_checks(df, today)
    fails = [r for r in report if r[1] == "FAIL"]
    if fails:
        raise ValidationError("; ".join(f"{n}: {d}" for n, _, d in fails))
    return report


def show(report):
    for name, status, detail in report:
        print(f"  {status:4}  {name:12}  {detail}")


if __name__ == "__main__":
    from fetch import fetch
    df, _ = fetch()
    print("Real data:")
    show(run_checks(df))

    if "--demo" in sys.argv:
        print("\nBroken copies (each should FAIL its check):")
        cases = {
            "schema": df.assign(value_kb=df["value_kb"].where(df.index != 5)),
            "completeness": df.drop(df.index[10]),
            "duplicates": pd.concat([df, df.iloc[[0]]]),
            "dates": df.assign(week=df["week"].replace({df["week"].iloc[0]: df["week"].iloc[0] + timedelta(days=1)})),
            "range": df.assign(value_kb=df["value_kb"].where(df.index != 20, df["value_kb"] * 1000)),
        }
        for want, bad in cases.items():
            hit = [r for r in run_checks(bad) if r[0] == want][0]
            print(f"  {hit[1]:4}  {want:12}  {hit[2]}")
