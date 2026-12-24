"""Figuras em tons de cinza, fonte Times, PDF vetorial."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402
from scipy.stats import gaussian_kde  # noqa: E402

from prismo.relatorio import formato, rotulos  # noqa: E402
from prismo.relatorio.dados import Banco, Calibragem, csv  # noqa: E402
from prismo.relatorio.formato import br as _br  # noqa: E402

ESTILO = {"font.family": "serif", "font.serif": ["Times New Roman", "Nimbus Roman", "TeX Gyre Termes", "DejaVu Serif"], "mathtext.fontset": "stix", "font.size": 9,
          "axes.titlesize": 9, "axes.labelsize": 9, "xtick.labelsize": 8, "ytick.labelsize": 8, "legend.fontsize": 8, "pdf.fonttype": 42, "axes.spines.top": False,
          "axes.spines.right": False, "axes.linewidth": 0.6, "lines.linewidth": 1.0, "legend.frameon": False}
LARGURA = 6.3


def br(x: float, casas: int = 3) -> str:
    return _br(x, casas).replace("-", "\u2212")


PRETO, ESCURO, MEDIO, CLARO, MUITO_CLARO = "0.0", "0.3", "0.55", "0.75", "0.88"


def _fmt(casas: int):
    return FuncFormatter(lambda x, _: br(x, casas))


def _auto(eixo):
    eixo.set_major_formatter(FuncFormatter(lambda x, _: br(x, 0) if abs(x) >= 100 or float(x).is_integer() else br(x, 1)))


def _salvar(fig, arq: Path) -> None:
    fig.savefig(arq, bbox_inches="tight", metadata={"Creator": "PRISMO", "Author": None, "Title": None, "CreationDate": None})
    plt.close(fig)


def _densidade(x: np.ndarray, w: np.ndarray, grade: np.ndarray) -> np.ndarray:
    return gaussian_kde(x, weights=w / w.sum())(grade)


def distribuicao(b: Banco, anos: int, perda: str, arq: Path) -> None:
    """Densidade da perda com PE, VaR 99,9% e capital econômico, rodada estocástica contra ICAAP estresse (R$ milhões)."""
    d = b.distribuicao()
    d = d[d.horizonte_anos == anos]
    e = pd.read_parquet(b.insumos / "distribuicao_icaap_estresse.parquet")
    e = e[e.horizonte_anos == anos]
    x, w = formato.valor(1) * d[perda].to_numpy(), d.peso.to_numpy()
    y, v = formato.valor(1) * e[perda].to_numpy(), e.peso.to_numpy()
    m = b.m(anos, perda)
    ref = b.csv("cenarios")
    r = ref[(ref.cenario == "icaap_estresse") & (ref.horizonte_anos == anos) & (ref.perda == perda)].iloc[0]
    est = (formato.valor(m.perda_esperada), formato.valor(m["var"]))
    icp = (formato.valor(r.perda_esperada), formato.valor(r.var_999))

    def limites(a, p):
        o = np.argsort(a)
        ac = np.cumsum(p[o]) / p.sum()
        return a[o][np.searchsorted(ac, 0.0005)], a[o][min(np.searchsorted(ac, 0.9999), len(a) - 1)]
    lo, hi = limites(x, w)
    lo2, hi2 = limites(y, v)
    lo, hi = min(lo, lo2), max(hi, hi2, est[1], icp[1])
    folga = 0.06 * (hi - lo)
    grade = np.linspace(lo - folga, hi + folga, 600)
    f, g = _densidade(x, w, grade), _densidade(y, v, grade)
    with plt.rc_context(ESTILO):
        fig, ax = plt.subplots(figsize=(LARGURA, 3.0))
        ax.fill_between(grade, f, where=grade >= est[1], color=MEDIO, lw=0)
        ax.plot(grade, f, color=PRETO, label="Estocástico")
        ax.plot(grade, g, color=MEDIO, ls="--", label="ICAAP estresse")
        topo = max(f.max(), g.max())
        ax.set_ylim(0, topo * 1.45)
        for xv, ls in ((est[0], ":"), (est[1], "-")):
            ax.axvline(xv, color=PRETO, ls=ls, lw=0.8, ymax=0.76)
        for xv, ls in ((icp[0], ":"), (icp[1], "-")):
            ax.axvline(xv, color=MEDIO, ls=ls, lw=0.8, ymax=0.62)
        ax.annotate("", xy=(est[1], topo * 1.05), xytext=(est[0], topo * 1.05), arrowprops={"arrowstyle": "<->", "color": PRETO, "lw": 0.7})
        ax.text((est[0] + est[1]) / 2, topo * 1.07, "PI (capital econômico)", ha="center", va="bottom")
        ax.text(est[0], topo * 1.13, "PE ", ha="right", va="bottom")
        ax.text(est[1], topo * 1.13, " VaR 99,9%", ha="left", va="bottom")
        linhas = [(formato.rotulo_unidade(), "Estocástico", "ICAAP estresse"), ("PE", br(est[0]), br(icp[0])), ("VaR 99,9%", br(est[1]), br(icp[1])),
                  ("PI", br(formato.valor(m.capital)), br(formato.valor(r.capital_999)))]
        t = ax.table(cellText=[list(c) for c in linhas], cellLoc="right", bbox=[0.0, -0.52, 1.0, 0.30], edges="open")
        t.auto_set_font_size(False)
        t.set_fontsize(8)
        ax.set_xlabel(f"Perda {'econômica' if perda == 'economica' else 'contábil'} acumulada em {anos} ano{'s' if anos > 1 else ''} ({formato.rotulo_unidade()})")
        ax.set_yticks([])
        ax.spines["left"].set_visible(False)
        _auto(ax.xaxis)
        ax.legend(loc="upper right")
        _salvar(fig, arq)


def euler(b: Banco, arq: Path) -> None:
    e = b.csv("euler_1a")
    e = e[e.perda == "economica"]
    tp = e[e.recorte == "tipo_pessoa"].sort_values("pct_es")
    sc = e[(e.recorte == "secao_cnae") & (e.categoria != "PF") & (e.pct_es.abs() >= 0.05)].sort_values("pct_es")
    with plt.rc_context(ESTILO):
        fig, (a, c) = plt.subplots(2, 1, figsize=(LARGURA, 1.4 + 0.19 * len(sc) + 0.6), gridspec_kw={"height_ratios": [2.2, max(len(sc), 3)]})
        for ax, t, rec, titulo in ((a, tp, "tipo_pessoa", "Tipo de pessoa"), (c, sc, "secao_cnae", "Seção CNAE (pessoa jurídica)")):
            nomes = [rotulos.categoria(rec, x) for x in t.categoria]
            ax.barh(nomes, t.pct_es, color=ESCURO if rec == "tipo_pessoa" else MEDIO, height=0.65)
            for i, val in enumerate(t.pct_es):
                ax.annotate(br(val), (val, i), xytext=(3 if val >= 0 else -3, 0), textcoords="offset points", va="center", ha="left" if val >= 0 else "right", fontsize=7)
            ax.axvline(0, color=PRETO, lw=0.6)
            ax.set_title(titulo, loc="left")
            lo, hi = min(0, t.pct_es.min()), max(0, t.pct_es.max())
            ax.set_xlim(lo - 0.18 * (hi - lo), hi + 0.18 * (hi - lo))
            _auto(ax.xaxis)
        c.set_xlabel("% do ES 99,9% de 1 ano")
        fig.tight_layout()
        _salvar(fig, arq)


# fontes que somam até o capital sem o fator da instituição, com o nome curto do eixo
FONTES_CASCATA = {"Macro e regimes": "Macro e\nregimes", "Fatores setoriais": "Fatores\nsetoriais", "Grupos econômicos": "Grupos", "LGD estocástica": "LGD", "CCF dinâmico": "CCF",
                  "Migração (só econômica)": "Migração", "Risco de cada nome e interação entre as fontes": "Nomes e\ninteração"}


def cascata(b: Banco, arq: Path) -> None:
    """Capital econômico de 1 ano por fonte; o fator da instituição entra à parte, como ajuste de nível."""
    f = b.csv("fontes_1a")
    f = f[f.perda == "economica"].set_index("fonte").efeito * formato.valor(1)
    total, fator = f["Capital completo"], f["Fator do banco"]
    with plt.rc_context(ESTILO):
        fig, ax = plt.subplots(figsize=(LARGURA, 3.4))
        base, rotulos_x, i = 0.0, [], 0
        alto = 0.0

        def barra(i, ini, val, cor):
            ax.bar(i, val, bottom=ini, color=cor, edgecolor=PRETO, lw=0.5, width=0.7)
            ax.annotate(br(val), (i, max(ini, ini + val)), xytext=(0, 2), textcoords="offset points", ha="center", va="bottom", fontsize=6)
        for p, n in FONTES_CASCATA.items():
            barra(i, base, f[p], CLARO)
            base += f[p]
            alto = max(alto, base)
            rotulos_x.append(n)
            i += 1
        barra(i, 0, total - fator, MEDIO)
        rotulos_x.append("Sem o\nfator da\ninstituição")
        barra(i + 1, total - fator, fator, "white")
        ax.patches[-1].set_hatch("////")
        rotulos_x.append("Fator da\ninstituição")
        barra(i + 2, 0, total, ESCURO)
        rotulos_x.append("Capital\ncompleto")
        ax.set_xticks(range(len(rotulos_x)), rotulos_x, fontsize=7)
        ax.set_ylabel(formato.rotulo_unidade())
        ax.set_ylim(0, 1.12 * max(alto, total, total - fator))
        ax.axhline(0, color=PRETO, lw=0.6)
        _auto(ax.yaxis)
        _salvar(fig, arq)


def tornado(b: Banco, arq: Path, n: int = 15) -> None:
    t = b.csv("tornado")
    t = t[(t.perda == "economica") & (t.premissa != rotulos.DESCARTADA)]
    t = t.loc[t.dif_capital.abs().sort_values(ascending=False).index].head(n).iloc[::-1]
    nomes = [rotulos.premissa(p, v) for p, v in zip(t.premissa, t.valor)]
    with plt.rc_context(ESTILO):
        fig, ax = plt.subplots(figsize=(LARGURA, 0.24 * n + 0.6))
        ax.barh(nomes, t.dif_capital_pct, color=[ESCURO if v > 0 else CLARO for v in t.dif_capital_pct], edgecolor=PRETO, lw=0.4)
        for i, val in enumerate(t.dif_capital_pct):
            ax.annotate(br(val), (val, i), xytext=(3 if val >= 0 else -3, 0), textcoords="offset points", va="center", ha="left" if val >= 0 else "right", fontsize=7)
        ax.axvline(0, color=PRETO, lw=0.6)
        lo, hi = min(0, t.dif_capital_pct.min()), max(0, t.dif_capital_pct.max())
        ax.set_xlim(lo - 0.2 * (hi - lo), hi + 0.14 * (hi - lo))
        ax.set_xlabel("Variação do capital econômico de 99,9% em 1 ano (%)")
        _auto(ax.xaxis)
        _salvar(fig, arq)


def leque(b: Banco, anos: int, arq: Path) -> None:
    q = csv(b.insumos / "leque.csv")
    c = csv(b.insumos / "cauda_mensal.csv")
    c = c[c.horizonte_anos == anos]
    estilos = ["-", "--", "-.", ":", (0, (5, 1)), (0, (3, 1, 1, 1)), (0, (1, 1)), (0, (5, 5)), (0, (3, 5, 1, 5)), (0, (7, 2, 1, 2))]
    with plt.rc_context(ESTILO):
        fig, eixos = plt.subplots(3, 2, figsize=(LARGURA, 7.2), sharex=True)
        for ax, v in zip(eixos.ravel(), ["desemprego", "atividade", "selic_real", "cambio", "imoveis", "spread"]):
            g = q[q.variavel == v].iloc[:12 * anos]
            t = np.arange(1, len(g) + 1)
            ax.fill_between(t, g.p05, g.p95, color=MUITO_CLARO, lw=0, label="90%")
            ax.fill_between(t, g.p25, g.p75, color=CLARO, lw=0, label="50%")
            ax.plot(t, g.p50, color=PRETO, lw=1.8, label="Mediana")
            for r in range(10):
                s = c[(c.variavel == v) & (c.cenario == f"E{r + 1}")].iloc[:12 * anos]
                ax.plot(t, s.valor, color=ESCURO, lw=0.6, ls=estilos[r], label="10 cenários do ES" if r == 0 else None)
            ax.set_title(rotulos.MACRO[v], loc="left")
            ax.set_xlim(1, 12 * anos)
            ax.set_xticks([1, 3, 6, 9, 12] if anos == 1 else list(range(12, 12 * anos + 1, 12)))
            _auto(ax.yaxis)
        for ax in eixos[-1]:
            ax.set_xlabel("Meses após a data-base")
        h, rot = eixos[0, 0].get_legend_handles_labels()
        fig.legend(h, rot, loc="lower center", ncol=4)
        fig.tight_layout(rect=(0, 0.035, 1, 1))
        _salvar(fig, arq)


def reguas(b: Banco, arq: Path) -> None:
    a = b.csv("asrf").set_index("tipo_pessoa")
    series = [("motor_pct", "PRISMO condicional", ESCURO, ""), ("motor_pct_incondicional", "PRISMO incondicional", MEDIO, ""),
              ("vasicek_filme_pct", "Vasicek-filme", CLARO, ""), ("asrf_pct", "ASRF (Basileia)", "white", "////")]
    grupos = [g for g in ("PF", "PJ", "Total") if g in a.index]
    with plt.rc_context(ESTILO):
        fig, ax = plt.subplots(figsize=(LARGURA, 3.0))
        x = np.arange(len(grupos))
        for k, (col, nome, cor, h) in enumerate(series):
            v = a.loc[grupos, col].to_numpy(float)
            ax.bar(x + (k - 1.5) * 0.2, v, 0.19, color=cor, edgecolor=PRETO, lw=0.5, hatch=h, label=nome)
            for i, val in enumerate(v):
                ax.annotate(br(val), (x[i] + (k - 1.5) * 0.2, val), xytext=(0, 2), textcoords="offset points", ha="center", va="bottom", fontsize=6.5, rotation=90)
        ax.set_xticks(x, [rotulos.PESSOA[g] for g in grupos])
        ax.set_ylabel("% da exposição")
        ax.set_ylim(0, 1.32 * a.loc[grupos, [s[0] for s in series]].to_numpy().max())
        ax.legend(ncol=4, loc="upper center")
        _auto(ax.yaxis)
        _salvar(fig, arq)


def backtest(b: Banco, arq: Path) -> None:
    t = b.csv("backtest_dre")
    data = pd.to_datetime(t.data_base)
    with plt.rc_context(ESTILO):
        fig, ax = plt.subplots(figsize=(LARGURA, 3.0))
        ax.fill_between(data, 100 * t.p05 / t.saldo, 100 * t.p95 / t.saldo, color=MUITO_CLARO, lw=0, label="Motor, intervalo de 5% a 95%")
        ax.plot(data, t.motor_pct, color=PRETO, label="Motor, perda contábil esperada")
        ax.plot(data, t.dre_seguintes_pct, color=MEDIO, marker="o", ms=2.5, label="Publicado, 4 trimestres seguintes")
        ax.plot(data, t.dre_anteriores_pct, color=ESCURO, ls="--", lw=0.8, label="Publicado, 4 trimestres anteriores")
        ax.set_ylabel("% da carteira")
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2)
        _auto(ax.yaxis)
        _salvar(fig, arq)


def regimes(cal: Calibragem, arq: Path) -> None:
    t = cal["indice_estresse"]
    data = pd.to_datetime(t.mes)
    with plt.rc_context(ESTILO):
        fig, ax = plt.subplots(figsize=(LARGURA, 2.6))
        for i, r in enumerate(cal["regimes_crises"].itertuples()):
            ax.axvspan(pd.to_datetime(r.inicio), pd.to_datetime(r.fim) + pd.offsets.MonthEnd(1), color=CLARO, lw=0, label="Crises de referência" if i == 0 else None)
        ax.plot(data, t.prob_crise, color=PRETO, label="Probabilidade suavizada do regime de crise")
        ax.set_ylim(0, 1.02)
        ax.set_xlim(data.min(), data.max())
        ax.yaxis.set_major_formatter(_fmt(1))
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2)
        _salvar(fig, arq)


def do_banco(b: Banco, cal: Calibragem, pasta: Path) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    for anos in (1, b.principal["horizonte_anos"]):
        for perda in ("economica", "contabil"):
            distribuicao(b, anos, perda, pasta / f"dist_{perda}_{anos}.pdf")
        leque(b, anos, pasta / f"leque_{anos}.pdf")
    euler(b, pasta / "euler.pdf")
    cascata(b, pasta / "cascata.pdf")
    tornado(b, pasta / "tornado.pdf")
    reguas(b, pasta / "reguas.pdf")
    backtest(b, pasta / "backtest.pdf")
    regimes(cal, pasta / "regimes.pdf")
