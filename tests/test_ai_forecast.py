"""The AI forecast pipeline: cleaning, per-horizon selection, the advice on top, and the evidence it reports."""
from datetime import datetime, timedelta

import numpy as np
import pytest

from app import ml
from app.forecast import Series
from app.database import SessionLocal
from app.models import District, Reading, WeatherObs


def _series(n=400, seed=0):
    rng = np.random.default_rng(seed)
    hours = np.arange(n) % 24
    wind = 2 + np.sin(np.arange(n) / 9) + rng.normal(0, 0.1, n)
    pm = 30 + 10 * np.sin(np.arange(n) / 20) + rng.normal(0, 1.5, n)
    return Series(hours=hours, pm25=pm, wind=wind)


def test_clean_removes_flagged_hours_and_fills_only_short_gaps():
    s = Series(hours=np.arange(20) % 24, pm25=np.arange(20, dtype=float), wind=np.full(20, 2.0))
    clean, removed = ml.clean_series(s, {5: "spike", 6: "spike", 10: "stuck", 11: "stuck", 12: "stuck", 13: "stuck",
                                         14: "stuck", 15: "stuck", 16: "stuck", 17: "stuck", 18: "stuck"})
    assert removed == 11
    assert clean.pm25[5] == pytest.approx(np.interp(5, [4, 7], [4, 7]))   # short gap: interpolated
    assert np.isnan(clean.pm25[12])                                      # long gap (9 h): stays missing


def test_stuck_and_spike_flags():
    pm = np.full(60, 20.0) + np.random.default_rng(1).normal(0, 1, 60)
    pm[20:30] = 55.0
    pm[45] = 180.0
    flags = ml.flag_hours(pm, np.full(60, 2.0))
    assert all(flags[i] == "stuck" for i in range(20, 30))
    assert flags.get(45) == "spike"


def test_selection_reports_all_candidates_and_a_consistent_choice():
    sel = ml.select_model(_series(), horizon=6)
    assert set(sel.mae) == {"linear_ridge", "gradient_boosting", "persistence", "climatology"}
    expected = "gradient_boosting" if sel.mae["gradient_boosting"] < sel.mae["linear_ridge"] * (1 - ml.MARGIN) else "linear_ridge"
    assert sel.chosen == expected


def test_selection_refuses_to_guess_with_too_little_history():
    with pytest.raises(ValueError, match="need more history"):
        ml.select_model(_series(n=60), horizon=6)


def test_advise_ai_returns_verdict_and_the_evidence_block():
    out = ml.advise_ai(_series(), "child", 12)
    assert out["verdict"] in {"go_now", "wait", "avoid"} and len(out["steps"]) == 12
    ai = out["ai"]
    assert set(ai["model_by_horizon"]) == {str(h) for h in range(1, 13)}
    assert set(ai["model_by_horizon"].values()) <= {"linear_ridge", "gradient_boosting"}
    assert ai["cleaned_hours"] >= 0 and ai["evaluated_on_hours"] == 6
    assert ai["mae_classic"] is None or ai["mae_classic"] > 0


def test_advice_endpoint_defaults_to_ai_and_keeps_classic_available(client):
    t0 = datetime(2026, 11, 1, 0)
    with SessionLocal() as db:
        d = District(name="AI district", lat=43.2, lon=76.9)
        db.add(d)
        db.flush()
        for i in range(400):
            ts = t0 + timedelta(hours=i)
            db.add(Reading(district_id=d.id, observed_at=ts, pm25=20 + 5 * np.sin(i / 7), source="openaq"))
            db.add(WeatherObs(district_id=d.id, observed_at=ts, wind_speed=2 + np.sin(i / 6), temperature=-3.0))
        db.commit()
        did = d.id
    ai = client.get(f"/advice/{did}", params={"profile": "general", "hours": 6}).json()
    assert "ai" in ai and ai["ai"]["evaluated_on_hours"] == 6
    classic = client.get(f"/advice/{did}", params={"profile": "general", "hours": 6, "model": "classic"}).json()
    assert "ai" not in classic and classic["verdict"] in {"go_now", "wait", "avoid"}
