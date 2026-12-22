"""Figuras e seções do resumo da sessão 3b: quebra de 2025, teste condicional, correlações, LGD, CCF e validação."""
from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from prismo.calibragem import relatorio as R

GARANTIAS = {"IMOVEL": "Imóvel", "VEICULO": "Veículo", "EQUIPAMENTO": "Equipamento", "RECEBIVEIS": "Recebíveis",
             "APLICACAO_FINANCEIRA": "Aplicação financeira", "FGI": "Fundo garantidor", "AVAL": "Aval", "CONSIGNACAO": "Consignação",
             "SEM_GARANTIA": "Sem garantia"}
TABELAS = ["aah_rolagem", "dispersao_pj", "quebra_2025", "teste_condicional", "teste_condicional_mensal", "teste_condicional_resumo",
           "pd_celula_sem_correcao", "satelites_coeficientes_sem_correcao", "variantes_resumo", "cenarios_icaap", "fator_banco",
           "correlacao_pj", "correlacao_pj_cargas", "correlacao_pj_acoplamento", "correlacao_pj_fontes", "correlacao_pj_conferencia",
           "correlacao_filme", "correlacao_filme_resumo", "correlacao_celulas", "correlacao_celulas_blocos", "correlacao_motor",
           "lgd", "lgd_sensibilidade", "lgd_premissas", "lgd_macro", "lgd_debentures", "ccf", "ccf_grade", "validacao_discriminacao",
           "validacao_calibragem", "validacao_niveis", "validacao_roc", "validacao_ancoragem", "validacao_ancoragem_secoes"]


def _rotulo_lgd(t: pd.DataFrame) -> list[str]:
    return [GARANTIAS[r.tipo_garantia] + (f" · {r.segmento}" if r.tipo_garantia == "SEM_GARANTIA" else "") for r in t.itertuples()]


def fig_quebra(t):
    d = t["quebra_2025"]
    d = d[~d.celula.str.endswith("|TOTAL") & (d.erro_padrao < 0.6)].sort_values("delta_logit").reset_index(drop=True)
    f, ax = plt.subplots(figsize=(7, 9.5), constrained_layout=True)
    ax.hlines(d.index, d.delta_logit - 1.96 * d.erro_padrao, d.delta_logit + 1.96 * d.erro_padrao, color=R.CLARO, lw=2)
    for s, cor, rot in ((False, "white", "Não significativa"), (True, R.PRETO, "Significativa: corrigida")):
        q = d[d.significativa == s]
        ax.plot(q.delta_logit, q.index, "o", mfc=cor, mec=R.PRETO, ms=5.5, label=rot)
    ax.axvline(0, color=R.CINZA, lw=0.8)
    ax.set_yticks(d.index, d.celula.str.replace("|", " · ", regex=False), fontsize=7.5)
    ax.set_ylim(-0.8, len(d) - 0.2)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Salto no logit da PD mensal (barra: intervalo de 95%)")
    ax.set_title("Quebra de janeiro de 2025 por célula (erro-padrão abaixo de 0,6)")
    ax.legend(loc="lower right")
    return f


def fig_condicional(t):
    d = t["teste_condicional_mensal"]
    f, eixos = plt.subplots(2, 2, figsize=(9, 5.4), constrained_layout=True)
    for linha, pes in zip(eixos, ("PF", "PJ")):
        for ax, j in zip(linha, sorted(d.janela.unique())):
            q = d[(d.celula == f"{pes}|TOTAL") & (d.janela == j)]
            x = R._mes(q.mes)
            ax.fill_between(x, q.ic_inf, q.ic_sup, color="#dcdcdc", lw=0, label="Intervalo de 95%")
            ax.plot(x, q.prevista, color=R.CINZA, ls="--", lw=1.6, label="Prevista com o macro realizado")
            ax.plot(x, q.realizada, color=R.PRETO, lw=1.8, label="Realizada")
            topo = q[["realizada", "prevista"]].to_numpy().max()
            ax.set_ylim(0, 1.05 * np.clip(q.ic_sup.max(), topo, 3 * topo))
            ax.set_title(f"{pes}, {j}: PD anual")
            ax.xaxis.set_major_locator(plt.matplotlib.dates.MonthLocator(bymonth=(1, 7)))
            ax.xaxis.set_major_formatter(plt.matplotlib.dates.DateFormatter("%m/%Y"))
            R._pct(ax)
    f.legend(*eixos[0, 0].get_legend_handles_labels(), loc="outside lower center", ncol=3)
    return f


