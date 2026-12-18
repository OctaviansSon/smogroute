"""Google Weather API: hourly forecast (forecast.hours.lookup). Needs GOOGLE_WEATHER_KEY and a Google Cloud project
with billing enabled; free monthly usage per SKU applies (see Google's pricing page).

GET https://weather.googleapis.com/v1/forecast/hours:lookup?key=...&location.latitude=..&location.longitude=..&hours=..
Pages are followed with nextPageToken / pageToken. Units are requested in metric.
Fields used: interval.startTime (UTC), temperature.degrees (°C), wind.speed.value (km/h or m/s, see unit),
wind.gust.value, precipitation.probability.percent, precipitation.qpf.quantity (mm).
"""
from datetime import datetime, timezone

import httpx

from app.sources.base import WEATHER_VARS, Obs, ParseResult

NAME = "google_weather"
URL = "https://weather.googleapis.com/v1/forecast/hours:lookup"
MAX_HOURS = 48          # enough for a two-day window; the API allows up to 240


def _speed_ms(block: dict | None) -> float | None:
    """Google reports speed with a unit; convert to m/s so every source is comparable."""
    if not block or block.get("value") is None:
        return None
    v = float(block["value"])
    unit = block.get("unit", "METERS_PER_SECOND")
    if unit == "KILOMETERS_PER_HOUR":
        return v / 3.6
    if unit == "MILES_PER_HOUR":
        return v * 0.44704
    return v


def parse(payload: dict) -> ParseResult:
    out = ParseResult()
    for h in payload.get("forecastHours", []):
        start = (h.get("interval") or {}).get("startTime")
        if not start:
            continue
        t = datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone(timezone.utc).replace(tzinfo=None)
        temp = (h.get("temperature") or {}).get("degrees")
        if temp is not None:
            out.obs.append(Obs("temperature_c", t, float(temp), WEATHER_VARS["temperature_c"]))
        wind = _speed_ms((h.get("wind") or {}).get("speed"))
        if wind is not None:
            out.obs.append(Obs("wind_ms", t, wind, WEATHER_VARS["wind_ms"]))
        gust = _speed_ms((h.get("wind") or {}).get("gust"))
        if gust is not None:
            out.obs.append(Obs("gust_ms", t, gust, WEATHER_VARS["gust_ms"]))
        pr = h.get("precipitation") or {}
        if (pr.get("probability") or {}).get("percent") is not None:
            out.obs.append(Obs("precip_prob_pct", t, float(pr["probability"]["percent"]), WEATHER_VARS["precip_prob_pct"]))
        if (pr.get("qpf") or {}).get("quantity") is not None:
            out.obs.append(Obs("precip_mm", t, float(pr["qpf"]["quantity"]), WEATHER_VARS["precip_mm"]))
    return out


def fetch(lat: float, lon: float, api_key: str, timeout: float = 20) -> ParseResult:
    merged = ParseResult()
    token = None
    fetched = 0
    while fetched < MAX_HOURS:
        params = {"key": api_key, "location.latitude": lat, "location.longitude": lon,
                  "unitsSystem": "METRIC", "hours": MAX_HOURS}
        if token:
            params["pageToken"] = token
        r = httpx.get(URL, params=params, timeout=timeout)
        r.raise_for_status()
        payload = r.json()
        page = parse(payload)
        merged.obs += page.obs
        fetched += len(payload.get("forecastHours", []))
        token = payload.get("nextPageToken")
        if not token or not payload.get("forecastHours"):
            break
    return merged
