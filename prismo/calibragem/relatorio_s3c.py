"""Figuras e seções do resumo da sessão 3c: regimes de crédito, fator residual, sensibilidades e limitações."""
from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from prismo.calibragem import relatorio as R
from prismo.calibragem import sensibilidades

TABELAS = ["regimes_medias_credito", "regimes_simulados", "fator_residual", "fator_residual_resumo", "fator_residual_cobertura", "correlacao_filme_antes",
           "correlacao_celulas_blocos_antes", "correlacao_motor_antes", "sensibilidade_correlacao_pf", "sensibilidade_correlacao_pj", "ccf_vigencia",
           "lgd_checagem_debentures", "pd_celula_salto_estimado", "satelites_coeficientes_salto_estimado"]
ANTERIOR = "3var"


def fig_residual(t):
    d = t["fator_residual"].sort_values(["tipo_pessoa", "rho"], ascending=[False, True])
    pj, pf = d[d.tipo_pessoa == "PJ"], d[d.tipo_pessoa == "PF"]
    f, eixos = plt.subplots(2, 1, figsize=(7, 11), height_ratios=[len(pj), len(pf) + 3], constrained_layout=True)
    for ax, q, tit in zip(eixos, (pj, pf), ("PJ", "PF")):
        y = np.arange(len(q))
        ax.hlines(y, q.ic_inf.clip(lower=5e-4), q.ic_sup, color=R.CLARO, lw=2)
        ax.plot(q.rho_antes.clip(lower=5e-4), y, "o", mfc="white", mec=R.PRETO, ms=4.5, label="Antes: ajuste dentro da amostra")
        ax.plot(q.rho, y, "o", color=R.PRETO, ms=4.5, label="Depois: cobertura condicional (barra: intervalo de 95%)")
        ax.set_yticks(y, q.celula.str[3:].str.replace("|", " · ", regex=False), fontsize=7)
        ax.set_ylim(-0.7, len(q) - 0.3)
        R._log_pct(ax, "x")
        ax.grid(axis="y", visible=False)
        ax.set_title(f"{tit}: correlação residual, dado o macro")
    f.legend(*eixos[0].get_legend_handles_labels(), loc="outside lower center", ncol=2, fontsize=8.5)
    return f


FIGURAS = {"fator_residual": fig_residual}


def _tab(d: pd.DataFrame, nomes: dict) -> str:
    return R.tab(d[list(nomes)].rename(columns=nomes))


def resumo_regimes(t) -> list[str]:
    m = t["regimes_medias_credito"]
    col = {"regime": "Regime", "meses": "Meses", "atividade": "Atividade 12m (%)", "desemprego": "Desemprego (%)", "desemprego_d12": "Δ12m desemprego",
           "selic_real": "Selic real (%)", "ipca": "IPCA (%)", "cambio": "Câmbio 12m (%)", "icbr": "IC-Br 12m (%)", "imoveis": "Imóveis real 12m (%)",
           "spread": "Spread (p.p.)", "spread_d12": "Δ12m spread", "pd_prevista": "PD implícita (%)", "pd_observada": "PD observada (%)"}
    s, c = t["regimes_selecao"], t["indice_cargas"].groupby("serie_macro").carga.sum().sort_values(key=abs, ascending=False)
    sn = s.assign(**{k: s[k].map({True: "sim", False: "não"}) for k in s if s[k].dtype == bool})
    return ["Índice de estresse de crédito: efeito de um desvio-padrão de cada série no logit da PD agregada, somadas as defasagens: "
            + ", ".join(f"{k} {R.n(v)}" for k, v in c.items()) + ".", "",
            _tab(sn, {"regimes": "Regimes", "bic": "BIC", "pd_mais_alta": "PD mais alta", "desemprego_sobe": "Desemprego sobe", "atividade_cai": "Atividade cai",
                      "spread_sobe": "Spread sobe", "inclui_2015_16": "Inclui 2015-16", "separa_estimulo": "Isola 2020 (4 regimes)", "escolhido": "Escolhido"}), "",
            "Médias por regime, depois (índice de crédito; PD só nos meses com PD observada):", "", _tab(m[m.indice == "credito"], col), "",
            f"Médias por regime, antes (índice `{ANTERIOR}`, agora variante de sensibilidade):", "", _tab(m[m.indice == ANTERIOR], col), "",
            "Simulação desde a data-base com o regime imposto (médias dos meses 13 a 24):", "",
            _tab(t["regimes_simulados"], {"regime": "Regime", "atividade": "Atividade", "desemprego": "Desemprego", "selic_real": "Selic real", "imoveis":
                                          "Imóveis real", "spread": "Spread", "pd_ano_1": "PD ano 1 (%)", "pd_ano_2": "PD ano 2 (%)", "pd_ano_3": "PD ano 3 (%)"}), ""]


def resumo_residual(t) -> list[str]:
    return ["## Fator residual pela cobertura condicional", "",
            "- O erro dos testes condicionais de 2015-16 e 2020-21 entra como risco sistêmico. `antes` = resíduo dentro da amostra.", "",
            _tab(t["fator_residual_resumo"], {"tipo_pessoa": "Pessoa", "celulas": "Células", "rho_antes": "ρ antes", "rho_depois": "ρ depois",
                                              "rho_antes_mediana": "ρ antes, mediana", "rho_depois_mediana": "ρ depois, mediana", "rho_depois_minimo": "Mínimo",
                                              "rho_depois_maximo": "Máximo", "encolhimento": "Encolhimento", "multiplicador": "Multiplicador",
                                              "pd_mediana": "PD mediana", "pd_media": "PD média"}), "",
            _tab(t["fator_residual_cobertura"].fillna({"cobertura_agregada": np.nan}).astype(object).where(lambda d: d.notna(), "–"),
                 {"janela": "Janela", "pessoa": "Pessoa", "antes": "Cobertura antes", "depois": "Cobertura depois", "cobertura_simulada": "Simulada",
                  "cobertura_agregada": "PD agregada no intervalo", "agregada_abaixo": "Realizada abaixo", "agregada_acima": "Realizada acima"}), "",
            "Correlação residual entre células, antes e depois:", "",
            _tab(t["correlacao_celulas_blocos_antes"].merge(t["correlacao_celulas_blocos"], on="bloco", suffixes=("_a", "_d")),
                 {"bloco": "Bloco", "correlacao_media_a": "Antes", "erro_padrao_a": "Erro-padrão", "correlacao_media_d": "Depois", "erro_padrao_d":
                  "Erro-padrão (depois)"}), ""]


def resumo_final(t) -> list[str]:
    pj = t["sensibilidade_correlacao_pj"].assign(faixa=lambda d: np.where(d.dentro_da_faixa, "sim", "não"),
                                                      rho_motor=lambda d: d.rho_motor.astype(object).where(d.rho_motor.notna(), "–"))
    return ["## Sensibilidades obrigatórias do motor", "", "Correlação de PF pela fórmula de varejo de Basileia:", "",
            _tab(t["sensibilidade_correlacao_pf"], {"celula": "Célula", "classe": "Classe", "rho_basileia": "Basileia", "rho_motor": "Motor", "rho_motor_antes":
                                                    "Motor, antes da cobertura"}), "",
            "Correlação PJ (Grande) contra a faixa de Basileia, 0,120 a 0,240:", "",
            _tab(pj, {"secao": "Seção", "rho": "Estimada", "rho_crise": "Crise", "rho_basileia": "Basileia na PD média", "faixa": "Dentro da faixa",
                      "rho_motor": "Motor, dado o macro"}), "",
            "## Limitações", "", *sensibilidades.limitacoes(t, R.n), ""]
