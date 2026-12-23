"""Figuras e seções do resumo da sessão 3c: regimes de crédito, fator residual, sensibilidades e limitações."""
from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from prismo.calibragem import relatorio as R
from prismo.calibragem import sensibilidades

TABELAS = ["regimes_medias_credito", "regimes_simulados", "fator_residual", "fator_residual_resumo", "fator_residual_cobertura", "correlacao_filme_residual_cobertura",
           "correlacao_celulas_blocos_residual_cobertura", "correlacao_motor_residual_cobertura", "elasticidade_encolhida",
           "satelites_coeficientes_elasticidade_encolhida", "sensibilidade_correlacao_pf", "sensibilidade_correlacao_pj", "ccf_vigencia",
           "correlacao_implicita", "correlacao_implicita_resumo", "amortecimento", "persistencia_anual", "correlacao_setores_media", "lgd_checagem_debentures", "pd_celula_salto_estimado", "satelites_coeficientes_salto_estimado"]
ANTERIOR = "3var"


def fig_residual(t):
    d = t["fator_residual"].sort_values(["tipo_pessoa", "rho"], ascending=[False, True])
    pj, pf = d[d.tipo_pessoa == "PJ"], d[d.tipo_pessoa == "PF"]
    f, eixos = plt.subplots(2, 1, figsize=(7, 11), height_ratios=[len(pj), len(pf) + 3], constrained_layout=True)
    for ax, q, tit in zip(eixos, (pj, pf), ("PJ", "PF")):
        y = np.arange(len(q))
        ax.hlines(y, q.ic_inf.clip(lower=5e-4), q.ic_sup, color=R.CLARO, lw=2)
        ax.plot(q.rho_antes.clip(lower=5e-4), y, "o", mfc="white", mec=R.PRETO, ms=4.5, label="residual_amostra: resíduo dentro da amostra")
        ax.plot(q.rho, y, "o", color=R.PRETO, ms=4.5, label="residual_cobertura (barra: intervalo de 95%)")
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


def resumo_implicita(t) -> list[str]:
    r = t["correlacao_implicita_resumo"]
    v = r.assign(**{k: r[k].map({True: "sim", False: "não"}) for k in ("aceite_antes", "aceite_depois")})
    c = [x for x in ("macro_1a", "implicita_1a", "agregada_1a", "implicita_5a", "agregada_5a", "efeito_1a", "efeito_5a")]
    a = t["amortecimento"].astype({x: object for x in c})
    a[c] = a[c].where(a[c].notna(), "–")
    return ["Correlação implícita no 1º ano do motor, ponderada pela carteira do sistema (antes = `residual_amostra`):", "",
            _tab(v, {"tipo_pessoa": "Pessoa", "rho_total": "Total do filme", "ic_inf": "IC inf.", "ic_sup": "IC sup.", "alvo": "Alvo encolhido", "macro": "Só macro", "rho_antes": "ρ residual antes",
                     "rho_depois": "ρ residual depois", "implicita_antes": "Implícita antes", "implicita_depois": "Implícita depois", "celulas_dentro_antes": "Células no IC antes",
                     "celulas_dentro_depois": "Células no IC depois", "aceite_antes": "Aceite antes", "aceite_depois": "Aceite depois"}), "",
            "Correlação implícita na taxa agregada do tipo de pessoa, contra o filme do agregado:", "",
            _tab(r, {"tipo_pessoa": "Pessoa", "agregada_antes": "Antes", "agregada_depois": "Depois", "agregada_setores_residual": "Depois, com `setores_residual`", "agregada_filme": "Filme", "agregada_ic_inf": "IC inf.",
                     "agregada_ic_sup": "IC sup."}), "",
            "Correlação implícita da taxa agregada acumulada, por horizonte (κ = parcela do componente comum do choque setorial mantida a partir do 2º ano):", "",
            _tab(t["correlacao_horizonte"], {"leitura": "Leitura", "tipo_pessoa": "Pessoa", "horizonte_anos": "Anos", "so_macro": "Só macro", "setores_residual": "Com `setores_residual`",
                                             "antes": "Antes", "depois": "Depois", "ic_sup": "Limite do filme", "kappa": "κ"}), "",
            "Fontes de amortecimento, uma de cada vez, sobre o motor da 4a (média das células; efeito = diferença para a base):", "",
            _tab(a, {"descricao": "Caso", "tipo_pessoa": "Pessoa", "macro_1a": "Só macro, 1 ano", "implicita_1a": "Implícita, 1 ano", "efeito_1a": "Efeito, 1 ano", "implicita_5a": "Implícita, 5 anos",
                     "efeito_5a": "Efeito, 5 anos", "agregada_1a": "Agregada, 1 ano", "agregada_5a": "Agregada, 5 anos"}), "",
            "Persistência anual do fator residual:", "",
            _tab(t["persistencia_anual"].assign(significativa=lambda d: d.significativa.map({True: "sim", False: "não (premissa)"})),
                 {"tipo_pessoa": "Pessoa", "phi": "AR(1)", "erro_padrao": "Erro-padrão", "t": "t", "significativa": "Significativa a 5%"}), ""]


