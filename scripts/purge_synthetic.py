"""Removes the synthetic districts and readings left over from the old seed_synthetic.py.

Dry run by default: it only prints what it would delete. Add --yes to delete.
    docker compose exec api python scripts/purge_synthetic.py          # look first
    docker compose exec api python scripts/purge_synthetic.py --yes    # delete
Real districts and their data are not touched.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import models  # noqa: F401  (register tables with Base)
from app.database import SessionLocal
from app.models import District, Reading, WeatherObs

MARKER = "(synthetic)"


def purge(db: Session, apply: bool) -> dict:
    ids = db.scalars(select(District.id).where(District.name.contains(MARKER))).all()
    n_reading_by_district = db.scalar(select(func.count()).select_from(Reading)
                                      .where(Reading.district_id.in_(ids))) if ids else 0
    n_synth_readings = db.scalar(select(func.count()).select_from(Reading).where(Reading.source == "synthetic"))
    n_weather = db.scalar(select(func.count()).select_from(WeatherObs).where(WeatherObs.district_id.in_(ids))) if ids else 0
    report = {"districts": len(ids), "readings_in_those_districts": int(n_reading_by_district or 0),
              "readings_with_source_synthetic": int(n_synth_readings or 0), "weather_rows": int(n_weather or 0),
              "applied": apply}
    if apply:
        if ids:
            db.execute(delete(Reading).where(Reading.district_id.in_(ids)))
            db.execute(delete(WeatherObs).where(WeatherObs.district_id.in_(ids)))
            db.execute(delete(District).where(District.id.in_(ids)))
        db.execute(delete(Reading).where(Reading.source == "synthetic"))
        db.commit()
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="actually delete (default: dry run)")
    args = ap.parse_args()
    with SessionLocal() as db:
        r = purge(db, apply=args.yes)
    action = "deleted" if args.yes else "would delete (dry run, add --yes)"
    print(f"{action}: districts={r['districts']}, readings in them={r['readings_in_those_districts']}, "
          f"readings marked synthetic={r['readings_with_source_synthetic']}, weather rows={r['weather_rows']}")


if __name__ == "__main__":
    main()
