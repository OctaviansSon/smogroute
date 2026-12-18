from datetime import datetime

from app.sources.base import Obs, ParseResult
from scripts.hiking_report import format_table


def test_format_table_has_header_and_one_line_per_hour():
    hours = [{"observed_at": "2026-03-01T06:00:00", "temperature_c": -8.7, "wind_ms": 3.0, "gust_ms": 6.0,
              "precip_mm": 0.0, "precip_prob_pct": 10, "score": 100, "verdict": "good", "reasons": []}]
    out = format_table(hours).splitlines()
    assert out[0].startswith("time (UTC)") and len(out) == 3
    assert "2026-03-01T06:00" in out[2] and out[2].endswith("-")


def test_ingest_all_store_skips_duplicates(client):
    from app.database import SessionLocal
    from app.models import Place
    from app.ingest import store_observations as store
    with SessionLocal() as db:
        p = Place(name="T", lat=43, lon=77, elevation_m=2000, kind="trail")
        db.add(p)
        db.commit()
        t = datetime(2026, 3, 1, 6)
        res = ParseResult([Obs("temperature_c", t, -2.0, "°C")], model_elevation_m=1000.0)
        assert store(db, p, "open_meteo", res, t, t) == (1, 0, 0)
        assert store(db, p, "open_meteo", res, t, t) == (0, 1, 0)   # second run: already stored
