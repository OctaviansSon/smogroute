"""OpenAQ v3 hourly PM2.5 for one sensor (needs OPENAQ_API_KEY). Times are UTC. Docs: docs.openaq.org"""
from datetime import datetime

import httpx

from app.sources.base import AIR_VARS, Obs, ParseResult

NAME = "openaq"


def parse(payload: dict) -> ParseResult:
    out = ParseResult()
    for r in payload.get("results", []):
        t = datetime.fromisoformat(r["period"]["datetimeFrom"]["utc"].replace("Z", "+00:00")).replace(tzinfo=None)
        if r.get("value") is not None:
            out.obs.append(Obs("pm25", t, float(r["value"]), AIR_VARS["pm25"]))
    return out


def fetch(sensor_id: int, start: datetime, end: datetime, api_key: str, timeout: float = 20) -> ParseResult:
    r = httpx.get(f"https://api.openaq.org/v3/sensors/{sensor_id}/hours",
                  # OpenAQ v3 expects datetime_from / datetime_to. Older names are sent too; an ignored name
                  # makes the API return the oldest 1000 hours of the station, which is outside the window.
                  params={"datetime_from": start.isoformat() + "Z", "datetime_to": end.isoformat() + "Z",
                          "date_from": start.isoformat() + "Z", "date_to": end.isoformat() + "Z",
                          "limit": 1000},
                  headers={"X-API-Key": api_key}, timeout=timeout)
    r.raise_for_status()
    return parse(r.json())
