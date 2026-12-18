"""Copies air-quality and weather observations for districts into the tables that the forecast reads.

Why: ingest writes every value to `observations` (one table for all sources). The forecast reads `readings`
(PM2.5) and `weather` (wind, temperature), which are keyed by District. This module keeps them in step.
A district and a place with the same name are the same area.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import District, Observation, Place, Reading, WeatherObs

AIR_PRIORITY = ["openaq", "sensor_community", "open_meteo_air", "aqicn"]   # PM2.5: first available source wins for each hour
WEATHER_PRIORITY = ["open_meteo", "met_no", "openweathermap", "yandex_weather", "google_weather"]   # first available source wins for each hour


def sync_districts(db: Session) -> dict:
    report = {"districts": 0, "readings": 0, "weather": 0}
    for place in db.scalars(select(Place).where(Place.kind == "district")).all():
        district = db.scalar(select(District).where(District.name == place.name))
        if district is None:
            continue
        report["districts"] += 1

        have_r = set(db.scalars(select(Reading.observed_at).where(Reading.district_id == district.id)).all())
        pm = db.scalars(select(Observation).where(Observation.place_id == place.id, Observation.variable == "pm25")
                        .order_by(Observation.observed_at)).all()
        # Measured stations first; the model and the city-wide feed only fill hours that nothing else covers.
        pm.sort(key=lambda o: (AIR_PRIORITY.index(o.source) if o.source in AIR_PRIORITY else len(AIR_PRIORITY), o.observed_at))
        for o in pm:
            if o.observed_at not in have_r:
                db.add(Reading(district_id=district.id, observed_at=o.observed_at, pm25=o.value, source=o.source))
                have_r.add(o.observed_at)
                report["readings"] += 1

        have_w = set(db.scalars(select(WeatherObs.observed_at).where(WeatherObs.district_id == district.id)).all())
        obs = db.scalars(select(Observation).where(Observation.place_id == place.id,
                                                   Observation.variable.in_(["wind_ms", "temperature_c"]))).all()
        by_hour: dict = {}
        for o in obs:
            rank = WEATHER_PRIORITY.index(o.source) if o.source in WEATHER_PRIORITY else len(WEATHER_PRIORITY)
            key = o.observed_at
            cur = by_hour.setdefault(key, {"rank": {}, "wind": None, "temp": None})
            if o.variable == "wind_ms" and (cur["wind"] is None or rank < cur["rank"].get("wind", 99)):
                cur["wind"], cur["rank"]["wind"] = o.value, rank
            if o.variable == "temperature_c" and (cur["temp"] is None or rank < cur["rank"].get("temp", 99)):
                cur["temp"], cur["rank"]["temp"] = o.value, rank
        for t, v in sorted(by_hour.items()):
            if t in have_w or v["wind"] is None or v["temp"] is None:
                continue
            db.add(WeatherObs(district_id=district.id, observed_at=t, wind_speed=v["wind"], temperature=v["temp"]))
            report["weather"] += 1
    db.commit()
    return report
