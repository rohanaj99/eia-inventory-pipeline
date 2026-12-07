"""Step 7 - build the results page (report/index.html) from the database.

Usage:  py -3.14 report.py          (pipeline.py also calls build() after every good run)
The page is one self-contained HTML file: data is put inside it as JSON, no server needed.
"""
import json
from datetime import datetime

import config
import store

LABELS = {"crude": "Crude oil (ex SPR)", "gasoline": "Motor gasoline", "distillate": "Distillate fuel"}
OUT = config.ROOT / "report" / "index.html"


def build():
    con = store.connect()
    week, year = con.execute("SELECT max(week), isoyear(max(week)) FROM stocks").fetchone()

    products = []
    for prod in LABELS:
        latest = con.execute("SELECT * FROM stocks_vs_5y WHERE product = ? AND week = ?", [prod, week]).df()
        latest = {k: (None if v != v else v) for k, v in latest.iloc[0].to_dict().items()}   # NaN -> None
        latest = {k: (float(v) if isinstance(v, (int, float)) else str(v)) for k, v in latest.items()}

        def year_rows(y):
            return con.execute("""
                SELECT least(weekofyear(week), 52) AS wk, value_kb FROM stocks
                WHERE product = ? AND isoyear(week) = ? ORDER BY week""", [prod, y]).fetchall()

        # 5-year envelope for the whole year (also weeks this year hasn't reached yet)
        band = con.execute("""
            SELECT least(weekofyear(week), 52) AS wk, round(avg(value_kb)), min(value_kb), max(value_kb)
            FROM stocks WHERE product = ? AND isoyear(week) BETWEEN ? AND ?
            GROUP BY wk ORDER BY wk""", [prod, year - 5, year - 1]).fetchall()

        products.append({"key": prod, "label": LABELS[prod], "latest": latest,
                         "cur": year_rows(year), "prev": year_rows(year - 1),
                         "band": [list(map(float, r)) for r in band]})

    # headline = the product furthest from its 5-year average
    far = max(products, key=lambda p: abs(p["latest"]["vs_avg5_pct"] or 0))
    pct = far["latest"]["vs_avg5_pct"]
    title = (f"{far['label'].split(' (')[0]} stocks are {abs(pct):.1f}% "
             f"{'below' if pct < 0 else 'above'} their 5-year average")

    runs = con.execute("""
        SELECT strftime(run_at, '%d %b %Y %H:%M') AS run_at, rows_fetched, rows_new, rows_revised, status
        FROM load_log ORDER BY run_id DESC LIMIT 8""").df()
    last_ok = con.execute("SELECT checks FROM load_log WHERE status = 'OK' ORDER BY run_id DESC LIMIT 1").fetchone()
    con.close()

    data = {
        "title": title, "week": str(week), "year": int(year),
        "built": datetime.now().strftime("%d %b %Y %H:%M"),
        "products": products,
        "runs": json.loads(runs.to_json(orient="records")),
        "checks": json.loads(last_ok[0]) if last_ok else [],
    }
    blob = json.dumps(data, default=str).replace("</", "<\\/")      # can't close the <script> early
    html = (config.ROOT / "report_template.html").read_text(encoding="utf-8").replace("__DATA__", blob)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(html, encoding="utf-8")
    return OUT, title


if __name__ == "__main__":
    path, title = build()
    print(f"{title}\nwritten: {path}")
