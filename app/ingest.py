"""Fetching from providers and storing their values.

Shared by the API (routers/places.py) and the command-line scripts, so both store data the same way.
"""
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import IngestRun, Observation, Place
from app.sources import aqicn, google_weather, met_no, open_meteo, open_meteo_air, openaq, openweathermap, sensor_community, yandex_weather
from app.sources.base import ParseResult
from app.sources.registry import SOURCES, key_for

# Default window when a caller gives none. The forecast needs about 60 to 80 aligned hours (48 of history
# plus the horizon), so two days is too short; seven days is the largest window the API accepts.
DEFAULT_WINDOW = timedelta(days=7)
MAX_WINDOW = timedelta(days=7)


def fetch_source(name: str, place: Place, start: datetime, end: datetime, sensor_id: int | None = None) -> ParseResult:
    """Call one provider adapter. Raises ValueError for an unknown source or a missing sensor id."""
    if name == "open_meteo":
        return open_meteo.fetch(place.lat, place.lon, start.date(), end.date())
    if name == "met_no":
        return met_no.fetch(place.lat, place.lon)
    if name == "openweathermap":
        return openweathermap.fetch(place.lat, place.lon, key_for(SOURCES[name]))
    if name == "openaq":
        if sensor_id is None:
            raise ValueError("openaq needs sensor_id")
        return openaq.fetch(sensor_id, start, end, key_for(SOURCES[name]))
    if name == "yandex_weather":
        return yandex_weather.fetch(place.lat, place.lon, key_for(SOURCES[name]))
    if name == "google_weather":
        return google_weather.fetch(place.lat, place.lon, key_for(SOURCES[name]))
    if name == "sensor_community":
        return sensor_community.fetch(place.lat, place.lon)
    if name == "open_meteo_air":
        return open_meteo_air.fetch(place.lat, place.lon, start.date(), end.date())
    if name == "aqicn":
        # Nearest station first; if it does not measure PM2.5, the city-wide feed is used. That value describes
        # the whole city, not the district, so the forecast for every district shares the same PM2.5 signal.
        return aqicn.fetch(place.lat, place.lon, key_for(SOURCES[name]))
    raise ValueError(f"unknown source {name}")


def store_observations(db: Session, place: Place, source: str, result: ParseResult,
                       start: datetime | None = None, end: datetime | None = None) -> tuple[int, int, int]:
    """Insert values that are not stored yet. Returns (added, already_stored, outside_window).

    If start and end are given, values outside them are skipped. Duplicates are identified by
    (place, source, variable, hour), which matches the table's unique constraint.
    """
    existing = set(db.execute(select(Observation.variable, Observation.observed_at)
                              .where(Observation.place_id == place.id, Observation.source == source)).all())
    added = already = outside = 0
    for o in result.obs:
        if start is not None and end is not None and not (start <= o.observed_at <= end):
            outside += 1
        elif (o.variable, o.observed_at) in existing:
            already += 1
        else:
            db.add(Observation(place_id=place.id, source=source, variable=o.variable, observed_at=o.observed_at,
                               value=o.value, unit=o.unit, model_elevation_m=result.model_elevation_m))
            existing.add((o.variable, o.observed_at))
            added += 1
    db.commit()
    return added, already, outside


def record_run(db: Session, source: str, place_name: str, ok: bool, stored: int = 0, error: str | None = None) -> None:
    """One line per fetch attempt, shown on /status."""
    db.add(IngestRun(source=source, place_name=place_name, ok=ok, stored=stored,
                     error=error[:400] if error else None))
    db.commit()


def attribution(names) -> list[dict]:
    """Credits for the sources that contributed to a response, with links to their terms."""
    return [{"name": SOURCES[n].name, "title": SOURCES[n].title, "homepage": SOURCES[n].homepage,
             "terms_url": SOURCES[n].terms_url} for n in sorted(names) if n in SOURCES]
