"""Kazhydromet values imported by hand from kazhydromet.kz (no public API was found).

Expected CSV (UTF-8, header required):
    observed_at,temperature_c,wind_ms,gust_ms,precip_mm
    2026-12-18T06:00:00,-12.5,3.0,7.0,0.0
observed_at is UTC. Empty cells are skipped. Only values you typed in or copied from the official site belong here.
"""
import csv
import io
from datetime import datetime

from app.sources.base import ALL_VARS, Obs, ParseResult

NAME = "kazhydromet"
COLUMNS = ["temperature_c", "wind_ms", "gust_ms", "precip_mm"]


def parse_csv(text: str) -> ParseResult:
    out = ParseResult()
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or "observed_at" not in reader.fieldnames:
        raise ValueError("CSV must have an 'observed_at' column")
    unknown = [c for c in reader.fieldnames if c != "observed_at" and c not in COLUMNS]
    if unknown:
        raise ValueError(f"unknown columns: {unknown}; allowed: {COLUMNS}")
    for row in reader:
        t = datetime.fromisoformat(row["observed_at"].strip().replace("Z", "+00:00")).replace(tzinfo=None)
        for var in COLUMNS:
            raw = (row.get(var) or "").strip()
            if raw:
                out.obs.append(Obs(var, t, float(raw), ALL_VARS[var]))
    return out
