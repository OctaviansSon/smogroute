import json
import numpy as np

import scripts.compare_nn_ridge as cmp

def test_block_bootstrap_ci_brackets_the_mean():
    d = np.random.default_rng(0).normal(0.3, 1.0, 500)
    mean, lo, hi = cmp.block_bootstrap_mean(d, n_boot=300)
    assert lo < mean < hi

def test_verdict_rules():
    assert cmp.verdict(-2.0, -0.5) == "NN better"
    assert cmp.verdict(0.5, 2.0) == "Ridge better"
    assert cmp.verdict(-0.5, 0.5) == "no clear difference"

def test_compare_and_report_on_synthetic(tmp_path):
    s = cmp.synthetic_series(days=60)
    r = cmp.compare(s, 6)
    assert {"mae_ridge", "mae_neural_net", "diff_ci_low", "diff_ci_high", "verdict"} <= set(r)
    cmp.run({"synthetic": s}, str(tmp_path))
    data = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert data["rows"] and (tmp_path / "report.md").exists()

def test_main_unpacks_series_info_pair(monkeypatch, tmp_path):
    """_series_or_422 returns (Series, info); the script must unpack it like the API router does."""
    import scripts.compare_nn_ridge as cmp_mod
    from app import ml
    from app.routers import forecast_api
    s = cmp.synthetic_series(days=60)
    captured = {}
    monkeypatch.setattr(cmp_mod, "run", lambda data, out: captured.update(data))

    class FakeDistrict:
        id = 1

    class FakeQuery:
        def all(self):
            return [FakeDistrict()]

    class FakeDB:
        def query(self, *_):
            return FakeQuery()

    monkeypatch.setattr("app.database.get_db", lambda: iter([FakeDB()]))
    monkeypatch.setattr(forecast_api, "_series_or_422", lambda db, did: (s, {"hours": 1}))
    monkeypatch.setattr("sys.argv", ["compare", "--all", "--out", str(tmp_path)])
    cmp_mod.main()
    assert np.allclose(captured["district 1"].pm25, ml.cleaned(s).pm25, equal_nan=True)
