from datetime import datetime, timedelta

from app.database import SessionLocal
from app.models import District, Reading, WeatherObs
from scripts.purge_synthetic import purge


def _seed():
    with SessionLocal() as db:
        fake = District(name="Almaly (synthetic)", lat=43.2, lon=76.9)
        real = District(name="Алмалинский (Almaly)", lat=43.2, lon=76.9)
        db.add_all([fake, real])
        db.flush()
        t = datetime(2026, 1, 1)
        db.add(Reading(district_id=fake.id, observed_at=t, pm25=10, source="synthetic"))
        db.add(WeatherObs(district_id=fake.id, observed_at=t, wind_speed=1, temperature=0))
        db.add(Reading(district_id=real.id, observed_at=t + timedelta(hours=1), pm25=12, source="openaq"))
        db.commit()
        return fake.id, real.id


def test_dry_run_changes_nothing():
    fake, _ = _seed()
    with SessionLocal() as db:
        r = purge(db, apply=False)
    assert r["districts"] == 1 and r["applied"] is False
    with SessionLocal() as db:
        assert db.get(District, fake) is not None


def test_apply_removes_synthetic_and_keeps_real_data():
    fake, real = _seed()
    with SessionLocal() as db:
        purge(db, apply=True)
    with SessionLocal() as db:
        assert db.get(District, fake) is None
        assert db.get(District, real) is not None
        assert db.query(Reading).filter(Reading.source == "synthetic").count() == 0
        assert db.query(Reading).filter(Reading.district_id == real).count() == 1
