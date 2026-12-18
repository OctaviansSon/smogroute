"""Turns stored readings and weather into the regular hourly arrays used by forecast.py.

Gaps in PM2.5 are filled by linear interpolation (and reported in the response); missing weather stays NaN,
so those hours are skipped when fitting.
"""
from datetime import timedelta

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.forecast import MIN_HISTORY, Series, aligned_hours
from app.models import Reading, WeatherObs

COVERAGE_HORIZONS = (1, 6, 12, 24)


def build_series(db: Session, district_id: int) -> tuple[Series, dict]:
    readings = db.scalars(select(Reading).where(Reading.district_id == district_id).order_by(Reading.observed_at)).all()
    if len(readings) < 2:
        raise ValueError("need at least two readings for this district")
    weather = db.scalars(select(WeatherObs).where(WeatherObs.district_id == district_id)).all()
    wind_by_time = {w.observed_at: w.wind_speed for w in weather}

    start, end = readings[0].observed_at, readings[-1].observed_at
    grid = [start + timedelta(hours=i) for i in range((end - start).days * 24 + (end - start).seconds // 3600 + 1)]
    known_t = np.array([(r.observed_at - start).total_seconds() / 3600 for r in readings])
    known_y = np.array([r.pm25 for r in readings])
    grid_t = np.arange(len(grid), dtype=float)
    pm25 = np.interp(grid_t, known_t, known_y)
    wind = np.array([wind_by_time.get(t, np.nan) for t in grid], dtype=float)
    hours = np.array([t.hour for t in grid])

    observed = {r.observed_at for r in readings}
    info = {"start": start, "end": end, "hours": len(grid),
            "interpolated_hours": int(sum(t not in observed for t in grid)),
            "weather_hours": int(np.sum(~np.isnan(wind)))}
    return Series(hours=hours, pm25=pm25, wind=wind), info


def coverage(db: Session, district_id: int) -> dict:
    """How much history a district has, and for which forecast horizons the model has enough of it."""
    pm25_hours = db.scalar(select(func.count()).select_from(Reading).where(Reading.district_id == district_id))
    weather_hours = db.scalar(select(func.count()).select_from(WeatherObs).where(WeatherObs.district_id == district_id))
    out = {"pm25_hours": int(pm25_hours or 0), "weather_hours": int(weather_hours or 0),
           "aligned_hours": 0, "ready_for_horizon": {}, "needed_hours_for_horizon": {}}
    try:
        series, _ = build_series(db, district_id)
    except ValueError as e:
        out["problem"] = str(e)
        return out
    out["aligned_hours"] = int(np.count_nonzero(~np.isnan(series.wind)))
    for h in COVERAGE_HORIZONS:
        have = aligned_hours(series, h)
        out["needed_hours_for_horizon"][str(h)] = MIN_HISTORY + h
        out["ready_for_horizon"][str(h)] = have >= MIN_HISTORY
    return out
