"""The air-quality forecast needs enough PM2.5 and weather history. These tests pin the thresholds and the messages."""
from datetime import datetime, timedelta

import numpy as np

from app.database import SessionLocal
from app.forecast import MIN_HISTORY, Series, aligned_hours, advise
from app.models import District, Reading, WeatherObs


def _district_with_hours(hours: int, name: str = "Test district") -> int:
    with SessionLocal() as db:
        d = District(name=name, lat=43.2, lon=76.9)
        db.add(d)
        db.flush()
        t0 = datetime(2026, 12, 14, 0)
        for i in range(hours):
            ts = t0 + timedelta(hours=i)
            db.add(Reading(district_id=d.id, observed_at=ts, pm25=20 + (i % 6), source="openaq"))
            db.add(WeatherObs(district_id=d.id, observed_at=ts, wind_speed=2.0, temperature=-3.0))
        db.commit()
        return d.id


def test_two_days_of_history_is_not_enough_for_twelve_hours(client):
    did = _district_with_hours(48)
    r = client.get(f"/advice/{did}", params={"profile": "child", "hours": 12})
    assert r.status_code == 422
    assert "need 60 aligned hours for +12 h" in r.json()["detail"]


def test_three_days_of_history_gives_advice(client):
    did = _district_with_hours(80)
    r = client.get(f"/advice/{did}", params={"profile": "child", "hours": 12})
    assert r.status_code == 200
    assert r.json()["verdict"] in {"go_now", "wait", "avoid"}
    assert len(r.json()["steps"]) == 12


def test_coverage_reports_what_is_missing(client):
    did = _district_with_hours(50)
    c = client.get(f"/coverage/{did}").json()
    assert c["pm25_hours"] == 50 and c["weather_hours"] == 50
    assert c["ready_for_horizon"]["1"] is True
    assert c["ready_for_horizon"]["24"] is False
    assert c["needed_hours_for_horizon"]["24"] == MIN_HISTORY + 24


def test_coverage_for_district_without_readings(client):
    did = _district_with_hours(0)
    c = client.get(f"/coverage/{did}").json()
    assert c["pm25_hours"] == 0 and c["ready_for_horizon"] == {}
    assert "need at least two readings" in c["problem"]


def test_coverage_unknown_district_is_404(client):
    assert client.get("/coverage/999").status_code == 404


def test_aligned_hours_drops_hours_without_weather():
    n = 70
    wind = np.full(n, 2.0)
    wind[10] = np.nan
    s = Series(hours=np.arange(n) % 24, pm25=np.full(n, 20.0), wind=wind)
    assert aligned_hours(s, 1) == n - 1 - 1
    assert aligned_hours(s, 6) == n - 6 - 1


def test_advise_fails_early_with_the_longest_horizon_in_the_message():
    n = 50
    s = Series(hours=np.arange(n) % 24, pm25=np.full(n, 20.0), wind=np.full(n, 2.0))
    try:
        advise(s, "general", 12)
    except ValueError as e:
        assert str(e) == "need 60 aligned hours for +12 h, have 38"
    else:
        raise AssertionError("expected ValueError")
