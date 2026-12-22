"""Índice de estresse de crédito: o macro pesado pelo efeito sobre a PD agregada.

Peso da série v na defasagem l: soma, nas células, de (carteira da célula / carteira total) · β da célula. O índice é
    y_t = Σ peso_{v,l} · x̃_{v,t-l},   padronizado (média 0, desvio 1),
e a carga informada é peso · desvio-padrão da série: o efeito de um desvio sobre o logit da PD agregada. Índice alto significa PD
alta por construção.

x̃ = ciclo da série. Atividade, IPCA, câmbio, IC-Br e imóveis já são variações em 12 meses. Desemprego, Selic real e spreads são
níveis e entram como desvio da tendência HP (λ mensal de 129.600). Em nível, o juro real domina o índice e o "pior regime" passa a
ser 2005-07 (juro alto em plena expansão), período sem PD observada. O filtro é bilateral, como as probabilidades suavizadas: o
índice serve para classificar a história, não para previsão, e os últimos meses são menos precisos.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from statsmodels.tsa.filters.hp_filter import hpfilter

from prismo.calibragem import satelites
from prismo.calibragem.estat import pd_anual

NIVEIS = ("desemprego", "selic_real")
CHOQUE_ESTIMULO = ("2020-03", "2020-12")


def pesos_celulas(pd_celula: pd.DataFrame) -> pd.Series:
    """Participação de cada célula na carteira (sem os agregados)."""
    p = pd_celula[~pd_celula.celula.str.endswith("|TOTAL")].set_index("celula").carteira.astype(float)
    return p / p.sum()


def _completar_spreads(macro: pd.DataFrame) -> pd.DataFrame:
    """Spreads por modalidade antes de 03/2011: spread geral menos a diferença média do período comum."""
    m = macro.copy()
    for c in [c for c in m if c.startswith("spread_")]:
        m[c] = m[c].fillna(m.spread - (m.spread - m[c]).mean())
    return m


def ciclo(macro: pd.DataFrame, lamb: float) -> pd.DataFrame:
    m = _completar_spreads(macro)
    for c in m:
        if c in NIVEIS or c.startswith("spread"):
            s = m[c].dropna()
            m[c] = pd.Series(np.asarray(hpfilter(s.to_numpy(), lamb)[0]), index=s.index)
    return m


def cargas(coefs: pd.DataFrame, w: pd.Series, x: pd.DataFrame, inicio: str) -> pd.DataFrame:
    c = coefs[coefs.celula.isin(w.index) & (coefs.variavel != "constante")]
    c = c.assign(peso=c.celula.map(w) * c.coeficiente, v=(c.celula.map(w) * c.erro_padrao) ** 2)
    t = c.groupby(["serie_macro", "defasagem"]).agg(peso=("peso", "sum"), v=("v", "sum"), celulas=("celula", "nunique")).reset_index()
    ref = x[x.index >= pd.Period(inicio, "M")]
    dp = t.serie_macro.map(ref.std(ddof=0))
    return pd.DataFrame({"variavel": t.serie_macro + "@" + t.defasagem.astype(str), "serie_macro": t.serie_macro, "defasagem": t.defasagem,
                         "carga": t.peso * dp, "erro_padrao": np.sqrt(t.v) * dp, "media": t.serie_macro.map(ref.mean()),
                         "desvio_padrao": dp, "peso": t.peso, "celulas": t.celulas})


def indice(macro: pd.DataFrame, coefs: pd.DataFrame, pd_celula: pd.DataFrame, inicio: str, lamb: float) -> tuple[pd.Series, pd.DataFrame]:
    x = ciclo(macro, lamb)
    t = cargas(coefs, pesos_celulas(pd_celula), x, inicio)
    y = sum(r.peso * x[r.serie_macro].shift(r.defasagem) for r in t.itertuples()).dropna()
    y = y[y.index >= pd.Period(inicio, "M")]
    return ((y - y.mean()) / y.std(ddof=0)).rename("indice"), t


def pd_agregada(coefs: pd.DataFrame, w: pd.Series, macro: pd.DataFrame) -> pd.Series:
    """PD anual da carteira prevista pelos satélites (média das células, pesos `w`)."""
    return sum(p * pd.Series(pd_anual(satelites.prever_pd(coefs, macro, c)), index=macro.index) for c, p in (w / w.sum()).items())


def medias_por_regime(prob: pd.DataFrame, macro: pd.DataFrame, pd_prevista: pd.Series, pd_observada: pd.Series) -> pd.DataFrame:
    """Médias ponderadas pelas probabilidades suavizadas: níveis, variações em 12 meses e PD agregada (%)."""
    q = macro[["atividade", "desemprego", "selic_real", "ipca", "cambio", "icbr", "imoveis", "spread"]].assign(
        desemprego_d12=macro.desemprego.diff(12), selic_real_d12=macro.selic_real.diff(12), spread_d12=macro.spread.diff(12),
        pd_prevista=100 * pd_prevista, pd_observada=100 * pd_observada).reindex(prob.index)
    t = pd.DataFrame({r: q.mul(prob[r], axis=0).sum() / q.notna().mul(prob[r], axis=0).sum() for r in prob}).T
    return t.rename_axis("regime").reset_index().assign(meses=prob.sum().to_numpy())


def aceite(medias: pd.DataFrame, prob: pd.DataFrame) -> dict[str, bool]:
    """Critério do pior regime de crédito, aplicado ao último regime (maior índice)."""
    t = medias.set_index("regime")
    pior = t.iloc[-1]
    p = prob.iloc[:, -1]
    em = p[(p.index >= pd.Period("2015-01", "M")) & (p.index <= pd.Period("2016-12", "M"))]
    return {"pd_mais_alta": bool(t.pd_prevista.idxmax() == t.index[-1]), "desemprego_sobe": bool(pior.desemprego_d12 > 0),
            "atividade_cai": bool(pior.atividade < 0), "spread_sobe": bool(pior.spread_d12 > 0),
            "inclui_2015_16": bool((em > 0.5).mean() >= 0.5)}


def separa_estimulo(medias: pd.DataFrame, prob: pd.DataFrame) -> bool:
    """O 4º regime só se justifica se isolar o choque com estímulo: um regime que não o pior, com atividade em queda e com a
    maioria dos meses de 2020."""
    x = prob[(prob.index >= pd.Period(CHOQUE_ESTIMULO[0], "M")) & (prob.index <= pd.Period(CHOQUE_ESTIMULO[1], "M"))]
    fr = x.idxmax(axis=1).value_counts(normalize=True)
    t = medias.set_index("regime")
    return any(r != t.index[-1] and f > 0.5 and t.atividade[r] < 0 for r, f in fr.items())
