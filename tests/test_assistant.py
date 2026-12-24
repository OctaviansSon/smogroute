"""The assistant: model output is checked against the facts; without a model everything still works."""
from datetime import datetime, timedelta

import app.ai as ai
from app import assistant
from app.database import SessionLocal
from app.models import District, Place, Reading, WeatherObs

FACTS = {"district": "Алмалинский (Almaly)", "pm25_next_hour": 38.8, "best_hour_ahead": 3, "threshold_ug_m3": 15.0}


def test_validate_accepts_numbers_from_facts_and_rejects_invented_ones():
    assert assistant.validate("Прогноз 38.8 мкг/м³, лучший час через 3 ч.", FACTS)
    assert not assistant.validate("Прогноз 45 мкг/м³.", FACTS)            # 45 is not in the facts
    assert not assistant.validate("", FACTS) and not assistant.validate(None, FACTS)
    assert not assistant.validate("x" * 800, FACTS)                       # too long


def test_keyword_intent_without_any_model():
    air = ["Алмалинский (Almaly)", "Медеуский (Medeu district)"]
    trail = ["Пик Талгар (Talgar peak)", "Медеу (урочище, Medeu)"]
    a = assistant.keyword_intent("можно ли с ребёнком в Алмалинский район сегодня", air, trail)
    assert a["kind"] == "air" and a["target"] == "Алмалинский (Almaly)" and a["profile"] == "child"
    t = assistant.keyword_intent("поход на пик Талгар с ребёнком", air, trail)
    assert t["kind"] == "trail" and t["target"] == "Пик Талгар (Talgar peak)"
    u = assistant.keyword_intent("какая погода в Париже", air, trail)
    assert u["kind"] == "unknown" and u["target"] is None


def test_model_intent_only_accepts_known_names():
    air = ["Алмалинский (Almaly)"]
    trail = ["Пик Талгар (Talgar peak)"]
    ok = assistant.model_intent('{"kind":"air","target":"Алмалинский (Almaly)","profile":"asthma"}', air, trail)
    assert ok["target"] == "Алмалинский (Almaly)" and ok["profile"] == "asthma"
    assert assistant.model_intent('{"kind":"air","target":"Выдуманный район","profile":null}', air, trail) is None
    assert assistant.model_intent("not json", air, trail) is None
    assert assistant.model_intent('{"kind":"weather"}', air, trail) is None


def test_ops_text_is_deterministic():
    ok = assistant.ops_text({"ok": True, "problems_count": 0, "problems": [], "sources_state": {}})
    assert ok.startswith("Всё в норме")
    bad = assistant.ops_text({"ok": False, "problems_count": 2, "problems": ["a", "b"], "sources_state": {}})
    assert "2 проблем" in bad


def test_chat_returns_none_when_provider_is_unreachable(monkeypatch):
    monkeypatch.setattr(ai, "_status_cache", {"at": 0.0, "status": None})
    monkeypatch.setattr(ai.settings, "llm_api_key", "test-key")
    monkeypatch.setattr(ai.settings, "llm_base_url", "http://127.0.0.1:9/v1")   # nothing listens here
    monkeypatch.setattr(ai.settings, "llm_timeout", 2.0)
    assert ai.chat("sys", "user") is None
    assert ai.status()["available"] is True


def test_chat_is_off_without_key(monkeypatch):
    monkeypatch.setattr(ai, "_status_cache", {"at": 0.0, "status": None})
    monkeypatch.setattr(ai.settings, "llm_api_key", "")
    assert ai.chat("sys", "user") is None
    assert ai.status()["available"] is False


def _seed_district_with_data():
    with SessionLocal() as db:
        d = District(name="Тест район", lat=43.2, lon=76.9)
        db.add(d)
        db.flush()
        t0 = datetime(2026, 12, 14, 0)
        for i in range(80):
            ts = t0 + timedelta(hours=i)
            db.add(Reading(district_id=d.id, observed_at=ts, pm25=20.0 + i % 5, source="openaq"))
            db.add(WeatherObs(district_id=d.id, observed_at=ts, wind_speed=2.0, temperature=-3.0))
        db.commit()
        return d.id


