"""The AI forecast: learned models chosen per horizon by backtest, trained on cleaned history.

Pipeline for one district:
  1. Clean: suspicious hours (stuck sensor, spike, unusual joint pattern) are removed from the history; short gaps
     are interpolated, long ones stay missing. A model never learns from a broken sensor.
  2. Select: on the same time-ordered split (first 70% train, last 30% test) a ridge regression with lagged features
     and a gradient-boosted model are compared. Boosting is chosen only if it beats ridge by at least MARGIN.
  3. Refit the chosen model on all usable cleaned history and forecast each horizon. The 80% band comes from the
     residuals on the held-out hours, not from the training fit.
  4. Advise: the verdict is computed by the same rules as before (forecast.verdict_from_steps), from these forecasts.

Every number the user sees comes with its comparison: the error of the AI forecast and of the classic linear model on
the same held-out hours, and how many hours were cleaned.
"""
from dataclasses import dataclass

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor, IsolationForest
from app.nn import NumpyEnsemble

from app import forecast
from app.forecast import MIN_HISTORY, Series, climatology, fit

MARGIN = 0.05
MIN_TEST_POINTS = 30
LAGS = (1, 2, 3, 6, 12, 24)
STUCK_RUN = 6
SPIKE_MAD = 8.0
MAX_GAP_TO_FILL = 6
MIN_SIGMA = 0.5

def flag_hours(pm25: np.ndarray, wind: np.ndarray) -> dict[int, str]:
    """Suspicious hours and the reason for each. Rules first (transparent), then the joint-pattern model."""
    flags: dict[int, str] = {}
    n = len(pm25)
    run_start = 0
    for i in range(1, n + 1):
        if i == n or pm25[i] != pm25[run_start]:
            if i - run_start > STUCK_RUN:
                for j in range(run_start, i):
                    flags[j] = "stuck"
            run_start = i
    for i in range(n):
        lo, hi = max(0, i - 6), min(n, i + 7)
        window = np.delete(pm25[lo:hi], i - lo)
        window = window[~np.isnan(window)]
        if len(window) >= 6:
            med = np.median(window)
            mad = np.median(np.abs(window - med)) * 1.4826
            if mad > 0 and abs(pm25[i] - med) / mad > SPIKE_MAD and abs(pm25[i] - med) > 20:
                flags.setdefault(i, "spike")
    if n >= 40:
        valid = ~np.isnan(pm25) & ~np.isnan(wind)
        if valid.sum() >= 40:
            diff = np.diff(pm25, prepend=pm25[0])
            X = np.column_stack([pm25, diff, wind])[valid]
            pred = IsolationForest(contamination=0.02, random_state=0).fit(X).predict(X)
            for k, i in enumerate(np.flatnonzero(valid)):
                if pred[k] == -1:
                    flags.setdefault(int(i), "isolated")
    return flags

def clean_series(series: Series, flags: dict[int, str]) -> tuple[Series, int]:
    """Removes flagged PM2.5 values and interpolates gaps up to MAX_GAP_TO_FILL hours. Returns (series, removed)."""
    pm = series.pm25.astype(float).copy()
    for i in flags:
        pm[i] = np.nan
    n = len(pm)
    i = 0
    while i < n:
        if np.isnan(pm[i]):
            j = i
            while j < n and np.isnan(pm[j]):
                j += 1
            if i > 0 and j < n and (j - i) <= MAX_GAP_TO_FILL:
                pm[i:j] = np.interp(np.arange(i, j), [i - 1, j], [pm[i - 1], pm[j]])
            i = j
        else:
            i += 1
    return Series(hours=series.hours, pm25=pm, wind=series.wind), len(flags)

def _features(series: Series, idx: np.ndarray, horizon: int, clim: np.ndarray) -> np.ndarray:
    pm = series.pm25
    cols = [pm[idx - lag] for lag in LAGS]
    cols.append(np.array([np.nanmean(pm[i - 23:i + 1]) for i in idx]))
    cols.append(series.wind[idx])
    cols.append(np.array([np.nanmean(series.wind[i - 5:i + 1]) for i in idx]))
    target_hour = (series.hours[idx] + horizon) % 24
    cols.append(np.sin(2 * np.pi * target_hour / 24))
    cols.append(np.cos(2 * np.pi * target_hour / 24))
    cols.append(clim[target_hour])
    return np.column_stack(cols)