def fig_correlacao_pj(t):
    d = t["correlacao_pj"]
    d = pd.concat([d[d.secao == "agregado"], d[d.secao != "agregado"].sort_values("rho")]).reset_index(drop=True)
    f, ax = plt.subplots(figsize=(7, 5.6), constrained_layout=True)
    ax.axvspan(0.12, 0.24, color="#ececec", lw=0)
    ax.text(0.18, len(d) - 0.35, "faixa de Basileia", ha="center", fontsize=8.5, color=R.CINZA)
    ax.hlines(d.index, d.ic_inf_geral, d.ic_sup_geral, color=R.CLARO, lw=4)
    ax.plot(d.rho, d.index, "o", color=R.PRETO, ms=6, label="Geral (barra: intervalo de 95%)")
    ax.plot(d.rho_crise, d.index, "^", mfc="white", mec=R.PRETO, ms=6, label="Crise")
    ax.plot(d.rho_fora_da_crise, d.index, "s", mfc="white", mec=R.CINZA, ms=4.5, label="Fora da crise")
    ax.set_yticks(d.index, [s.capitalize() if s == "agregado" else f"Seção {s}{'' if p else ' *'}" for s, p in zip(d.secao, d.fator_proprio)])
    ax.set_ylim(-0.7, len(d) + 0.3)
    ax.set_xlim(0)
    ax.xaxis.set_major_formatter(plt.matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.1f}".replace(".", ",")))
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("* poucas companhias: sem fator próprio, encolhida para o agregado")
    ax.set_title("Correlação de ativos das companhias listadas, por seção CNAE")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.13), ncol=3)
    return f


def fig_correlacao_filme(t):
    d = t["correlacao_filme_antes"]
    pf = d[(d.tipo_pessoa == "PF") & (d.celula != "PF|TOTAL")].sort_values("rho_total")
    pj = d[(d.tipo_pessoa == "PJ") & ~d.celula.str.endswith(("TOTAL", "Grande"))].sort_values("rho_total")
    f, eixos = plt.subplots(2, 1, figsize=(7, 10.5), height_ratios=[len(pj), len(pf) + 2], constrained_layout=True)
    for ax, q, tit in zip(eixos, (pj, pf), ("PJ não Grande", "PF")):
        y = np.arange(len(q))
        ax.hlines(y, q.ic_inf, q.ic_sup, color=R.CLARO, lw=2)
        ax.plot(q.rho_total, y, "o", color=R.PRETO, ms=5, label="Total (barra: intervalo de 95%)")
        ax.plot(q.rho_condicional, y, "o", mfc="white", mec=R.PRETO, ms=5, label="Residual, dado o macro (usada no motor)")
        ax.plot(q.rho_simulado, y, "x", color=R.CINZA, ms=5, label="Macro + residual, simulado")
        ax.set_yticks(y, q.celula.str[3:].str.replace("|", " · ", regex=False), fontsize=7.5)
        ax.set_ylim(-0.7, len(q) - 0.3)
        R._log_pct(ax, "x")
        ax.grid(axis="y", visible=False)
        ax.set_title(f"{tit}: correlação pelo filme")
    f.legend(*eixos[0].get_legend_handles_labels(), loc="outside lower center", ncol=3, fontsize=8.5)
    return f


def fig_lgd(t):
    d = t["lgd"].iloc[::-1].reset_index(drop=True)
    f, ax = plt.subplots(figsize=(7, 5), constrained_layout=True)
    ax.hlines(d.index, d.ic_inf_base, d.ic_sup_base, color=R.CLARO, lw=4)
    ax.plot(d.lgd_base, d.index, "o", mfc="white", mec=R.PRETO, ms=6, label="Base (barra: faixa das premissas)")
    ax.plot(d.lgd_crise, d.index, "D", color=R.PRETO, ms=4, label="Crise")
    ax.plot(d.lgd_icaap, d.index, "x", color=R.CINZA, ms=6, label="ICAAP")
    ax.plot(d.piso_mes_0, d.index, "|", color=R.CINZA, ms=13, mew=1.8, label="Piso da Res. BCB 352 no 91º dia")
    ax.set_yticks(d.index, _rotulo_lgd(d))
    R._pct(ax, "x")
    ax.set_xlim(0, 1)
    ax.grid(axis="y", visible=False)
    ax.set_title("LGD por tipo de garantia")
    ax.legend(loc="upper center", bbox_to_anchor=(0.45, -0.08), ncol=2, fontsize=8.5)
    return f