def test_brief_falls_back_to_template_when_model_is_absent(client, monkeypatch):
    monkeypatch.setattr(ai, "chat", lambda *a, **k: None)
    did = _seed_district_with_data()
    body = client.get(f"/ai/brief/district/{did}", params={"profile": "child", "hours": 12}).json()
    assert body["ai_used"] is False
    assert "Тест район" in body["text"] and "мкг/м³" in body["text"]
    assert body["disclaimer"] == assistant.DISCLAIMER


def test_brief_uses_model_text_only_when_numbers_check_out(client, monkeypatch):
    did = _seed_district_with_data()
    monkeypatch.setattr(ai, "chat", lambda *a, **k: "Тест район: можно выходить, PM2.5 около 999 мкг/м³.")
    bad = client.get(f"/ai/brief/district/{did}", params={"profile": "child", "hours": 12}).json()
    assert bad["ai_used"] is False                          # 999 is not a number from the facts

    def good(system, user, **k):
        import json, re
        facts = json.loads(user.split("Факты (JSON): ", 1)[1])
        return f"Район {facts['district']}: вердикт — {facts['verdict']}."
    monkeypatch.setattr(ai, "chat", good)
    ok = client.get(f"/ai/brief/district/{did}", params={"profile": "child", "hours": 12}).json()
    assert ok["ai_used"] is True and "Тест район" in ok["text"]


def test_ask_routes_a_russian_question_to_the_district(client, monkeypatch):
    monkeypatch.setattr(ai, "chat", lambda *a, **k: None)
    _seed_district_with_data()
    r = client.post("/ai/ask", json={"question": "можно ли с ребёнком в Тест район сегодня"})
    assert r.status_code == 200
    body = r.json()
    assert body["intent"]["kind"] == "air" and body["intent"]["profile"] == "child"
    assert body["ai_used"] is False and body["text"]


def test_ask_admits_when_it_does_not_understand(client, monkeypatch):
    monkeypatch.setattr(ai, "chat", lambda *a, **k: None)
    r = client.post("/ai/ask", json={"question": "расскажи анекдот"})
    assert r.status_code == 200 and "Не поняла" in r.json()["text"]


def test_ops_summary_and_status_endpoints_work_without_a_model(client, monkeypatch):
    monkeypatch.setattr(ai, "chat", lambda *a, **k: None)
    ops = client.get("/ai/ops").json()
    assert ops["ai_used"] is False and ops["text"]
    st = client.get("/ai/status").json()
    assert st["ai_available"] is False and "model" in st


def test_validate_rejects_chinese_latin_and_verdict_contradictions():
    facts = {"district": "Алмалинский (Almaly)", "verdict": "лучше не выходить", "pm25_next_hour": 38.8}
    assert not assistant.validate("Алмалинский (Almaly): 空气质量 хорош. Лучше не выходить.", facts, "avoid")   # CJK
    assert not assistant.validate("Алмалинский (Almaly): остаться дома, лучше не выходить.", facts, "go_now")
    assert not assistant.validate("Алмалинский (Almaly): можно выходить сейчас, всё хорошо.", facts, "avoid")
    assert assistant.validate("Алмалинский (Almaly): лучше не выходить, PM2.5 38.8 мкг/м³.", facts, "avoid")
    assert not assistant.validate("Алмалинский (Almaly): лучше не выходить, PM2.5 38.8 mg/m3.", facts, "avoid")


def test_driver_note_is_a_measured_rule():
    assert "скапливается" in assistant.driver_note(1.0, 30.0)
    assert "рассеивать" in assistant.driver_note(4.5, 30.0)
    assert assistant.driver_note(None, None) is None
