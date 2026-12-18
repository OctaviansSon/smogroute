"""Asks OpenAQ about each district's sensor: does it exist, what does it measure, and when did it last report?

Usage (inside the container, or on the host with OPENAQ_API_KEY in the environment):
    python scripts/check_sensors.py              # every sensor in app/data/almaty_presets.json
    python scripts/check_sensors.py 8967245      # one sensor id

Reading the output:
  * "not found" or HTTP 401/403 -> the id is wrong or the key is missing/invalid
  * last report older than a few days -> the sensor is offline; choose another one (find_openaq_sensors.py)
  * parameter is not pm25 -> the sensor measures something else
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import json

import httpx

from app.config import settings

PRESET = Path(__file__).resolve().parent.parent / "app" / "data" / "almaty_presets.json"
URL = "https://api.openaq.org/v3/sensors/{id}"


def summarize(sensor_id: int, payload: dict) -> dict:
    """Pull the fields that matter out of an OpenAQ v3 sensor response."""
    results = payload.get("results") or []
    if not results:
        return {"sensor_id": sensor_id, "problem": "not found: check the id"}
    s = results[0]
    param = (s.get("parameter") or {}).get("name")
    last = ((s.get("datetimeLast") or {}).get("utc"))
    first = ((s.get("datetimeFirst") or {}).get("utc"))
    problem = None
    if param != "pm25":
        problem = f"measures {param}, not pm25"
    elif not last:
        problem = "no data reported at all"
    return {"sensor_id": sensor_id, "name": s.get("name"), "parameter": param,
            "first": first, "last": last, "problem": problem}


def check(sensor_id: int, key: str) -> dict:
    try:
        r = httpx.get(URL.format(id=sensor_id), headers={"X-API-Key": key}, timeout=20)
    except httpx.HTTPError as e:
        return {"sensor_id": sensor_id, "problem": f"network error: {e}"}
    if r.status_code in (401, 403):
        return {"sensor_id": sensor_id, "problem": f"HTTP {r.status_code}: OPENAQ_API_KEY missing or invalid"}
    if r.status_code != 200:
        return {"sensor_id": sensor_id, "problem": f"HTTP {r.status_code}"}
    return summarize(sensor_id, r.json())


def main() -> None:
    if not settings.openaq_api_key:
        print("OPENAQ_API_KEY is not set in .env")
        sys.exit(2)
    if len(sys.argv) > 1:
        ids = [int(x) for x in sys.argv[1:]]
        names = {}
    else:
        districts = json.loads(PRESET.read_text(encoding="utf-8"))["districts"]
        ids = [d["openaq_sensor_id"] for d in districts if d.get("openaq_sensor_id")]
        names = {d["openaq_sensor_id"]: d["name"] for d in districts if d.get("openaq_sensor_id")}
    bad = 0
    for sid in ids:
        info = check(sid, settings.openaq_api_key)
        label = names.get(sid, "")
        if info.get("problem"):
            bad += 1
            print(f"[problem] {sid} {label}: {info['problem']}")
        else:
            print(f"[ok]      {sid} {label}: {info['name']} | {info['parameter']} | "
                  f"first {info['first']} | last {info['last']}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
