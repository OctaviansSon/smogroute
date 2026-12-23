"""Machine learning endpoints: which PM2.5 model wins on the district's own backtest, and which values look wrong."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import ml
from app.database import get_db
from app.forecast import finite_or_none
from app.routers.forecast_api import _series_or_422

router = APIRouter(prefix="/ml", tags=["ml"])


@router.get("/compare/{district_id}")
def compare(district_id: int, horizon: int = Query(6, ge=1, le=24), db: Session = Depends(get_db)):
    """Linear, gradient-boosted, persistence and climatology on the same last 30% of hours, with the chosen model."""
    series, info = _series_or_422(db, district_id)
    try:
        result = ml.compare_models(series, horizon)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return finite_or_none({"district_id": district_id, "as_of": info["end"], **result})


@router.get("/anomalies/{district_id}")
def anomalies(district_id: int, db: Session = Depends(get_db)):
    """Suspicious PM2.5 values in the district's history, each with the reason it was flagged."""
    series, info = _series_or_422(db, district_id)
    times = [info["start"] + timedelta(hours=i) for i in range(len(series.pm25))]
    flags = ml.detect_anomalies(times, series.pm25, series.wind)
    counts: dict[str, int] = {}
    for f in flags:
        counts[f["reason"]] = counts.get(f["reason"], 0) + 1
    return {"district_id": district_id, "checked_hours": len(series.pm25), "flagged": len(flags),
            "by_reason": counts, "flags": flags[-50:]}