def fig_ccf(t):
    d = t["ccf_grade"]
    anc = t["ccf"].drop_duplicates("ancora")
    anc = anc[anc.ancora < 1]
    f, eixos = plt.subplots(1, len(anc), figsize=(10, 3), sharey=True, constrained_layout=True)
    for ax, r in zip(eixos, anc.itertuples()):
        for s, ls in ((1, "-"), (2, "--"), (3, ":")):
            q = d[(d.produto == r.produto) & (d.estagio == s)]
            ax.plot(q.razao_pd, q.ccf, color=R.PRETO if s != 2 else R.CINZA, ls=ls, lw=1.7, label=f"Estágio {s}")
        ax.set_xscale("log")
        ax.set_xticks([1, 2, 5, 10], ["1", "2", "5", "10"])
        ax.xaxis.set_minor_locator(plt.matplotlib.ticker.NullLocator())
        ax.set_ylim(0, 1)
        R._pct(ax)
        ax.set_title(f"Âncora de {100 * r.ancora:.0f}%")
        ax.set_xlabel("PD atual / PD da concessão")
    f.legend(*eixos[0].get_legend_handles_labels(), loc="outside lower center", ncol=3)
    return f


def fig_validacao(t):
    r, n = t["validacao_roc"], t["validacao_niveis"]
    disc = t["validacao_discriminacao"].query("frequencia == 'anual' and populacao == 'todas com EDF'").set_index("amostra")
    f, eixos = plt.subplots(1, 3, figsize=(11.5, 3.9), constrained_layout=True)
    nomes = {"estrita": "Fora da amostra", "completa": "Todos os eventos"}
    for ax, a in zip(eixos, nomes):
        for e, cor, ls in (("EDF", R.PRETO, "-"), ("Z-score", R.CINZA, "--")):
            q = r[(r.amostra == a) & (r.escore == e)]
            ax.plot(q.falso_positivo, q.verdadeiro_positivo, color=cor, ls=ls, lw=1.7, label=e)
        ax.plot([0, 1], [0, 1], color=R.CLARO, lw=1)
        ax.set_title(f"ROC, {nomes[a].lower()} ({int(disc.defaults[a])} defaults)")
        ax.set_xlabel("Falsos positivos")
        ax.legend(loc="lower right")
        R._pct(ax)
        R._pct(ax, "x")
    ax, q = eixos[2], n[n.amostra == "completa"].reset_index(drop=True)
    ax.vlines(q.index, q.ic_inf.clip(lower=1e-4), q.ic_sup, color=R.CLARO, lw=3)
    ax.plot(q.index, q.pd_prevista, color=R.PRETO, lw=1.5, label="PD prevista")
    z = q[q.defaults > 0]
    ax.plot(z.index, z.taxa_observada, "o", color=R.PRETO, ms=5, label="Taxa observada (barra: 95%)")
    ax.set_xticks(q.index, q.nivel, rotation=90)
    R._log_pct(ax)
    ax.set_ylim(2e-4, 1.8)
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper left", fontsize=8.5)
    ax.set_title("Calibragem por nível, todos os eventos")
    return f


FIGURAS = {"quebra_2025": fig_quebra, "teste_condicional": fig_condicional, "correlacao_pj": fig_correlacao_pj,
           "correlacao_filme": fig_correlacao_filme, "lgd": fig_lgd, "ccf": fig_ccf, "validacao_edf": fig_validacao}


# ------------------------------------------------------------------ resumo
def _tab(d: pd.DataFrame, nomes: dict) -> str:
    return R.tab(d[list(nomes)].rename(columns=nomes))


