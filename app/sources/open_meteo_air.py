"""Open-Meteo Air Quality API: hourly PM2.5 from the CAMS model (free, no key, up to 92 days of history).

This is model output on an ~11 km grid, not a station measurement. Attribution is required:
"Copernicus Atmosphere Monitoring Service (CAMS) via Open-Meteo". Docs: open-meteo.com/en/docs/air-quality-api
"""
from datetime import date, datetime

import httpx

from app.sources.base import AIR_VARS, Obs, ParseResult

NAME = "open_meteo_air"
URL = "https://air-quality-api.open-meteo.com/v1/air-quality"


def request_params(lat: float, lon: float, start: date, end: date) -> dict:
    return {"latitude": lat, "longitude": lon, "hourly": "pm2_5", "timezone": "UTC",
            "start_date": start.isoformat(), "end_date": end.isoformat()}


def parse(payload: dict) -> ParseResult:
    hourly = payload.get("hourly") or {}
    times = hourly.get("time") or []
    values = hourly.get("pm2_5") or []
    out = ParseResult()
    for t, v in zip(times, values):
        if v is not None:
            out.obs.append(Obs("pm25", datetime.fromisoformat(t), float(v), AIR_VARS["pm25"]))
    return out


def fetch(lat: float, lon: float, start: date, end: date, timeout: float = 20) -> ParseResult:
    r = httpx.get(URL, params=request_params(lat, lon, start, end), timeout=timeout)
    r.raise_for_status()
    return parse(r.json())
