from datetime import datetime, timedelta

from app.database import SessionLocal
from app.models import District, Observation, Place, Reading
from app.sources import open_meteo_air
from app.sources.registry import SOURCES
from app.sync import sync_districts
from scripts.ingest_all import PLACE_SOURCES


def test_parse_hourly_pm25_and_skip_nulls():
    payload = {"hourly": {"time": ["2026-12-18T00:00", "2026-12-18T01:00", "2026-12-18T02:00"],
                          "pm2_5": [21.5, None, 30.0]}}
    r = open_meteo_air.parse(payload)
    assert [(o.variable, o.observed_at.hour, o.value) for o in r.obs] == [("pm25", 0, 21.5), ("pm25", 2, 30.0)]


def test_request_params_ask_for_utc_pm25_only():
    from datetime import date
    p = open_meteo_air.request_params(43.2, 76.9, date(2026, 12, 11), date(2026, 12, 18))
    assert p["hourly"] == "pm2_5" and p["timezone"] == "UTC" and p["start_date"] == "2026-12-11"


def test_source_is_registered_free_and_attributed():
    info = SOURCES["open_meteo_air"]
    assert info.needs_key is None and info.kind == "air" and "CAMS" in info.title
    assert "open_meteo_air" in PLACE_SOURCES["district"]


def test_measured_pm25_wins_over_model_for_the_same_hour():
    t = datetime(2026, 12, 18, 3)
    with SessionLocal() as db:
        d = District(name="Prio", lat=43.2, lon=76.9)
        p = Place(name="Prio", lat=43.2, lon=76.9, elevation_m=0, kind="district")
        db.add_all([d, p])
        db.flush()
        db.add(Observation(place_id=p.id, source="open_meteo_air", variable="pm25", observed_at=t, value=50.0, unit="µg/m³"))
        db.add(Observation(place_id=p.id, source="openaq", variable="pm25", observed_at=t, value=20.0, unit="µg/m³"))
        db.add(Observation(place_id=p.id, source="open_meteo_air", variable="pm25", observed_at=t + timedelta(hours=1),
                           value=33.0, unit="µg/m³"))
        db.commit()
        sync_districts(db)
        rows = {r.observed_at: (r.pm25, r.source) for r in db.query(Reading).filter(Reading.district_id == d.id)}
    assert rows[t] == (20.0, "openaq")                       # measured wins
    assert rows[t + timedelta(hours=1)] == (33.0, "open_meteo_air")   # model fills the gap