def resumo_correcoes(t) -> list[str]:
    n, q = R.n, t["quebra_2025"]
    s = q[q.significativa & ~q.celula.str.endswith("|TOTAL")]
    ic = t["cenarios_icaap"].pivot(index="mes", columns="cenario", values="icbr")
    fb = t["fator_banco"].sort_values(["cnpj", "saldo"], ascending=[True, False]).groupby("cnpj").head(3)
    c = t["teste_condicional_resumo"]
    out = ["## Quebra de 2025", "", f"- {len(s)} células com quebra significativa; correção padrão pelo salto local, em média {n(s.correcao_logit.mean())} "
           f"no logit e {n(s.salto_pp.mean())} p.p. na PD anual. O salto estimado, {n(s.delta_logit.mean())} no logit e {n(s.salto_pp_estimado.mean())} p.p., é a "
           "sensibilidade (tabelas `_salto_estimado`); a versão sem correção está em `_sem_correcao`.",
           f"- Nas janelas falsas antes de 2025 a indicadora sozinha rejeita em {R.p(q.placebo_rejeicoes.mean())} dos casos; a diferença entre "
           "os dois saltos é piora gradual, que fica na série.", "",
           _tab(s, {"celula": "Célula", "correcao_logit": "Salto local (logit)", "ep_correcao": "Erro-padrão", "delta_logit": "Salto estimado (logit)",
                    "pd_anual_sem_correcao": "PD sem correção", "pd_anual_corrigida": "PD corrigida", "salto_pp": "Salto (p.p.)"}), "",
           "## Teste condicional dos satélites", "",
           "Projeção com o macro realizado; erro = prevista menos realizada, em p.p. da PD anual.", "",
           _tab(c, {"janela": "Janela", "pessoa": "Pessoa", "peso": "Peso", "celulas": "Células", "erro_medio_pp": "Erro médio",
                    "erro_absoluto_pp": "Erro absoluto", "cobertura_95": "Cobertura do IC 95%", "erro_absoluto_ultimo_valor_pp": "Erro absoluto, último valor"}),
           "", "## Variantes do índice de estresse", "",
           _tab(t["variantes_resumo"], {"variante": "Variante", "variaveis": "Variáveis", "regimes": "Regimes", "fracao_crise": "Fração em crise",
                                        "crises_identificadas": "Crises identificadas", "interpretavel": "Interpretável"}), "",
           "## Cenários do ICAAP", "",
           "- IC-Br " + ("**igual na base e no estresse** no arquivo de origem: o canal de commodities do estresse fica subestimado."
                         if np.allclose(ic.iloc[:, 0], ic.iloc[:, 1]) else "diferente entre base e estresse."),
           "- Imóveis e spread: esperança condicional do VAR do regime atribuído (base = normal, estresse = crise).", "",
           "## Fator específico dos bancos (3 maiores modalidades)", "",
           _tab(fb, {"cnpj": "Banco", "modalidade": "Modalidade", "fator": "Fator (meia-vida 4 tri)", "ic_inf": "IC inf.", "ic_sup": "IC sup.",
                     "fator_media": "Sensibilidade (média desde 2014)"}), ""]
    return out


def resumo_dependencia(t) -> list[str]:
    n, d, b = R.n, t["correlacao_pj"], t["correlacao_celulas_blocos"]
    ag = d[d.secao == "agregado"].iloc[0]
    sec = d[d.secao != "agregado"]
    fora = sec[~sec.dentro_da_faixa]
    ac = t["correlacao_pj_acoplamento"].drop_duplicates("fator").set_index("fator").r2
    f = t["correlacao_filme_antes"]
    f = f[~f.celula.str.endswith("|TOTAL")]
    return ["## Correlação de ativos PJ (listadas)", "",
            f"- Agregado {n(ag.rho)} (erro-padrão {n(ag.ep_geral)}); crise {n(ag.rho_crise)}, fora da crise {n(ag.rho_fora_da_crise)}; diferença "
            f"{n(ag.dif_crise)} com erro-padrão {n(ag.ep_dif_crise)}{': não significativa' if abs(ag.dif_crise) < 1.96 * ag.ep_dif_crise else ''}.",
            f"- Fórmula de Basileia: 0,120 a 0,240. Acima da faixa: {', '.join(fora[fora.rho > .24].secao) or 'nenhuma'}; abaixo: "
            f"{', '.join(fora[fora.rho < .12].secao) or 'nenhuma'}.",
            f"- O macro explica {R.p(ac['mercado'])} do fator de mercado e, em média, {R.p(ac.drop('mercado').mean())} dos fatores de seção.", "",
            _tab(d, {"secao": "Seção", "companhias": "Companhias", "peso_proprio": "Peso próprio", "rho": "Geral", "ep_geral": "Erro-padrão",
                     "rho_crise": "Crise", "rho_fora_da_crise": "Fora da crise", "rho_macro": "Parte macro", "rho_residual": "Parte residual",
                     "rho_basileia": "Basileia na PD média"}), "",
            "## Correlação pelo filme", "", "Partição dentro da amostra, antes do ajuste pela cobertura condicional:", "",
            f"- A soma macro + residual simulada cai no intervalo da total em {int(f.reproduz.sum())} de {len(f)} células; os intervalos são largos "
            f"(em média {n(f.n_ef.mean())} anos efetivos). Fora: {', '.join(f[~f.reproduz].celula) or 'nenhuma'}.",
            "- Médias ponderadas pela carteira; o motor usa a condicional da seção seguinte.", "",
            _tab(t["correlacao_filme_resumo"], {"tipo_pessoa": "Pessoa", "porte": "Porte", "celulas": "Células", "rho_total": "Total", "rho_macro": "Macro",
                                                "rho_residual": "Residual", "rho_condicional": "Condicional", "rho_simulado": "Total simulada",
                                                "rho_total_mediana": "Total, mediana"}), "",
            "Correlação entre células, depois do ajuste:", "",
            _tab(b, {"bloco": "Bloco", "correlacao_media": "Média", "erro_padrao": "Erro-padrão", "intensidade": "Encolhimento", "minima": "Mínima",
                     "maxima": "Máxima"}), ""]


