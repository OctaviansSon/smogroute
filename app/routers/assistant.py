"""Assistant endpoints: plain-language briefs, questions in Russian, and an operator summary of the data state.

Every response has `text` (always present), `ai_used` (true only if the model wrote it and it passed the number
check) and `facts` (the numbers the text is based on), so the user can see what the sentence is built from.
"""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import ai, assistant
from app.database import get_db
from app.models import District, Place
from app.monitor import build_report
from app.routers import forecast_api, places
from app.timeutil import utc_now

router = APIRouter(prefix="/assistant", tags=["assistant"])


class Question(BaseModel):
    question: str = Field(..., min_length=2, max_length=300)


def _envelope(text: str, facts: dict, ai_text: str | None, extra: dict | None = None) -> dict:
    use_ai = assistant.validate(ai_text, facts)
    out = {"text": ai_text if use_ai else text, "ai_used": use_ai, "facts": facts,
           "disclaimer": assistant.DISCLAIMER, "model": ai.settings.ollama_model}
    if extra:
        out.update(extra)
    return out


def _brief(system: str, text: str, facts: dict) -> dict:
    ai_text = ai.chat(system, assistant.brief_user_message(facts), max_tokens=200)
    return _envelope(text, facts, ai_text)


@router.get("/status")
def assistant_status():
    st = ai.status()
    return {"ai_available": st["available"] and st["model_present"], **st}


@router.get("/brief/district/{district_id}")
def brief_district(district_id: int, profile: str = "general", hours: int = 12, db: Session = Depends(get_db)):
    d = db.get(District, district_id)
    if d is None:
        raise HTTPException(404, "District not found")
    try:
        advice = forecast_api.advice(district_id, profile=profile, hours=hours, db=db)
    except HTTPException as e:
        return {"text": f"Для района «{d.name}» пока мало данных для прогноза. Нужна почасовая история PM2.5 "
                        f"(проверка: /coverage/{district_id}).", "ai_used": False,
                "facts": {}, "disclaimer": assistant.DISCLAIMER, "model": ai.settings.ollama_model}
    facts = assistant.air_facts(advice, d.name)
    return _brief(assistant.SYSTEM_BRIEF, assistant.air_text(facts), facts)


@router.get("/brief/trail/{place_id}")
def brief_trail(place_id: int, hours: int = 12, db: Session = Depends(get_db)):
    p = db.get(Place, place_id)
    if p is None:
        raise HTTPException(404, "Place not found")
    now = utc_now().replace(minute=0, second=0, microsecond=0)
    try:
        hiking = places.hiking_endpoint(place_id, start=now, end=now + timedelta(hours=hours), reference="consensus", db=db)
    except HTTPException as e:
        return {"text": f"Данные для «{p.name}» пока не загружены. Запустите загрузку и обновите страницу.", "ai_used": False,
                "facts": {}, "disclaimer": assistant.DISCLAIMER, "model": ai.settings.ollama_model}
    facts = assistant.trail_facts(hiking)
    return _brief(assistant.SYSTEM_BRIEF, assistant.trail_text(facts), facts)


@router.post("/ask")
def ask(body: Question, db: Session = Depends(get_db)):
    """Answers a question in Russian, e.g. 'можно ли с ребёнком на Медео сегодня'. Routes it to a district or a trail."""
    air_names = [d.name for d in db.scalars(select(District)).all()]
    trail_names = [p.name for p in db.scalars(select(Place).where(Place.kind == "trail")).all()]
    intent = assistant.model_intent(ai.chat(assistant.SYSTEM_INTENT, body.question, json_mode=True, max_tokens=80,
                                            timeout=30), air_names, trail_names)
    if intent is None or intent["kind"] == "unknown":
        intent = assistant.keyword_intent(body.question, air_names, trail_names)
    if intent["kind"] == "unknown" or not intent["target"]:
        return {"text": "Не поняла, о каком месте речь. Назовите район (например, Алмалинский) или тропу "
                        "(например, Пик Талгар), и я посмотрю прогноз.", "ai_used": False, "facts": {},
                "intent": intent, "disclaimer": assistant.DISCLAIMER, "model": ai.settings.ollama_model}
    if intent["kind"] == "air":
        d = db.scalar(select(District).where(District.name == intent["target"]))
        return {**brief_district(d.id, profile=intent["profile"] or "general", hours=12, db=db), "intent": intent}
    p = db.scalar(select(Place).where(Place.name == intent["target"]))
    return {**brief_trail(p.id, hours=12, db=db), "intent": intent}


@router.get("/ops")
def ops_summary(db: Session = Depends(get_db)):
    """Plain-language summary of what is broken in the data, with the first step to take."""
    report = build_report(db)
    facts = assistant.ops_facts(report)
    return _brief(assistant.SYSTEM_OPS, assistant.ops_text(facts), facts)
