"""Compare the old Ridge forecaster with the numpy neural network on identical data and split.

Usage:
  docker compose exec api python scripts/compare_nn_ridge.py --all            # every district in the DB
  docker compose exec api python scripts/compare_nn_ridge.py --district 1
  python scripts/compare_nn_ridge.py --synthetic                              # nonlinear demo series, no DB

Both models get the same features (ml._features), the same time split (first 70% train, last 30% test),
and the same horizons. Ridge is fitted here only, as the baseline; the app no longer uses it.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
from sklearn.linear_model import Ridge

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import ml
from app.forecast import Series
from app.nn import NumpyEnsemble

HORIZONS = (1, 6, 12, 24)

def block_bootstrap_mean(d: np.ndarray, block: int = 24, n_boot: int = 2000, seed: int = 0) -> tuple[float, float, float]:
    """Mean of d with a 95% CI from a moving-block bootstrap (hourly errors are autocorrelated, so blocks of 24 h)."""
    rng = np.random.default_rng(seed)
    n = len(d)
    n_blocks = int(np.ceil(n / block))
    starts = rng.integers(0, n, size=(n_boot, n_blocks))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(n_boot, -1)[:, :n] % n
    means = d[idx].mean(axis=1)
    return float(d.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))

def verdict(ci_low: float, ci_high: float) -> str:
    """Difference is NN minus Ridge: negative means the network has the lower error."""
    if ci_high < 0:
        return "NN better"
    if ci_low > 0:
        return "Ridge better"
    return "no clear difference"

def compare(series: Series, horizon: int) -> dict:
    series = ml.cleaned(series)
    """Ridge, 3-seed neural net ensemble and naive baselines on the same test rows (last 30% of time)."""
    idx = ml._usable(series, horizon)
    n = len(series.pm25)
    split = int(n * 0.7)
    tr, te = idx[idx < split], idx[idx >= split]
    clim = ml.climatology(Series(series.hours[:split], series.pm25[:split], series.wind[:split]))
    X_tr, y_tr = ml._finite(ml._features(series, tr, horizon, clim), series.pm25[tr + horizon])
    X_te_raw, y_te_raw = ml._features(series, te, horizon, clim), series.pm25[te + horizon]
    ok_te = np.isfinite(X_te_raw).all(axis=1) & np.isfinite(y_te_raw)
    te, X_te, y_te = te[ok_te], X_te_raw[ok_te], y_te_raw[ok_te]

    p_ridge = Ridge(alpha=1.0).fit(X_tr, y_tr).predict(X_te)
    ensemble = NumpyEnsemble().fit(X_tr, y_tr)
    nn_preds = [m.predict(X_te) for m in ensemble.models]
    p_nn = np.mean(nn_preds, axis=0)
    p_persist = series.pm25[te]
    p_clim = clim[(series.hours[te] + horizon) % 24]

    err_ridge = np.abs(p_ridge - y_te)
    err_nn = np.abs(p_nn - y_te)
    d = err_nn - err_ridge
    diff, lo, hi = block_bootstrap_mean(d)
    seed_mae = [float(np.mean(np.abs(p - y_te))) for p in nn_preds]
    return {"horizon_h": horizon, "train_rows": int(len(tr)), "test_rows": int(len(te)),
            "mae_ridge": round(float(err_ridge.mean()), 3),
            "mae_neural_net": round(float(err_nn.mean()), 3),
            "nn_seed_sd": round(float(np.std(seed_mae)), 3),
            "mae_persistence": round(float(np.mean(np.abs(p_persist - y_te))), 3),
            "mae_climatology": round(float(np.mean(np.abs(p_clim - y_te))), 3),
            "diff_nn_minus_ridge": round(diff, 3), "diff_ci_low": round(lo, 3), "diff_ci_high": round(hi, 3),
            "verdict": verdict(lo, hi),
            "nn_vs_ridge_percent": round(100 * (float(err_nn.mean()) - float(err_ridge.mean())) / float(err_ridge.mean()), 1)}

def synthetic_series(days: int = 120, seed: int = 0) -> Series:
    """Hourly PM2.5 with a nonlinear wind effect: ventilation removes pollution exponentially."""
    rng = np.random.default_rng(seed)
    n = 24 * days
    hours = np.arange(n) % 24
    wind = np.abs(np.convolve(rng.normal(0, 1.0, n), np.ones(6) / 6, mode="same")) * 2 + 0.2
    pm = np.zeros(n)
    pm[0] = 30.0
    for t in range(1, n):
        diurnal = 8.0 * np.sin(2 * np.pi * hours[t] / 24)
        pm[t] = 0.55 * pm[t - 1] + 40.0 * np.exp(-1.5 * wind[t]) + diurnal + rng.normal(0, 1.5)
    return Series(hours=hours, pm25=np.clip(pm, 0, None), wind=wind)

def run(series_by_name: dict[str, Series], out_dir: str) -> None:
    rows = []
    for name, series in series_by_name.items():
        for h in HORIZONS:
            try:
                r = compare(series, h)
            except ValueError as e:
                print(f"{name} +{h} h: skipped ({e})")
                continue
            rows.append({"series": name, **r})
            print(f"{name:>12} +{h:>2} h  ridge {r['mae_ridge']:>7.3f}  NN {r['mae_neural_net']:>7.3f} "
                  f"(seed sd {r['nn_seed_sd']:.3f})  diff {r['diff_nn_minus_ridge']:+.3f} "
                  f"[{r['diff_ci_low']:+.3f}, {r['diff_ci_high']:+.3f}]  {r['verdict']}  "
                  f"persist {r['mae_persistence']:.3f}  clim {r['mae_climatology']:.3f}")
    if not rows:
        print("no district had enough history: nothing to report")
        return
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "report.json"), "w", encoding="utf-8") as f:
        json.dump({"seeds": 3, "horizons": list(HORIZONS), "rows": rows}, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8") as f:
        f.write("| series | +h | test rows | Ridge | NN (3-seed) | NN seed sd | NN-Ridge [95% CI] | verdict | persistence | climatology |\n")
        f.write("|---|---|---|---|---|---|---|---|---|---|\n")
        for r in rows:
            f.write(f"| {r['series']} | {r['horizon_h']} | {r['test_rows']} | {r['mae_ridge']} | {r['mae_neural_net']} | "
                    f"{r['nn_seed_sd']} | {r['diff_nn_minus_ridge']:+} [{r['diff_ci_low']:+}, {r['diff_ci_high']:+}] | "
                    f"{r['verdict']} | {r['mae_persistence']} | {r['mae_climatology']} |\n")
        f.write("\nMAE in ug/m3 on the last 30% of hours. Negative difference = neural net has lower error. "
                "CI from a 24 h block bootstrap.\n")
    print(f"saved {out_dir}/report.md and report.json")

def main() -> None:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--all", action="store_true")
    g.add_argument("--district", type=int)
    g.add_argument("--synthetic", action="store_true")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "results"))
    args = ap.parse_args()

    if args.synthetic:
        run({"synthetic": synthetic_series()}, args.out)
        return

    from app.database import get_db
    from app.routers.forecast_api import _series_or_422
    from app.models import District
    db = next(get_db())
    ids = [d.id for d in db.query(District).all()] if args.all else [args.district]
    data = {}
    for district_id in ids:
        try:
            series, _info = _series_or_422(db, district_id)
            series = ml.cleaned(series)
            data[f"district {district_id}"] = series
        except Exception as e:
            print(f"district {district_id}: skipped ({getattr(e, 'detail', e)})")
    run(data, args.out)

if __name__ == "__main__":
    main()
