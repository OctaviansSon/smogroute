"""Which data sources exist, whether they are configured, and how their last fetches went."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.monitor import build_report, source_states
from app.sources.registry import SOURCES, is_configured

router = APIRouter(tags=["sources"])


@router.get("/sources")
def list_sources():
    return [{"name": s.name, "title": s.title, "kind": s.kind, "hourly": s.hourly, "variables": list(s.variables),
             "needs_key": s.needs_key, "configured": is_configured(s),
             "homepage": s.homepage, "terms_url": s.terms_url,
             "coverage_radius_km": s.coverage_radius_km, "coverage_note": s.coverage_note} for s in SOURCES.values()]


@router.get("/status")
def status_page(db: Session = Depends(get_db)):
    """Health of every source: last successful fetch, last error, values stored in the last 24 hours."""
    return source_states(db)


@router.get("/monitor")
def monitor(db: Session = Depends(get_db)):
    """Everything to watch in one call: sources, data freshness and forecast readiness per district.
    `ok` is false when anything needs attention; the list `problems` says what."""
    return build_report(db)
