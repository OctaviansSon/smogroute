"""One data pass from the terminal: fetch every configured source, sync districts, print the monitor summary.

Usage (inside the container):  docker compose exec api python scripts/ingest_all.py --days 7
For continuous loading use the worker service (scripts/autoload.py), which runs this on start and every hour.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse

from app.loader import run_ingest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7, help="how far back to fetch (the API allows at most 7)")
    args = ap.parse_args()
    run_ingest(days=args.days, log=print)


if __name__ == "__main__":
    main()
