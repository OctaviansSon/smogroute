from datetime import datetime, timedelta, timezone



def _district(client, name="Almaly"):
    return client.post("/districts", json={"name": name, "lat": 43.25, "lon": 76.93}).json()["id"]


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_district_crud(client):
    did = _district(client)
    assert client.get(f"/districts/{did}").json()["name"] == "Almaly"
    assert client.put(f"/districts/{did}", json={"name": "Almaly", "lat": 43.3, "lon": 76.9}).json()["lat"] == 43.3
    assert client.post("/districts", json={"name": "Almaly", "lat": 1, "lon": 1}).status_code == 409
    assert len(client.get("/districts").json()) == 1
    assert client.delete(f"/districts/{did}").status_code == 204
    assert client.get(f"/districts/{did}").status_code == 404


def test_reading_crud_and_rules(client):
    did = _district(client)
    body = {"district_id": did, "observed_at": "2026-01-10T12:00:00", "pm25": 40.5}
    r = client.post("/readings", json=body)
    assert r.status_code == 201
    rid = r.json()["id"]
    assert client.post("/readings", json=body).status_code == 409                       # one per hour
    assert client.post("/readings", json={**body, "district_id": 999, "observed_at": "2026-01-10T13:00:00"}).status_code == 422
    assert client.post("/readings", json={**body, "pm25": -1, "observed_at": "2026-01-10T14:00:00"}).status_code == 422
    assert client.get(f"/readings/{rid}").json()["pm25"] == 40.5
    assert client.put(f"/readings/{rid}", json={"pm25": 12.0}).json()["pm25"] == 12.0
    assert client.get("/readings", params={"district_id": did}).json()[0]["id"] == rid
    assert client.delete(f"/readings/{rid}").status_code == 204
    assert client.get(f"/readings/{rid}").status_code == 404


def test_timezone_is_normalised_to_utc(client):
    did = _district(client)
    client.post("/readings", json={"district_id": did, "observed_at": "2026-01-10T18:00:00+06:00", "pm25": 20})
    stored = client.get("/readings", params={"district_id": did}).json()[0]
    assert stored["observed_at"].startswith("2026-01-10T12:00:00")


def test_weather_crud(client):
    did = _district(client)
    body = {"district_id": did, "observed_at": "2026-01-10T12:00:00", "wind_speed": 1.2, "temperature": -8.5}
    w = client.post("/weather", json=body)
    assert w.status_code == 201
    wid = w.json()["id"]
    assert client.post("/weather", json=body).status_code == 409
    assert client.put(f"/weather/{wid}", json={"wind_speed": 3.0}).json()["wind_speed"] == 3.0
    assert client.delete(f"/weather/{wid}").status_code == 204


def _fill_history(client, did, hours=120):
    """Deterministic daily cycle: higher PM2.5 at night, calm wind at night."""
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for i in range(hours):
        t = start + timedelta(hours=i)
        night = 1 if t.hour >= 20 or t.hour <= 6 else 0
        client.post("/readings", json={"district_id": did, "observed_at": t.isoformat(), "pm25": 20 + 30 * night + (i % 3)})
        client.post("/weather", json={"district_id": did, "observed_at": t.isoformat(),
                                      "wind_speed": 0.8 if night else 3.0, "temperature": -5.0})
    return start + timedelta(hours=hours - 1)


def test_forecast_and_advice(client):
    did = _district(client)
    _fill_history(client, did)
    f = client.get(f"/forecast/{did}", params={"horizon": 3}).json()
    assert len(f["forecast"]) == 3
    step = f["forecast"][0]
    assert step["lower80"] <= step["point"] <= step["upper80"]
    a = client.get(f"/advice/{did}", params={"profile": "child", "hours": 6}).json()
    assert a["verdict"] in {"go_now", "wait", "avoid"}
    assert len(a["steps"]) == 6 and "disclaimer" in a
    assert client.get(f"/advice/{did}", params={"profile": "pilot"}).status_code == 422


def test_evaluation_returns_three_maes(client):
    did = _district(client)
    _fill_history(client, did)
    e = client.get(f"/evaluation/{did}", params={"horizon": 6}).json()
    assert {"mae_persistence", "mae_climatology", "mae_model"} <= set(e)


def test_too_little_data_is_422(client):
    did = _district(client)
    client.post("/readings", json={"district_id": did, "observed_at": "2026-01-01T00:00:00", "pm25": 10})
    client.post("/readings", json={"district_id": did, "observed_at": "2026-01-01T01:00:00", "pm25": 11})
    assert client.get(f"/forecast/{did}").status_code == 422
