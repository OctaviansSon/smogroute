from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app import ml
from app.forecast import THRESHOLDS, advise, evaluate, finite_or_none, predict_next
from app.models import District, Reading
from app.series import build_series, coverage

router = APIRouter(tags=["forecast"])


def _data_sources(db: Session, district_id: int) -> list[str]:
    return sorted(db.scalars(select(Reading.source).where(Reading.district_id == district_id).distinct()).all())


def _series_or_422(db: Session, district_id: int):
    if db.get(District, district_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "District not found")
    try:
        return build_series(db, district_id)
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.get("/coverage/{district_id}")
def district_coverage(district_id: int, db: Session = Depends(get_db)):
    """Hours of PM2.5 and weather stored for a district, and whether the forecast has enough history."""
    if db.get(District, district_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "District not found")
    return {"district_id": district_id, **coverage(db, district_id)}


@router.get("/forecast/{district_id}")
def forecast(district_id: int, horizon: int = Query(6, ge=1, le=24), db: Session = Depends(get_db)):
    """Point forecast and 80% band for +1 … +horizon hours after the latest observation."""
    series, info = _series_or_422(db, district_id)
    try:
        steps = []
        for h in range(1, horizon + 1):
            f = predict_next(series, h)
            steps.append({"hours_ahead": h, "point": round(f["point"], 2),
                          "lower80": round(f["lower80"], 2), "upper80": round(f["upper80"], 2)})
    except ValueError as e:
        raise HTTPException(422, str(e))
    return finite_or_none({"district_id": district_id, "as_of": info["end"], "method": "linear model, per horizon",
            "interpolated_hours": info["interpolated_hours"], "data_sources": _data_sources(db, district_id),
            "forecast": steps})


@router.get("/advice/{district_id}")
def advice(
    district_id: int,
    profile: str = Query("general", pattern="^(general|child|asthma|runner)$"),
    hours: int = Query(12, ge=1, le=24),
    model: str = Query("ai", pattern="^(ai|classic)$"),
    db: Session = Depends(get_db),
):
    """Recommends whether and when to go outside, with the probability that PM2.5 stays under the profile's threshold.

    model=ai (default): forecasts from a model chosen per horizon by backtest, on history with suspicious hours removed.
    model=classic: the original linear model, kept for comparison.
    """
    series, info = _series_or_422(db, district_id)
    try:
        result = ml.advise_ai(series, profile, hours) if model == "ai" else advise(series, profile, hours)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return finite_or_none({"district_id": district_id, "as_of": info["end"], "profile": profile,
            "data_sources": _data_sources(db, district_id), **result,
            "disclaimer": "Decision support only, not medical advice. Thresholds are configurable."})


@router.get("/evaluation/{district_id}")
def backtest(district_id: int, horizon: int = Query(6, ge=1, le=24), db: Session = Depends(get_db)):
    """Time-ordered backtest of the model against persistence and climatology baselines."""
    series, info = _series_or_422(db, district_id)
    try:
        return finite_or_none({"district_id": district_id, "as_of": info["end"], **evaluate(series, horizon)})
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.get("/profiles")
def profiles():
    return {"thresholds_ug_m3": THRESHOLDS, "note": "Configurable decision thresholds, not medical advice."}
