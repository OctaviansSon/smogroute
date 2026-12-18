"""AQICN / WAQI current air quality by coordinates (free token: AQICN_TOKEN). Current value only, no history."""
from datetime import datetime, timezone

import httpx

from app.sources.base import AIR_VARS, Obs, ParseResult

NAME = "aqicn"


def parse(payload: dict) -> ParseResult:
    out = ParseResult()
    if payload.get("status") != "ok":
        # AQICN answers HTTP 200 even for a bad token; without this check the failure looked like a successful, empty fetch.
        raise ValueError(f"AQICN error: {payload.get('data')}")
    data = payload["data"]
    pm25 = data.get("iaqi", {}).get("pm25", {}).get("v")
    if pm25 is None:
        return out
    t = datetime.fromisoformat(data["time"]["iso"]).astimezone(timezone.utc).replace(tzinfo=None)
    out.obs.append(Obs("pm25", t, float(pm25), AIR_VARS["pm25"]))
    return out


def fetch(lat: float, lon: float, token: str, timeout: float = 15, city_fallback: str | None = "almaty") -> ParseResult:
    """Nearest station by coordinates first. If that station does not measure PM2.5, use the city feed."""
    r = httpx.get(f"https://api.waqi.info/feed/geo:{lat};{lon}/", params={"token": token}, timeout=timeout)
    r.raise_for_status()
    out = parse(r.json())
    if out.obs or not city_fallback:
        return out
    r = httpx.get(f"https://api.waqi.info/feed/{city_fallback}/", params={"token": token}, timeout=timeout)
    r.raise_for_status()
    return parse(r.json())
