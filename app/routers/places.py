"""Places (trails and districts): creation, fetching from providers, reconciliation and the hiking view."""
import logging
from datetime import datetime

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import hiking, ingest
from app.database import get_db
from app.ingest import DEFAULT_WINDOW, MAX_WINDOW
from app.models import Observation, Place
from app.reconcile import reconcile
from app.schemas import to_naive_utc
from app.security import require_admin
from app.sources.kazhydromet import parse_csv
from app.sources.registry import SOURCES, is_configured
from app.timeutil import utc_now

router = APIRouter(tags=["places"])
log = logging.getLogger("smogroute.ingest")

HIKING_VARIABLES = ["temperature_c", "wind_ms", "gust_ms", "precip_mm", "precip_prob_pct", "cloud_pct"]


def _place(db: Session, place_id: int) -> Place:
    p = db.get(Place, place_id)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Place not found")
    return p


def check_window(start: datetime, end: datetime) -> None:
    if end <= start:
        raise HTTPException(422, "end must be after start")
    if end - start > MAX_WINDOW:
        raise HTTPException(422, "period is longer than 7 days")


def _place_dict(p: Place) -> dict:
    return {"id": p.id, "name": p.name, "lat": p.lat, "lon": p.lon, "elevation_m": p.elevation_m, "kind": p.kind}


@router.post("/places", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_admin)])
def create_place(body: dict, db: Session = Depends(get_db)):
    try:
        p = Place(name=body["name"], lat=float(body["lat"]), lon=float(body["lon"]),
                  elevation_m=float(body.get("elevation_m", 0)), kind=body.get("kind", "trail"))
    except (KeyError, TypeError, ValueError):
        raise HTTPException(422, "name, lat, lon are required; elevation_m numeric")
    if db.scalar(select(Place.id).where(Place.name == p.name)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Place name already exists")
    db.add(p)
    db.commit()
    db.refresh(p)
    return _place_dict(p)


@router.get("/places")
def list_places(db: Session = Depends(get_db)):
    return [_place_dict(p) for p in db.scalars(select(Place).order_by(Place.id)).all()]


@router.post("/places/{place_id}/ingest", dependencies=[Depends(require_admin)])
def ingest_place(
    place_id: int,
    source: str = Query(...),
    start: datetime | None = None,
    end: datetime | None = None,
    sensor_id: int | None = None,
    db: Session = Depends(get_db),
):
    """Fetch from one source and store the values. Duplicates (same place, source, variable, hour) are skipped."""
    place = _place(db, place_id)
    info = SOURCES.get(source)
    if info is None:
        raise HTTPException(422, f"unknown source {source}")
    if not is_configured(info):
        raise HTTPException(422, f"{source} needs {info.needs_key} in the environment")
    if source == "openaq" and sensor_id is None:
        raise HTTPException(422, "openaq needs sensor_id")
    end = to_naive_utc(end) if end else utc_now().replace(minute=0, second=0, microsecond=0)
    start = to_naive_utc(start) if start else end - DEFAULT_WINDOW
    check_window(start, end)
    try:
        result = ingest.fetch_source(source, place, start, end, sensor_id)
    except Exception as e:  # network or format error from the provider
        ingest.record_run(db, source, place.name, ok=False, error=f"{type(e).__name__}: {e}")
        log.exception("ingest failed for %s / %s", place.name, source)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"{source} request failed: {type(e).__name__}: {e}")
    added, skipped, outside = ingest.store_observations(db, place, source, result, start, end)
    ingest.record_run(db, source, place.name, ok=True, stored=added)
    return {"place_id": place.id, "source": source, "stored": added, "skipped_duplicates": skipped,
            "outside_window": outside, "model_elevation_m": result.model_elevation_m}


def _series(db: Session, place_id: int, variable: str, start: datetime, end: datetime,
            adjust_to: float | None = None) -> dict:
    """Values per source and hour, optionally corrected to a trail elevation (temperature only)."""
    rows = db.scalars(select(Observation).where(
        Observation.place_id == place_id, Observation.variable == variable,
        Observation.observed_at >= start, Observation.observed_at <= end)).all()
    out: dict = {}
    for r in rows:
        v = r.value
        if adjust_to is not None and variable == "temperature_c":
            v = hiking.adjust_temperature(v, r.model_elevation_m, adjust_to)
        out.setdefault(r.source, {})[r.observed_at] = v
    return out


