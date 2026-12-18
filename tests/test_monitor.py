"""Monitoring: what the report flags, and how the OpenAQ sensor check reads a response."""
from datetime import timedelta

from app.database import SessionLocal
from app.ingest import record_run
from app.models import District, Reading, WeatherObs
from app.monitor import build_report, district_report
from app.timeutil import utc_now
from scripts.check_sensors import summarize


def _hour_now() -> object:
    return utc_now().replace(minute=0, second=0, microsecond=0)


def _district(hours_back: int, name: str = "Mon district") -> int:
    """A district with `hours_back` hourly PM2.5 and weather values ending now."""
    with SessionLocal() as db:
        d = District(name=name, lat=43.2, lon=76.9)
        db.add(d)
        db.flush()
        end = _hour_now()
        for i in range(hours_back):
            ts = end - timedelta(hours=hours_back - 1 - i)
            db.add(Reading(district_id=d.id, observed_at=ts, pm25=20.0 + i % 5, source="openaq"))
            db.add(WeatherObs(district_id=d.id, observed_at=ts, wind_speed=2.0, temperature=-3.0))
        db.commit()
        return d.id


def test_empty_database_needs_attention():
    report = build_report(_session())
    assert report["ok"] is False
    assert any("no districts loaded" in p for p in report["problems"])


def test_district_without_pm25_is_flagged_with_the_sensor_hint():
    _district(0, "No sensor")
    d = district_report(_session())[0]
    assert d["pm25_hours"] == 0
    assert any("no PM2.5 data" in p and "check_sensors" in p for p in d["problems"])


def test_district_with_enough_fresh_history_has_no_forecast_problem():
    _district(80, "Good")
    d = district_report(_session())[0]
    assert d["ready_for_horizon"]["12"] is True
    assert d["problems"] == []


def test_stale_pm25_is_flagged():
    with SessionLocal() as db:
        d = District(name="Old", lat=43.2, lon=76.9)
        db.add(d)
        db.flush()
        old = _hour_now() - timedelta(hours=20)
        for i in range(80):
            ts = old - timedelta(hours=79 - i)
            db.add(Reading(district_id=d.id, observed_at=ts, pm25=20.0, source="openaq"))
            db.add(WeatherObs(district_id=d.id, observed_at=ts, wind_speed=2.0, temperature=-3.0))
        db.commit()
    d = district_report(_session())[0]
    assert any("PM2.5 is" in p and "h old" in p for p in d["problems"])


def test_failed_source_appears_in_problems(monkeypatch):
    import app.monitor as monitor
    monkeypatch.setattr(monitor, "is_configured", lambda info: True)   # without a key the state is "no_key", not "error"
    with SessionLocal() as db:
        record_run(db, "openaq", "Almaly", ok=False, error="provider returned no values for this window")
    report = build_report(_session())
    assert any(p.startswith("source openaq:") for p in report["problems"])


def test_monitor_endpoint_returns_the_same_report(client):
    _district(80, "Endpoint")
    r = client.get("/monitor")
    assert r.status_code == 200
    body = r.json()
    assert {"ok", "problems", "sources", "districts"} <= body.keys()
    assert body["districts"][0]["name"] == "Endpoint"


def test_summarize_reads_openaq_v3_sensor_response():
    payload = {"results": [{"id": 1, "name": "Almaly station", "parameter": {"name": "pm25"},
                            "datetimeFirst": {"utc": "2026-01-01T00:00:00Z"},
                            "datetimeLast": {"utc": "2026-12-18T08:00:00Z"}}]}
    s = summarize(1, payload)
    assert s["problem"] is None and s["parameter"] == "pm25"
    assert s["last"] == "2026-12-18T08:00:00Z"


def test_summarize_flags_missing_sensor_and_wrong_parameter():
    assert "not found" in summarize(9, {"results": []})["problem"]
    wrong = {"results": [{"parameter": {"name": "no2"}, "datetimeLast": {"utc": "x"}}]}
    assert "measures no2" in summarize(9, wrong)["problem"]


def _session():
    return SessionLocal()
