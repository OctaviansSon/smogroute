"""Monitoring report: sources, data freshness and forecast readiness per district.

Usage:  python scripts/check_data.py            (text report)
        python scripts/check_data.py --json     (for dashboards)
Exit code 0 = everything fine, 1 = something needs attention. Use it in cron with an alert on exit code 1:
    0 * * * * cd /path/to/smogroute && docker compose exec -T api python scripts/check_data.py || echo "SmogRoute needs attention" >> alerts.log
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import json

from app import models  # noqa: F401  (register tables with Base)
from app.database import SessionLocal
from app.monitor import build_report


def format_text(report: dict) -> str:
    lines = [f"checked at {report['checked_at']} UTC: {'OK' if report['ok'] else 'NEEDS ATTENTION'}", "", "Sources:"]
    for s in report["sources"]:
        lines.append(f"  {s['source']:<16} {s['state']:<10} last ok: {s['last_success'] or '-'}")
    lines += ["", "Districts:"]
    for d in report["districts"]:
        ready = "ready to +12 h" if d["ready_for_horizon"].get("12") else "not ready"
        lines.append(f"  {d['name']:<32} PM2.5 hours: {d['pm25_hours']:<5} last PM2.5: {d['last_pm25'] or '-':<20} {ready}")
    if report["problems"]:
        lines += ["", "Problems:"] + [f"  - {p}" for p in report["problems"]]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    with SessionLocal() as db:
        report = build_report(db)
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else format_text(report))
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
