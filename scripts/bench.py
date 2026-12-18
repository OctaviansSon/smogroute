"""Latency of the main endpoints against a running API (run after `docker compose up -d` and a seed).

    python bench.py --base http://localhost:8000 --district 1 --n 100
Writes results/benchmark.csv.
"""
import argparse
import csv
import os
import statistics
import time

import httpx


def timed(fn, n):
    samples = []
    for _ in range(n):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000)
    samples.sort()
    return {"p50_ms": round(statistics.median(samples), 2),
            "p95_ms": round(samples[int(0.95 * (len(samples) - 1))], 2),
            "mean_ms": round(statistics.fmean(samples), 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--district", type=int, default=1)
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--out", default="results/benchmark.csv")
    args = ap.parse_args()
    c = httpx.Client(base_url=args.base, timeout=30)
    cases = [
        ("GET /health", lambda: c.get("/health")),
        ("GET /readings?district_id (500)", lambda: c.get("/readings", params={"district_id": args.district, "limit": 500})),
        ("GET /forecast horizon=6", lambda: c.get(f"/forecast/{args.district}", params={"horizon": 6})),
        ("GET /advice profile=child", lambda: c.get(f"/advice/{args.district}", params={"profile": "child", "hours": 12})),
        ("GET /evaluation horizon=6", lambda: c.get(f"/evaluation/{args.district}", params={"horizon": 6})),
    ]
    rows = [{"endpoint": name, **timed(fn, args.n)} for name, fn in cases]
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["endpoint", "p50_ms", "p95_ms", "mean_ms"])
        w.writeheader()
        w.writerows(rows)
    print(f"{'endpoint':34s} {'p50':>9s} {'p95':>9s} {'mean':>9s}")
    for r in rows:
        print(f"{r['endpoint']:34s} {r['p50_ms']:9.2f} {r['p95_ms']:9.2f} {r['mean_ms']:9.2f}")


if __name__ == "__main__":
    main()
