"""Forecasting and advice logic. Pure functions on numpy arrays, so they are testable without a database.

Model (one linear model per horizon h, fitted on the district's own history):
    pm25[t+h] ~ 1 + pm25[t] + climatology[hour(t+h)] + wind[t] + sin(hour) + cos(hour)
Baselines for the evaluation:
    persistence : pm25[t+h] = pm25[t]
    climatology : pm25[t+h] = mean PM2.5 over all history at the same hour of day
The 80% band uses the residual standard deviation on the training data (not calibrated out of sample).
"""
import math
from dataclasses import dataclass

import numpy as np

MIN_HISTORY = 48   # aligned hours needed before a model is fitted
Z80 = 1.2816       # 80% two-sided normal quantile
THRESHOLDS = {"general": 35.0, "child": 15.0, "asthma": 15.0, "runner": 25.0}  # µg/m³, configurable, not medical advice


@dataclass
class Series:
    hours: np.ndarray   # hour of day (0..23), one per sample
    pm25: np.ndarray    # hourly PM2.5, consecutive hours
    wind: np.ndarray    # wind speed aligned with pm25; NaN where weather is missing


def climatology(series: Series) -> np.ndarray:
    """Mean PM2.5 per hour of day (length 24). Hours with no data fall back to the overall mean, never NaN."""
    overall = float(np.mean(series.pm25))
    out = np.full(24, overall)
    for h in range(24):
        vals = series.pm25[series.hours == h]
        if vals.size:
            out[h] = float(vals.mean())
    return out


def _features(series: Series, idx: np.ndarray, clim: np.ndarray, horizon: int) -> np.ndarray:
    # The series is consecutive hours, so the hour of the target is (hour + horizon) mod 24.
    # This also works for the last index, which has no stored target row.
    angle = 2 * np.pi * series.hours[idx] / 24
    target_hour = (series.hours[idx] + horizon) % 24
    return np.column_stack([
        np.ones(len(idx)),
        series.pm25[idx],
        clim[target_hour],
        series.wind[idx],
        np.sin(angle),
        np.cos(angle),
    ])


def aligned_hours(series: Series, horizon: int) -> int:
    """Training rows the model can use for this horizon: hours with a PM2.5 value and a wind value."""
    n = len(series.pm25)
    idx = np.arange(0, max(n - horizon, 0))
    return int(np.count_nonzero(~np.isnan(series.wind[idx])))


def fit(series: Series, horizon: int):
    """Returns (coefficients, residual_sigma, climatology). Raises ValueError if history is too short."""
    n = len(series.pm25)
    idx = np.arange(0, n - horizon)
    idx = idx[~np.isnan(series.wind[idx])]
    if len(idx) < MIN_HISTORY:
        raise ValueError(f"need {MIN_HISTORY + horizon} aligned hours for +{horizon} h, have {len(idx)}")
    clim = climatology(series)
    X = _features(series, idx, clim, horizon)
    y = series.pm25[idx + horizon]
    if not np.all(np.isfinite(X)) or not np.all(np.isfinite(y)):
        raise ValueError("history contains non-finite values; check the source data")
    try:
        coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    except np.linalg.LinAlgError as e:
        raise ValueError(f"model could not be fitted: {e}")
    sigma = float(np.std(y - X @ coef, ddof=min(X.shape[1], len(y) - 1)))
    return coef, sigma, clim


def predict_next(series: Series, horizon: int) -> dict:
    """Forecast `horizon` hours after the last observation."""
    coef, sigma, clim = fit(series, horizon)
    last = len(series.pm25) - 1
    if np.isnan(series.wind[last]):
        raise ValueError("latest weather observation is missing")
    x = _features(series, np.array([last]), clim, horizon)[0]
    point = float(x @ coef)
    if not (math.isfinite(point) and math.isfinite(sigma)):
        # Starlette refuses NaN/inf in JSON (allow_nan=False), which would surface as a bare 500.
        raise ValueError("forecast is not a finite number; the history has too little variation to fit")
    point = max(point, 0.0)
    return {"point": point, "lower80": max(point - Z80 * sigma, 0.0),
            "upper80": point + Z80 * sigma, "sigma": sigma}


def prob_below(point: float, sigma: float, threshold: float) -> float:
    """P(PM2.5 < threshold) under a normal approximation."""
    if sigma <= 0:
        return 1.0 if point < threshold else 0.0
    return 0.5 * (1 + math.erf((threshold - point) / (sigma * math.sqrt(2))))


def verdict_from_steps(steps: list, profile: str, hours: int) -> dict:
    """Turns per-hour chances into the verdict shown to the user. Shared by the classic and the AI forecast."""
    threshold = THRESHOLDS[profile]
    best = max(steps, key=lambda s: (s["p_below_threshold"], -s["hours_ahead"]))
    if best["p_below_threshold"] < 0.5:
        verdict = "avoid"
        text = f"No window in the next {hours} h looks safe for '{profile}' (threshold {threshold} µg/m³)."
    elif steps[0]["p_below_threshold"] >= 0.5 and best["hours_ahead"] == 1:
        verdict = "go_now"
        text = f"Safe now for '{profile}' (p = {steps[0]['p_below_threshold']:.0%})."
    else:
        verdict = "wait"
        text = f"Best window in {best['hours_ahead']} h for '{profile}' (p = {best['p_below_threshold']:.0%})."
    return {"verdict": verdict, "text": text, "threshold": threshold, "best": best, "steps": steps}


def advise(series: Series, profile: str, hours: int) -> dict:
    """The classic advice: one linear model per horizon. Kept for comparison; the default advice is the AI one."""
    fit(series, hours)   # the longest horizon needs the most history; fail early with the clearest message
    threshold = THRESHOLDS[profile]
    steps = []
    for h in range(1, hours + 1):
        f = predict_next(series, h)
        steps.append({"hours_ahead": h, "point": round(f["point"], 2),
                      "p_below_threshold": round(prob_below(f["point"], f["sigma"], threshold), 3)})
    return verdict_from_steps(steps, profile, hours)


def evaluate(series: Series, horizon: int, train_fraction: float = 0.7) -> dict:
    """Time-ordered backtest: fit on the first part, score on the last part. Lower MAE is better."""
    n = len(series.pm25)
    split = int(n * train_fraction)
    train = Series(series.hours[:split], series.pm25[:split], series.wind[:split])
    coef, _, clim = fit(train, horizon)
    idx = np.arange(split, n - horizon)
    idx = idx[~np.isnan(series.wind[idx])]
    y = series.pm25[idx + horizon]
    model_pred = _features(series, idx, clim, horizon) @ coef
    persist_pred = series.pm25[idx]
    clim_pred = clim[(series.hours[idx] + horizon) % 24]
    mae = lambda p: float(np.mean(np.abs(p - y)))
    return {"horizon_h": horizon, "test_points": int(len(idx)),
            "mae_persistence": round(mae(persist_pred), 3),
            "mae_climatology": round(mae(clim_pred), 3),
            "mae_model": round(mae(model_pred), 3)}


def finite_or_none(obj):
    """Recursively replace NaN and infinity with None. JSON cannot carry them, and Starlette refuses to send them (500)."""
    if isinstance(obj, dict):
        return {k: finite_or_none(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [finite_or_none(v) for v in obj]
    if isinstance(obj, (float, np.floating)):
        return float(obj) if math.isfinite(float(obj)) else None
    if isinstance(obj, np.integer):
        return int(obj)
    return obj
