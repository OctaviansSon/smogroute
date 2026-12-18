"""Yandex Weather, GraphQL API: hourly forecast for a point. Docs: yandex.ru/dev/weather/doc/ru/concepts/forecast

Request: POST https://api.weather.yandex.ru/graphql/query with header X-Yandex-Weather-Key.
Fields used (as in the documentation): time (ISO 8601 with offset), temperature (°C), windSpeed (m/s).
Hours are returned in the point's local time with an offset; they are converted to naive UTC here.
Not checked against a live response from this environment: compare the first real JSON with parse().
"""
from datetime import datetime, timezone

import httpx

from app.sources.base import WEATHER_VARS, Obs, ParseResult

NAME = "yandex_weather"
URL = "https://api.weather.yandex.ru/graphql/query"
DAYS = 2


def build_query(lat: float, lon: float, days: int = DAYS) -> str:
    return ("{ weatherByPoint(request: {lat: %s, lon: %s}) { forecast { days(limit: %d) { "
            "hours { time temperature windSpeed } } } } }") % (lat, lon, days)


def parse(payload: dict) -> ParseResult:
    out = ParseResult()
    days = (((payload.get("data") or {}).get("weatherByPoint") or {}).get("forecast") or {}).get("days") or []
    for day in days:
        for h in day.get("hours") or []:
            t = datetime.fromisoformat(h["time"]).astimezone(timezone.utc).replace(tzinfo=None)
            if h.get("temperature") is not None:
                out.obs.append(Obs("temperature_c", t, float(h["temperature"]), WEATHER_VARS["temperature_c"]))
            if h.get("windSpeed") is not None:
                out.obs.append(Obs("wind_ms", t, float(h["windSpeed"]), WEATHER_VARS["wind_ms"]))
    return out


def fetch(lat: float, lon: float, api_key: str, timeout: float = 20) -> ParseResult:
    r = httpx.post(URL, json={"query": build_query(lat, lon)},
                   headers={"X-Yandex-Weather-Key": api_key, "Content-Type": "application/json"}, timeout=timeout)
    r.raise_for_status()
    payload = r.json()
    if payload.get("errors"):
        raise ValueError(f"Yandex GraphQL error: {payload['errors'][0].get('message')}")
    return parse(payload)
