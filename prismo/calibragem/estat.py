"""Estatística de apoio: logit, erro-padrão Newey-West e MQO com covariância HAC."""
from __future__ import annotations

import numpy as np


def logit(p):
    p = np.asarray(p, dtype=float)
    return np.log(p / (1 - p))


def expit(z):
    return 1.0 / (1.0 + np.exp(-np.asarray(z, dtype=float)))


def _hac(u: np.ndarray, defasagens: int) -> np.ndarray:
    """Soma de longo prazo de u_t u_t' com pesos de Bartlett."""
    s = u.T @ u
    for l in range(1, min(defasagens, len(u) - 1) + 1):
        g = u[l:].T @ u[:-l]
        s += (1 - l / (defasagens + 1)) * (g + g.T)
    return s


def ep_media(x, defasagens: int) -> float:
    """Erro-padrão Newey-West da média."""
    x = np.asarray(x, dtype=float)
    u = (x - x.mean())[:, None]
    return float(np.sqrt(max(_hac(u, defasagens)[0, 0], 0.0)) / len(x))


def mqo_nw(y: np.ndarray, X: np.ndarray, defasagens: int) -> dict:
    """MQO (X já com constante) e covariância Newey-West com correção n/(n-k)."""
    n, k = X.shape
    inv = np.linalg.inv(X.T @ X)
    b = inv @ X.T @ y
    e = y - X @ b
    cov = inv @ _hac(X * e[:, None], defasagens) @ inv * n / (n - k)
    sqt = float(((y - y.mean()) ** 2).sum())
    return {"coef": b, "cov": cov, "ep": np.sqrt(np.diag(cov)), "residuo": e, "n": n,
            "r2": 1 - float(e @ e) / sqt, "r2_aj": 1 - (float(e @ e) / (n - k)) / (sqt / (n - 1))}


def pd_mensal(pd_anual):
    return 1 - (1 - np.asarray(pd_anual, dtype=float)) ** (1 / 12)


def pd_anual(pd_mes):
    return 1 - (1 - np.asarray(pd_mes, dtype=float)) ** 12
