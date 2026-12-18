"""Checks that the project runs on itself. Each function returns Result objects; none of them writes to a provider.

Statuses: ok (passed), warn (works, but look at it), fail (broken), skip (could not run here, with the reason).
"""
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Observation, Place
from app.monitor import build_report
from app.sources import met_no, open_meteo, open_meteo_air

OK, WARN, FAIL, SKIP = "ok", "warn", "fail", "skip"


@dataclass
class Result:
    group: str
    name: str
    status: str
    detail: str = ""


def check_presets(data: dict) -> list[Result]:
    """Coordinates, elevations and verification status in the presets file. Nothing is fetched."""
    out = []
    for p in data.get("places", []):
        if p.get("generic"):
            continue
        name = p["name"]
        if p.get("lat") is None or p.get("lon") is None or p.get("elevation_m") is None:
            out.append(Result("presets", name, WARN, "coordinates or elevation missing: the loader skips it"))
        elif not p.get("verified"):
            out.append(Result("presets", name, WARN, p.get("todo") or "not verified"))
        else:
            out.append(Result("presets", name, OK, f"verified: {p.get('source', '')}"))
    for d in data.get("districts", []):
        if d.get("lat") is None or d.get("lon") is None:
            out.append(Result("presets", d["name"], FAIL, "district without coordinates"))
        elif d.get("openaq_sensor_id") is None:
            out.append(Result("presets", d["name"], WARN, "no OpenAQ sensor: PM2.5 comes from the CAMS model only"))
        else:
            out.append(Result("presets", d["name"], OK, f"sensor id {d['openaq_sensor_id']} set; liveness is checked in the sensors group"))
    return out


def check_links(links: dict[str, str], timeout: float = 15) -> list[Result]:
    """Are the cited pages and provider homepages still reachable? Only a GET of the page; no data is downloaded."""
    out = []
    for label, url in links.items():
        try:
            r = httpx.get(url, follow_redirects=True, timeout=timeout, headers={"User-Agent": "SmogRoute-checks/1.0"})
        except httpx.ConnectError:
            out.append(Result("links", label, SKIP, f"no network: {url}"))
            continue
        except httpx.HTTPError as e:
            out.append(Result("links", label, FAIL, f"{type(e).__name__}: {url}"))
            continue
        if r.status_code < 400:
            out.append(Result("links", label, OK, f"HTTP {r.status_code}: {url}"))
        else:
            out.append(Result("links", label, WARN, f"HTTP {r.status_code}: {url}"))
    return out


def check_live_sources(lat: float, lon: float, days: int = 2) -> list[Result]:
    """Ask each free source for the last few days at one point. Needs network; reports skip without it."""
    end = date.today()
    start = end - timedelta(days=days)
    probes = {
        "open_meteo": lambda: open_meteo.fetch(lat, lon, start, end),
        "met_no": lambda: met_no.fetch(lat, lon),
        "open_meteo_air": lambda: open_meteo_air.fetch(lat, lon, start, end),
    }
    out = []
    for name, probe in probes.items():
        try:
            res = probe()
        except httpx.ConnectError:
            out.append(Result("live", name, SKIP, "no network here"))
            continue
        except Exception as e:  # provider error or format change: this is what the check is for
            out.append(Result("live", name, FAIL, f"{type(e).__name__}: {e}"))
            continue
        if res.obs:
            out.append(Result("live", name, OK, f"{len(res.obs)} values"))
        else:
            out.append(Result("live", name, WARN, "answered, but no values for this window"))
    return out


def compare_series(a: dict, b: dict) -> dict:
    """Hour-by-hour comparison of two sources for one variable: how many hours overlap, mean absolute and mean signed difference."""
    common = sorted(set(a) & set(b))
    if not common:
        return {"hours": 0, "mae": None, "bias": None}
    diffs = [a[t] - b[t] for t in common]
    return {"hours": len(common), "mae": round(mean(abs(d) for d in diffs), 2), "bias": round(mean(diffs), 2)}


def _series(db: Session, place_id: int, source: str, variable: str) -> dict:
    rows = db.scalars(select(Observation).where(Observation.place_id == place_id, Observation.source == source,
                                                Observation.variable == variable)).all()
    return {r.observed_at: r.value for r in rows}


# Acceptable disagreement with a reference, per variable. These are project judgements, not standards.
TOLERANCE = {"temperature_c": 2.0, "wind_ms": 1.5}


def check_manual_import(db: Session, place_id: int, reference: str = "open_meteo") -> list[Result]:
    """Compares values typed or copied by hand from Казгидромет (CSV import) with a free reference source."""
    place = db.get(Place, place_id)
    if place is None:
        return [Result("kazhydromet", f"place {place_id}", FAIL, "no such place")]
    out = []
    for var, tol in TOLERANCE.items():
        ours = _series(db, place.id, "kazhydromet", var)
        ref = _series(db, place.id, reference, var)
        if not ours:
            out.append(Result("kazhydromet", f"{place.name} {var}", SKIP, "no manual import for this place"))
            continue
        cmp = compare_series(ours, ref)
        if cmp["mae"] is None:
            out.append(Result("kazhydromet", f"{place.name} {var}", WARN,
                              f"no overlapping hours with {reference}: fetch {reference} for the same period"))
        elif cmp["mae"] <= tol:
            out.append(Result("kazhydromet", f"{place.name} {var}", OK,
                              f"MAE {cmp['mae']} vs {reference} over {cmp['hours']} h, bias {cmp['bias']:+}"))
        else:
            out.append(Result("kazhydromet", f"{place.name} {var}", WARN,
                              f"MAE {cmp['mae']} > {tol} vs {reference}, bias {cmp['bias']:+}: check units and time zone"))
    return out


def check_monitor(db: Session) -> list[Result]:
    report = build_report(db)
    if report["ok"]:
        return [Result("monitor", "data and sources", OK, "no problems")]
    return [Result("monitor", "data and sources", WARN, f"{len(report['problems'])} problem(s): see scripts/check_data.py")]
