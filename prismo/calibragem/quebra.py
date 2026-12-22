"""Quebra contábil de 01/2025 (Res. CMN 4.966) nas taxas de estoque, por célula.

Modelo: y_t = a + δ·D_t + b'x_t + e_t, com y = logit(PD mensal), D = 1 a partir de `mes` e x = até 4 variáveis macro
escolhidas como nos satélites (BIC, sinais impostos), mas com y e x centrados antes e depois da quebra, para que a
seleção não use as variáveis para explicar o degrau. Célula sem variável com sinal usa as do agregado da pessoa.

Dois testes: (1) t de δ com erro-padrão Newey-West(12); (2) Chow: igualdade de todos os coeficientes antes e depois. O F de
Chow supõe resíduo sem autocorrelação; aqui ele é multiplicado por (1 - φ)/(1 + φ), φ = autocorrelação de 1ª ordem do
resíduo do modelo com dois regimes (0 a 0,95), que é a perda de informação de um AR(1). A quebra é significativa quando os
dois rejeitam.

`salto_local_logit` = média dos 3 primeiros meses menos a dos 3 últimos anteriores; o erro-padrão é o desvio da mesma medida nos
meses anteriores a 2025. δ muito maior que o salto local indica piora gradual depois de 2025, e não degrau contábil: δ absorve
qualquer piora real de 2025-26 que o macro escolhido não explique.

Correção, só nas células significativas: y_t - salto·D_t, com o salto local (padrão: tira só o degrau e deixa a piora gradual na
série) ou o estimado δ (sensibilidade). A taxa volta à base contábil anterior a 2025.

Placebo: o mesmo t em janelas falsas do mesmo comprimento, só com dados anteriores à quebra. A parcela de rejeições mostra
o quanto o teste exagera com esta autocorrelação.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import f as dist_f
from scipy.stats import norm

from prismo.calibragem.config import Quebra, Satelites
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.estat import expit, logit, mqo_nw, pd_anual
from prismo.calibragem.satelites import DEFASAGENS_NW, desenho, selecionar


def _colunas(y: np.ndarray, X: pd.DataFrame, sinais: dict, D: np.ndarray, cfg: Satelites) -> list[str]:
    var = np.array([c.split("@")[0] for c in X.columns])
    A, b = X.to_numpy(float).copy(), y.copy()
    for g in (0.0, 1.0):
        A[D == g] -= A[D == g].mean(axis=0)
        b[D == g] -= b[D == g].mean()
    return [X.columns[j] for j in selecionar(b, A, var, np.array([sinais[v] for v in var]), cfg.max_variaveis)]


def _sqr(y: np.ndarray, M: np.ndarray) -> tuple[float, np.ndarray]:
    e = y - M @ np.linalg.lstsq(M, y, rcond=None)[0]
    return float(e @ e), e


def testar_celula(y: pd.Series, X: pd.DataFrame, colunas: list[str], mes: pd.Period, cfg: Quebra) -> dict:
    """`y` e `X` alinhados e sem ausentes."""
    D = (y.index >= mes).astype(float)
    n, k = len(y), len(colunas) + 1
    M = np.column_stack([np.ones(n), X[colunas].to_numpy(float)])
    v = y.to_numpy(float)
    r = mqo_nw(v, np.column_stack([M, D]), DEFASAGENS_NW)
    delta, ep = float(r["coef"][-1]), float(r["ep"][-1])
    s0, _ = _sqr(v, M)
    a, b = D == 0, D == 1
    (s1, e1), (s2, e2) = _sqr(v[a], M[a]), _sqr(v[b], M[b])
    F = ((s0 - s1 - s2) / k) / ((s1 + s2) / (n - 2 * k))
    e = np.concatenate([e1, e2])
    phi = float(np.clip(np.corrcoef(e[:-1], e[1:])[0, 1], 0, 0.95))
    Fa = F * (1 - phi) / (1 + phi)
    p_t = float(2 * norm.sf(abs(delta / ep)))
    p_chow, p_aj = float(dist_f.sf(F, k, n - 2 * k)), float(dist_f.sf(Fa, k, n - 2 * k))
    return {"delta_logit": delta, "erro_padrao": ep, "t": delta / ep, "p_t": p_t, "f_chow": F, "p_chow": p_chow,
            "phi": phi, "f_chow_ajustado": Fa, "p_chow_ajustado": p_aj, "n": n, "n_depois": int(b.sum()),
            "variaveis": ", ".join(colunas), "significativa": p_t < cfg.significancia and p_aj < cfg.significancia}


def placebo(y: pd.Series, X: pd.DataFrame, colunas: list[str], mes: pd.Period, comprimento: int, cfg: Quebra,
            passo: int = 6) -> list[bool]:
    a = y.index < mes
    v, A = y[a].to_numpy(float), X.loc[a, colunas].to_numpy(float)
    fora = []
    for i in range(24, len(v) - comprimento + 1, passo):
        D = np.zeros(len(v))
        D[i: i + comprimento] = 1.0
        r = mqo_nw(v, np.column_stack([np.ones(len(v)), A, D]), DEFASAGENS_NW)
        fora.append(bool(2 * norm.sf(abs(r["coef"][-1] / r["ep"][-1])) < cfg.significancia))
    return fora


def testar(est: pd.DataFrame, macro: pd.DataFrame, cfg: Quebra, sat: Satelites) -> pd.DataFrame:
    """Uma linha por célula (agregados incluídos)."""
    mes, dados, cols = pd.Period(cfg.mes, "M"), {}, {}
    for c, d in est.groupby("celula"):
        taxa = d.set_index("mes").pd_mensal.sort_index().clip(1e-7, 1 - 1e-7)
        X, sinais = desenho(macro, c, sat.max_defasagem)
        q = X.join(pd.Series(logit(taxa), index=taxa.index, name="y"), how="inner").dropna()
        y, X = q.pop("y"), q
        depois = y.index >= mes
        if (~depois).sum() < cfg.min_antes or depois.sum() < cfg.min_depois:
            continue
        dados[c] = (y, X)
        cols[c] = _colunas(y.to_numpy(float), X, sinais, depois.astype(float), sat)
    linhas = []
    for c, (y, X) in dados.items():
        usa = cols[c] or cols.get(f"{c.split('|')[0]}|TOTAL", [])
        r = testar_celula(y, X, usa, mes, cfg)
        pl = placebo(y, X, usa, mes, r["n_depois"], cfg)
        ult = float(est[(est.celula == c)].sort_values("mes").pd_mensal.iloc[-1])
        local = float(y[(y.index >= mes) & (y.index < mes + 3)].mean() - y[(y.index < mes) & (y.index >= mes - 3)].mean())
        v = y[y.index < mes].to_numpy()
        m3 = np.convolve(v, np.ones(3) / 3, "valid")
        ep_local = float((m3[3:] - m3[:-3]).std(ddof=1))
        usado, ep_usado = (local, ep_local) if cfg.correcao == "local" else (r["delta_logit"], r["erro_padrao"])
        base = logit(np.clip(ult, 1e-7, 1 - 1e-7))
        corr, corr_est = float(expit(base - usado)), float(expit(base - r["delta_logit"]))
        linhas.append({"celula": c, **r, "salto_local_logit": local, "ep_salto_local": ep_local, "correcao_logit": usado, "ep_correcao": ep_usado,
                       "salto_pp_estimado": 100 * float(pd_anual(ult) - pd_anual(corr_est)),
                       "pd_anual_sem_correcao": float(pd_anual(ult)), "pd_anual_corrigida": float(pd_anual(corr)),
                       "salto_pp": 100 * float(pd_anual(ult) - pd_anual(corr)), "placebo_rejeicoes": float(np.mean(pl)),
                       "placebo_janelas": len(pl)})
    return pd.DataFrame(linhas)


def registrar(t: pd.DataFrame, cfg: Quebra, conj: ConjuntoParametros) -> None:
    for r in t.itertuples():
        conj.parametro("quebra", "salto_logit_2025", r.celula, r.delta_logit, r.n, "indicadora de 01/2025 com macro, Newey-West(12); "
                       + ("significativa e corrigida" if r.significativa else "não significativa: sem correção"),
                       erro_padrao=r.erro_padrao)
        if r.significativa:
            conj.parametro("quebra", "correcao_logit_2025", r.celula, r.correcao_logit, 6, f"salto {cfg.correcao} descontado da série desde {cfg.mes}",
                           erro_padrao=r.ep_correcao)
    conj.tabelas["quebra_2025"] = t
    cel = t[~t.celula.str.endswith("|TOTAL")]
    conj.premissa(f"Quebra de {cfg.mes} (Res. CMN 4.966): corrigida só onde a indicadora (Newey-West) e o teste de Chow ajustado pela "
                  f"autocorrelação rejeitam a {cfg.significancia:.0%}; as taxas voltam à base anterior a 2025.")
    conj.premissa(f"Quebra de {cfg.mes}: o degrau descontado é o salto {cfg.correcao} (média dos 3 meses depois menos a dos 3 antes, se local); a "
                  "piora gradual posterior fica na série como risco de crédito. A versão com o salto estimado fica nas tabelas _salto_estimado.")
    conj.premissa("O salto estimado de 2025 também absorve piora real que o macro escolhido não explica; nas janelas falsas anteriores a 2025, "
                  f"a indicadora rejeita em {cel.placebo_rejeicoes.mean():.3f} dos casos (nominal: {cfg.significancia:.3f}).")
    conj.premissa("O fator de ancoragem PJ é reestimado com as taxas corrigidas; os agregados somam as células já corrigidas.")
