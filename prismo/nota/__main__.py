"""Gera o exemplo da base S3, o diagrama e o PDF da nota técnica: python -m prismo.nota [--sem-exemplo]

Grava em app/dados_publicacao/docs/, que o app lê. Precisa de LaTeX (pdflatex) e de PyMuPDF. `--sem-exemplo` reaproveita o exemplo gravado.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from prismo import nota
from prismo.relatorio import latex, rotulos
from prismo.relatorio.formato import esc

SEGMENTO = "S3"


def calcular_exemplo() -> dict:
    """Execução da página Use o PRISMO sobre a base de exemplo S3, resumida no que a nota mostra."""
    from prismo.uso import execucao
    base = execucao.tipar(execucao.ler_arquivo(execucao.base_exemplo(SEGMENTO), "base.csv"))
    r = execucao.executar(base, SEGMENTO)
    saldo = base.saldo_devedor.sum()
    recortes = {}
    for rec in ("modalidade", "secao_cnae", "tipo_pessoa"):
        g = r.euler[(r.euler.perda == "economica") & (r.euler.recorte == rec)].sort_values("pct_es", ascending=False)
        recortes[rec] = [{"nome": rotulos.categoria(rec, x.categoria), **{k: round(float(getattr(x, k)), 6) for k in ("pct_saldo", "pct_es", "capital_alocado", "pct_capital")}}
                         for x in g.itertuples()]
    medidas = {x.pop("perda"): {k: round(float(v), 6) for k, v in x.items()} for x in r.medidas.to_dict("records")}
    fontes = [{"perda": x.perda, "fonte": x.fonte, "efeito": round(float(x.efeito), 6), "pct_capital": round(float(x.pct_capital), 6)} for x in r.fontes.itertuples()]
    return {"segmento": SEGMENTO, "operacoes": r.operacoes, "cenarios": execucao.CENARIOS, "provisao": round(r.provisao, 6), "top10": round(r.top10, 6),
            "pct_pj": round(float(100 * base.saldo_devedor[base.tipo_pessoa == "PJ"].sum() / saldo), 6),
            "pct_estagio3": round(float(100 * base.saldo_devedor[base.estagio_4966 == 3].sum() / saldo), 6),
            "medidas": medidas, "fontes": fontes, "recortes": recortes}


# ------------------------------------------------------------------ diagrama
TIKZ = r"""\begin{tikzpicture}[
  caixa/.style={draw, line width=0.7pt, align=center, text width=6.2cm, minimum height=0.95cm, inner sep=3pt, fill=black!4},
  lado/.style={draw, line width=0.5pt, align=center, text width=3.6cm, minimum height=0.95cm, inner sep=3pt},
  seta/.style={-{Latex[length=2.2mm]}, line width=0.8pt}]
  \node[caixa] (macro) at (0,0) {\textbf{Macro}\\ \small séries do BCB e medianas do Focus};
  \node[caixa] (reg) at (0,-1.65) {\textbf{Regimes de Markov e VAR}\\ \small trajetórias por regime};
  \node[caixa] (sat) at (0,-3.30) {\textbf{Modelos satélite por célula}\\ \small PD anual dada a trajetória};
  \node[caixa] (fator) at (0,-4.95) {\textbf{Fator da instituição}\\ \small atraso relativo ao sistema};
  \node[caixa] (edf) at (0,-6.60) {\textbf{EDF do KMV}\\ \small nível da PD de PJ, escala e migração};
  \node[caixa] (sim) at (0,-8.25) {\textbf{Simulação}\\ \small fatores setoriais, defaults, migração e provisão};
  \node[caixa, fill=black!14] (dist) at (0,-9.90) {\textbf{Distribuição de perdas e capital}\\ \small PE, VaR, ES e contribuições};
  \foreach \a/\b in {macro/reg, reg/sat, sat/fator, fator/edf, edf/sim, sim/dist} \draw[seta] (\a) -- (\b);
  \node[lado] (cart) at (6.2,-6.60) {\small Carteira\\ operações e grupos};
  \node[lado] (lgd) at (6.2,-8.25) {\small LGD por garantia\\ e CCF};
  \node[lado] (is) at (6.2,-9.90) {\small Amostragem por importância\\ e ponto de sela};
  \draw[seta] (cart.west) -- (sim.north east);
  \draw[seta] (lgd) -- (sim);
  \draw[seta] (is.north west) -- (sim.south east);
