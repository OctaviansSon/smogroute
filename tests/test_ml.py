"""ML model selection and anomaly detection, tested on synthetic arrays inside the tests only."""
from datetime import datetime, timedelta

import numpy as np
import pytest

from app import ml
from app.forecast import Series


def _series(n=400, seed=0, nonlinear=False):
    rng = np.random.default_rng(seed)
    hours = np.arange(n) % 24
    wind = 2 + np.sin(np.arange(n) / 9) + rng.normal(0, 0.1, n)
    pm = 30 + 10 * np.sin(np.arange(n) / 20) + rng.normal(0, 1.5, n)
    if nonlinear:   # a rule a linear model cannot express: high PM when the wind is low at night
        pm = pm + np.where((wind < 1.5) & (hours < 6), 25, 0)
    return Series(hours=hours, pm25=pm, wind=wind)


def test_compare_reports_all_four_models_and_a_choice():
    r = ml.compare_models(_series(), horizon=6)
    assert set(r["mae"]) == {"linear_ridge", "gradient_boosting", "persistence", "climatology"}
    assert r["chosen"] in {"linear_ridge", "gradient_boosting"}
    assert r["test_points"] >= ml.MIN_TEST_POINTS


def test_boosted_model_is_chosen_only_when_it_wins_by_the_margin():
    r = ml.compare_models(_series(nonlinear=True, n=800), horizon=1)
    expected = "gradient_boosting" if r["mae"]["gradient_boosting"] < r["mae"]["linear_ridge"] * (1 - ml.MARGIN) else "linear_ridge"
    assert r["chosen"] == expected


def test_too_little_history_is_an_error_not_a_guess():
    with pytest.raises(ValueError, match="need more history"):
        ml.compare_models(_series(n=60), horizon=6)


def test_stuck_sensor_is_flagged_as_stuck():
    n = 60
    pm = np.full(n, 20.0) + np.random.default_rng(1).normal(0, 1, n)
    pm[20:30] = 55.0                    # ten identical hours
    times = [datetime(2026, 12, 1) + timedelta(hours=i) for i in range(n)]
    flags = ml.detect_anomalies(times, pm, np.full(n, 2.0))
    stuck = [f for f in flags if f["reason"] == "stuck"]
    assert len(stuck) == 10 and stuck[0]["pm25"] == 55.0


def test_spike_is_flagged_as_spike():
    n = 60
    rng = np.random.default_rng(2)
    pm = 20 + rng.normal(0, 1, n)
    pm[30] = 150.0
    times = [datetime(2026, 12, 1) + timedelta(hours=i) for i in range(n)]
    flags = ml.detect_anomalies(times, pm, np.full(n, 2.0))
    assert any(f["reason"] == "spike" and f["pm25"] == 150.0 for f in flags)


def test_clean_series_has_no_rule_flags():
    rng = np.random.default_rng(3)
    n = 80
    pm = 20 + rng.normal(0, 1, n)
    times = [datetime(2026, 12, 1) + timedelta(hours=i) for i in range(n)]
    flags = ml.detect_anomalies(times, pm, np.full(n, 2.0))
    assert not [f for f in flags if f["reason"] in {"stuck", "spike"}]
