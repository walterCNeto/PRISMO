"""PD por operação da base interna: visão de mercado (PRISMO) e visão interna (banco).

pd_prismo: célula (modalidade; ou seção CNAE x porte), estágio e atraso. Atraso > 90 dias vale estágio 3 e atraso > 30
dias vale ao menos estágio 2 (Res. CMN 4.966, arts. 3º e 38). pd_interna: da escala_rating do banco, se vier; na falta,
o campo pd_interna da base; na falta de ambos, vazia.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from prismo.base.perfil import secao_cnae
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.escala import DEFAULT, nivel_mais_proximo
from prismo.calibragem.taxas_default import id_pf

PORTE_SCR = {"MEI": "Micro", "ME": "Micro", "EPP": "Pequeno", "MEDIA": "Médio", "GRANDE": "Grande"}


def celulas_da_base(base: pd.DataFrame, agrupamentos: pd.DataFrame) -> pd.Series:
    mapa = agrupamentos.set_index(["cnae_secao", "porte"]).celula
    pj = base.tipo_pessoa == "PJ"
    out = base.modalidade_bcb.map(id_pf).astype(object)
    chaves = pd.MultiIndex.from_arrays([secao_cnae(base.cnae[pj]).fillna("").astype(str), base.porte[pj].map(PORTE_SCR)])
    out[pj] = mapa.reindex(chaves).fillna("PJ|TOTAL").to_numpy()
    return out


def atribuir_pd(base: pd.DataFrame, conj: ConjuntoParametros, escala_banco: pd.DataFrame | None = None) -> pd.DataFrame:
    atraso, est = base.dias_atraso.astype(int), base.estagio_4966.astype(int)
    est = np.maximum(est, np.where(atraso > 90, 3, np.where(atraso > 30, 2, 1)))
    cel = celulas_da_base(base, conj.tabelas["agrupamentos"])
    tab = conj.tabelas["pd_estagio"].set_index(["celula", "estagio"]).pd_12m
    pd_prismo = tab.reindex(pd.MultiIndex.from_arrays([cel, est])).to_numpy()
    if np.isnan(pd_prismo).any():
        raise ValueError(f"células sem PD: {sorted(set(cel[np.isnan(pd_prismo)]))}")
    if escala_banco is not None:
        interna = base.rating_interno.map(escala_banco.assign(pd_12m=escala_banco.pd_12m.astype(float))
                                          .set_index("rating_interno").pd_12m)
    else:
        interna = pd.to_numeric(base.get("pd_interna", pd.Series(np.nan, index=base.index)), errors="coerce")
    esc = conj.tabelas["escala"]
    nivel = np.where(est == 3, DEFAULT, nivel_mais_proximo(pd_prismo, esc[esc.nivel != DEFAULT]))
    return pd.DataFrame({"id_operacao": base.id_operacao, "celula": cel, "estagio_efetivo": est, "pd_prismo": pd_prismo,
                         "nivel_prismo": nivel, "pd_interna": interna.astype(float),
                         "saldo_devedor": base.saldo_devedor.astype(float), "tipo_pessoa": base.tipo_pessoa})


def comparar_visoes(v: pd.DataFrame) -> pd.DataFrame:
    """PD média ponderada pelo saldo nas duas visões, por tipo de pessoa e estágio (operações com PD interna)."""
    d = v[v.pd_interna.notna()]
    linhas = []
    for (p, e), g in d.groupby(["tipo_pessoa", "estagio_efetivo"]):
        w = g.saldo_devedor / g.saldo_devedor.sum()
        a, b = float(w @ g.pd_prismo), float(w @ g.pd_interna)
        linhas.append({"tipo_pessoa": p, "estagio": e, "operacoes": len(g), "saldo": g.saldo_devedor.sum(),
                       "pd_mercado": a, "pd_interna": b, "razao": a / b})
    return pd.DataFrame(linhas)
