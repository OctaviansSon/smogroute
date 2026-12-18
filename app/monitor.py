"""One place that answers: are the sources healthy, is the data fresh, and can each district be forecast?

Used by GET /monitor (JSON), GET /status (sources only) and scripts/check_data.py (text, exit code for cron).
"""
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import District, IngestRun, Reading, WeatherObs
from app.series import coverage
from app.sources.registry import SOURCES, is_configured
from app.timeutil import utc_now

PM25_MAX_AGE = timedelta(hours=6)     # OpenAQ publishes with a lag of a few hours; more than this is stale
WEATHER_MAX_AGE = timedelta(hours=3)
FORECAST_HORIZON = "12"               # the advice page's default; the district is "ready" if this horizon works


def source_states(db: Session) -> list[dict]:
    """Health of every source: last successful fetch, last error, values stored in the last 24 hours."""
    since = utc_now() - timedelta(hours=24)
    out = []
    for name, info in SOURCES.items():
        last_ok = db.scalar(select(func.max(IngestRun.ran_at)).where(IngestRun.source == name, IngestRun.ok.is_(True)))
        last_err = db.scalars(select(IngestRun).where(IngestRun.source == name, IngestRun.ok.is_(False))
                              .order_by(IngestRun.ran_at.desc()).limit(1)).first()
        stored_24h = db.scalar(select(func.coalesce(func.sum(IngestRun.stored), 0))
                               .where(IngestRun.source == name, IngestRun.ok.is_(True), IngestRun.ran_at >= since))
        if not is_configured(info):
            state = "no_key"
        elif last_ok is None and last_err is None:
            state = "never_run"
        elif last_err is not None and (last_ok is None or last_err.ran_at > last_ok):
            state = "error"
        else:
            state = "ok"
        out.append({"source": name, "title": info.title, "state": state,
                    "last_success": last_ok.isoformat() if last_ok else None,
                    "last_error": last_err.error if last_err and state == "error" else None,
                    "stored_last_24h": int(stored_24h or 0)})
    return out


def district_report(db: Session) -> list[dict]:
    """For each district: latest PM2.5 and weather times, history size, forecast readiness, and what is wrong."""
    now = utc_now()
    out = []
    for d in db.scalars(select(District).order_by(District.id)).all():
        cov = coverage(db, d.id)
        last_pm = db.scalar(select(func.max(Reading.observed_at)).where(Reading.district_id == d.id))
        # Open-Meteo also stores forecast hours; only past weather counts as "current".
        last_w = db.scalar(select(func.max(WeatherObs.observed_at))
                           .where(WeatherObs.district_id == d.id, WeatherObs.observed_at <= now))
        problems = []
        if last_pm is None:
            problems.append("no PM2.5 data (district needs an OpenAQ sensor, see scripts/check_sensors.py)")
        elif now - last_pm > PM25_MAX_AGE:
            problems.append(f"PM2.5 is {int((now - last_pm).total_seconds() // 3600)} h old")
        if last_w is None or now - last_w > WEATHER_MAX_AGE:
            problems.append("weather is missing or older than 3 h")
        if not cov.get("ready_for_horizon", {}).get(FORECAST_HORIZON):
            problems.append(f"forecast +{FORECAST_HORIZON} h not ready: {cov['pm25_hours']} PM2.5 hours stored")
        out.append({"district_id": d.id, "name": d.name, "pm25_hours": cov["pm25_hours"],
                    "weather_hours": cov["weather_hours"], "aligned_hours": cov["aligned_hours"],
                    "last_pm25": last_pm.isoformat() if last_pm else None,
                    "last_weather": last_w.isoformat() if last_w else None,
                    "ready_for_horizon": cov["ready_for_horizon"], "problems": problems})
    return out


def build_report(db: Session) -> dict:
    sources = source_states(db)
    districts = district_report(db)
    problems = []
    if not districts:
        problems.append("no districts loaded: run python scripts/load_presets.py")
    problems += [f"source {s['source']}: {s['last_error']}" for s in sources if s["state"] == "error"]
    problems += [f"{d['name']}: {p}" for d in districts for p in d["problems"]]
    return {"checked_at": utc_now().isoformat(), "ok": not problems, "problems": problems,
            "sources": sources, "districts": districts}
