"""Parsers are tested on payloads written in each API's documented shape (hand-made, not captured live)."""
from datetime import datetime

from app.sources import aqicn, met_no, open_meteo, openaq, openweathermap


def test_open_meteo_parse_units_and_elevation():
    payload = {"elevation": 1012.0, "hourly": {
        "time": ["2026-03-01T06:00", "2026-03-01T07:00"],
        "temperature_2m": [-4.2, None], "wind_speed_10m": [3.1, 3.4], "wind_gusts_10m": [6.0, 7.5],
        "precipitation": [0.0, 0.4], "precipitation_probability": [10, 35], "cloud_cover": [80, 90]}}
    r = open_meteo.parse(payload)
    assert r.model_elevation_m == 1012.0
    temps = [o for o in r.obs if o.variable == "temperature_c"]
    assert len(temps) == 1 and temps[0].value == -4.2          # None is skipped, not stored as 0
    assert temps[0].observed_at == datetime(2026, 3, 1, 6, 0)
    assert {o.unit for o in r.obs if o.variable == "wind_ms"} == {"m/s"}


def test_met_no_parse_converts_to_utc_and_reads_altitude():
    payload = {"geometry": {"coordinates": [76.98, 43.09, 2510.0]}, "properties": {"timeseries": [
        {"time": "2026-03-01T12:00:00Z", "data": {
            "instant": {"details": {"air_temperature": -6.1, "wind_speed": 9.0, "wind_speed_of_gust": 13.5,
                                    "cloud_area_fraction": 70.0}},
            "next_1_hours": {"details": {"precipitation_amount": 0.6}}}}]}}
    r = met_no.parse(payload)
    assert r.model_elevation_m == 2510.0
    assert any(o.variable == "precip_mm" and o.value == 0.6 for o in r.obs)
    assert all(o.observed_at == datetime(2026, 3, 1, 12, 0) for o in r.obs)


def test_met_no_converts_non_utc_offset():
    payload = {"properties": {"timeseries": [{"time": "2026-03-01T18:00:00+06:00", "data": {
        "instant": {"details": {"air_temperature": 1.0}}}}]}}
    assert met_no.parse(payload).obs[0].observed_at == datetime(2026, 3, 1, 12, 0)


def test_openweathermap_parse_three_hourly():
    payload = {"list": [{"dt": 1772366400, "main": {"temp": -3.0}, "wind": {"speed": 4.0, "gust": 8.0},
                         "pop": 0.4, "clouds": {"all": 60}, "rain": {"3h": 1.2}}]}
    r = openweathermap.parse(payload)
    assert r.model_elevation_m is None
    assert {o.variable for o in r.obs} >= {"temperature_c", "wind_ms", "gust_ms", "precip_prob_pct", "precip_mm"}
    assert next(o.value for o in r.obs if o.variable == "precip_prob_pct") == 40.0


def test_openaq_parse_pm25():
    payload = {"results": [{"period": {"datetimeFrom": {"utc": "2026-01-10T14:00:00Z"}}, "value": 88.5},
                           {"period": {"datetimeFrom": {"utc": "2026-01-10T15:00:00Z"}}, "value": None}]}
    r = openaq.parse(payload)
    assert len(r.obs) == 1 and r.obs[0].variable == "pm25" and r.obs[0].value == 88.5


def test_aqicn_parse_current_pm25_and_error_status():
    ok = {"status": "ok", "data": {"time": {"iso": "2026-01-10T20:00:00+06:00"}, "iaqi": {"pm25": {"v": 120}}}}
    r = aqicn.parse(ok)
    assert r.obs[0].value == 120.0 and r.obs[0].observed_at == datetime(2026, 1, 10, 14, 0)
    import pytest
    with pytest.raises(ValueError, match="Invalid key"):
        aqicn.parse({"status": "error", "data": "Invalid key"})


def test_openaq_request_uses_v3_time_parameters(monkeypatch):
    """Regression: ignored parameter names made OpenAQ return the station's oldest hours, outside the window."""
    from datetime import datetime
    import httpx
    captured = {}

    class R:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"results": []}

    def fake_get(url, params=None, headers=None, timeout=None):
        captured.update(params or {})
        return R()

    monkeypatch.setattr(httpx, "get", fake_get)
    openaq.fetch(8967245, datetime(2026, 12, 15), datetime(2026, 12, 18), api_key="x")
    assert captured["datetime_from"].startswith("2026-12-15") and captured["datetime_to"].startswith("2026-12-18")
