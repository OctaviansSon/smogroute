"""Feed-forward neural network written from scratch with numpy only.

Architecture: input -> hidden ReLU layers -> one linear output (regression).
Training: mini-batch gradient descent with Adam, MSE loss, L2 weight decay,
early stopping on a time-ordered validation block (the last 15% of the training rows).
It replaces the Ridge forecaster in app/ml.py. The API is the same as sklearn's: fit(X, y), predict(X).
"""
from __future__ import annotations

import numpy as np

class NumpyMLP:
    def __init__(self, hidden: tuple[int, ...] = (16,), lr: float = 1e-3, epochs: int = 300,
                 batch_size: int = 128, l2: float = 1e-3, patience: int = 20, val_frac: float = 0.15,
                 seed: int = 0):
        self.hidden = hidden
        self.lr = lr
        self.epochs = epochs
        self.batch_size = batch_size
        self.l2 = l2
        self.patience = patience
        self.val_frac = val_frac
        self.seed = seed
        self.W: list[np.ndarray] = []
        self.b: list[np.ndarray] = []

    def _init_params(self, n_in: int, rng: np.random.Generator) -> None:
        sizes = [n_in, *self.hidden, 1]

        self.W = [rng.normal(0.0, np.sqrt(2.0 / sizes[i]), (sizes[i], sizes[i + 1])) for i in range(len(sizes) - 1)]
        self.b = [np.zeros(sizes[i + 1]) for i in range(len(sizes) - 1)]

    def _forward(self, X: np.ndarray) -> tuple[list[np.ndarray], list[np.ndarray]]:
        """Returns activations (acts[0] = input) and pre-activations of each layer."""
        acts, pre = [X], []
        a = X
        last = len(self.W) - 1
        for i, (W, b) in enumerate(zip(self.W, self.b)):
            z = a @ W + b
            pre.append(z)
            a = np.maximum(z, 0.0) if i < last else z
            acts.append(a)
        return acts, pre

    def _gradients(self, X: np.ndarray, y: np.ndarray) -> tuple[list[np.ndarray], list[np.ndarray]]:
        """Backpropagation for the MSE loss (+ L2). Returns gradients for W and b."""
        acts, pre = self._forward(X)
        n = X.shape[0]
        err = acts[-1][:, 0] - y
        delta = (2.0 * err / n)[:, None]
        gW = [None] * len(self.W)
        gb = [None] * len(self.W)
        for i in reversed(range(len(self.W))):
            gW[i] = acts[i].T @ delta + 2.0 * self.l2 * self.W[i]
            gb[i] = delta.sum(axis=0)
            if i > 0:
                delta = (delta @ self.W[i].T) * (pre[i - 1] > 0)
        return gW, gb

    def loss(self, X: np.ndarray, y: np.ndarray) -> float:
        """MSE on the scaled targets, without the L2 term (for reporting)."""
        return float(np.mean((self._predict_scaled(X) - y) ** 2))

    def fit(self, X: np.ndarray, y: np.ndarray) -> "NumpyMLP":
        X = np.asarray(X, dtype=float)
        y = np.asarray(y, dtype=float)
        if X.ndim != 2 or len(X) != len(y):
            raise ValueError("X must be 2-D with one row per target")
        if len(X) < 20:
            raise ValueError("need at least 20 rows to train")

        self.x_mu, self.x_sd = X.mean(axis=0), X.std(axis=0) + 1e-8
        self.y_mu, self.y_sd = y.mean(), y.std() + 1e-8
        Xs = (X - self.x_mu) / self.x_sd
        ys = (y - self.y_mu) / self.y_sd

        n_val = max(5, int(len(Xs) * self.val_frac))
        X_tr, y_tr = Xs[:-n_val], ys[:-n_val]
        X_va, y_va = Xs[-n_val:], ys[-n_val:]

        rng = np.random.default_rng(self.seed)
        self._init_params(Xs.shape[1], rng)
        m_W = [np.zeros_like(W) for W in self.W]; v_W = [np.zeros_like(W) for W in self.W]
        m_b = [np.zeros_like(b) for b in self.b]; v_b = [np.zeros_like(b) for b in self.b]
        beta1, beta2, eps = 0.9, 0.999, 1e-8

        best_val, best_state, bad_epochs, step = np.inf, None, 0, 0
        for _ in range(self.epochs):
            order = rng.permutation(len(X_tr))
            for start in range(0, len(X_tr), self.batch_size):
                idx = order[start:start + self.batch_size]
                gW, gb = self._gradients(X_tr[idx], y_tr[idx])
                step += 1
                for k in range(len(self.W)):
                    m_W[k] = beta1 * m_W[k] + (1 - beta1) * gW[k]
                    v_W[k] = beta2 * v_W[k] + (1 - beta2) * gW[k] ** 2
                    m_b[k] = beta1 * m_b[k] + (1 - beta1) * gb[k]
                    v_b[k] = beta2 * v_b[k] + (1 - beta2) * gb[k] ** 2
                    mW_hat = m_W[k] / (1 - beta1 ** step)
                    vW_hat = v_W[k] / (1 - beta2 ** step)
                    mb_hat = m_b[k] / (1 - beta1 ** step)
                    vb_hat = v_b[k] / (1 - beta2 ** step)
                    self.W[k] -= self.lr * mW_hat / (np.sqrt(vW_hat) + eps)
                    self.b[k] -= self.lr * mb_hat / (np.sqrt(vb_hat) + eps)

            val = float(np.mean((self._predict_scaled(X_va) - y_va) ** 2))
            if val < best_val - 1e-6:
                best_val, bad_epochs = val, 0
                best_state = ([W.copy() for W in self.W], [b.copy() for b in self.b])
            else:
                bad_epochs += 1
                if bad_epochs >= self.patience:
                    break

        if best_state is not None:
            self.W, self.b = best_state
        self.best_val_mse = best_val
        return self

    def _predict_scaled(self, Xs: np.ndarray) -> np.ndarray:
        return self._forward(Xs)[0][-1][:, 0]

    def predict(self, X: np.ndarray) -> np.ndarray:
        if not self.W:
            raise RuntimeError("model is not fitted")
        Xs = (np.asarray(X, dtype=float) - self.x_mu) / self.x_sd
        return self._predict_scaled(Xs) * self.y_sd + self.y_mu

class NumpyEnsemble:
    """Average of several networks trained from different seeds. Cuts the seed-to-seed variance seen in the report."""

    def __init__(self, n_models: int = 3, **kwargs):
        self.models = [NumpyMLP(seed=s, **kwargs) for s in range(n_models)]

    def fit(self, X: np.ndarray, y: np.ndarray) -> "NumpyEnsemble":
        for m in self.models:
            m.fit(X, y)
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        return np.mean([m.predict(X) for m in self.models], axis=0)
