"""Which sources exist, what they measure, and whether they need a key (keys come from environment, never from requests)."""
from dataclasses import dataclass

from app.config import settings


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


SOURCES = {
    "open_meteo": SourceInfo("open_meteo", "weather", None, True,
                             ("temperature_c", "wind_ms", "gust_ms", "precip_mm", "precip_prob_pct", "cloud_pct"), title="Open-Meteo", homepage="https://open-meteo.com/", terms_url="https://open-meteo.com/en/terms"),
    "met_no": SourceInfo("met_no", "weather", None, True,
                         ("temperature_c", "wind_ms", "gust_ms", "precip_mm", "cloud_pct"), title="MET Norway (Locationforecast)", homepage="https://www.met.no/", terms_url="https://api.met.no/doc/License"),
    "openweathermap": SourceInfo("openweathermap", "weather", "OPENWEATHER_API_KEY", False,
                                 ("temperature_c", "wind_ms", "gust_ms", "precip_mm", "precip_prob_pct", "cloud_pct"), title="OpenWeatherMap", homepage="https://openweathermap.org/", terms_url="https://openweathermap.org/terms"),
    "yandex_weather": SourceInfo("yandex_weather", "weather", "YANDEX_WEATHER_KEY", True,
                                 ("temperature_c", "wind_ms", "gust_ms", "precip_mm", "precip_prob_pct", "cloud_pct"),
                                 title="Яндекс Погода", homepage="https://yandex.ru/pogoda",
                                 terms_url="https://yandex.ru/dev/weather/doc/ru/concepts/api"),
    "kazhydromet": SourceInfo("kazhydromet", "weather", None, True,
                              ("temperature_c", "wind_ms", "gust_ms", "precip_mm"),
                              title="Казгидромет (ручной импорт)", homepage="https://www.kazhydromet.kz/",
                              terms_url="https://www.kazhydromet.kz/"),
    "openaq": SourceInfo("openaq", "air", "OPENAQ_API_KEY", True, ("pm25",), title="OpenAQ", homepage="https://openaq.org/", terms_url="https://openaq.org/"),
    "open_meteo_air": SourceInfo("open_meteo_air", "air", None, True, ("pm25",),
                                 title="Open-Meteo Air Quality (CAMS model)", homepage="https://open-meteo.com/en/docs/air-quality-api",
                                 terms_url="https://open-meteo.com/en/terms"),
    "aqicn": SourceInfo("aqicn", "air", "AQICN_TOKEN", False, ("pm25",), title="AQICN / WAQI", homepage="https://aqicn.org/", terms_url="https://aqicn.org/api/"),
}


def key_for(info: SourceInfo) -> str | None:
    if info.needs_key is None:
        return None
    return getattr(settings, info.needs_key.lower(), None)


def is_configured(info: SourceInfo) -> bool:
    return info.needs_key is None or bool(key_for(info))
