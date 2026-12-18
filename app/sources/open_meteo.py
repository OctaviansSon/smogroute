"""Open-Meteo forecast API (free, no key). Hourly, UTC. Docs: open-meteo.com/en/docs"""
from datetime import date, datetime

import httpx

from app.sources.base import WEATHER_VARS, Obs, ParseResult

NAME = "open_meteo"
URL = "https://api.open-meteo.com/v1/forecast"
HOURLY = [
    ("temperature_2m", "temperature_c"),
    ("wind_speed_10m", "wind_ms"),
    ("wind_gusts_10m", "gust_ms"),
    ("precipitation", "precip_mm"),
    ("precipitation_probability", "precip_prob_pct"),
    ("cloud_cover", "cloud_pct"),
]


def request_params(lat: float, lon: float, start: date, end: date) -> dict:
    return {
        "latitude": lat, "longitude": lon,
        "hourly": ",".join(src for src, _ in HOURLY),
        "wind_speed_unit": "ms", "timezone": "UTC",
        "start_date": start.isoformat(), "end_date": end.isoformat(),
    }


def parse(payload: dict) -> ParseResult:
    hourly = payload["hourly"]
    times = [datetime.fromisoformat(t) for t in hourly["time"]]
    out = ParseResult(model_elevation_m=payload.get("elevation"))
    for src, var in HOURLY:
        for t, v in zip(times, hourly.get(src, [])):
            if v is not None:
                out.obs.append(Obs(var, t, float(v), WEATHER_VARS[var]))
    return out


def fetch(lat: float, lon: float, start: date, end: date, timeout: float = 15) -> ParseResult:
    r = httpx.get(URL, params=request_params(lat, lon, start, end), timeout=timeout)
    r.raise_for_status()
    return parse(r.json())
