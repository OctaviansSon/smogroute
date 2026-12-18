"""Lists OpenAQ locations near a point that measure PM2.5, with their sensor ids (needs OPENAQ_API_KEY).

Usage: python scripts/find_openaq_sensors.py --lat 43.2567 --lon 76.9286 --radius 8000
Then store a sensor with: POST /places/{id}/ingest?source=openaq&sensor_id=<id>

NOT verified live in the build environment: the endpoint and field names follow the OpenAQ v3 docs as written
(GET /v3/locations with coordinates, radius and parameters_id; PM2.5 is parameter id 2). Check the first output.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

from app.config import settings  # noqa: E402

PM25_PARAMETER_ID = 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--radius", type=int, default=8000, help="metres")
    args = ap.parse_args()
    if not settings.openaq_api_key:
        print("OPENAQ_API_KEY is empty in .env")
        return
    r = httpx.get("https://api.openaq.org/v3/locations",
                  params={"coordinates": f"{args.lat},{args.lon}", "radius": args.radius,
                          "parameters_id": PM25_PARAMETER_ID, "limit": 20},
                  headers={"X-API-Key": settings.openaq_api_key}, timeout=20)
    if r.status_code != 200:
        print(f"HTTP {r.status_code}: {r.text[:300]}")
        return
    rows = r.json().get("results", [])
    if not rows:
        print("no PM2.5 stations within the radius; try a bigger --radius")
        return
    for loc in rows:
        sensors = [s for s in loc.get("sensors", []) if (s.get("parameter") or {}).get("id") == PM25_PARAMETER_ID]
        for s in sensors:
            print(f"sensor_id={s.get('id')}  location={loc.get('name')}  id={loc.get('id')}")


if __name__ == "__main__":
    main()
