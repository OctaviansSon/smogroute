import numpy as np

from app.forecast import MIN_HISTORY, Series, advise, evaluate, fit, prob_below, predict_next


def _sample_series(n=24 * 40, seed=1):
    rng = np.random.default_rng(seed)
    hours = np.arange(n) % 24
    night = ((hours >= 20) | (hours <= 6)).astype(float)
    wind = np.where(night > 0, 0.8, 3.0) + rng.normal(0, 0.1, n)
    pm = 20 + 30 * night + rng.normal(0, 2, n)
    return Series(hours=hours, pm25=pm, wind=wind)


def test_prob_below_is_a_probability_and_monotone():
    assert 0 < prob_below(20, 5, 15) < 0.5
    assert prob_below(10, 5, 15) > prob_below(20, 5, 15)
    assert prob_below(10, 0, 15) == 1.0


def test_model_beats_persistence_on_daily_cycle():
    e = evaluate(_sample_series(), horizon=6)
    assert e["mae_model"] < e["mae_persistence"]


def test_fit_rejects_short_history():
    s = _sample_series(n=MIN_HISTORY // 2)
    try:
        fit(s, 1)
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_advise_says_go_now_for_clean_air():
    n = 24 * 20
    s = Series(hours=np.arange(n) % 24, pm25=np.full(n, 5.0) + np.random.default_rng(0).normal(0, 0.5, n),
               wind=np.full(n, 3.0))
    assert advise(s, "child", 3)["verdict"] == "go_now"


def test_advise_says_avoid_for_very_polluted_air():
    n = 24 * 20
    s = Series(hours=np.arange(n) % 24, pm25=np.full(n, 150.0) + np.random.default_rng(0).normal(0, 1, n),
               wind=np.full(n, 3.0))
    assert advise(s, "child", 3)["verdict"] == "avoid"


def test_predict_next_band_is_ordered():
    f = predict_next(_sample_series(), 3)
    assert f["lower80"] <= f["point"] <= f["upper80"]


def test_sparse_hours_do_not_crash_the_model():
    # data only for a few hours of the day: climatology must not turn into NaN
    n = 60
    hours = np.array([12, 13, 14] * 20)
    pm = np.linspace(10, 30, n)
    s = Series(hours=hours, pm25=pm, wind=np.full(n, 2.0))
    f = predict_next(s, 1)
    assert np.isfinite(f["point"]) and np.isfinite(f["sigma"])


def test_non_finite_history_is_a_clean_value_error():
    n = 60
    pm = np.linspace(10, 30, n)
    pm[5] = np.nan
    s = Series(hours=np.arange(n) % 24, pm25=pm, wind=np.full(n, 2.0))
    import pytest
    with pytest.raises(ValueError):
        fit(s, 1)
