from datetime import datetime

import pytest

from app.sources.base import Obs, ParseResult

START = "2026-03-01T06:00:00"
END = "2026-03-01T08:00:00"


def _fake_fetch(name, place, start, end, sensor_id=None):
    """Replaces the network. Three weather sources with known values; open_meteo at 1000 m, met_no at 2500 m."""
    hours = [datetime(2026, 3, 1, h) for h in (6, 7, 8)]
    if name == "open_meteo":
        return ParseResult([Obs("temperature_c", t, 1.0, "°C") for t in hours] +
                           [Obs("wind_ms", t, 3.0, "m/s") for t in hours], model_elevation_m=1000.0)
    if name == "met_no":
        return ParseResult([Obs("temperature_c", t, -4.0, "°C") for t in hours] +
                           [Obs("wind_ms", t, 3.4, "m/s") for t in hours], model_elevation_m=2510.0)
    if name == "openweathermap":
        return ParseResult([Obs("temperature_c", t, -3.8, "°C") for t in hours] +
                           [Obs("wind_ms", t, 9.0, "m/s") for t in hours], model_elevation_m=None)
    raise AssertionError(name)


@pytest.fixture
def trail(client, monkeypatch):
    import app.ingest as ingest
    import app.routers.places as m
    monkeypatch.setattr(ingest, "fetch_source", _fake_fetch)
    monkeypatch.setattr(m, "is_configured", lambda info: True)
    pid = client.post("/places", json={"name": "Kok-Zhailau", "lat": 43.09, "lon": 76.98, "elevation_m": 2500}).json()["id"]
    for src in ("open_meteo", "met_no", "openweathermap"):
        r = client.post(f"/places/{pid}/ingest", params={"source": src, "start": START, "end": END})
        assert r.status_code == 200, r.text
    return pid


def test_sources_listing(client):
    names = {s["name"] for s in client.get("/sources").json()}
    assert {"open_meteo", "met_no", "openweathermap", "openaq", "aqicn"} <= names


def test_ingest_stores_and_skips_duplicates(client, trail):
    again = client.post(f"/places/{trail}/ingest", params={"source": "met_no", "start": START, "end": END}).json()
    assert again["stored"] == 0 and again["skipped_duplicates"] > 0


def test_unknown_source_and_missing_key(client, monkeypatch):
    pid = client.post("/places", json={"name": "P1", "lat": 43, "lon": 77}).json()["id"]
    assert client.post(f"/places/{pid}/ingest", params={"source": "nope"}).status_code == 422
    import app.routers.places as m
    monkeypatch.setattr(m, "is_configured", lambda info: False)
    assert client.post(f"/places/{pid}/ingest", params={"source": "openweathermap"}).status_code == 422


def test_reconcile_adjusts_temperature_to_trail_elevation(client, trail):
    r = client.get(f"/places/{trail}/reconcile",
                   params={"variable": "temperature_c", "start": START, "end": END, "reference": "open_meteo"}).json()
    assert r["elevation_adjusted_to_m"] == 2500
    row = r["rows"][0]
    # open_meteo: 1.0 at 1000 m -> 1.0 - 0.0065*1500 = -8.75 at 2500 m
    assert row["values"]["open_meteo"] == pytest.approx(-8.75, abs=0.01)
    assert row["reference_used"] == "open_meteo"


def test_reconcile_flags_unknown_reference(client, trail):
    r = client.get(f"/places/{trail}/reconcile",
                   params={"variable": "wind_ms", "start": START, "end": END, "reference": "aqicn"}).json()
    assert r["rows"][0]["flag"] == "reference_missing_this_hour"


def test_hiking_endpoint_shape_and_score(client, trail):
    h = client.get(f"/places/{trail}/hiking", params={"start": START, "end": END}).json()
    assert h["elevation_m"] == 2500 and len(h["hours"]) == 3
    first = h["hours"][0]
    assert {"temperature_c", "wind_ms", "score", "verdict", "reasons", "freezing_level_m_est"} <= set(first)
    assert first["verdict"] in {"good", "marginal", "poor"}
    assert "open_meteo" in h["sources_checked"]["temperature_c"]["per_source"]


def test_reconcile_without_data_is_404(client):
    pid = client.post("/places", json={"name": "Empty", "lat": 43, "lon": 77}).json()["id"]
    assert client.get(f"/places/{pid}/reconcile",
                      params={"variable": "wind_ms", "start": START, "end": END}).status_code == 404


def test_pm25_uses_the_same_reconciliation_for_air_sources(client, monkeypatch):
    """SmogRoute air quality goes through exactly the same ingest and reconcile path as the mountain weather."""
    import app.ingest as ingest
    import app.routers.places as m
    t = datetime(2026, 1, 10, 14)

    def fake(name, place, start, end, sensor_id=None):
        values = {"openaq": 88.0, "aqicn": 120.0}
        return ParseResult([Obs("pm25", t, values[name], "µg/m³")])

    monkeypatch.setattr(ingest, "fetch_source", fake)
    monkeypatch.setattr(m, "is_configured", lambda info: True)
    pid = client.post("/places", json={"name": "Bostandyk", "lat": 43.22, "lon": 76.95, "kind": "district"}).json()["id"]
    window = {"start": "2026-01-10T00:00:00", "end": "2026-01-10T23:00:00"}   # explicit window; the default is now 7 days
    assert client.post(f"/places/{pid}/ingest", params={"source": "openaq", "sensor_id": 1, **window}).json()["stored"] == 1
    assert client.post(f"/places/{pid}/ingest", params={"source": "aqicn", **window}).json()["stored"] == 1
    r = client.get(f"/places/{pid}/reconcile", params={"variable": "pm25", "start": "2026-01-10T00:00:00",
                                                       "end": "2026-01-10T23:00:00", "reference": "openaq"}).json()
    assert r["elevation_adjusted_to_m"] is None           # districts are not elevation-adjusted
    assert r["rows"][0]["diff_vs_reference"]["aqicn"] == 32.0
