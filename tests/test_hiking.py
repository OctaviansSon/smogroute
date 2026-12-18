import pytest

from app import hiking


def test_lapse_rate_moves_temperature_down_with_altitude():
    # model grid at 1000 m says +5 °C; trail at 2500 m is 1500 m higher: 5 - 0.0065 * 1500 = -4.75
    assert hiking.adjust_temperature(5.0, 1000.0, 2500.0) == pytest.approx(-4.75)


def test_missing_model_elevation_leaves_temperature_unchanged():
    assert hiking.adjust_temperature(5.0, None, 2500.0) == 5.0


def test_freezing_level_estimate():
    # 0 °C at 1000 m with 5 °C -> freezing level about 1000 + 5 / 0.0065 = 1769 m
    assert hiking.freezing_level_m(5.0, 1000.0) == pytest.approx(1769, abs=1)


def test_good_conditions_score_high():
    r = hiking.score({"temperature_c": 8.0, "wind_ms": 2.0, "gust_ms": 4.0, "precip_mm": 0.0, "precip_prob_pct": 5})
    assert r["verdict"] == "good" and r["score"] == 100


def test_storm_scores_poor_with_reasons():
    r = hiking.score({"temperature_c": -18.0, "gust_ms": 17.0, "precip_mm": 2.0, "precip_prob_pct": 90})
    assert r["verdict"] == "poor"
    assert {"heavy rain", "strong gusts", "severe cold"} <= set(r["reasons"])
    assert r["score"] == 0
