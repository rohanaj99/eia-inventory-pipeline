"""One full run: fetch -> validate -> store -> log. This is the script the scheduler will call.

Usage:  py -3.14 pipeline.py
Exit code 0 = OK, 1 = failed (nothing written to `stocks`, failure recorded in `load_log`).
"""
import logging
import sys

import config
import store
from fetch import fetch
from validate import ValidationError, run_checks

config.LOGS.mkdir(exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(config.LOGS / "pipeline.log", encoding="utf-8"),
              logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("eia")


def main():
    con = store.connect()
    start = store.fetch_start(con)
    log.info("fetching from %s", start)
    in_tx = False
    try:
        new, _ = fetch(start)
        report = run_checks(store.merged_view(con, new))      # check the table as it WILL be
        for name, status, detail in report:
            (log.warning if status != "PASS" else log.info)("check %-12s %s %s", name, status, detail)
        fails = [r for r in report if r[1] == "FAIL"]
        if fails:
            raise ValidationError("; ".join(f"{n}: {d}" for n, _, d in fails))

        con.begin()                                            # all-or-nothing write
        in_tx = True
        n_new, n_rev = store.upsert(con, new)
        store.log_run(con, fetch_from=start, rows_fetched=len(new), rows_new=n_new,
                      rows_revised=n_rev, latest_week=max(new["week"]), status="OK", checks=report)
        con.commit()
        log.info("stored: %d new rows, %d revised, latest week %s", n_new, n_rev, max(new["week"]))
        con.close()
        try:                                                   # the page is a by-product: never fail the run for it
            import report
            log.info("report: %s", report.build()[0])
        except Exception as e:
            log.warning("report not rebuilt: %s", e)
        return 0
    except Exception as e:
        if in_tx:
            con.rollback()                                     # undo a half-written load
        log.error("run FAILED: %s", e)
        store.log_run(con, fetch_from=start, status="FAILED", checks=[["error", "FAIL", str(e)]])
        return 1
    finally:
        con.close()


if __name__ == "__main__":
    sys.exit(main())
