"""What the assistant says, and how it is checked.

Pure functions only: no database, no network. Each text the model writes goes through validate(): every number in it
must come from the facts that were passed in. A sentence with an invented number is rejected and the deterministic
text is shown instead. The same functions produce the deterministic text when the model is not available.
"""
import json
import re

DISCLAIMER = "Справочная рекомендация, не медицинская. Решение за вами."
VERDICT_RU = {"go_now": "можно выходить сейчас", "wait": "лучше подождать", "avoid": "лучше не выходить"}
PROFILE_RU = {"general": "общий", "child": "ребёнок", "asthma": "астма", "runner": "бег"}
PROFILE_WORDS = {"child": ["ребен", "дет", "малыш", "школ"], "asthma": ["астм"],
                 "runner": ["бег", "спорт", "трениров"], "general": []}
AIR_WORDS = ["воздух", "pm", "дыш", "смог", "загрязн", "район", "город"]
TRAIL_WORDS = ["поход", "тропа", "пик", "гор", "подъем", "восхожд", "вершин", "прогулк", "медео", "шымбулак", "талгар"]

SYSTEM_BRIEF = (
    "Ты ИИ-аналитик SmogRoute. Пиши только по-русски, 2–3 коротких предложения, без списков и заголовков. "
    "Первое предложение начинается с названия места и содержит точно фразу из поля verdict. "
    "Используй только числа из фактов, записывай их так же. Если есть поле driver, одной фразой объясни причину. "
    "Не придумывай время суток, погоду, источники, диагнозы и медицинские советы. Не используй иностранные слова и иероглифы."
)
SYSTEM_INTENT = (
    "Разбери вопрос пользователя о воздухе и горах. Верни только JSON вида "
    "{\"kind\": \"air\" или \"trail\" или \"unknown\", \"target\": точное название из списка или null, "
    "\"profile\": \"general\" или \"child\" или \"asthma\" или \"runner\" или null}. Без пояснений."
)
SYSTEM_OPS = (
    "Ты ИИ-помощник оператора SmogRoute. По списку проблем объясни простыми словами, только по-русски, что сломано "
    "и какой первый шаг сделать. 2–3 предложения, без списков. Не придумывай числа и названия, которых нет во входных данных."
)


def numbers_in(text: str) -> set[float]:
    out = set()
    for m in re.finditer(r"-?\d+(?:[.,]\d+)?", text):
        try:
            out.add(round(abs(float(m.group().replace(",", "."))), 1))
        except ValueError:
            pass
    return out


def _allowed(facts) -> set[float]:
    vals: set[float] = set()

    def walk(x):
        if isinstance(x, bool) or x is None:
            return
        if isinstance(x, (int, float)):
            vals.add(round(abs(float(x)), 1))
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)
    walk(facts)
    return vals


CJK = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")
# Phrases that contradict a verdict. If the model writes one, its text is rejected.
FORBIDDEN = {
    "go_now": ["не выходить", "остаться дома", "лучше подождать", "не стоит выходить"],
    "wait": ["можно выходить сейчас", "не выходить", "остаться дома", "безопасно выходить"],
    "avoid": ["можно выходить сейчас", "лучше подождать", "безопасно выходить", "выходить можно"],
}


def validate(text: str | None, facts, verdict_key: str | None = None) -> bool:
    """A model text is shown only if all of these hold:
    it is Russian (no CJK characters, most letters Cyrillic); every Latin word and every number comes from the facts;
    it names the verdict in the facts and does not contradict it. Anything else falls back to the template."""
    if not text or len(text) > 700 or CJK.search(text):
        return False
    letters = [c for c in text if c.isalpha()]
    if not letters or sum(1 for c in letters if "а" <= c.lower() <= "я" or c in "ёЁ") / len(letters) < 0.6:
        return False
    facts_text = json.dumps(facts, ensure_ascii=False).lower()
    if any(w.lower() not in facts_text for w in re.findall(r"[A-Za-z]{3,}", text)):
        return False
    allowed = _allowed(facts)
    # "PM2.5" is a name, not a number; strip it before checking the numbers.
    if not all(n in allowed for n in numbers_in(re.sub(r"PM2\.5", "", text))):
        return False
    low = text.lower()
    if verdict_key:
        if VERDICT_RU.get(verdict_key, "") not in low:
            return False
        if any(f in low for f in FORBIDDEN.get(verdict_key, [])):
            return False
    return True


# ---------- facts: the numbers the model may talk about ----------

def air_facts(advice: dict, district: str) -> dict:
    steps = advice["steps"]
    best = max(steps, key=lambda s: s["p_below_threshold"])
    return {
        "district": district,
        "profile": PROFILE_RU.get(advice["profile"], advice["profile"]),
        "verdict": VERDICT_RU.get(advice["verdict"], advice["verdict"]),
        "threshold_ug_m3": advice["threshold"],
        "hours_checked": len(steps),
        "pm25_next_hour": round(steps[0]["point"], 1),
        "best_hour_ahead": best["hours_ahead"],
        "best_chance_percent": round(best["p_below_threshold"] * 100),
        "data_sources": advice.get("data_sources", []),
    }


