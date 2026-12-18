"""Runs the backtest for every district and horizon and writes results/evaluation.csv (used in the presentation)."""

import sys
from pathlib import Path

# Make the project root importable, so scripts run from any folder (including scripts/).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import csv
import os

from app.database import SessionLocal
from app.forecast import evaluate
from app.models import District
from app.series import build_series

HORIZONS = [1, 6, 12, 24]


def main():
    os.makedirs("results", exist_ok=True)
    rows = []
    with SessionLocal() as db:
        for d in db.query(District).order_by(District.id).all():
            series, info = build_series(db, d.id)
            for h in HORIZONS:
                r = evaluate(series, h)
                rows.append({"district": d.name, **r, "interpolated_hours": info["interpolated_hours"]})
    with open("results/evaluation.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"{'district':28s} {'h':>3s} {'persist':>9s} {'climat':>9s} {'model':>9s}  (MAE, µg/m³)")
    for r in rows:
        print(f"{r['district']:28s} {r['horizon_h']:3d} {r['mae_persistence']:9.2f} {r['mae_climatology']:9.2f} {r['mae_model']:9.2f}")
    print("written to results/evaluation.csv")


if __name__ == "__main__":
    main()
