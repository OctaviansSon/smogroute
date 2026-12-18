from datetime import datetime, timedelta

from app.database import SessionLocal
from app.models import District, Observation, Place, Reading, WeatherObs
from app.sync import sync_districts


def test_district_observations_reach_forecast_tables(client):
    t0 = datetime(2026, 12, 18, 0)
    with SessionLocal() as db:
        d = District(name="Test district", lat=43.2, lon=76.9)
        p = Place(name="Test district", lat=43.2, lon=76.9, elevation_m=0, kind="district")
        db.add_all([d, p]); db.commit()
        for h in range(3):
            t = t0 + timedelta(hours=h)
            db.add(Observation(place_id=p.id, source="aqicn", variable="pm25", observed_at=t, value=40.0 + h, unit="µg/m³"))
            db.add(Observation(place_id=p.id, source="met_no", variable="wind_ms", observed_at=t, value=2.0, unit="m/s"))
            db.add(Observation(place_id=p.id, source="open_meteo", variable="wind_ms", observed_at=t, value=3.0, unit="m/s"))
            db.add(Observation(place_id=p.id, source="open_meteo", variable="temperature_c", observed_at=t, value=-5.0, unit="°C"))
        db.commit()
        r = sync_districts(db)
        assert r["readings"] == 3 and r["weather"] == 3
        assert db.query(Reading).count() == 3
        w = db.query(WeatherObs).order_by(WeatherObs.observed_at).first()
        assert w.wind_speed == 3.0            # open_meteo has priority over met_no
        assert sync_districts(db)["readings"] == 0   # idempotent
