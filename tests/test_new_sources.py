"""Yandex parser uses the documented shape (not a captured response). Kazhydromet is a CSV import."""
from datetime import datetime

import pytest

from app.sources import yandex_weather
from app.sources.kazhydromet import parse_csv
from app.sources.registry import SOURCES


def test_yandex_parse_documented_shape():
    payload = {"forecasts": [{"hours": [{"hour_ts": 1797576000, "temp": -9, "wind_speed": 4.5, "wind_gust": 8.0,
                                         "prec_mm": 0.2, "prec_prob": 40, "cloudness": 0.75}]}]}
    r = yandex_weather.parse(payload)
    by = {o.variable: o.value for o in r.obs}
    assert by["temperature_c"] == -9.0 and by["cloud_pct"] == pytest.approx(75.0)
    assert r.obs[0].observed_at == datetime.utcfromtimestamp(1797576000)


def test_kazhydromet_csv_import_and_validation():
    r = parse_csv("observed_at,temperature_c,wind_ms\n2026-12-18T06:00:00,-12.5,3.0\n2026-12-18T07:00:00,,4.0\n")
    values = [(o.variable, o.value) for o in r.obs]
    assert ("temperature_c", -12.5) in values and ("wind_ms", 4.0) in values
    assert len(r.obs) == 3                      # empty cell skipped
    with pytest.raises(ValueError):
        parse_csv("time,temperature_c\n2026-12-18T06:00:00,1\n")
    with pytest.raises(ValueError):
        parse_csv("observed_at,humidity\n2026-12-18T06:00:00,80\n")


def test_registry_lists_new_sources_with_links():
    assert SOURCES["yandex_weather"].needs_key == "YANDEX_WEATHER_KEY"
    assert SOURCES["kazhydromet"].needs_key is None
    assert all(SOURCES[n].homepage.startswith("https://") for n in ("yandex_weather", "kazhydromet"))


def test_kazhydromet_endpoint_stores_values(client):
    pid = client.post("/places", json={"name": "Kazh test", "lat": 43.2, "lon": 76.9, "elevation_m": 1000}).json()["id"]
    csv_text = "observed_at,temperature_c\n2026-12-18T06:00:00,-3.0\n"
    r = client.post(f"/places/{pid}/import-kazhydromet", content=csv_text, headers={"Content-Type": "text/csv"})
    assert r.status_code == 201 and r.json()["stored"] == 1
    again = client.post(f"/places/{pid}/import-kazhydromet", content=csv_text, headers={"Content-Type": "text/csv"}).json()
    assert again["skipped_duplicates"] == 1
    bad = client.post(f"/places/{pid}/import-kazhydromet", content="x,y\n1,2\n", headers={"Content-Type": "text/csv"})
    assert bad.status_code == 422
