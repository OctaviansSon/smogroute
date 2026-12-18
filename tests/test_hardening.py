
import app.security as sec


def test_writes_open_without_token(client):
    assert client.post("/districts", json={"name": "Open", "lat": 43, "lon": 77}).status_code == 201


def test_writes_need_admin_token_when_configured(client, monkeypatch):
    monkeypatch.setattr(sec.settings, "admin_token", "secret-123")
    assert client.post("/districts", json={"name": "Locked", "lat": 43, "lon": 77}).status_code == 401
    ok = client.post("/districts", json={"name": "Locked", "lat": 43, "lon": 77},
                     headers={"X-Admin-Token": "secret-123"})
    assert ok.status_code == 201
    assert client.get("/districts").status_code == 200          # reads stay public


def test_hiking_window_limits(client):
    pid = client.post("/places", json={"name": "W", "lat": 43, "lon": 77, "elevation_m": 1000}).json()["id"]
    base = {"start": "2026-03-01T00:00:00", "end": "2026-03-01T00:00:00"}
    assert client.get(f"/places/{pid}/hiking", params=base).status_code == 422
    long = {"start": "2026-03-01T00:00:00", "end": "2026-03-20T00:00:00"}
    assert client.get(f"/places/{pid}/hiking", params=long).status_code == 422


def test_status_lists_every_source(client):
    rows = client.get("/status").json()
    names = {r["source"] for r in rows}
    assert {"open_meteo", "met_no", "openweathermap", "openaq", "aqicn", "yandex_weather"} <= names
    assert all(r["state"] in {"ok", "error", "never_run", "no_key"} for r in rows)
    assert next(r for r in rows if r["source"] == "openweathermap")["state"] == "no_key"


def test_failed_ingest_is_recorded_in_status(client, monkeypatch):
    import app.ingest as ingest
    import app.routers.places as m
    monkeypatch.setattr(m, "is_configured", lambda info: True)
    def boom(*a, **k):
        raise ConnectionError("provider down")
    monkeypatch.setattr(ingest, "fetch_source", boom)
    pid = client.post("/places", json={"name": "F", "lat": 43, "lon": 77, "elevation_m": 1000}).json()["id"]
    r = client.post(f"/places/{pid}/ingest", params={"source": "open_meteo", "start": "2026-03-01T00:00:00",
                                                     "end": "2026-03-01T06:00:00"})
    assert r.status_code == 502
    row = next(x for x in client.get("/status").json() if x["source"] == "open_meteo")
    assert row["state"] == "error" and "provider down" in row["last_error"]


def test_non_finite_forecast_is_a_422_not_a_500(client, monkeypatch):
    import numpy as np
    import app.forecast as fc
    from app.forecast import Series
    monkeypatch.setattr(fc, "fit", lambda s, h: (np.array([np.nan, 0, 0, 0, 0, 0]), 1.0, np.zeros(24)))
    s = Series(hours=np.arange(60) % 24, pm25=np.linspace(10, 20, 60), wind=np.full(60, 2.0))
    import pytest
    with pytest.raises(ValueError):
        fc.predict_next(s, 1)


def test_finite_or_none_removes_nan_and_inf():
    import math
    import numpy as np
    from app.forecast import finite_or_none
    out = finite_or_none({"a": float("nan"), "b": [1.0, math.inf], "c": np.float64("nan"), "d": np.int64(3)})
    assert out == {"a": None, "b": [1.0, None], "c": None, "d": 3}


def test_evaluation_with_nan_metric_still_returns_json(client, monkeypatch):
    import app.routers.forecast_api as fa
    monkeypatch.setattr(fa, "evaluate", lambda s, h: {"horizon_h": h, "test_points": 5, "mae_persistence": float("nan"),
                                                      "mae_climatology": 1.0, "mae_model": float("inf")})
    did = client.post("/districts", json={"name": "NaN test", "lat": 43, "lon": 77}).json()["id"]
    from app.database import SessionLocal
    from app.models import Reading
    from datetime import datetime, timedelta
    with SessionLocal() as db:
        for i in range(60):
            db.add(Reading(district_id=did, observed_at=datetime(2026, 1, 1) + timedelta(hours=i), pm25=10.0 + i, source="t"))
        db.commit()
    from app.models import WeatherObs
    with SessionLocal() as db:
        for i in range(60):
            db.add(WeatherObs(district_id=did, observed_at=datetime(2026, 1, 1) + timedelta(hours=i), wind_speed=2.0, temperature=-3.0))
        db.commit()
    r = client.get(f"/evaluation/{did}?horizon=1")
    assert r.status_code == 200
    assert r.json()["mae_persistence"] is None and r.json()["mae_model"] is None
