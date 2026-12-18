import json
from pathlib import Path

from app.database import SessionLocal
from app.models import District, Place
from scripts.load_presets import PRESET, load


def test_preset_file_is_valid_and_flags_unverified_entries():
    data = json.loads(Path(PRESET).read_text(encoding="utf-8"))
    assert len(data["places"]) >= 8 and len(data["districts"]) >= 5
    assert all("verified" in p for p in data["places"])
    assert any(p["verified"] is False for p in data["places"])       # honesty: some values are not verified


def test_loader_skips_incomplete_and_is_idempotent(client):
    data = json.loads(Path(PRESET).read_text(encoding="utf-8"))
    with SessionLocal() as db:
        r1 = load(data, db)
        r2 = load(data, db)
        assert r1["skipped"] and set(r1["skipped"]) == set(r2["skipped"])
        assert db.query(Place).count() == r1["places"] + r1["districts"]   # districts also get a matching place; no duplicates on rerun
        assert db.query(District).count() == r1["districts"]
