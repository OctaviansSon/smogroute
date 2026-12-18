"""The data loop: fetch every configured source for every place, sync districts, report what is still missing.

Used by scripts/ingest_all.py (one run from the terminal) and scripts/autoload.py (start-up backfill, then hourly).
`log` receives one line per event, so the same code prints to the terminal or to the container log.
"""
import json
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from app import ingest, models  # noqa: F401  (register tables)
from app.database import Base, SessionLocal, engine
from app.models import Place
from app.monitor import build_report
from app.sources.registry import SOURCES, is_configured
from app.sync import sync_districts
from app.timeutil import utc_now

PRESET = Path(__file__).resolve().parent / "data" / "almaty_presets.json"
DISTRICT_SENSORS = {d["name"]: d["openaq_sensor_id"] for d in json.loads(PRESET.read_text(encoding="utf-8"))["districts"]
                    if d.get("openaq_sensor_id")}
PLACE_SOURCES = {
    "trail": ["open_meteo", "met_no", "openweathermap", "yandex_weather", "google_weather"],
    "district": ["openaq", "sensor_community", "open_meteo_air", "aqicn", "open_meteo", "met_no",
                 "yandex_weather", "google_weather"],
}
AIR_SOURCES = {"openaq", "sensor_community", "open_meteo_air", "aqicn"}   # measured or modelled PM2.5: never store future hours


def run_ingest(days: int = 7, log=print) -> dict:
    """One full pass. Returns the monitor report so callers can act on `ok` and `problems`."""
    Base.metadata.create_all(bind=engine)
    now = utc_now().replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(days=min(days, 7))
    end = now + timedelta(hours=48)   # Open-Meteo and MET Norway also return forecast hours
    with SessionLocal() as db:
        places = db.scalars(select(Place).order_by(Place.id)).all()
        if not places:
            log("no places yet: run python scripts/load_presets.py first")
        for place in places:
            for source in PLACE_SOURCES.get(place.kind, []):
                info = SOURCES[source]
                if not is_configured(info):
                    log(f"[skip] {place.name} / {source}: set {info.needs_key} in .env")
                    continue
                sensor_id = DISTRICT_SENSORS.get(place.name) if source == "openaq" else None
                if source == "openaq" and sensor_id is None:
                    log(f"[skip] {place.name} / openaq: no sensor chosen")
                    continue
                try:
                    result = ingest.fetch_source(source, place, start, end, sensor_id)
                except Exception as e:
                    log(f"[fail] {place.name} / {source}: {type(e).__name__}: {e}")
                    ingest.record_run(db, source, place.name, ok=False, error=f"{type(e).__name__}: {e}")
                    continue
                if not result.obs:
                    hint = " (check the sensor: scripts/check_sensors.py)" if source == "openaq" else ""
                    log(f"[empty] {place.name} / {source}: no values for this window{hint}")
                    ingest.record_run(db, source, place.name, ok=False, error="provider returned no values for this window")
                    continue
                air_end = min(end, now) if source in AIR_SOURCES else end
                added, already, outside = ingest.store_observations(db, place, source, result, start, air_end)
                ingest.record_run(db, source, place.name, ok=True, stored=added)
                log(f"[ok]   {place.name} / {source}: new={added} already_stored={already} outside_window={outside}")
        r = sync_districts(db)
        log(f"[sync] districts: {r['districts']}, new PM2.5 readings: {r['readings']}, new weather hours: {r['weather']}")
        report = build_report(db)
    log("Monitor: " + ("OK" if report["ok"] else f"NEEDS ATTENTION ({len(report['problems'])} problem(s))"))
    for p in report["problems"]:
        log(f"  - {p}")
    return report
