from datetime import datetime

from app.reconcile import reconcile

T = datetime(2026, 3, 1, 12)


def test_three_agreeing_sources_are_consistent():
    s = {"a": {T: -4.0}, "b": {T: -4.5}, "c": {T: -3.8}}
    r = reconcile(s, "temperature_c")
    row = r["rows"][0]
    assert row["status"] == "agree" and row["outliers"] == []
    assert row["consensus"] == -4.0


def test_outlier_is_detected_and_excluded_from_consensus():
    s = {"a": {T: -4.0}, "b": {T: -4.5}, "c": {T: 6.0}}
    row = reconcile(s, "temperature_c")["rows"][0]
    assert row["outliers"] == ["c"] and row["status"] == "outlier"
    assert row["consensus"] == -4.25


def test_two_sources_report_difference_only():
    row = reconcile({"a": {T: 10.0}, "b": {T: 12.0}}, "wind_ms")["rows"][0]
    assert row["consensus"] == 11.0 and row["diff_vs_reference"]["b"] == 1.0  # with two sources, consensus is the mean


def test_named_reference_is_used_when_present():
    s = {"a": {T: 5.0}, "b": {T: 9.0}, "c": {T: 7.0}}
    r = reconcile(s, "temperature_c", reference="b")
    assert r["rows"][0]["reference_value"] == 9.0 and r["rows"][0]["reference_used"] == "b"


def test_missing_named_reference_falls_back_and_flags():
    s = {"a": {T: 5.0}, "b": {T: 9.0}}
    row = reconcile(s, "temperature_c", reference="met_no")["rows"][0]
    assert row["reference_used"] == "consensus" and row["flag"] == "reference_missing_this_hour"


def test_summary_mean_abs_diff_per_source():
    s = {"a": {T: 0.0, datetime(2026, 3, 1, 13): 0.0}, "b": {T: 2.0, datetime(2026, 3, 1, 13): 4.0}}
    per = reconcile(s, "temperature_c", reference="a")["per_source"]
    assert per["a"]["mean_abs_diff_vs_reference"] == 0.0
    assert per["b"]["mean_abs_diff_vs_reference"] == 3.0