\end{tikzpicture}"""


def _rodar(tex: str, pasta: Path, nome: str, passadas: int) -> Path:
    (pasta / f"{nome}.tex").write_text(tex, encoding="utf-8")
    for _ in range(passadas):
        r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", f"{nome}.tex"], cwd=pasta, capture_output=True, text=True, errors="replace")
        if r.returncode != 0:
            raise RuntimeError(f"LaTeX falhou em {nome}:\n" + r.stdout[-3000:])
    return pasta / f"{nome}.pdf"


def gerar_diagrama(pasta: Path) -> None:
    import fitz
    tex = "\n".join([r"\documentclass[11pt,border=6pt]{standalone}", r"\usepackage[T1]{fontenc}", r"\usepackage[utf8]{inputenc}", r"\usepackage{newtxtext,newtxmath,tikz}",
                     r"\usetikzlibrary{arrows.meta}", r"\begin{document}", TIKZ, r"\end{document}"])
    with fitz.open(_rodar(tex, pasta, "cadeia", 1)) as d:
        d[0].get_pixmap(dpi=200, colorspace=fitz.csGRAY).save(nota.DIAGRAMA)


# ------------------------------------------------------------------ PDF
def tex_texto(s: str) -> str:
    """Texto da fonte em LaTeX: preserva $...$, converte **negrito** e endereços."""
    out = []
    for i, parte in enumerate(re.split(r"(\$[^$]+\$|https?://\S+|\*\*.+?\*\*)", s)):
        if i % 2 == 0:
            out.append(esc(parte))
        elif parte.startswith("$"):
            out.append(parte)
        elif parte.startswith("**"):
            out.append(r"\textbf{" + esc(parte[2:-2]) + "}")
        else:
            out.append(r"\url{" + parte + "}")
    return "".join(out).replace("→", r"$\rightarrow$")


def tex_tabela(t: nota.Tabela) -> str:
    n = len(t.colunas)
    if t.larguras:
        spec = "".join(rf">{{\raggedright\arraybackslash}}p{{{w - 0.015:.3f}\linewidth}}" for w in t.larguras)
    else:
        texto = [any(re.search(r"[A-Za-zÀ-ú]{2}", x[j]) for x in t.linhas) for j in range(n)]
        spec = "".join("l" if texto[j] or j == 0 else "r" for j in range(n))
    cabeca = " & ".join(r"\bfseries " + tex_texto(c) for c in t.colunas) + r" \\"
    if t.larguras:
        cabeca = " & ".join(r"\bfseries\raggedright " + tex_texto(c) for c in t.colunas) + r" \tabularnewline"
    corpo = []
    for x in t.linhas:
        if x[0].startswith("**") and not any(x[1:]):
            corpo.append(rf"\addlinespace\multicolumn{{{n}}}{{l}}{{{tex_texto(x[0])}}} \\*")
        else:
            corpo.append(" & ".join(tex_texto(c) for c in x) + r" \\")
    return "\n".join([r"{\footnotesize\setlength{\tabcolsep}{4pt}", rf"\begin{{longtable}}{{{spec}}}", r"\caption{" + tex_texto(t.titulo) + r"} \\", r"\toprule", cabeca,
                      r"\midrule", r"\endfirsthead", r"\toprule", cabeca, r"\midrule", r"\endhead", r"\bottomrule", r"\endfoot", *corpo, r"\end{longtable}}"])


PREAMBULO = r"""\documentclass[11pt,a4paper]{report}
\usepackage[T1]{fontenc}
\usepackage[utf8]{inputenc}
\usepackage[brazilian]{babel}
\usepackage{newtxtext,newtxmath}
\usepackage{microtype}
\usepackage[a4paper,margin=2.4cm]{geometry}
\usepackage{graphicx,booktabs,longtable,array,enumitem,tikz,fancyhdr,titlesec,url}
\usetikzlibrary{arrows.meta}
\usepackage[labelfont={bf,small},textfont=small,labelsep=period,skip=4pt]{caption}
\pdfinfoomitdate=1
\pdftrailerid{}
\pdfsuppressptexinfo=-1
\usepackage[hidelinks]{hyperref}
\hypersetup{pdftitle={PRISMO. Nota técnica},pdfauthor={Walter C. Neto},pdfsubject={},pdfcreator={PRISMO},pdfproducer={}}
\titleformat{\chapter}{\Large\bfseries}{\thechapter}{0.8em}{}
\titlespacing*{\chapter}{0pt}{0pt}{1.2em}
\pagestyle{fancy}
\fancyhf{}
\fancyhead[L]{\small\itshape PRISMO}
\fancyhead[R]{\small\itshape Nota técnica}
\fancyfoot[C]{\small\thepage}
\fancypagestyle{plain}{\fancyhf{}\fancyfoot[C]{\small\thepage}\renewcommand{\headrulewidth}{0pt}}
\setlength{\headheight}{14pt}
\setlength{\parskip}{0.45em}
\setlength{\parindent}{0pt}
\setlist{itemsep=0.2em,topsep=0.3em}
\urlstyle{same}
\emergencystretch=3em
\begin{document}
"""


def capa(logo: str) -> str:
    return "\n".join([r"\begin{titlepage}", r"\centering", r"\vspace*{2.2cm}", logo + r"\par", r"\vspace{1.2cm}", r"{\fontsize{34}{40}\selectfont PRISMO\par}", r"\vspace{0.4cm}",
                      r"{\large Public-data Risk Integrated Scenario MOdel\par}", r"\vspace{1.8cm}", r"{\LARGE\bfseries Nota técnica\par}", r"\vspace{0.6cm}",
                      r"{\large Metodologia, guia de uso, leitura dos resultados e referencial teórico\par}", r"\vfill", r"{\large Walter C. Neto\par}", r"\vspace{0.6cm}",
                      rf"{{Data-base {nota.data_base()} \quad Versão {nota.VERSAO}\par}}", r"\vspace{0.4cm}", r"{\small Todos os direitos reservados\par}", r"\end{titlepage}"])


def montar(logo: str) -> str:
    corpo = [capa(logo), r"\pagenumbering{roman}", r"\tableofcontents", r"\clearpage", r"\pagenumbering{arabic}"]
    for titulo, blocos in nota.capitulos():
        corpo.append(rf"\chapter{{{tex_texto(titulo)}}}")
        for tipo, x in blocos:
            if tipo == "sub":
                if x == "Referências":
                    corpo.append(r"\section*{Referências}\addcontentsline{toc}{section}{Referências}")
                else:
                    corpo.append(rf"\section{{{tex_texto(x)}}}")
            elif tipo == "p":
                corpo.append(tex_texto(x))
            elif tipo == "eq":
                corpo.append(r"\begin{center}\resizebox{\ifdim\width>\linewidth\linewidth\else\width\fi}{!}{$\displaystyle " + x + r"$}\end{center}")
            elif tipo == "lista":
                corpo.append("\\begin{itemize}\n" + "\n".join(r"\item " + tex_texto(i) for i in x) + "\n\\end{itemize}")
            elif tipo == "diagrama":
                corpo.append("\\begin{figure}[ht]\\centering\n\\resizebox{0.95\\linewidth}{!}{%\n" + TIKZ + "}\n\\caption{Cadeia de cálculo do PRISMO}\n\\end{figure}")
            else:
                corpo.append(tex_tabela(x))
    return PREAMBULO + "\n\n".join(corpo) + "\n\\end{document}\n"


def gerar_pdf(pasta: Path) -> Path:
    logo_pdf = latex.LOGO.with_name("logo_prismo.pdf")
    if logo_pdf.exists():
        shutil.copy(logo_pdf, pasta / logo_pdf.name)
        logo = r"\includegraphics[width=6cm]{logo_prismo.pdf}"
    else:
        shutil.copy(latex.LOGO, pasta / "logo.tex")
        logo = r"\input{logo.tex}"
    shutil.copy(_rodar(montar(logo), pasta, "nota_tecnica", 3), nota.PDF)
    return nota.PDF


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m prismo.nota")
    p.add_argument("--sem-exemplo", action="store_true", help="reaproveita o exemplo já gravado")
    a = p.parse_args()
    nota.DOCS.mkdir(parents=True, exist_ok=True)
    if not (a.sem_exemplo and nota.EXEMPLO.exists()):
        nota.EXEMPLO.write_text(json.dumps(calcular_exemplo(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    with tempfile.TemporaryDirectory() as tmp:
        gerar_diagrama(Path(tmp))
        saida = gerar_pdf(Path(tmp))
    import fitz
    with fitz.open(saida) as d:
        print(f"{saida} ({d.page_count} páginas)")


if __name__ == "__main__":
    main()