@router.get("/places/{place_id}/reconcile")
def reconcile_endpoint(
    place_id: int,
    variable: str = Query(..., pattern="^(temperature_c|wind_ms|gust_ms|precip_mm|precip_prob_pct|cloud_pct|pm25)$"),
    start: datetime = Query(...),
    end: datetime = Query(...),
    reference: str = "consensus",
    adjust_elevation: bool = True,
    db: Session = Depends(get_db),
):
    """Compares sources hour by hour. reference = 'consensus' or a source name such as 'open_meteo'."""
    place = _place(db, place_id)
    s, e = to_naive_utc(start), to_naive_utc(end)
    check_window(s, e)
    adjust = place.elevation_m if (adjust_elevation and place.kind == "trail") else None
    series = _series(db, place.id, variable, s, e, adjust_to=adjust)
    if not series:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No observations for this variable and period; ingest first")
    return {"place": place.name, "elevation_adjusted_to_m": adjust, "sources_used": sorted(series),
            "attribution": ingest.attribution(series), **reconcile(series, variable, reference)}


@router.get("/places/{place_id}/hiking")
def hiking_endpoint(
    place_id: int,
    start: datetime = Query(...),
    end: datetime = Query(...),
    reference: str = "consensus",
    db: Session = Depends(get_db),
):
    """Hour-by-hour conditions at trail elevation, reconciled across sources, with a hiking score."""
    place = _place(db, place_id)
    s, e = to_naive_utc(start), to_naive_utc(end)
    check_window(s, e)
    table: dict[datetime, dict] = {}
    checks = {}
    for var in HIKING_VARIABLES:
        series = _series(db, place.id, var, s, e, adjust_to=place.elevation_m if var == "temperature_c" else None)
        if not series:
            continue
        rec = reconcile(series, var, reference)
        checks[var] = {"per_source": rec["per_source"]}
        for row in rec["rows"]:
            t = datetime.fromisoformat(row["observed_at"])
            cell = table.setdefault(t, {"observed_at": row["observed_at"]})
            cell[var] = row["reference_value"]
            cell[f"{var}_status"] = row["status"]
            if row["flag"]:
                cell[f"{var}_flag"] = row["flag"]
    if not table:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No weather observations for this period; ingest first")
    elev_by_src = db.execute(select(Observation.source, Observation.model_elevation_m)
                             .where(Observation.place_id == place.id).distinct()).all()
    rows = []
    for t in sorted(table):
        cell = table[t]
        cell["freezing_level_m_est"] = hiking.freezing_level_m(cell.get("temperature_c"), place.elevation_m)
        cell.update(hiking.score(cell))
        rows.append(cell)
    used = {src for info in checks.values() for src in info["per_source"]}
    return {"place": place.name, "elevation_m": place.elevation_m, "reference": reference,
            "sources_used": sorted(used), "attribution": ingest.attribution(used),
            "fetched_until": rows[-1]["observed_at"],
            "lapse_rate_c_per_100m": round(hiking.LAPSE_C_PER_M * 100, 2),
            "model_elevations_m": {s: m for s, m in elev_by_src if m is not None},
            "sources_checked": checks, "hours": rows,
            "note": "Scores are rule-based and documented in app/hiking.py. Not a substitute for mountain forecasts from the local service."}


@router.post("/places/{place_id}/import-kazhydromet", status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_admin)])
def import_kazhydromet(place_id: int, body: str = Body(..., media_type="text/csv"), db: Session = Depends(get_db)):
    """Hand-typed or copied Kazhydromet values, as CSV text (format in app/sources/kazhydromet.py)."""
    place = _place(db, place_id)
    try:
        result = parse_csv(body)
    except (ValueError, KeyError) as e:
        raise HTTPException(422, f"bad CSV: {e}")
    added, skipped, _ = ingest.store_observations(db, place, "kazhydromet", result)
    return {"place_id": place.id, "source": "kazhydromet", "stored": added, "skipped_duplicates": skipped}
