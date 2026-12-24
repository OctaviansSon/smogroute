import numpy as np
import pytest

from app.nn import NumpyMLP

def test_gradients_match_finite_differences():
    rng = np.random.default_rng(1)
    X = rng.normal(size=(12, 4))
    y = rng.normal(size=12)
    m = NumpyMLP(hidden=(5, 3), l2=1e-3, seed=2)
    m._init_params(4, np.random.default_rng(2))
    gW, gb = m._gradients(X, y)

    def total_loss():
        pred = m._forward(X)[0][-1][:, 0]
        return float(np.mean((pred - y) ** 2) + m.l2 * sum(np.sum(W ** 2) for W in m.W))

    eps = 1e-6
    for k in range(len(m.W)):
        for idx in [(0, 0), (1, 1)]:
            if idx[0] >= m.W[k].shape[0] or idx[1] >= m.W[k].shape[1]:
                continue
            old = m.W[k][idx]
            m.W[k][idx] = old + eps; up = total_loss()
            m.W[k][idx] = old - eps; down = total_loss()
            m.W[k][idx] = old
            assert gW[k][idx] == pytest.approx((up - down) / (2 * eps), rel=1e-4, abs=1e-7)

def test_learns_a_nonlinear_function_better_than_a_line():
    rng = np.random.default_rng(0)
    X = rng.uniform(-2, 2, size=(600, 2))
    y = np.sin(2 * X[:, 0]) + 0.5 * X[:, 1] ** 2
    split = 450
    model = NumpyMLP(hidden=(32, 16), epochs=300, seed=0).fit(X[:split], y[:split])
    mae_nn = np.mean(np.abs(model.predict(X[split:]) - y[split:]))
    A = np.column_stack([X[:split], np.ones(split)])
    w = np.linalg.lstsq(A, y[:split], rcond=None)[0]
    mae_line = np.mean(np.abs(np.column_stack([X[split:], np.ones(len(X) - split)]) @ w - y[split:]))
    assert mae_nn < 0.5 * mae_line

def test_is_deterministic_for_a_fixed_seed():
    rng = np.random.default_rng(3)
    X = rng.normal(size=(200, 3)); y = X[:, 0] - X[:, 1]
    a = NumpyMLP(epochs=20, seed=7).fit(X, y).predict(X)
    b = NumpyMLP(epochs=20, seed=7).fit(X, y).predict(X)
    assert np.allclose(a, b)

def test_predict_shape_and_guards():
    X = np.random.default_rng(4).normal(size=(50, 2)); y = X.sum(axis=1)
    assert NumpyMLP(epochs=5).fit(X, y).predict(X[:3]).shape == (3,)
    with pytest.raises(RuntimeError):
        NumpyMLP().predict(X)
    with pytest.raises(ValueError):
        NumpyMLP().fit(X[:10], y[:10])
