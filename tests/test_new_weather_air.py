"""New sources, parsed from the response shapes in each provider's documentation (not from live responses)."""
from datetime import datetime

import pytest

from app.sources import google_weather, sensor_community, yandex_weather
from app.sources.registry import SOURCES


def test_yandex_query_and_parse_documented_shape():
    q = yandex_weather.build_query(43.2, 76.9, days=2)
    assert "weatherByPoint(request: {lat: 43.2, lon: 76.9})" in q and "days(limit: 2)" in q
    payload = {"data": {"weatherByPoint": {"forecast": {"days": [{"hours": [
        {"time": "2026-12-18T09:00:00+05:00", "temperature": -9, "windSpeed": 4.5},
        {"time": "2026-12-18T10:00:00+05:00", "temperature": -8, "windSpeed": 3.0}]}]}}}}
    r = yandex_weather.parse(payload)
    temps = {o.observed_at: o.value for o in r.obs if o.variable == "temperature_c"}
    assert temps[datetime(2026, 12, 18, 4)] == -9.0       # 09:00 at +05:00 is 04:00 UTC
    assert any(o.variable == "wind_ms" and o.value == 4.5 for o in r.obs)


def test_yandex_graphql_error_is_raised_by_fetch(monkeypatch):
    class R:
        def raise_for_status(self): pass
        def json(self): return {"errors": [{"message": "bad key"}]}
    monkeypatch.setattr(yandex_weather.httpx, "post", lambda *a, **k: R())
    with pytest.raises(ValueError, match="bad key"):
        yandex_weather.fetch(43.2, 76.9, "k")


def test_google_parse_documented_shape_and_units():
    payload = {"forecastHours": [{
        "interval": {"startTime": "2025-02-07T02:00:00Z", "endTime": "2025-02-07T03:00:00Z"},
        "temperature": {"degrees": 14.1, "unit": "CELSIUS"},
        "wind": {"direction": {"degrees": 335}, "speed": {"value": 36, "unit": "KILOMETERS_PER_HOUR"},
                 "gust": {"value": 7.2, "unit": "METERS_PER_SECOND"}},
        "precipitation": {"probability": {"percent": 20}, "qpf": {"quantity": 0.4, "unit": "MILLIMETERS"}},
    }]}
    r = google_weather.parse(payload)
    by = {o.variable: o.value for o in r.obs}
    assert by["temperature_c"] == 14.1
    assert by["wind_ms"] == pytest.approx(10.0)            # 36 km/h = 10 m/s
    assert by["gust_ms"] == 7.2
    assert by["precip_prob_pct"] == 20 and by["precip_mm"] == 0.4
    assert r.obs[0].observed_at == datetime(2025, 2, 7, 2)


def test_google_follows_pages(monkeypatch):
    pages = [
        {"forecastHours": [{"interval": {"startTime": "2026-12-18T00:00:00Z"}, "temperature": {"degrees": 1}}],
         "nextPageToken": "T2"},
        {"forecastHours": [{"interval": {"startTime": "2026-12-18T01:00:00Z"}, "temperature": {"degrees": 2}}]},
    ]
    seen = []
    class R:
        def __init__(self, body): self._b = body
        def raise_for_status(self): pass
        def json(self): return self._b
    def fake_get(url, params, timeout):
        seen.append(params.get("pageToken"))
        return R(pages[len(seen) - 1])
    monkeypatch.setattr(google_weather.httpx, "get", fake_get)
    r = google_weather.fetch(43.2, 76.9, "k")
    assert seen == [None, "T2"] and len(r.obs) == 2


def test_sensor_community_median_per_hour_and_min_sensors():
    samples = [
        {"timestamp": "2026-12-18 09:05:00", "sensordatavalues": [{"value": "10.0", "value_type": "P2"},
                                                                  {"value": "30.0", "value_type": "P1"}]},
        {"timestamp": "2026-12-18 09:10:00", "sensordatavalues": [{"value": "20.0", "value_type": "P2"}]},
        {"timestamp": "2026-12-18 09:20:00", "sensordatavalues": [{"value": "40.0", "value_type": "P2"}]},
        {"timestamp": "2026-12-18 10:00:00", "sensordatavalues": [{"value": "50.0", "value_type": "P2"}]},  # lone sensor
    ]
    r = sensor_community.parse(samples)
    assert [(o.observed_at, o.value) for o in r.obs] == [(datetime(2026, 12, 18, 9), 20.0)]


def test_new_sources_are_registered_with_keys_where_needed():
    assert SOURCES["google_weather"].needs_key == "GOOGLE_WEATHER_KEY"
    assert SOURCES["yandex_weather"].needs_key == "YANDEX_WEATHER_KEY"
    assert SOURCES["sensor_community"].needs_key is None and SOURCES["sensor_community"].kind == "air"
