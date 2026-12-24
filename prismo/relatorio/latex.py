"""Preâmbulo, capa e compilação (pdflatex via latexmk)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from prismo.relatorio.formato import esc

AVISO = ("Carteira hipotética construída a partir do perfil público da instituição. "
         "Os resultados não representam a carteira, o risco nem o capital da instituição.")
LOGO = Path(__file__).with_name("logo.tex")

PREAMBULO = r"""\documentclass[11pt,a4paper]{%(classe)s}
\usepackage[T1]{fontenc}
\usepackage[utf8]{inputenc}
\usepackage[brazilian]{babel}
\usepackage{newtxtext,newtxmath}
\usepackage{microtype}
\usepackage[a4paper,margin=2.4cm]{geometry}
\usepackage{graphicx,booktabs,longtable,array,float,pdflscape,enumitem,tikz,fancyhdr}
\usepackage[labelfont={bf,small},textfont=small,labelsep=period,skip=4pt]{caption}
\usepackage[hidelinks]{hyperref}
\hypersetup{pdftitle={%(titulo)s},pdfauthor={PRISMO},pdfsubject={},pdfcreator={PRISMO},pdfproducer={}}
\pagestyle{fancy}
\fancyhf{}
\fancyhead[L]{\small\itshape PRISMO}
\fancyhead[R]{\small\itshape %(cabeca)s}
\fancyfoot[C]{\small\thepage}
\renewcommand{\headrulewidth}{0.4pt}
\setlength{\headheight}{14pt}
\setlength{\parskip}{0.45em}
\setlength{\parindent}{0pt}
\setlist{itemsep=0.2em,topsep=0.3em}
\renewcommand{\topfraction}{0.9}
\emergencystretch=2em
\begin{document}
"""


def capa(titulo: str, subtitulo: str, data_base: str, aviso: str | None, linha: str | None = None) -> str:
    bloco = r"\vspace{1.2cm}\fbox{\parbox{0.82\textwidth}{\centering\itshape " + esc(aviso) + r"}}\par" if aviso else ""
    return "\n".join([r"\begin{titlepage}", r"\centering", r"\vspace*{2.5cm}", r"\input{logo.tex}\par", r"\vspace{1.2cm}", r"{\fontsize{34}{40}\selectfont PRISMO\par}",
                      r"\vspace{0.3cm}", r"{\small Public-data Risk Integrated Scenario MOdel\par}", r"\vspace{1.6cm}", r"{\LARGE\bfseries " + esc(titulo) + r"\par}",
                      r"\vspace{0.5cm}", r"{\large " + esc(subtitulo) + r"\par}", r"\vspace{0.3cm}{\large\itshape " + esc(linha) + r"\par}" if linha else "", bloco, r"\vfill", r"{\large Data-base " + esc(data_base) + r"\par}", r"\end{titlepage}"])


def documento(classe: str, titulo: str, cabeca: str, corpo: str) -> str:
    return PREAMBULO % {"classe": classe, "titulo": esc(titulo), "cabeca": esc(cabeca)} + corpo + "\n\\end{document}\n"


def compilar(tex: str, pasta: Path, nome: str, destino: Path) -> Path:
    """Grava o .tex na pasta de trabalho, compila e copia o PDF para o destino."""
    pasta.mkdir(parents=True, exist_ok=True)
    shutil.copy(LOGO, pasta / "logo.tex")
    (pasta / f"{nome}.tex").write_text(tex, encoding="utf-8")
    r = None
    if shutil.which("latexmk") and shutil.which("perl"):
        r = subprocess.run(["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error", f"{nome}.tex"], cwd=pasta, capture_output=True, text=True, errors="replace")
    if r is None or r.returncode != 0:
        for _ in range(3):
            r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", f"{nome}.tex"], cwd=pasta, capture_output=True, text=True, errors="replace")
            if r.returncode != 0:
                raise RuntimeError(f"LaTeX falhou em {nome}:\n" + r.stdout[-3000:])
    destino.mkdir(parents=True, exist_ok=True)
    saida = destino / f"{nome}.pdf"
    shutil.copy(pasta / f"{nome}.pdf", saida)
    return saida
