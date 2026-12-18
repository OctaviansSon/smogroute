"""Which sources exist, what they measure, and whether they need a key (keys come from environment, never from requests).

coverage_radius_km is the radius the map draws around a point for that source. For the weather and air models it is
half of the grid cell; for stations and city feeds it is an assumption and says so in coverage_note.
"""
from dataclasses import dataclass

from app.config import settings
from app.sources import aqicn, met_no, open_meteo, open_meteo_air, openaq, openweathermap, yandex_weather  # noqa: F401
from app.sources import google_weather, sensor_community  # noqa: F401


@dataclass(frozen=True)
class SourceInfo:
    name: str
    kind: str                 # "weather" or "air"
    needs_key: str | None     # env var name, or None
    hourly: bool
    variables: tuple[str, ...]
    title: str = ""
    homepage: str = ""
    terms_url: str = ""
    coverage_radius_km: float | None = None
    coverage_note: str = ""


SOURCES = {
    "open_meteo": SourceInfo(
        "open_meteo", "weather", None, True,
        ("temperature_c", "wind_ms", "gust_ms", "precip_mm", "precip_prob_pct", "cloud_pct"),
        title="Open-Meteo", homepage="https://open-meteo.com/", terms_url="https://open-meteo.com/en/terms",
        coverage_radius_km=5.5, coverage_note="half of the ~11 km weather grid cell (documentation); a model value, not a station"),
    "met_no": SourceInfo(
        "met_no", "weather", None, True,
        ("temperature_c", "wind_ms", "gust_ms", "precip_mm", "cloud_pct"),
        title="MET Norway (Locationforecast)", homepage="https://www.met.no/", terms_url="https://api.met.no/doc/License"),
    "openweathermap": SourceInfo(
        "openweathermap", "weather", "OPENWEATHER_API_KEY", False,
        ("temperature_c", "wind_ms", "gust_ms", "precip_mm", "precip_prob_pct", "cloud_pct"),
        title="OpenWeatherMap", homepage="https://openweathermap.org/", terms_url="https://openweathermap.org/terms"),
    "yandex_weather": SourceInfo(
        "yandex_weather", "weather", "YANDEX_WEATHER_KEY", True,
        ("temperature_c", "wind_ms", "gust_ms", "precip_mm", "precip_prob_pct", "cloud_pct"),
        title="Яндекс Погода", homepage="https://yandex.ru/pogoda",
        terms_url="https://yandex.ru/dev/weather/doc/ru/concepts/api"),
    "google_weather": SourceInfo(
        "google_weather", "weather", "GOOGLE_WEATHER_KEY", True,
        ("temperature_c", "wind_ms", "gust_ms", "precip_mm", "precip_prob_pct"),
        title="Google Weather API", homepage="https://developers.google.com/maps/documentation/weather",
        terms_url="https://cloud.google.com/maps-platform/terms"),
    "kazhydromet": SourceInfo(
        "kazhydromet", "weather", None, True,
        ("temperature_c", "wind_ms", "gust_ms", "precip_mm"),
        title="Казгидромет (ручной импорт)", homepage="https://www.kazhydromet.kz/",
        terms_url="https://www.kazhydromet.kz/"),
    "open_meteo_air": SourceInfo(
        "open_meteo_air", "air", None, True, ("pm25",),
        title="Open-Meteo Air Quality (CAMS model)", homepage="https://open-meteo.com/en/docs/air-quality-api",
        terms_url="https://open-meteo.com/en/terms",
        coverage_radius_km=5.5, coverage_note="half of the ~11 km CAMS grid cell (documentation); a model value, not a station"),
    "sensor_community": SourceInfo(
        "sensor_community", "air", None, False, ("pm25",),
        title="Sensor.Community (citizen sensors, median in radius)", homepage="https://sensor.community/",
        terms_url="https://sensor.community/en/imprint/",
        coverage_radius_km=5.0, coverage_note="radius used for the median of sensors; the sensor network is the coverage"),
    "openaq": SourceInfo(
        "openaq", "air", "OPENAQ_API_KEY", True, ("pm25",),
        title="OpenAQ", homepage="https://openaq.org/", terms_url="https://openaq.org/",
        coverage_radius_km=2.0, coverage_note="assumed radius around a station; not validated for Almaty"),
    "aqicn": SourceInfo(
        "aqicn", "air", "AQICN_TOKEN", False, ("pm25",),
        title="AQICN / WAQI", homepage="https://aqicn.org/", terms_url="https://aqicn.org/api/",
        coverage_radius_km=15.0, coverage_note="assumed radius of the city-wide feed; not validated"),
}


def key_for(info: SourceInfo) -> str | None:
    if info.needs_key is None:
        return None
    return getattr(settings, info.needs_key.lower(), None)


def is_configured(info: SourceInfo) -> bool:
    return info.needs_key is None or bool(key_for(info))