def resumo_perda(t) -> list[str]:
    n, l = R.n, t["lgd"].assign(tipo=lambda x: _rotulo_lgd(x))
    out = ["## LGD por tipo de garantia", "",
           f"- Crise = pior regime de crédito até o default. A LGD sobe em média {n(100 * l.dif_crise.mean())} p.p. na crise e {n(100 * l.dif_icaap.mean())} p.p. no "
           "estresse do ICAAP; garantias em valores reais.",
           "- Abaixo do piso da Res. BCB 352 no 91º dia: " + (", ".join(l[~l.lgd_acima_do_piso].tipo) or "nenhuma") + ".", "",
           _tab(l, {"tipo": "Garantia", "carteira_352": "Carteira", "piso_mes_0": "Piso no 91º dia", "lgd_base": "Base", "ic_inf_base": "IC inf.",
                    "ic_sup_base": "IC sup.", "lgd_crise": "Crise", "ic_inf_crise": "Crise, IC inf.", "ic_sup_crise": "Crise, IC sup.", "lgd_icaap": "ICAAP", "lgd_2015-16": "Macro de 2015-16"}), ""]
    if "lgd_debentures" in t:
        d = t["lgd_debentures"]
        g = t["lgd_checagem_debentures"].iloc[0]
        out += [f"Sem garantia PJ Grande: base {n(g.lgd_base)}, crise {n(g.lgd_crise)}, ICAAP {n(g.lgd_icaap)}; a mediana das debêntures "
                f"{'fica dentro' if g.dentro_do_intervalo_base else 'fica FORA'} do intervalo da base.", "", f"Checagem de mercado (preços posteriores à data-base): 1 - preço/par após o evento, mediana {n(d.lgd_mercado.median())}.", "",
                _tab(d, {"emissor": "Emissor", "tipo": "Evento", "data_evento": "Data", "preco": "Preço (% do par)", "lgd_mercado": "LGD implícita"}), ""]
    return out + ["## CCF por produto", "",
                  _tab(t["ccf"], {"produto": "Produto", "ancora": "Âncora", "dispositivo": "Dispositivo", "estagio1": "Estágio 1", "estagio1_pd_x5":
                                  "Estágio 1, PD x5", "estagio2": "Estágio 2", "estagio2_pd_x5": "Estágio 2, PD x5", "estagio3": "Estágio 3"}), ""]


def resumo_validacao(t) -> list[str]:
    return ["## Validação da EDF e da ancoragem (1 ano)", "",
            "- Estrita = eventos fora da estimação do mapa: poucos defaults, e a taxa observada é subestimada por construção. Completa = todos os "
            "eventos, inclusive os da estimação: mede o nível, mas não é fora da amostra.", "",
            _tab(t["validacao_discriminacao"], {"amostra": "Amostra", "frequencia": "Frequência", "populacao": "População", "escore": "Escore",
                                                "observacoes": "Obs.", "defaults": "Defaults", "auc": "AUC", "razao_acuracia": "Razão de acurácia",
                                                "ic_inf": "IC inf.", "ic_sup": "IC sup."}), "",
            "Calibragem da EDF pela escala:", "",
            _tab(t["validacao_calibragem"], {"amostra": "Amostra", "periodo": "Período", "n": "Companhias-ano", "defaults": "Defaults", "pd_prevista":
                                             "PD prevista", "taxa_observada": "Taxa observada", "ic_inf": "IC inf.", "ic_sup": "IC sup.",
                                             "p_binomial": "p binomial", "p_hl_niveis": "p Hosmer-Lemeshow"}), "",
            "Ancoragem PJ (PD da célula Grande da seção contra as listadas):", "",
            _tab(t["validacao_ancoragem"], {"amostra": "Amostra", "periodo": "Período", "n": "Companhias-ano", "defaults": "Defaults", "pd_prevista":
                                            "PD ancorada", "taxa_observada": "Taxa observada", "ic_inf": "IC inf.", "ic_sup": "IC sup.",
                                            "p_binomial": "p binomial", "p_hl_secoes": "p Hosmer-Lemeshow"}), ""]
