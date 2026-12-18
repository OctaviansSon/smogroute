"""MET Norway Locationforecast 2.0 (free). Requires an identifying User-Agent. Times are UTC (ISO 8601 with Z).
Docs: api.met.no/weatherapi/locationforecast/2.0/documentation"""
from datetime import datetime, timezone

import httpx

from app.sources.base import WEATHER_VARS, Obs, ParseResult

NAME = "met_no"
URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
USER_AGENT = "SmogRoute-student-project/1.0 (github.com/example/smogroute)"
INSTANT = [
    ("air_temperature", "temperature_c"),
    ("wind_speed", "wind_ms"),
    ("wind_speed_of_gust", "gust_ms"),
    ("cloud_area_fraction", "cloud_pct"),
]


def parse(payload: dict) -> ParseResult:
    coords = payload.get("geometry", {}).get("coordinates", [None, None, None])
    out = ParseResult(model_elevation_m=coords[2] if len(coords) > 2 else None)
    for entry in payload["properties"]["timeseries"]:
        t = datetime.fromisoformat(entry["time"].replace("Z", "+00:00")).astimezone(timezone.utc).replace(tzinfo=None)
        details = entry["data"]["instant"]["details"]
        for src, var in INSTANT:
            if src in details:
                out.obs.append(Obs(var, t, float(details[src]), WEATHER_VARS[var]))
        next1 = entry["data"].get("next_1_hours", {}).get("details", {})
        if "precipitation_amount" in next1:
            out.obs.append(Obs("precip_mm", t, float(next1["precipitation_amount"]), "mm"))
    return out


def fetch(lat: float, lon: float, timeout: float = 15) -> ParseResult:
    r = httpx.get(URL, params={"lat": round(lat, 4), "lon": round(lon, 4)},
                  headers={"User-Agent": USER_AGENT}, timeout=timeout)
    r.raise_for_status()
    return parse(r.json())
