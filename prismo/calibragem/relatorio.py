"""Relatório da calibragem em saida/calibragem/<data_base>/: CSVs, figuras monocromáticas em Times e resumo.md."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from prismo.base.provisao_regulatoria import PREMISSAS as NORMATIVAS  # noqa: E402
from prismo.calibragem.conjunto import ConjuntoParametros  # noqa: E402
from prismo.calibragem.satelites import prever_pd  # noqa: E402
from prismo.coleta.comum import RAIZ  # noqa: E402

PRETO, CINZA, CLARO, GRADE = "#111111", "#6b6b6b", "#c4c4c4", "#e6e6e6"
ESTILO = {"font.family": "serif", "font.serif": ["Times New Roman", "Times", "DejaVu Serif"], "font.size": 10,
          "mathtext.fontset": "stix", "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": CINZA,
          "axes.titlesize": 11, "axes.titlelocation": "left", "axes.grid": True, "grid.color": GRADE, "grid.linewidth": 0.6,
          "axes.axisbelow": True, "legend.frameon": False, "figure.dpi": 100, "savefig.dpi": 200, "text.color": PRETO,
          "axes.labelcolor": PRETO, "xtick.color": CINZA, "ytick.color": CINZA}
ROTULOS = {"atividade": "Atividade (var. 12m, %)", "desemprego": "Desemprego (%)", "selic_real": "Selic real (% a.a.)",
           "ipca": "IPCA 12m (%)", "cambio": "Câmbio (var. 12m, %)", "icbr": "IC-Br (var. 12m, %)",
           "imoveis": "Imóveis, real (var. 12m, %)", "spread": "Spread pessoal PF (p.p.)"}
NA_PASTA = ["pd_celula", "pd_celula_mensal", "agrupamentos", "fatores", "ancoragem_secoes", "ancoragem_pares", "escala",
            "aah_mapa", "aah_serie", "pd_estagio", "estrutura_termo_resumo", "estrutura_termo", "satelites_coeficientes",
            "satelites_diagnosticos", "indice_estresse", "indice_cargas", "regimes_selecao", "regimes_transicao", "regimes_crises",
            "regimes_episodios", "regimes_medias", "var_criterios", "var_coeficientes", "var_covariancias", "simulacao_leque",
            "simulacao_regimes", "cobertura_12m", "focus_ancoras", "emendas", "pontes_spread", "apoio_externo"]


def _mes(s) -> pd.DatetimeIndex:
    return pd.PeriodIndex(s, freq="M").to_timestamp()


def _pct(ax, eixo="y", casas=0):
    f = matplotlib.ticker.FuncFormatter(lambda v, _: f"{100 * v:.{casas}f}%".replace(".", ","))
    (ax.yaxis if eixo == "y" else ax.xaxis).set_major_formatter(f)


def _log_pct(ax, eixo="y"):
    f = matplotlib.ticker.FuncFormatter(lambda v, _: f"{100 * v:g}%".replace(".", ","))
    (ax.set_yscale if eixo == "y" else ax.set_xscale)("log")
    e = ax.yaxis if eixo == "y" else ax.xaxis
    e.set_major_formatter(f)
    e.set_minor_formatter(matplotlib.ticker.NullFormatter())


def fig_pd_celulas(t):
    d = t["pd_celula"]
    d = d[~d.celula.str.endswith("|TOTAL")]
    pj, pf = d[d.tipo_pessoa == "PJ"].sort_values("pd_ancorada"), d[d.tipo_pessoa == "PF"].sort_values("pd_residencia")
    f, (a, b) = plt.subplots(2, 1, figsize=(7, 12.5), height_ratios=[len(pj), len(pf) + 3], constrained_layout=True)
    y = np.arange(len(pj))
    lim = 1e-4
    r, m = pj.pd_residencia.clip(lower=lim), pj.pd_ancorada.clip(lower=lim)
    a.hlines(y, r, m, color=CLARO, lw=1.5)
    a.plot(r, y, "o", mfc="white", mec=PRETO, ms=5, label="Residência")
    a.plot(m, y, "o", color=PRETO, ms=5, label="Ancoragem de mercado (padrão)")
    a.set_yticks(y, pj.celula.str[3:].str.replace("|", " · ", regex=False), fontsize=7.5)
    a.set_ylim(-0.8, len(pj) - 0.2)
    a.set_title("PJ: PD anual por célula na data-base (mínimo exibido: 0,01%)")
    a.legend(loc="lower right")
    y = np.arange(len(pf))
    b.hlines(y, pf.pd_residencia_18m, pf.pd_residencia_6m, color=CLARO, lw=4)
    b.plot(pf.pd_residencia, y, "o", mfc="white", mec=PRETO, ms=5)
    b.set_yticks(y, pf.celula.str[3:], fontsize=8.5)
    b.set_ylim(-0.6, len(pf) - 0.4)
    b.set_title("PF: PD por residência; barra = permanência de 6 a 18 meses")
    for x in (a, b):
        _log_pct(x, "x")
        x.grid(axis="y", visible=False)
    return f


def fig_pd_tempo(t):
    s = t["pd_celula_mensal"]
    f, eixos = plt.subplots(1, 2, figsize=(8, 3.2), sharey=True, constrained_layout=True)
    for ax, c in zip(eixos, ("PF|TOTAL", "PJ|TOTAL")):
        d = s[s.celula == c]
        ax.plot(_mes(d.mes), d.pd_residencia, color=PRETO, lw=1.6, ls="-" if c[:2] == "PF" else "--", label="Residência")
        if c[:2] == "PJ":
            ax.plot(_mes(d.mes), d.pd_ancorada, color=PRETO, lw=1.6, label="Ancoragem de mercado")
            ax.legend(loc="upper left")
        ax.set_title("PF: PD anual (residência)" if c[:2] == "PF" else "PJ: PD anual")
        _pct(ax)
    eixos[0].set_ylim(0)
    return f


def fig_escala(t):
    e, m = t["escala"], t["aah_mapa"]
    e = e[e.nivel != "D"]
    f, (a, b) = plt.subplots(1, 2, figsize=(9, 3.8), width_ratios=[1.6, 1], constrained_layout=True)
    x = np.arange(len(e))
    a.vlines(x, e.ic_inf, e.ic_sup, color=CLARO, lw=4)
    a.plot(x, e.pd_curva, color=CINZA, lw=1.2, ls="--", label="Curva log-linear")
    a.plot(x, e.pd_12m, "o", color=PRETO, ms=5, label="PD do nível (barra: intervalo de 95%)")
    a.set_xticks(x, e.nivel, rotation=90)
    a.set_title("Escala PRISMO: PD de 12 meses")
    a.legend(loc="upper left")
    y = np.arange(len(m))
    b.vlines(y, m.ic_inf.clip(lower=1e-3), m.ic_sup, color=CLARO, lw=4)
    b.plot(y, m.pd_implicita, "o", color=PRETO, ms=5)
    for i, r in enumerate(m.itertuples()):
        b.annotate(r.nivel, (i, r.pd_implicita), xytext=(0, 9 if r.nivel != "D" else -14), textcoords="offset points",
                   ha="center", fontsize=8.5)
    b.set_xticks(y, m.aah)
    b.set_title("AA–H histórico: PD implícita e nível")
    for ax in (a, b):
        _log_pct(ax)
        ax.grid(axis="x", visible=False)
    b.set_ylim(3e-3, 2)
    return f


def fig_estagio(t):
    d = t["pd_estagio"]
    cel = [c for c in d.celula.unique() if c.startswith("PF|")] + ["PJ|TOTAL"]
    cel = sorted(cel, key=lambda c: d[(d.celula == c) & (d.estagio == 1)].pd_12m.iloc[0])
    g = d.set_index(["celula", "estagio"])
    y = np.arange(len(cel))
    col = [c for c in d.columns if c.startswith("pd_mult_")]
    p1, p2 = np.array([g.pd_12m[(c, 1)] for c in cel]), np.array([g.pd_12m[(c, 2)] for c in cel])
    f, ax = plt.subplots(figsize=(7, 3.4), constrained_layout=True)
    ax.hlines(y, [g.loc[(c, 2), col].min() for c in cel], [g.loc[(c, 2), col].max() for c in cel], color=CLARO, lw=4)
    ax.plot(p1, y, "o", mfc="white", mec=PRETO, ms=6, label="Estágio 1")
    ax.plot(p2, y, "o", color=PRETO, ms=6, label="Estágio 2 (barra: sensibilidade)")
    ax.set_yticks(y, [c.replace("|TOTAL", ": total").replace("|", ": ") for c in cel])
    _pct(ax, "x")
    ax.set_xlim(0)
    ax.grid(axis="y", visible=False)
    ax.set_title("PD de 12 meses por estágio (estágio 3 = 100%)")
    ax.legend(loc="lower right")
    return f


def fig_satelites(t, macro):
    s, co = t["pd_celula_mensal"], t["satelites_coeficientes"]
    f, eixos = plt.subplots(1, 3, figsize=(10.5, 3.3), constrained_layout=True)
    for ax, c in zip(eixos, ("PF|TOTAL", "PJ|TOTAL")):
        d = s[s.celula == c].set_index("mes")
        p = prever_pd(co, macro, c)
        p.index = p.index.astype(str)
        p = p.reindex(d.index)
        ax.plot(_mes(d.index), d.pd_mensal, color=PRETO, lw=1.6, label="Observada")
        ax.plot(_mes(d.index), p, color=CINZA, lw=1.4, ls="--", label="Ajustada pelo satélite")
        _pct(ax, casas=2)
        ax.set_ylim(0)
        ax.set_title(f"{c[:2]}: PD mensal")
        ax.legend(loc="lower left")
    v = variaveis_escolhidas(t).sort_values()
    ax = eixos[2]
    ax.barh([ROTULOS[i].split(" (")[0].split(",")[0].replace(" pessoal PF", "") for i in v.index], v, color=CINZA, height=0.6)
    for i, n in enumerate(v):
        ax.text(n + 0.4, i, str(n), va="center", fontsize=9)
    ax.set_title("Variáveis escolhidas (nº de células)")
    ax.grid(visible=False)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    return f


def fig_regimes(t):
    d, tr = t["indice_estresse"], t["regimes_transicao"]
    nomes = [c for c in tr.columns if c not in ("de", "duracao_meses")]
    x = _mes(d.mes)
    f = plt.figure(figsize=(9, 5.2), constrained_layout=True)
    g = f.add_gridspec(2, 2, width_ratios=[2.4, 1])
    a, b, c = f.add_subplot(g[0, 0]), f.add_subplot(g[1, 0]), f.add_subplot(g[:, 1])
    a.plot(x, d.indice, color=PRETO, lw=1.5)
    crise = (d[f"prob_{nomes[-1]}"] > 0.5).to_numpy()
    a.fill_between(x, 0, 1, where=crise, step="mid", color=CLARO, alpha=0.7, lw=0, transform=a.get_xaxis_transform())
    a.set_title("Índice de estresse de crédito (faixa cinza: pior regime)")
    for n, est in zip(nomes, ((CINZA, ":"), (CINZA, "--"), (PRETO, "-"))[-len(nomes):]):
        b.plot(x, d[f"prob_{n}"], color=est[0], ls=est[1], lw=1.5, label=n)
    b.set_title("Probabilidade suavizada de cada regime")
    b.set_ylim(0, 1.02)
    b.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=3)
    P = tr[nomes].to_numpy()
    c.imshow(P, cmap="Greys", vmin=0, vmax=1.3)
    for i in range(len(nomes)):
        for j in range(len(nomes)):
            c.text(j, i, f"{P[i, j]:.3f}".replace(".", ","), ha="center", va="center",
                   color="white" if P[i, j] > 0.6 else PRETO)
    c.set_xticks(range(len(nomes)), nomes)
    c.set_yticks(range(len(nomes)), [f"{n}\n({q:.1f} meses)".replace(".", ",") for n, q in zip(nomes, tr.duracao_meses)])
    c.set_title("Transição mensal (linha → coluna)")
    c.grid(visible=False)
    return f


def fig_leque(t, macro, inicio="2004-01"):
    s = t["simulacao_leque"]
    s = s[s.trajetoria == "Focus"]
    f, eixos = plt.subplots(4, 2, figsize=(9, 10), constrained_layout=True)
    for ax, (v, g) in zip(eixos.ravel(), s.groupby("variavel", sort=False)):
        h = macro[v][macro.index >= pd.Period(inicio, "M")]
        ax.plot(h.index.to_timestamp(), h, color=PRETO, lw=1.2)
        x = _mes(g.mes)
        ax.fill_between(x, g.p5, g.p95, color="#dcdcdc", lw=0)
        ax.fill_between(x, g.p25, g.p75, color="#a9a9a9", lw=0)
        ax.plot(x, g.media, color=PRETO, lw=1.3, ls="--")
        ax.set_title(ROTULOS[v])
    f.suptitle("História (linha cheia) e simulação ancorada no Focus: média (tracejada), 25–75% e 5–95%", x=0.01, ha="left")
    return f


def fig_termo(t):
    d = t["estrutura_termo_resumo"]
    f, ax = plt.subplots(figsize=(5.5, 3.3), constrained_layout=True)
    ax.fill_between(d.horizonte_anos, d.ic_inf, d.ic_sup, color="#dcdcdc", lw=0)
    ax.plot(d.horizonte_anos, d.edf_acumulada, "-o", color=PRETO, ms=5)
    ax.plot(d.horizonte_anos, d.pd_rn_acumulada, "--o", color=CINZA, mfc="white", ms=5)
    ax.annotate("EDF (real)", (5, d.edf_acumulada.iloc[-1]), xytext=(8, -3), textcoords="offset points")
    ax.annotate("Merton (neutra)", (5, d.pd_rn_acumulada.iloc[-1]), xytext=(8, -3), textcoords="offset points")
    ax.set_xlim(0.8, 6.3)
    ax.set_xticks(range(1, 6))
    ax.set_xlabel("Horizonte (anos)")
    ax.set_title("Listadas: PD acumulada mediana na data-base")
    _log_pct(ax)
    return f


# ------------------------------------------------------------------ resumo
def variaveis_escolhidas(t) -> pd.Series:
    c = t["satelites_coeficientes"]
    c = c[(c.origem == "próprio") & (c.variavel != "constante") & ~c.celula.str.endswith("|TOTAL")]
    return c.variavel.value_counts()


def n(x, casas=3) -> str:
    return f"{x:,.{casas}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def p(x) -> str:
    return n(100 * x) + "%"


def tab(df: pd.DataFrame) -> str:
    cel = lambda v: n(v) if isinstance(v, (float, np.floating)) else str(v).replace("|", " · ")  # noqa: E731
    linhas = ["| " + " | ".join(df.columns) + " |", "|" + "---|" * df.shape[1]]
    return "\n".join(linhas + ["| " + " | ".join(map(cel, r)) + " |" for r in df.itertuples(index=False)])


def resumo(conj: ConjuntoParametros) -> str:
    from prismo.calibragem import relatorio_s3b as s3b, relatorio_s3c as s3c
    t = conj.tabelas
    r, ag = t["pd_celula"].set_index("celula"), t["agrupamentos"]
    cel = r[~r.index.str.endswith("|TOTAL")]
    fa = conj.parametros.query("nome == 'fator_ancoragem_agregado'").iloc[0]
    comp = ag.groupby("celula").agg(secoes=("cnae_secao", lambda s: ", ".join(x or "sem seção" for x in s)),
                                    n=("cnae_secao", "size"), motivo=("motivo", "first"))
    comp = comp[(comp.n > 1) | (comp.motivo != "própria")].reset_index()
    comp["celula"] = comp.celula.str.replace("|", " · ", regex=False)
    di = t["satelites_diagnosticos"]
    d = di[~di.celula.str.endswith("|TOTAL")]
    ac = d[d.aceito]
    e, m, tr = t["escala"], t["aah_mapa"], t["regimes_transicao"]
    pf, pj = r.loc["PF|TOTAL"], r.loc["PJ|TOTAL"]
    por = pd.DataFrame([
        ["PF", "residência (padrão)", pf.pd_residencia * 100, pf.pd_media_historica_residencia * 100],
        ["PF", "ancoragem", "não se aplica", "não se aplica"],
        ["PJ", "residência", pj.pd_residencia * 100, pj.pd_media_historica_residencia * 100],
        ["PJ", "ancoragem (padrão)", pj.pd_ancorada * 100, pj.pd_media_historica_ancorada * 100]],
        columns=["Pessoa", "Método", "PD anual na data-base (%)", "Média desde 2012 (%)"])
    esc = pd.DataFrame({"Nível": e.nivel, "PD 12m (%)": e.pd_12m * 100, "IC 95% inf. (%)": e.ic_inf * 100,
                        "IC 95% sup. (%)": e.ic_sup * 100, "Fonte": e.fonte})
    aah = pd.DataFrame({"AA–H": m.aah, "PD implícita (%)": m.pd_implicita * 100, "Nível": m.nivel})
    crises = t["regimes_crises"]
    cob = t["cobertura_12m"]
    P = [f"# Calibragem PRISMO, data-base {conj.data_base:%d/%m/%Y}", "",
         f"Conjunto {conj.versao}, semente {conj.semente}, {len(conj.parametros)} parâmetros, todos com erro-padrão ou intervalo.",
         "", "## Taxas de default", "",
         f"- {len(cel)} células: {(cel.tipo_pessoa == 'PF').sum()} PF e {(cel.tipo_pessoa == 'PJ').sum()} PJ; {len(comp)} são agrupamentos.",
         f"- Fator de ancoragem PJ agregado: {n(fa.estimativa)} (IC 95%: {n(fa.ic_inf)} a {n(fa.ic_sup)}), com "
         f"{int(fa.n_obs)} células Grande ancoradas.", "", tab(por), "", "Agrupamentos:", "",
         tab(comp[["celula", "secoes", "motivo"]].rename(columns={"celula": "Célula", "secoes": "Seções", "motivo": "Motivo"})),
         "", "## Escala", "", tab(esc), "", tab(aah), "", *s3b.resumo_correcoes(t), "## Satélites", "",
         f"- {len(ac)} de {len(d)} células com modelo próprio; {len(d) - len(ac)} herdam o agregado.",
         "- Variáveis mais escolhidas: " + ", ".join(f"{k} ({v})" for k, v in variaveis_escolhidas(t).items()) + ".",
         f"- Limite do método: em {int((ac.reqm_fora > ac.reqm_ultimo).sum())} das {len(ac)} aceitas, repetir o último valor erra "
         "menos que o satélite nos 6 meses seguintes. Os satélites servem para cenários, não para previsão de curto prazo.",
         "", "## Regimes", "", *s3c.resumo_regimes(t),
         tab(tr.rename(columns={"de": "De", "duracao_meses": "Duração média (meses)"})), "",
         "- Meses em crise: " + "; ".join(f"{a} a {b}" for a, b in t["regimes_episodios"].itertuples(index=False)) + ".",
         "- Conferência: " + "; ".join(f"{c.crise} {'identificada' if c.identificada else 'NÃO identificada'} "
                                       f"({p(c.fracao_meses_em_crise)} dos meses)" for c in crises.itertuples()) + ".",
         "- Cobertura do intervalo de 90% a 12 meses (dentro da amostra): "
         + ", ".join(f"{c.variavel} {p(c.cobertura_90)}" for c in cob.itertuples()) + ".",
         "", *s3b.resumo_dependencia(t), *s3c.resumo_residual(t), *s3b.resumo_perda(t), *s3b.resumo_validacao(t),
         *s3c.resumo_final(t), "## Premissas normativas (Res. CMN 4.966 e Res. BCB 352)", "", *[f"- {x}" for x in NORMATIVAS],
         "", "## Premissas da calibragem", "", *[f"- {x}" for x in conj.premissas], ""]
    return "\n".join(P)


def gerar(conj: ConjuntoParametros, macro: pd.DataFrame, raiz: Path | None = None) -> Path:
    from prismo.calibragem import relatorio_s3b as s3b, relatorio_s3c as s3c  # usam este módulo
    pasta = Path(raiz or RAIZ / "saida" / "calibragem") / conj.data_base.isoformat()
    (pasta / "tabelas").mkdir(parents=True, exist_ok=True)
    (pasta / "figuras").mkdir(exist_ok=True)
    t = conj.tabelas
    conj.parametros.to_csv(pasta / "tabelas" / "parametros.csv", index=False, encoding="utf-8-sig")
    for nome in [*NA_PASTA, *s3b.TABELAS, *s3c.TABELAS]:
        if nome in t:
            t[nome].to_csv(pasta / "tabelas" / f"{nome}.csv", index=False, encoding="utf-8-sig")
    with plt.rc_context(ESTILO):
        for nome, f in {"pd_celulas": lambda: fig_pd_celulas(t), "pd_tempo": lambda: fig_pd_tempo(t),
                        "escala": lambda: fig_escala(t), "pd_estagio": lambda: fig_estagio(t),
                        "satelites": lambda: fig_satelites(t, macro), "regimes": lambda: fig_regimes(t),
                        "leque": lambda: fig_leque(t, macro), "estrutura_termo": lambda: fig_termo(t),
                        **{k: (lambda g=g: g(t)) for k, g in {**s3b.FIGURAS, **s3c.FIGURAS}.items()}}.items():
            fig = f()
            fig.savefig(pasta / "figuras" / f"{nome}.png", facecolor="white")
            plt.close(fig)
    (pasta / "resumo.md").write_text(resumo(conj), encoding="utf-8")
    return pasta
