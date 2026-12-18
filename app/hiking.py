"""Mountain adjustments and a rule-based hiking score. Thresholds are simple, documented and configurable.

Temperature is corrected from the model's grid elevation to the trail elevation with the standard lapse rate
(6.5 °C per km, a standard-atmosphere average; real lapse rates vary with weather and time of day).
The freezing level is estimated as elevation + T / lapse, which is a rough guide, not a sounding.
"""
LAPSE_C_PER_M = 0.0065

SCORE_RULES = [
    # (name, test function on the hourly row, penalty)
    ("heavy rain", lambda r: (r.get("precip_mm") or 0) >= 1.0, 40),
    ("light rain", lambda r: 0.2 <= (r.get("precip_mm") or 0) < 1.0, 15),
    ("likely precipitation", lambda r: (r.get("precip_prob_pct") or 0) >= 60, 15),
    ("strong gusts", lambda r: (r.get("gust_ms") or 0) >= 15, 40),
    ("gusty", lambda r: 10 <= (r.get("gust_ms") or 0) < 15, 20),
    ("breezy", lambda r: 7 <= (r.get("gust_ms") or 0) < 10, 8),
    ("severe cold", lambda r: r.get("temperature_c") is not None and r["temperature_c"] < -15, 25),
    ("cold", lambda r: r.get("temperature_c") is not None and -15 <= r["temperature_c"] < -5, 10),
    ("very hot", lambda r: r.get("temperature_c") is not None and r["temperature_c"] > 30, 20),
    ("hot", lambda r: r.get("temperature_c") is not None and 28 < r["temperature_c"] <= 30, 10),
]


def adjust_temperature(t_c: float | None, model_elev_m: float | None, trail_elev_m: float) -> float | None:
    """Temperature at trail elevation. If the source did not report its grid elevation, return the value unchanged."""
    if t_c is None or model_elev_m is None:
        return t_c
    return t_c - LAPSE_C_PER_M * (trail_elev_m - model_elev_m)


def freezing_level_m(t_c: float | None, model_elev_m: float | None) -> float | None:
    if t_c is None or model_elev_m is None:
        return None
    return round(model_elev_m + t_c / LAPSE_C_PER_M, 0)


def score(row: dict) -> dict:
    points, reasons = 100, []
    for name, test, penalty in SCORE_RULES:
        if test(row):
            points -= penalty
            reasons.append(name)
    points = max(points, 0)
    verdict = "good" if points >= 70 else "marginal" if points >= 40 else "poor"
    return {"score": points, "verdict": verdict, "reasons": reasons}
