"""Matriz de migração anual entre P01–P20, condicional à sobrevivência, e a curva de spread por nível.

A matriz G1–G7 estimada no KMV não está no cache do PRISMO. A daqui sai do painel trimestral de EDF do KMV que está no cache: cada par
(companhia em t, a mesma em t + 4 trimestres) vira um par de níveis da escala PRISMO pela PD mais próxima em log. Níveis com poucos pares
usam os vizinhos: P(k → k+Δ) é a frequência de Δ entre os pares que partem de k', com peso exp(-½((k-k')/h)²).
Deriva: a EDF das listadas reverte à média (quem parte de um nível ruim e sobrevive melhora), o que contradiz o δ constante das operações e geraria
ganho esperado com migração. `neutralizar` desloca os limiares de cada linha até a PD esperada do nível final igualar a do nível inicial.
O default não entra na matriz: sua coluna é a PD condicional de cada operação, e os 20 níveis dividem o que sobra.
Condicionamento (CreditMetrics): com C(k, j) = Φ⁻¹(P(nível final >= j | k)),
    P(>= j | k, Z, macro) = Φ((C(k, j) + m - √ρ·Z)/√(1-ρ)),   m = variação no ano do probit da PD da célula pelo macro.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.special import ndtr, ndtri

NIVEIS = 20
FIM = 1e-9


def nivel_indice(pd_12m, escala: pd.DataFrame) -> np.ndarray:
    x = np.log(escala[escala.nivel != "D"].pd_12m.to_numpy(float))
    return np.searchsorted((x[1:] + x[:-1]) / 2, np.log(np.clip(np.asarray(pd_12m, float), 1e-12, 1)))


def pares(edf: pd.DataFrame, escala: pd.DataFrame) -> pd.DataFrame:
    d = edf[edf.usar].assign(t=lambda x: pd.PeriodIndex(x.data, freq="Q").asi8, k=lambda x: nivel_indice(x.edf, escala))[["cnpj_raiz", "t", "k"]]
    d = d.drop_duplicates(["cnpj_raiz", "t"], keep="last")
    return d.merge(d.assign(t=d.t - 4), on=["cnpj_raiz", "t"], suffixes=("_de", "_para"))


def matriz_base(edf: pd.DataFrame, escala: pd.DataFrame, h: float) -> np.ndarray:
    """20 x 20, linhas somam 1 (dado que não houve default). `edf`: o painel de EDF ou a contagem de pares (k_de, k_para, n) do pacote publicado."""
    p = edf if "k_de" in edf else pares(edf, escala).assign(n=1)
    N = np.zeros((NIVEIS, NIVEIS))
    np.add.at(N, (p.k_de.to_numpy(), p.k_para.to_numpy()), p.n.to_numpy())
    M = np.zeros_like(N)
    for k in range(NIVEIS):
        for q in range(NIVEIS):
            w = np.exp(-0.5 * ((k - q) / h) ** 2)
            np.add.at(M[k], np.clip(np.arange(NIVEIS) - q + k, 0, NIVEIS - 1), w * N[q])
    return M / M.sum(axis=1, keepdims=True)


def limiares(M: np.ndarray) -> np.ndarray:
    """C(k, j) = Φ⁻¹(P(final >= j | k)), j = 1..19."""
    pior = np.cumsum(M[:, ::-1], axis=1)[:, ::-1][:, 1:]
    return ndtri(np.clip(pior, FIM, 1 - FIM))


def neutralizar(C: np.ndarray, pd_nivel: np.ndarray) -> np.ndarray:
    """C(k, ·) + d_k com Σ_j P(k → j)·PD_j = PD_k. No P20 não há nível pior: a linha fica no próprio nível."""
    out = C.copy()
    for k in range(NIVEIS):
        f = lambda d: float(pd_nivel[0] + ndtr(C[k] + d) @ np.diff(pd_nivel) - pd_nivel[k])  # noqa: E731
        out[k] = C[k] + (brentq(f, -40, 40) if f(-40) < 0 < f(40) else (40 if k else -40))
    return out


def fatores_desconto(spreads: pd.DataFrame, ettj: pd.DataFrame, meses: int) -> np.ndarray:
    """(meses x 20): exp(-(z(t) + s_k(t))·t), z = prefixada da ANBIMA e s_k = spread total do nível, linear no prazo e constante além do último."""
    t = np.arange(1, meses + 1) / 12
    e = ettj[(ettj.curva == "pre") & (ettj.data == ettj.data.min())].sort_values("prazo_du")
    z = np.log1p(np.interp(t, e.prazo_du / 252, e.taxa))
    s = spreads[spreads.data == spreads.data.min()].pivot(index="nivel", columns="prazo_anos", values="spread_total_bps").sort_index()
    s = np.maximum.accumulate(s.to_numpy(float), axis=0), s.columns.to_numpy(float)
    S = np.column_stack([np.interp(t, s[1], linha) for linha in s[0]])
    return np.exp(-(z[:, None] + np.log1p(S / 1e4)) * t[:, None])