def driver_note(wind_ms: float | None, pm25_last: float | None) -> str | None:
    """Why the air is like this, from numbers the code measured. Stated as a rule, never as a guess."""
    if wind_ms is None:
        return None
    if wind_ms < 2.0:
        return f"слабый ветер {round(wind_ms, 1)} м/с: примесь скапливается у земли"
    return f"ветер {round(wind_ms, 1)} м/с помогает рассеивать примесь"


def trail_facts(hiking: dict) -> dict:
    hours = hiking["hours"]
    best = max(hours, key=lambda h: h.get("score") or 0)
    good = [h for h in hours if h.get("verdict") == "good"]
    temps = [h["temperature_c"] for h in hours if h.get("temperature_c") is not None]
    winds = [h["wind_ms"] for h in hours if h.get("wind_ms") is not None]
    return {
        "place": hiking["place"],
        "elevation_m": hiking["elevation_m"],
        "hours_total": len(hours),
        "hours_good": len(good),
        "best_hour_utc": best["observed_at"][11:16],
        "best_score": best.get("score"),
        "min_temp_c": round(min(temps), 1) if temps else None,
        "max_wind_ms": round(max(winds), 1) if winds else None,
        "sources": hiking.get("sources_used", []),
    }


def ops_facts(report: dict) -> dict:
    return {"ok": report["ok"], "problems_count": len(report["problems"]),
            "problems": report["problems"][:10],
            "sources_state": {s["source"]: s["state"] for s in report["sources"]}}


# ---------- deterministic text (always available) ----------

def air_text(f: dict) -> str:
    return (f"{f['district']}: для профиля «{f['profile']}» вердикт — {f['verdict']}. "
            f"Прогноз PM2.5 на ближайший час — {f['pm25_next_hour']} мкг/м³. "
            f"Лучший шанс уложиться в порог {f['threshold_ug_m3']} мкг/м³ — через {f['best_hour_ahead']} ч "
            f"({f['best_chance_percent']}%).")


def trail_text(f: dict) -> str:
    return (f"{f['place']} ({f['elevation_m']} м): хороших часов {f['hours_good']} из {f['hours_total']}. "
            f"Лучшее время — {f['best_hour_utc']} UTC, балл {f['best_score']}.")


def ops_text(f: dict) -> str:
    if f["ok"]:
        return "Всё в норме: проблем нет."
    head = f"Требует внимания: {f['problems_count']} проблем. Первые: "
    return head + "; ".join(f["problems"][:3]) + ". Полный отчёт: scripts/check_data.py."


def brief_user_message(facts: dict) -> str:
    """Facts are passed as JSON so the model cannot mix up fields; the driver is included only when measured."""
    return "Факты (JSON): " + json.dumps(facts, ensure_ascii=False)


# ---------- question routing ----------

def _name_tokens(name: str) -> list[str]:
    """Words of the Russian and English names, long enough to be distinctive (e.g. 'талгар', 'almaly')."""
    parts = re.findall(r"[\w]+", _norm(name).replace("(", " ").replace(")", " "))
    return [p for p in parts if len(p) >= 5]


def _norm(text: str) -> str:
    """Lower case and ё→е, so 'ребёнком' and 'ребенком' match the same stem."""
    return text.lower().replace("ё", "е")


def match_target(question: str, names: list[str]) -> str | None:
    q = _norm(question)
    best, best_score = None, 0
    for name in names:
        score = sum(1 for tok in _name_tokens(name) if tok in q)
        if score > best_score:
            best, best_score = name, score
    return best


def keyword_intent(question: str, air_names: list[str], trail_names: list[str]) -> dict:
    q = _norm(question)
    profile = next((p for p, words in PROFILE_WORDS.items() if any(w in q for w in words)), None)
    in_trail = match_target(question, trail_names)
    in_air = match_target(question, air_names)
    if in_trail and not in_air:
        kind, target = "trail", in_trail
    elif in_air and not in_trail:
        kind, target = "air", in_air
    elif any(w in q for w in TRAIL_WORDS) and not any(w in q for w in AIR_WORDS):
        kind, target = "trail", in_trail
    elif any(w in q for w in AIR_WORDS):
        kind, target = "air", in_air
    else:
        kind, target = "unknown", None
    return {"kind": kind, "target": target, "profile": profile, "source": "keywords"}


def model_intent(raw: str | None, air_names: list[str], trail_names: list[str]) -> dict | None:
    """Accepts the model's JSON only if its target is one of the known names; otherwise None."""
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    kind = data.get("kind")
    target = data.get("target")
    profile = data.get("profile")
    if kind not in {"air", "trail", "unknown"}:
        return None
    names = air_names if kind == "air" else trail_names if kind == "trail" else []
    if target is not None and target not in names:
        return None
    if profile not in (None, *PROFILE_RU.keys()):
        profile = None
    return {"kind": kind, "target": target, "profile": profile, "source": "model"}