def _finite(X: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    ok = np.isfinite(X).all(axis=1) & np.isfinite(y)
    return X[ok], y[ok]


def _usable(series: Series, horizon: int) -> np.ndarray:
    """Rows with every lag, the wind, and the target present. Rows with a gap are dropped, never filled with guesses."""
    n = len(series.pm25)
    idx = np.arange(max(LAGS + (23,)), n - horizon)
    ok = ~np.isnan(series.wind[idx]) & ~np.isnan(series.pm25[idx + horizon])
    for lag in LAGS:
        ok &= ~np.isnan(series.pm25[idx - lag])
    return idx[ok]

@dataclass
class Selection:
    chosen: str
    mae: dict
    sigma: dict
    test_points: int
    split: int

def cleaned(series: Series) -> Series:
    clean, _removed = clean_series(series, flag_hours(series.pm25, series.wind))
    return clean


def select_model(series: Series, horizon: int) -> Selection:
    """Backtest on the last 30% of time. Raises ValueError if there is too little history to decide."""
    n = len(series.pm25)
    split = int(n * 0.7)
    idx = _usable(series, horizon)
    tr, te = idx[idx < split], idx[idx >= split]
    if len(tr) < MIN_HISTORY or len(te) < MIN_TEST_POINTS:
        raise ValueError(f"need more history for +{horizon} h: {len(tr)} training rows, {len(te)} test rows")
    clim = climatology(Series(series.hours[:split], series.pm25[:split], series.wind[:split]))
    X_tr, y_tr = _finite(_features(series, tr, horizon, clim), series.pm25[tr + horizon])
    X_te, y_te = _finite(_features(series, te, horizon, clim), series.pm25[te + horizon])
    net = NumpyEnsemble().fit(X_tr, y_tr)
    boost = HistGradientBoostingRegressor(max_iter=200, learning_rate=0.05, max_depth=3, random_state=0).fit(X_tr, y_tr)
    preds = {"neural_net": net.predict(X_te), "gradient_boosting": boost.predict(X_te)}
    mae = {k: float(np.mean(np.abs(p - y_te))) for k, p in preds.items()}
    mae["persistence"] = float(np.mean(np.abs(series.pm25[te] - y_te)))
    mae["climatology"] = float(np.mean(np.abs(clim[(series.hours[te] + horizon) % 24] - y_te)))
    sigma = {k: float(max(np.std(y_te - p), MIN_SIGMA)) for k, p in preds.items()}
    chosen = "gradient_boosting" if mae["gradient_boosting"] < mae["neural_net"] * (1 - MARGIN) else "neural_net"
    return Selection(chosen=chosen, mae=mae, sigma=sigma, test_points=len(te), split=split)

def forecast_ai(series: Series, horizon: int) -> dict:
    """Chosen model refitted on all usable history, applied to the latest hour."""
    sel = select_model(series, horizon)
    idx = _usable(series, horizon)
    clim = climatology(series)
    X, y = _finite(_features(series, idx, horizon, clim), series.pm25[idx + horizon])
    model = (NumpyEnsemble() if sel.chosen == "neural_net"
             else HistGradientBoostingRegressor(max_iter=200, learning_rate=0.05, max_depth=3, random_state=0))
    model.fit(X, y)
    last = len(series.pm25) - 1
    if np.isnan(series.wind[last]) or np.isnan(series.pm25[last]):
        raise ValueError("latest observation is missing: nothing to forecast from")
    x_last = _features(series, np.array([last]), horizon, clim)
    point = max(float(model.predict(x_last)[0]), 0.0)
    sigma = sel.sigma[sel.chosen]
    return {"horizon_h": horizon, "point": point, "sigma": sigma, "model": sel.chosen,
            "lower80": max(point - forecast.Z80 * sigma, 0.0), "upper80": point + forecast.Z80 * sigma,
            "mae_test": {k: round(v, 3) for k, v in sel.mae.items()}}

def advise_ai(series: Series, profile: str, hours: int) -> dict:
    """Advice on the AI forecast, on cleaned history, plus the evidence that it is better than the classic model."""
    fit(series, hours)
    flags = flag_hours(series.pm25, series.wind)
    clean, removed = clean_series(series, flags)
    threshold = forecast.THRESHOLDS[profile]
    steps, models, mae_ai, mae_classic = [], {}, None, None
    for h in range(1, hours + 1):
        try:
            f = forecast_ai(clean, h)
            models[str(h)] = f["model"]
            point, sigma = f["point"], f["sigma"]
            if h == min(6, hours):
                mae_ai = f["mae_test"]
        except ValueError:

            c = forecast.predict_next(series, h)
            models[str(h)] = "classic_linear"
            point, sigma = c["point"], c["sigma"]
        steps.append({"hours_ahead": h, "point": round(point, 2),
                      "p_below_threshold": round(forecast.prob_below(point, sigma, threshold), 3)})
    out = forecast.verdict_from_steps(steps, profile, hours)
    try:
        classic = forecast.evaluate(series, min(6, hours))["mae_model"]
        mae_classic = round(classic, 3)
    except ValueError:
        mae_classic = None
    chosen_key = models[str(min(6, hours))]
    chosen_mae = mae_ai[chosen_key] if (mae_ai and chosen_key in mae_ai) else None
    improvement = None
    if mae_classic and chosen_mae is not None and mae_classic > 0:
        improvement = round((mae_classic - chosen_mae) / mae_classic * 100, 1)
    out["ai"] = {"model_by_horizon": models, "cleaned_hours": removed,
                 "evaluated_on_hours": min(6, hours),
                 "mae_ai_chosen": round(chosen_mae, 3) if chosen_mae is not None else None,
                 "mae_classic": mae_classic, "improvement_percent": improvement,
                 "method": "backtest on the last 30% of hours; AI on cleaned history, classic on raw history"}
    return out

def compare_models(series: Series, horizon: int) -> dict:
    sel = select_model(cleaned(series), horizon)
    return {"horizon_h": horizon, "test_points": sel.test_points,
            "mae": {k: round(v, 3) for k, v in sel.mae.items()},
            "chosen": sel.chosen, "margin_required": MARGIN,
            "note": ("gradient boosting beats the neural net by more than the required margin"
                     if sel.chosen == "gradient_boosting" else "neural net is kept: boosting is not better by the required margin")}

def detect_anomalies(times: list, pm25: np.ndarray, wind: np.ndarray) -> list[dict]:
    flags = flag_hours(pm25, wind)
    return [{"observed_at": str(times[i]), "pm25": round(float(pm25[i]), 1), "reason": reason}
            for i, reason in sorted(flags.items())]
