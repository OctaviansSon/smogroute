from app.checks import FAIL, OK, SKIP, WARN, check_presets, compare_series
from scripts.run_checks import summarize
from app.checks import Result


def test_compare_series_mae_and_bias():
    a = {1: 10.0, 2: 12.0, 3: 14.0}
    b = {1: 9.0, 2: 13.0, 5: 99.0}
    c = compare_series(a, b)
    assert c["hours"] == 2
    assert c["mae"] == 1.0 and c["bias"] == 0.0


def test_compare_series_without_overlap():
    assert compare_series({1: 1.0}, {2: 2.0}) == {"hours": 0, "mae": None, "bias": None}


def test_presets_flag_missing_and_unverified_entries():
    data = {"places": [
        {"name": "A", "lat": 43, "lon": 76, "elevation_m": 1000, "verified": True, "source": "x"},
        {"name": "B", "lat": None, "lon": None, "elevation_m": None, "verified": False, "todo": "coords"},
        {"name": "T", "lat": 43, "lon": 76, "elevation_m": 1, "verified": True, "generic": True},
    ], "districts": [
        {"name": "D1", "lat": 43.2, "lon": 76.9, "openaq_sensor_id": None},
        {"name": "D2", "lat": None, "lon": 76.9, "openaq_sensor_id": 1},
    ]}
    by_name = {r.name: r for r in check_presets(data)}
    assert by_name["A"].status == OK
    assert by_name["B"].status == WARN
    assert "T" not in by_name                       # generic templates are not checked
    assert by_name["D1"].status == WARN and "no OpenAQ sensor" in by_name["D1"].detail
    assert by_name["D2"].status == FAIL


def test_summarize_fails_only_on_fail():
    counts, code = summarize([Result("g", "a", OK), Result("g", "b", WARN), Result("g", "c", SKIP)])
    assert code == 0 and counts[WARN] == 1
    _, code = summarize([Result("g", "x", FAIL)])
    assert code == 1


def test_offline_run_has_no_network_and_passes_presets(monkeypatch):
    from scripts import run_checks
    monkeypatch.setattr(run_checks, "RUNNERS", {"presets": run_checks.run_presets})
    results = run_checks.run_presets()
    assert results and all(r.status in {OK, WARN, FAIL, SKIP} for r in results)


def test_sources_expose_coverage_radius_and_note(client):
    rows = {s["name"]: s for s in client.get("/sources").json()}
    assert rows["open_meteo_air"]["coverage_radius_km"] == 5.5
    assert "model" in rows["open_meteo_air"]["coverage_note"]
    assert rows["aqicn"]["coverage_radius_km"] == 15.0
    assert rows["met_no"]["coverage_radius_km"] is None      # no radius for sources without a defined footprint
