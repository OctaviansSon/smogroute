"""Keeps the database filled: one full backfill at start-up, then a refresh every hour, forever.

Start-up pass: 7 days of history. Every later pass: the last 2 days, which covers late-arriving values.
Each pass is timed and logged; an exception in one pass is logged and the loop goes on.

Usage:
    python scripts/autoload.py                 # loop (the Docker "worker" service runs this)
    python scripts/autoload.py --once          # one backfill pass, then exit
    python scripts/autoload.py --every 30      # every 30 minutes instead of hourly
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import logging
import time
import traceback
from datetime import datetime, timedelta

from app.loader import run_ingest
from app.timeutil import utc_now

log = logging.getLogger("smogroute.autoload")


def next_run_at(now: datetime, every_minutes: int, delay_minutes: int = 2) -> datetime:
    """The next slot: a multiple of `every_minutes` after `now`, plus a short delay so providers have published."""
    base = now.replace(second=0, microsecond=0)
    minutes_since_midnight = base.hour * 60 + base.minute
    slot = (minutes_since_midnight // every_minutes + 1) * every_minutes
    day_start = base.replace(hour=0, minute=0)
    return day_start + timedelta(minutes=slot + delay_minutes)


def run_forever(pass_fn, every_minutes: int = 60, max_passes: int | None = None,
                now_fn=utc_now, sleep_fn=time.sleep) -> int:
    """Runs pass_fn(days) first with the backfill window, then on each slot. Returns the number of passes done."""
    done = 0
    days = 7
    while max_passes is None or done < max_passes:
        started = now_fn()
        try:
            report = pass_fn(days)
            status = "OK" if report["ok"] else f"NEEDS ATTENTION ({len(report['problems'])})"
            log.info("pass %d finished in %.0fs: %s", done + 1, (now_fn() - started).total_seconds(), status)
        except Exception:
            log.error("pass %d crashed, will retry at the next slot:\n%s", done + 1, traceback.format_exc())
        done += 1
        days = 2
        if max_passes is not None and done >= max_passes:
            break
        target = next_run_at(now_fn(), every_minutes)
        wait = max((target - now_fn()).total_seconds(), 0)
        log.info("next pass at %s UTC (in %.0f min)", target.strftime("%H:%M"), wait / 60)
        sleep_fn(wait)
    return done


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="one backfill pass, then exit")
    ap.add_argument("--every", type=int, default=60, help="minutes between passes (default 60)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    pass_fn = lambda days: run_ingest(days=days, log=lambda line: log.info(line))
    if args.once:
        pass_fn(7)
        return
    log.info("autoload started: backfill now, then every %d min", args.every)
    run_forever(pass_fn, every_minutes=args.every)


if __name__ == "__main__":
    main()
