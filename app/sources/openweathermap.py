"""OpenWeatherMap 5-day / 3-hour forecast (free tier, needs OPENWEATHER_API_KEY). 3-hourly, not hourly; UTC."""
from datetime import datetime, timezone

import httpx

from app.sources.base import WEATHER_VARS, Obs, ParseResult

NAME = "openweathermap"
URL = "https://api.openweathermap.org/data/2.5/forecast"


def parse(payload: dict) -> ParseResult:
    out = ParseResult(model_elevation_m=None)   # the API does not report the grid elevation
    for item in payload.get("list", []):
        t = datetime.fromtimestamp(item["dt"], tz=timezone.utc).replace(tzinfo=None)
        main, wind = item["main"], item["wind"]
        out.obs.append(Obs("temperature_c", t, float(main["temp"]), WEATHER_VARS["temperature_c"]))
        out.obs.append(Obs("wind_ms", t, float(wind["speed"]), WEATHER_VARS["wind_ms"]))
        if "gust" in wind:
            out.obs.append(Obs("gust_ms", t, float(wind["gust"]), WEATHER_VARS["gust_ms"]))
        out.obs.append(Obs("precip_prob_pct", t, float(item.get("pop", 0)) * 100, WEATHER_VARS["precip_prob_pct"]))
        out.obs.append(Obs("cloud_pct", t, float(item["clouds"]["all"]), WEATHER_VARS["cloud_pct"]))
        rain = item.get("rain", {}).get("3h")
        if rain is not None:
            out.obs.append(Obs("precip_mm", t, float(rain), WEATHER_VARS["precip_mm"]))
    return out


def fetch(lat: float, lon: float, api_key: str, timeout: float = 15) -> ParseResult:
    r = httpx.get(URL, params={"lat": lat, "lon": lon, "appid": api_key, "units": "metric"}, timeout=timeout)
    r.raise_for_status()
    return parse(r.json())
