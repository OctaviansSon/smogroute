"""Yandex Weather API (needs YANDEX_WEATHER_KEY, paid tiers and a demo key). Docs: yandex.ru/dev/weather/doc/ru/concepts/api

NOTE: field names below follow the public documentation as read when this was written. They were NOT checked
against a live response from the build environment. On the first real call, compare the raw JSON with parse()
and fix any mismatch; the tests use a fixture in the documented shape, not a captured response.
"""
from datetime import datetime, timezone

import httpx

from app.sources.base import WEATHER_VARS, Obs, ParseResult

NAME = "yandex_weather"
URL = "https://api.weather.yandex.ru/v2/forecast"


def parse(payload: dict) -> ParseResult:
    out = ParseResult(model_elevation_m=None)
    for day in payload.get("forecasts", []):
        for h in day.get("hours", []):
            ts = h.get("hour_ts")
            if ts is None:
                continue
            t = datetime.fromtimestamp(ts, tz=timezone.utc).replace(tzinfo=None)
            mapping = [("temp", "temperature_c"), ("wind_speed", "wind_ms"), ("wind_gust", "gust_ms"),
                       ("prec_mm", "precip_mm"), ("prec_prob", "precip_prob_pct")]
            for src, var in mapping:
                if h.get(src) is not None:
                    out.obs.append(Obs(var, t, float(h[src]), WEATHER_VARS[var]))
            if h.get("cloudness") is not None:
                out.obs.append(Obs("cloud_pct", t, float(h["cloudness"]) * 100, WEATHER_VARS["cloud_pct"]))
    return out


def fetch(lat: float, lon: float, api_key: str, timeout: float = 15) -> ParseResult:
    r = httpx.get(URL, params={"lat": lat, "lon": lon, "hours": "true", "limit": 2},
                  headers={"X-Yandex-Weather-Key": api_key}, timeout=timeout)
    r.raise_for_status()
    return parse(r.json())
