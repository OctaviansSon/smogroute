"""Cross-checks several sources for the same variable and hour.

Per hour and variable:
  * n = number of sources with a value
  * n == 1       -> single source, nothing to compare
  * n == 2       -> report the difference only (two sources cannot tell which one is wrong)
  * n >= 3       -> robust outlier test: a source is an outlier if |value - median| > 3 * scale,
                    scale = max(1.4826 * MAD, floor[variable]); the consensus is the median of the rest
Reference choice:
  * "consensus"  -> the consensus value (median of non-outliers)
  * a source name -> that source's value; if it has no value this hour, fall back to consensus and flag it
"""
from datetime import datetime
from statistics import median

FLOORS = {  # minimum scale per variable, so tiny natural noise is not called an outlier
    "temperature_c": 2.0, "wind_ms": 1.0, "gust_ms": 2.0, "precip_mm": 0.5,
    "precip_prob_pct": 15.0, "cloud_pct": 20.0, "pm25": 5.0,
}


def reconcile(series: dict[str, dict[datetime, float]], variable: str, reference: str = "consensus") -> dict:
    floor = FLOORS.get(variable, 1.0)
    hours = sorted({t for s in series.values() for t in s})
    rows, summary = [], {s: {"hours": 0, "abs_diff_sum": 0.0, "outlier_hours": 0} for s in series}
    for t in hours:
        vals = {s: d[t] for s, d in series.items() if t in d}
        n = len(vals)
        med = median(vals.values())
        outliers = []
        if n >= 3:
            mad = median(abs(v - med) for v in vals.values()) * 1.4826
            scale = max(mad, floor)
            outliers = [s for s, v in vals.items() if abs(v - med) > 3 * scale]
        kept = {s: v for s, v in vals.items() if s not in outliers}
        consensus = median(kept.values())
        status = "single_source" if n == 1 else "outlier" if outliers else \
            ("agree" if n == 2 and abs(max(vals.values()) - min(vals.values())) <= 2 * floor or
             n >= 3 and max(kept.values()) - min(kept.values()) <= 2 * floor else "disagree")
        if reference == "consensus":
            ref_value, ref_used, flag = consensus, "consensus", None
        elif reference in vals:
            ref_value, ref_used, flag = vals[reference], reference, None
        else:
            ref_value, ref_used, flag = consensus, "consensus", "reference_missing_this_hour"
        for s, v in vals.items():
            summary[s]["hours"] += 1
            summary[s]["abs_diff_sum"] += abs(v - ref_value)
            summary[s]["outlier_hours"] += s in outliers
        rows.append({
            "observed_at": t.isoformat(), "values": {s: round(v, 2) for s, v in vals.items()},
            "consensus": round(consensus, 2), "reference_value": round(ref_value, 2), "reference_used": ref_used,
            "diff_vs_reference": {s: round(v - ref_value, 2) for s, v in vals.items()},
            "outliers": outliers, "status": status, "flag": flag,
        })
    for s, info in summary.items():
        info["mean_abs_diff_vs_reference"] = round(info.pop("abs_diff_sum") / info["hours"], 3) if info["hours"] else None
    return {"variable": variable, "reference": reference, "floor": floor, "rows": rows, "per_source": summary}
