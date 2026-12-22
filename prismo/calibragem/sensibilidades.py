"""Sensibilidades obrigatórias que o motor roda ao lado do padrão, e as limitações da calibragem.

Correlação de varejo da fórmula de Basileia (IRB, CRE31): habitacional 0,15; rotativo elegível 0,04; demais varejo
    ρ = 0,03 · g + 0,16 · (1 - g),   g = (1 - e^(-35·PD))/(1 - e^(-35)).
Correlação PJ: a estimada por seção contra a faixa corporativa de 0,12 a 0,24.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.correlacao_filme import GRANDE

HABITACIONAL, ROTATIVO = 0.15, 0.04
CLASSES = {"PF|Habitacional": "habitacional", "PF|Cartão de crédito": "rotativo", "PF|Outros créditos": "rotativo"}
RES_609 = "2027-07-01"


def demais_varejo(pd_12m):
    g = (1 - np.exp(-35 * np.asarray(pd_12m, float))) / (1 - np.exp(-35))
    return 0.03 * g + 0.16 * (1 - g)


def calibrar(conj: ConjuntoParametros) -> pd.DataFrame:
    t, M = conj.tabelas, "sensibilidades"
    r = t["pd_celula"].set_index("celula")
    m = t["correlacao_motor"]
    linhas = []
    for x in m[m.tipo_pessoa == "PF"].itertuples():
        classe = CLASSES.get(x.celula, "demais varejo")
        p, lo, hi = r.loc[x.celula, ["pd_residencia", "pd_residencia_inf", "pd_residencia_sup"]].astype(float)
        if classe == "demais varejo":
            v, faixa = float(demais_varejo(p)), sorted(float(demais_varejo(z)) for z in (lo, hi))
        else:
            v = HABITACIONAL if classe == "habitacional" else ROTATIVO
            faixa = [v, v]
        linhas.append({"celula": x.celula, "classe": classe, "pd_12m": p, "rho_basileia": v, "ic_inf": min(faixa[0], v), "ic_sup": max(faixa[1], v),
                       "rho_motor": x.rho_condicional, "rho_residual_cobertura": x.rho_residual_cobertura})
        conj.parametro(M, "rho_varejo_basileia", x.celula, v, int(r.meses[x.celula]), f"fórmula de Basileia, {classe}; intervalo pela PD da célula",
                       ic=(linhas[-1]["ic_inf"], linhas[-1]["ic_sup"]))
    pf = pd.DataFrame(linhas)
    g = m[(m.porte == GRANDE)].drop_duplicates("secao").set_index("secao")
    p = t["correlacao_pj"]
    pj = p[["secao", "rho", "ic_inf_geral", "ic_sup_geral", "rho_crise", "rho_basileia", "dentro_da_faixa"]] if "ic_inf_geral" in p else p[
        ["secao", "rho", "ep_geral", "rho_crise", "rho_basileia", "dentro_da_faixa"]]
    pj = pj.assign(piso_basileia=0.12, teto_basileia=0.24, rho_motor=pj.secao.map(g.rho_condicional))
    vig = pd.DataFrame([{"norma": "Res. BCB 229/2022, art. 21", "inicio": "2023-07-01", "fim": "2027-06-30", "uso": "âncora do CCF e benchmark regulatório"},
                        {"norma": "Res. BCB 609/2026", "inicio": RES_609, "fim": "", "uso": "só benchmark regulatório, por data"}])
    conj.tabelas |= {"sensibilidade_correlacao_pf": pf, "sensibilidade_correlacao_pj": pj, "ccf_vigencia": vig}
    conj.premissa("Sensibilidade obrigatória do motor: correlação de PF pela fórmula de varejo de Basileia (habitacional 0,150; rotativo 0,040, em "
                  "cartão e outros créditos; demais varejo de 0,030 a 0,160 pela PD).")
    conj.premissa("Comparação obrigatória: correlações PJ estimadas contra a faixa de Basileia (0,120 a 0,240).")
    conj.premissa(f"CCF: a Res. BCB 609 altera os fatores a partir de {RES_609}; entra só no benchmark regulatório, por data, e não muda as âncoras.")
    return pf


def limitacoes(t: dict[str, pd.DataFrame], n) -> list[str]:
    """Limitações do resumo, com os números da rodada. `n` formata com 3 casas."""
    c, a = (t[k].set_index(["amostra", "periodo"]) for k in ("validacao_calibragem", "validacao_ancoragem"))
    e, q = c.loc[("estrita", "todos")], a.loc[("completa", "2015-16")]
    l = t["lgd"]
    rot = {"VEICULO": "veículo", "RECEBIVEIS": "recebíveis", "APLICACAO_FINANCEIRA": "aplicação financeira"}
    nome = lambda d: ", ".join(f"{rot[x.tipo_garantia]} ({n(x.lgd_base)} contra {n(x.piso_mes_0)})" for x in d.itertuples())  # noqa: E731
    lista = l[l.tipo_garantia.isin(["VEICULO", "RECEBIVEIS", "APLICACAO_FINANCEIRA"])]
    sim = t["fator_residual_cobertura"].set_index(["janela", "pessoa"])
    v = t["elasticidade_encolhida"].set_index("tipo_pessoa")
    m = t["regimes_medias_credito"].query("indice == 'credito'").set_index("regime")
    out = [f"EDF fora da amostra: só {int(e.defaults)} defaults. O resultado é conservador: {n(e.pd_prevista)} previsto contra {n(e.taxa_observada)} observado.",
           f"Ancoragem PJ: subestima em 2015-16, com {n(q.pd_prevista)} previsto contra {n(q.taxa_observada)} observado (todos os eventos).",
           f"LGD econômica abaixo do piso contábil da Res. BCB 352 no 91º dia: {nome(lista[~lista.lgd_acima_do_piso]) or 'nenhuma'}. A perda contábil usa o "
           "piso." + (f" Com valores reais, deixam de ficar abaixo: {nome(lista[lista.lgd_acima_do_piso])}." if lista.lgd_acima_do_piso.any() else ""),
           "Res. BCB 609: altera os CCFs a partir de 01/07/2027. Aplicar só no benchmark regulatório, por data.",
           f"Satélites: em 2015-16 superestimaram a PD. A PD agregada PJ subiu {n(100 * v.variacao_realizada['PJ'])} p.p. e a prevista, {n(100 * v.variacao_prevista['PJ'])} "
           f"p.p. (PF: {n(100 * v.variacao_realizada['PF'])} e {n(100 * v.variacao_prevista['PF'])}). A sensibilidade `elasticidade_encolhida` corrige isso.",
           f"Sensibilidade `residual_cobertura`: a PD agregada PJ realizada fica fora do intervalo simulado em {n(1 - sim.cobertura_agregada[('2015-2016', 'PJ')])} dos "
           "meses de 2015-16, sempre abaixo dele.",
           f"Regimes: a PD observada na crise ({n(m.pd_observada['crise'])}%) não supera a do regime normal ({n(m.pd_observada['normal'])}%), que inclui a piora de "
           "2025-26; a implícita pelo macro supera." if m.pd_observada["crise"] < m.pd_observada["normal"] else
           "Regimes: a PD observada também é a mais alta no regime de crise.",
           "LGD: venda forçada, congestionamento e elasticidades são julgamento; não há dado público de recuperação por operação."]
    return [f"- {x}" for x in out]
