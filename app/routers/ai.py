"""SmogRoute AI: plain-language analysis of the air and the mountains, questions in Russian, and an operator summary.

The numbers and the verdicts come from the deterministic code. The language model writes the explanation, and the
explanation is shown only if it passes assistant.validate(). Every response carries `facts` (what the text is based on),
`driver` (the measured reason, stated as a rule) and `ai_used` (true only when the model's text was accepted).
"""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import ai, assistant
from app.database import get_db
from app.models import District, Place, Reading, WeatherObs
from app.monitor import build_report
from app.routers import forecast_api, places
from app.timeutil import utc_now

router = APIRouter(prefix="/ai", tags=["ai"])


class Question(BaseModel):
    question: str = Field(..., min_length=2, max_length=300)


def _envelope(template: str, facts: dict, ai_text: str | None, verdict_key: str | None = None,
              driver: str | None = None, extra: dict | None = None) -> dict:
    accepted = assistant.validate(ai_text, facts, verdict_key)
    if accepted:
        reason = None
    elif ai_text is None:
        reason = "no_response"        # provider off, unreachable, timed out or returned an error
    else:
        reason = "failed_number_check"  # model answered, but it used numbers not in the facts
    out = {"text": ai_text if accepted else template, "ai_used": accepted, "ai_reason": reason,
           "ai_last_error": ai.last_error, "driver": driver, "facts": facts,
           "disclaimer": assistant.DISCLAIMER, "model": ai.model_name()}
    if extra:
        out.update(extra)
    return out


def _unavailable(message: str) -> dict:
    return {"text": message, "ai_used": False, "driver": None, "facts": {}, "disclaimer": assistant.DISCLAIMER,
            "model": ai.model_name()}


def district_context(db: Session, district_id: int) -> dict:
    """Latest measured wind and PM2.5 for a district. Only measurements, never forecasts."""
    now = utc_now()
    wind = db.scalar(select(WeatherObs.wind_speed).where(WeatherObs.district_id == district_id,
                                                         WeatherObs.observed_at <= now)
                     .order_by(WeatherObs.observed_at.desc()).limit(1))
    pm = db.scalars(select(Reading).where(Reading.district_id == district_id, Reading.observed_at <= now)
                    .order_by(Reading.observed_at.desc()).limit(1)).first()
    return {"wind_ms_measured": round(float(wind), 1) if wind is not None else None,
            "pm25_last_measured": round(float(pm.pm25), 1) if pm is not None else None,
            "pm25_last_hour_utc": pm.observed_at.strftime("%H:%M") if pm is not None else None}


@router.get("/status")
def ai_status():
    st = ai.status()
    return {"ai_available": st["available"] and st["model_present"], **st}


@router.get("/brief/district/{district_id}")
def brief_district(district_id: int, profile: str = "general", hours: int = 12, db: Session = Depends(get_db)):
    d = db.get(District, district_id)
    if d is None:
        raise HTTPException(404, "District not found")
    try:
        advice = forecast_api.advice(district_id, profile=profile, hours=hours, db=db)
    except HTTPException:
        return _unavailable(f"Для района «{d.name}» пока мало данных для прогноза. Нужна почасовая история PM2.5 "
                            f"(проверка: /coverage/{district_id}).")
    ctx = district_context(db, district_id)
    facts = {**assistant.air_facts(advice, d.name), **ctx}
    driver = assistant.driver_note(ctx["wind_ms_measured"], ctx["pm25_last_measured"])
    if driver:
        facts["driver"] = driver
    template = assistant.air_text(facts)
    ai_text = ai.chat(assistant.SYSTEM_BRIEF, assistant.brief_user_message(facts), max_tokens=160)
    return _envelope(template, facts, ai_text, verdict_key=advice["verdict"], driver=driver)


@router.get("/brief/trail/{place_id}")
def brief_trail(place_id: int, hours: int = 12, db: Session = Depends(get_db)):
    p = db.get(Place, place_id)
    if p is None:
        raise HTTPException(404, "Place not found")
    now = utc_now().replace(minute=0, second=0, microsecond=0)
    try:
        hiking = places.hiking_endpoint(place_id, start=now, end=now + timedelta(hours=hours), reference="consensus", db=db)
    except HTTPException:
        return _unavailable(f"Данные для «{p.name}» пока не загружены. Запустите загрузку и обновите страницу.")
    facts = assistant.trail_facts(hiking)
    template = assistant.trail_text(facts)
    ai_text = ai.chat(assistant.SYSTEM_BRIEF, assistant.brief_user_message(facts), max_tokens=160)
    return _envelope(template, facts, ai_text)


@router.post("/ask")
def ask(body: Question, db: Session = Depends(get_db)):
    """Understands a Russian question about a district or a trail, then answers with the same analysis as above."""
    air_names = [d.name for d in db.scalars(select(District)).all()]
    trail_names = [p.name for p in db.scalars(select(Place).where(Place.kind == "trail")).all()]
    intent = assistant.model_intent(ai.chat(assistant.SYSTEM_INTENT, body.question, json_mode=True, max_tokens=80,
                                            timeout=30), air_names, trail_names)
    if intent is None or intent["kind"] == "unknown":
        intent = assistant.keyword_intent(body.question, air_names, trail_names)
    if intent["kind"] == "unknown" or not intent["target"]:
        return {**_unavailable("Не поняла, о каком месте речь. Назовите район (например, Алмалинский) или тропу "
                               "(например, Пик Талгар), и я посмотрю."), "intent": intent}
    if intent["kind"] == "air":
        d = db.scalar(select(District).where(District.name == intent["target"]))
        return {**brief_district(d.id, profile=intent["profile"] or "general", hours=12, db=db), "intent": intent}
    p = db.scalar(select(Place).where(Place.name == intent["target"]))
    return {**brief_trail(p.id, hours=12, db=db), "intent": intent}


@router.get("/ops")
def ops_summary(db: Session = Depends(get_db)):
    """What is broken in the data, explained, with the first step to fix it."""
    report = build_report(db)
    facts = assistant.ops_facts(report)
    ai_text = ai.chat(assistant.SYSTEM_OPS, assistant.brief_user_message(facts), max_tokens=160)
    return _envelope(assistant.ops_text(facts), facts, ai_text)
