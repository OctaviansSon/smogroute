"""Prints the hourly hiking table for one trail from the API (run the API first).

Usage: python scripts/hiking_report.py --base http://localhost:8000 --place 1 --start 2026-03-01T06:00 --end 2026-03-01T18:00
"""

import sys
from pathlib import Path

# Make the project root importable, so scripts run from any folder (including scripts/).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse

import httpx


def format_table(hours: list[dict]) -> str:
    head = f"{'time (UTC)':17s} {'T trail':>8s} {'wind':>6s} {'gust':>6s} {'rain':>6s} {'prob%':>6s} {'score':>6s}  verdict  reasons"
    lines = [head, "-" * len(head)]
    for h in hours:
        lines.append(
            f"{h['observed_at'][:16]:17s} {str(h.get('temperature_c', '-')):>8s} {str(h.get('wind_ms', '-')):>6s} "
            f"{str(h.get('gust_ms', '-')):>6s} {str(h.get('precip_mm', '-')):>6s} {str(h.get('precip_prob_pct', '-')):>6s} "
            f"{h['score']:>6d}  {h['verdict']:7s}  {', '.join(h['reasons']) or '-'}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--place", type=int, required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--reference", default="consensus")
    args = ap.parse_args()
    r = httpx.get(f"{args.base}/places/{args.place}/hiking",
                  params={"start": args.start, "end": args.end, "reference": args.reference}, timeout=30)
    r.raise_for_status()
    data = r.json()
    print(f"{data['place']} at {data['elevation_m']} m, reference={data['reference']}\n")
    print(format_table(data["hours"]))
    print("\nsources per variable (mean abs diff vs reference):")
    for var, info in data["sources_checked"].items():
        diffs = {s: v["mean_abs_diff_vs_reference"] for s, v in info["per_source"].items()}
        print(f"  {var:16s} {diffs}")


if __name__ == "__main__":
    main()
