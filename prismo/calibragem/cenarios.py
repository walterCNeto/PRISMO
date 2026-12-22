"""Cenários do ICAAP completos: variáveis que o cenário não traz, pela expectativa condicional do VAR do regime.

O cenário fixa atividade, desemprego, Selic real, IPCA, câmbio e IC-Br; faltam imóveis e spread (e os spreads por
modalidade). Com o regime r do cenário constante, o VAR é linear e gaussiano:
    e_t = y_t - c_r - A_r (y_{t-1}, ..., y_{t-p}),  e_t ~ N(0, S_r).
Dado o caminho inteiro das variáveis fixas, a esperança do caminho das que faltam é o mínimo de Σ e_t' S_r⁻¹ e_t, um
problema de mínimos quadrados linear; a covariância é a inversa da matriz normal. Usa o que o cenário fixa antes e depois
de cada mês. Os spreads por modalidade vêm das pontes (regimes.pontes_spread), sem choque.

As trajetórias são refeitas a partir da data-base com o arquivo de cenários do cache (o parquet da coleta começa depois
dela). O nível do IC-Br em reais do arquivo de origem é o mesmo na base e no estresse.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from prismo.calibragem import macro
from prismo.calibragem.config import Regimes
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.regimes import VarRegimes
from prismo.coleta import cenarios_icaap
from prismo.coleta.comum import Contexto

PASTA = "snapshot_reuso_dme"


def completar(var: VarRegimes, regime: int, historico: np.ndarray, Y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """`historico`: p x K até a data-base; `Y`: T x K com NaN no que falta. Devolve (Y completo, desvio-padrão condicional)."""
    c, A, p = var.c[regime], var.A[regime], var.p
    Li = np.linalg.inv(np.linalg.cholesky(var.S[regime] + 1e-10 * np.eye(len(c))))
    T, K = Y.shape
    falta = np.isnan(Y)
    pos = -np.ones((T, K), dtype=int)
    pos[falta] = np.arange(falta.sum())
    base = np.vstack([historico, np.where(falta, 0.0, Y)])
    J, r = np.zeros((T * K, falta.sum())), np.zeros(T * K)
    for t in range(T):
        e = base[p + t] - c
        B = np.zeros((K, falta.sum()))
        for k in np.flatnonzero(falta[t]):
            B[k, pos[t, k]] += 1.0
        for l in range(1, p + 1):
            Al = A[:, (l - 1) * K: l * K]
            e = e - Al @ base[p + t - l]
            if t - l >= 0:
                for k in np.flatnonzero(falta[t - l]):
                    B[:, pos[t - l, k]] -= Al[:, k]
        J[t * K: (t + 1) * K], r[t * K: (t + 1) * K] = Li @ B, Li @ e
    out, dp = Y.copy(), np.zeros((T, K))
    if falta.any():
        N = J.T @ J
        out[falta] = np.linalg.solve(N, -J.T @ r)
        dp[falta] = np.sqrt(np.diag(np.linalg.inv(N)))
    return out, dp


def _spreads(pontes: pd.DataFrame, Y: pd.DataFrame, ultimo: pd.Series) -> pd.DataFrame:
    out = {}
    for col, g in pontes.groupby("serie"):
        b, s, x = g.set_index("termo").coeficiente, float(ultimo[col]), []
        for r in Y.itertuples():
            s = b.constante + b.spread * r.spread + b.selic_real * r.selic_real + b.ar1 * s
            x.append(s)
        out[col] = x
    return pd.DataFrame(out, index=Y.index)


def calibrar(ctx: Contexto, cfg: Regimes, reg: dict, sgs: pd.DataFrame, conj: ConjuntoParametros) -> pd.DataFrame | None:
    arquivos = sorted((Path(ctx.dir) / PASTA).glob("cenarios_2*.csv"))
    if not arquivos:
        return None
    var, m = reg["var"], reg["modelo"]
    hist, _ = macro.montar(sgs, conj.data_base)
    ate = pd.Timestamp(conj.data_base)
    nivel = {n: macro._mensal(sgs, c, ate) for n, c in (("selic", macro.SELIC), ("cambio", macro.CAMBIO), ("icbr", macro.ICBR))}
    traj = cenarios_icaap.trajetorias(pd.read_csv(arquivos[-1]), hist, nivel)
    h = hist[var.variaveis].dropna()
    partes = []
    for cen, d in traj.groupby("cenario", sort=False):
        nome = cfg.regime_cenario[cen]
        r = m.nomes.index(nome)
        Y = d.set_index("mes")[var.variaveis].astype(float)
        fixa = [v for v in var.variaveis if not d[f"origem_{v}"].eq("constante").any()]
        Y.loc[:, [v for v in var.variaveis if v not in fixa]] = np.nan
        Z, dp = completar(var, r, h.to_numpy()[-var.p:], Y.to_numpy())
        q = pd.DataFrame(Z, index=Y.index, columns=var.variaveis)
        q = q.join(_spreads(reg["pontes"], q, hist.ffill().iloc[-1]))
        for v in var.variaveis:
            q[f"origem_{v}"] = d.set_index("mes")[f"origem_{v}"] if v in fixa else "esperança condicional"
            if v not in fixa:
                q[f"dp_{v}"] = dp[:, var.variaveis.index(v)]
                for ano, g in q.groupby(q.index.str[:4]):
                    conj.parametro("cenarios", f"{v}_medio", f"{cen}|{ano}", g[v].mean(), len(g),
                                   f"esperança condicional do VAR, regime {nome}", erro_padrao=float(g[f"dp_{v}"].mean()))
        partes.append(q.rename_axis("mes").reset_index().assign(cenario=cen, regime=nome))
    out = pd.concat(partes, ignore_index=True)
    conj.tabelas["cenarios_icaap"] = out
    conj.insumo("cenarios_icaap", arquivos[-1], arquivos[-1].stem.rsplit("_", 1)[1])
    conj.premissa("Cenários do ICAAP: regime atribuído e constante em todo o horizonte: "
                  + ", ".join(f"{c} = {r}" for c, r in cfg.regime_cenario.items())
                  + "; imóveis e spread pela esperança condicional do VAR desse regime, e spreads por modalidade pelas pontes.")
    lado = out.pivot(index="mes", columns="cenario", values="icbr")
    if len(lado.columns) == 2 and np.allclose(lado.iloc[:, 0], lado.iloc[:, 1]):
        conj.premissa("Cenários do ICAAP: o IC-Br em reais vem igual na base e no estresse no arquivo de origem e foi mantido, apesar do "
                      "câmbio mais depreciado no estresse; o canal de commodities do estresse fica subestimado.")
    return out
