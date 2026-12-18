"""Common types for all data sources. Every adapter turns its own JSON into these, in SI-like units."""
from dataclasses import dataclass, field
from datetime import datetime

WEATHER_VARS = {
    "temperature_c": "°C",
    "wind_ms": "m/s",
    "gust_ms": "m/s",
    "precip_mm": "mm",
    "precip_prob_pct": "%",
    "cloud_pct": "%",
}
AIR_VARS = {"pm25": "µg/m³"}
ALL_VARS = {**WEATHER_VARS, **AIR_VARS}


@dataclass(frozen=True)
class Obs:
    variable: str
    observed_at: datetime        # naive UTC
    value: float
    unit: str


@dataclass
class ParseResult:
    obs: list[Obs] = field(default_factory=list)
    model_elevation_m: float | None = None   # elevation of the grid cell the source actually used, if reported
