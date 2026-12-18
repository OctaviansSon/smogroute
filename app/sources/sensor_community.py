"""Sensor.Community: open air-quality network of citizen sensors. No key; open data (ODbL), attribution required.

Current snapshot of all sensors within a radius of a point, via the public filter endpoint:
    https://data.sensor.community/airrohr/v1/filter/area=LAT,LON,RADIUS_KM
PM2.5 is value_type "P2" (PM10 is "P1"). Each run gives one value per hour: the median of all sensors in the radius.
The `area=` syntax follows the public API description and is NOT checked against a live response here.
History builds up only as the job runs hourly, like AQICN.
"""
from datetime import datetime
from statistics import median

import httpx

from app.sources.base import AIR_VARS, Obs, ParseResult

NAME = "sensor_community"
URL = "https://data.sensor.community/airrohr/v1/filter/"
RADIUS_KM = 5.0
MIN_SENSORS = 2     # one sensor can be wrong; a median of one is just that sensor


def parse(samples: list[dict]) -> ParseResult:
    by_hour: dict[datetime, list[float]] = {}
    for s in samples:
        ts = s.get("timestamp")
        if not ts:
            continue
        t = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").replace(minute=0, second=0, microsecond=0)
        for v in s.get("sensordatavalues") or []:
            if v.get("value_type") == "P2" and v.get("value") not in (None, ""):
                by_hour.setdefault(t, []).append(float(v["value"]))
    out = ParseResult()
    for t, vals in sorted(by_hour.items()):
        if len(vals) >= MIN_SENSORS:
            out.obs.append(Obs("pm25", t, float(median(vals)), AIR_VARS["pm25"]))
    return out


def fetch(lat: float, lon: float, timeout: float = 20) -> ParseResult:
    r = httpx.get(URL, params={"area": f"{lat},{lon},{RADIUS_KM}"}, timeout=timeout)
    r.raise_for_status()
    return parse(r.json())
