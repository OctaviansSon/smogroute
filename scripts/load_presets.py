"""Loads the Almaty trail and district presets (app/data/almaty_presets.json). Idempotent: existing names are updated.

Usage: python scripts/load_presets.py
Entries with null coordinates are skipped and listed, so you can fill them in and run again.
"""

import sys
from pathlib import Path

# Make the project root importable, so scripts run from any folder (including scripts/).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import json
from pathlib import Path

from app import models  # noqa: F401
from app.database import Base, SessionLocal, engine
from app.models import District, Place

PRESET = Path(__file__).resolve().parent.parent / "app" / "data" / "almaty_presets.json"


def load(data: dict, db) -> dict:
    report = {"places": 0, "districts": 0, "skipped": []}
    for p in data["places"]:
        if p["lat"] is None or p["lon"] is None or p["elevation_m"] is None:
            report["skipped"].append(p["name"])
            continue
        row = db.query(Place).filter(Place.name == p["name"]).one_or_none() or Place(name=p["name"])
        row.lat, row.lon, row.elevation_m, row.kind = p["lat"], p["lon"], p["elevation_m"], p["kind"]
        db.add(row)
        report["places"] += 1
    for d in data["districts"]:
        row = db.query(District).filter(District.name == d["name"]).one_or_none() or District(name=d["name"])
        row.lat, row.lon = d["lat"], d["lon"]
        db.add(row)
        place = db.query(Place).filter(Place.name == d["name"]).one_or_none() or Place(name=d["name"])
        place.lat, place.lon, place.elevation_m, place.kind = d["lat"], d["lon"], 0, "district"
        db.add(place)
        report["districts"] += 1
    db.commit()
    return report


def main():
    Base.metadata.create_all(bind=engine)
    data = json.loads(PRESET.read_text(encoding="utf-8"))
    with SessionLocal() as db:
        r = load(data, db)
    print(f"loaded {r['places']} places, {r['districts']} districts")
    if r["skipped"]:
        print("skipped (fill coordinates in app/data/almaty_presets.json):")
        for name in r["skipped"]:
            print("  -", name)


if __name__ == "__main__":
    main()