def resumo_residual(t) -> list[str]:
    g = t["correlacao_motor"].query("porte == 'Grande'")
    e = t["elasticidade_encolhida"]
    return ["## Fator residual e leitura da PD do satélite", "",
            "- A PD do satélite é a **média** condicional ao macro, não a mediana: o fator residual não muda a perda esperada.",
            "- Padrão: calibrada no motor, para a correlação implícita na taxa simulada do 1º ano igualar a total do filme; nas PJ grandes, com o piso dos retornos de ativo. A calibrada "
            f"supera o piso em {int((g.rho_calibrada_no_motor > g.rho_retornos_de_ativo).sum())} de {len(g)} seções.",
            "- Sensibilidade `residual_amostra`: padrão até a sessão 4a (resíduo dentro da amostra), com o mesmo piso. O filme supera o piso em "
            f"{int((g.rho_residual_amostra > g.rho_retornos_de_ativo).sum())} de {len(g)} seções.",
            "- Sensibilidade `residual_cobertura`: padrão da sessão 3c, revertido porque em 2015-16 o satélite superestimou a PD.", "", *resumo_implicita(t),
            _tab(t["fator_residual_resumo"], {"tipo_pessoa": "Pessoa", "celulas": "Células", "rho_antes": "ρ residual_amostra", "rho_depois": "ρ residual_cobertura",
                                              "rho_antes_mediana": "ρ residual_amostra, mediana", "rho_depois_mediana": "ρ residual_cobertura, mediana"}), "",
            _tab(t["fator_residual_cobertura"].fillna({"cobertura_agregada": np.nan}).astype(object).where(lambda d: d.notna(), "–"),
                 {"janela": "Janela", "pessoa": "Pessoa", "antes": "Cobertura, residual_amostra", "depois": "Cobertura, residual_cobertura",
                  "cobertura_agregada": "PD agregada no intervalo", "agregada_abaixo": "Realizada abaixo", "agregada_acima": "Realizada acima"}), "",
            "Correlação residual entre células:", "",
            _tab(t["correlacao_celulas_blocos"].merge(t["correlacao_celulas_blocos_residual_cobertura"], on="bloco", suffixes=("_a", "_d")),
                 {"bloco": "Bloco", "correlacao_media_a": "Padrão", "erro_padrao_a": "Erro-padrão", "correlacao_media_d": "residual_cobertura",
                  "erro_padrao_d": "Erro-padrão (sensibilidade)"}), "",
            "Sensibilidade `elasticidade_encolhida`: coeficientes macro vezes a razão entre a variação realizada e a prevista da PD em 2015-16.", "",
            _tab(e.assign(variacao_realizada=100 * e.variacao_realizada, variacao_prevista=100 * e.variacao_prevista),
                 {"tipo_pessoa": "Pessoa", "variacao_realizada": "Realizada (p.p.)", "variacao_prevista": "Prevista (p.p.)", "razao": "Razão", "fator":
                  "Fator, em [0,250; 1,000]"}), ""]


def resumo_final(t) -> list[str]:
    pj = t["sensibilidade_correlacao_pj"].assign(faixa=lambda d: np.where(d.dentro_da_faixa, "sim", "não"),
                                                      rho_motor=lambda d: d.rho_motor.astype(object).where(d.rho_motor.notna(), "–"))
    return ["## Sensibilidades obrigatórias do motor", "", "Correlação de PF pela fórmula de varejo de Basileia:", "",
            _tab(t["sensibilidade_correlacao_pf"], {"celula": "Célula", "classe": "Classe", "rho_basileia": "Basileia", "rho_motor": "Motor", "rho_residual_cobertura":
                                                    "residual_cobertura"}), "",
            "Correlação PJ (Grande) contra a faixa de Basileia, 0,120 a 0,240:", "",
            _tab(pj, {"secao": "Seção", "rho": "Estimada", "rho_crise": "Crise", "rho_basileia": "Basileia na PD média", "faixa": "Dentro da faixa",
                      "rho_motor": "Motor, dado o macro"}), "",
            "## Limitações", "", *sensibilidades.limitacoes(t, R.n), ""]
