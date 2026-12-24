"""One command for every check: unit tests, presets, free sources, links, OpenAQ sensors, manual imports, monitor.

Usage (from the project root, or inside the container with `docker compose exec api python scripts/run_checks.py`):
    python scripts/run_checks.py              # everything
    python scripts/run_checks.py --offline    # no network: skips live sources, links and sensors
    python scripts/run_checks.py --only presets monitor
    python scripts/run_checks.py --json > checks.json

Exit code: 0 if nothing failed, 1 if something failed. Warnings do not fail the run.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import argparse
import json
import subprocess
from dataclasses import asdict

from app.checks import (FAIL, OK, SKIP, WARN, Result, check_links, check_live_sources, check_manual_import,
                        check_monitor, check_presets)
from app.config import settings
from app.sources.registry import SOURCES

PRESET = ROOT / "app" / "data" / "almaty_presets.json"
GROUPS = ["tests", "presets", "links", "live", "sensors", "kazhydromet", "monitor"]
TEST_POINT = (43.2220, 76.9512)

def run_tests() -> list[Result]:
    if not (ROOT / "tests").exists():
        return [Result("tests", "pytest", "skip", "tests folder is not in this image: run on the host")]
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT, capture_output=True, text=True)
    last = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "no output"
    return [Result("tests", "pytest", OK if proc.returncode == 0 else FAIL, last)]

def run_links() -> list[Result]:
    presets = json.loads(PRESET.read_text(encoding="utf-8"))
    links = {}
    for p in presets["places"] + presets["districts"]:
        if p.get("source"):
            links[f"source: {p['name']}"] = p["source"]
    for s in SOURCES.values():
        if s.homepage:
            links[f"homepage: {s.title}"] = s.homepage
        if s.terms_url:
            links[f"terms: {s.title}"] = s.terms_url
    return check_links(links)

def run_sensors() -> list[Result]:
    if not settings.openaq_api_key:
        return [Result("sensors", "OpenAQ", SKIP, "OPENAQ_API_KEY not set")]
    from scripts.check_sensors import check
    presets = json.loads(PRESET.read_text(encoding="utf-8"))
    out = []
    for d in presets["districts"]:
        sid = d.get("openaq_sensor_id")
        if sid is None:
            continue
        info = check(sid, settings.openaq_api_key)
        if info.get("problem"):
            out.append(Result("sensors", d["name"], FAIL, info["problem"]))
        else:
            out.append(Result("sensors", d["name"], OK, f"last report {info['last']}"))
    return out

def run_kazhydromet() -> list[Result]:
    from app import models
    from app.database import SessionLocal
    from app.models import Observation
    with SessionLocal() as db:
        place_ids = sorted({pid for (pid,) in db.query(Observation.place_id)
                            .filter(Observation.source == "kazhydromet").distinct()})
        if not place_ids:
            return [Result("kazhydromet", "manual import", SKIP, "no Kazhydromet values imported yet")]
        out = []
        for pid in place_ids:
            out += check_manual_import(db, pid)
        return out

def run_monitor() -> list[Result]:
    from app import models
    from app.database import SessionLocal
    try:
        with SessionLocal() as db:
            return check_monitor(db)
    except Exception as e:
        return [Result("monitor", "database", FAIL, f"{type(e).__name__}: {e}")]

def run_presets() -> list[Result]:
    return check_presets(json.loads(PRESET.read_text(encoding="utf-8")))

def run_live() -> list[Result]:
    return check_live_sources(*TEST_POINT)

RUNNERS = {"tests": run_tests, "presets": run_presets, "links": run_links, "live": run_live,
           "sensors": run_sensors, "kazhydromet": run_kazhydromet, "monitor": run_monitor}
NETWORK = {"links", "live", "sensors"}

def summarize(results: list[Result]) -> tuple[dict, int]:
    counts = {k: 0 for k in (OK, WARN, FAIL, SKIP)}
    for r in results:
        counts[r.status] += 1
    return counts, (1 if counts[FAIL] else 0)

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="skip everything that needs the internet")
    ap.add_argument("--only", nargs="+", choices=GROUPS, help="run only these groups")
    ap.add_argument("--skip-tests", action="store_true", help="do not run pytest (faster)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    groups = args.only or GROUPS
    if args.skip_tests:
        groups = [g for g in groups if g != "tests"]
    results: list[Result] = []
    for g in groups:
        if args.offline and g in NETWORK:
            results.append(Result(g, "all", SKIP, "offline mode"))
            continue
        try:
            results += RUNNERS[g]()
        except Exception as e:
            results.append(Result(g, "group crashed", FAIL, f"{type(e).__name__}: {e}"))

    counts, code = summarize(results)
    if args.json:
        print(json.dumps({"counts": counts, "results": [asdict(r) for r in results]}, ensure_ascii=False, indent=2))
    else:
        mark = {OK: "[ok]  ", WARN: "[warn]", FAIL: "[FAIL]", SKIP: "[skip]"}
        for r in results:
            print(f"{mark[r.status]} {r.group:<12} {r.name}: {r.detail}")
        print(f"\nsummary: ok={counts[OK]} warn={counts[WARN]} fail={counts[FAIL]} skip={counts[SKIP]}")
        print("RESULT:", "FAILED" if code else "PASSED (warnings are for you to read)")
    sys.exit(code)

if __name__ == "__main__":
    main()
