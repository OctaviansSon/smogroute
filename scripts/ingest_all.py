"""Pull data from every configured source for every place, then copy district data into the forecast tables.

Usage (run from the project root, with DATABASE_URL set as for the API):
    python scripts/ingest_all.py --days 7

Sources without a key are skipped with a message, so you can start with Open-Meteo and MET Norway.
Run it on a schedule (cron or a Compose service) so the PM2.5 history keeps growing.
"""
import sys
from pathlib import Path

# Make the project root importable, so the script runs from any folder.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import json
from datetime import timedelta

from sqlalchemy import select

from app import ingest, models  # noqa: F401  (register tables)
from app.database import Base, SessionLocal, engine
from app.models import District, Place
from app.monitor import build_report
from app.sync import sync_districts
from app.sources.registry import SOURCES, is_configured
from app.timeutil import utc_now

PRESET = Path(__file__).resolve().parent.parent / "app" / "data" / "almaty_presets.json"
DISTRICT_SENSORS = {d["name"]: d["openaq_sensor_id"] for d in json.loads(PRESET.read_text(encoding="utf-8"))["districts"]
                    if d.get("openaq_sensor_id")}

PLACE_SOURCES = {
    "trail": ["open_meteo", "met_no", "openweathermap"],
    "district": ["openaq", "open_meteo_air", "aqicn", "open_meteo", "met_no"],
}
AIR_SOURCES = {"openaq", "open_meteo_air", "aqicn"}   # measured or modelled PM2.5: never store future hours


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7, help="how far back to fetch (the API allows at most 7)")
    args = ap.parse_args()
    Base.metadata.create_all(bind=engine)
    now = utc_now().replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(days=min(args.days, 7))
    end = now + timedelta(hours=48)   # Open-Meteo and MET Norway also return forecast hours
    with SessionLocal() as db:
        places = db.scalars(select(Place).order_by(Place.id)).all()
        if not places:
            print("no places yet: run python scripts/load_presets.py first")
        for place in places:
            for source in PLACE_SOURCES.get(place.kind, []):
                info = SOURCES[source]
                if not is_configured(info):
                    print(f"[skip] {place.name} / {source}: set {info.needs_key} in .env")
                    continue
                sensor_id = DISTRICT_SENSORS.get(place.name) if source == "openaq" else None
                if source == "openaq" and sensor_id is None:
                    print(f"[skip] {place.name} / openaq: no sensor chosen (see app/data/almaty_presets.json)")
                    continue
                try:
                    result = ingest.fetch_source(source, place, start, end, sensor_id)
                except Exception as e:
                    print(f"[fail] {place.name} / {source}: {type(e).__name__}: {e}")
                    ingest.record_run(db, source, place.name, ok=False, error=f"{type(e).__name__}: {e}")
                    continue
                if not result.obs:
                    print(f"[empty] {place.name} / {source}: provider returned no values for this window"
                          + (" (check the sensor: python scripts/check_sensors.py)" if source == "openaq" else ""))
                    ingest.record_run(db, source, place.name, ok=False, error="provider returned no values for this window")
                    continue
                # Air values are stored up to now only: the forecast reads the last stored hour as "current".
                air_end = min(end, now) if source in AIR_SOURCES else end
                added, already, outside = ingest.store_observations(db, place, source, result, start, air_end)
                ingest.record_run(db, source, place.name, ok=True, stored=added)
                print(f"[ok]   {place.name} / {source}: new={added} already_stored={already} outside_window={outside}")
        r = sync_districts(db)
        print(f"[sync] districts: {r['districts']}, new PM2.5 readings: {r['readings']}, new weather hours: {r['weather']}")

        report = build_report(db)
        print("\nMonitor:", "OK" if report["ok"] else "NEEDS ATTENTION")
        for p in report["problems"]:
            print("  -", p)

if __name__ == "__main__":
    main()
