"""Números em português (3 casas, vírgula decimal), texto seguro para LaTeX e tabelas no padrão de editora (booktabs)."""
from __future__ import annotations

import numpy as np

_ESPECIAIS = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
              "²": r"$^2$", "×": r"$\times$", "≥": r"$\geq$", "≤": r"$\leq$", "−": r"$-$", "–": "--", "ρ": r"$\rho$", "γ": r"$\gamma$", "κ": r"$\kappa$", "Φ": r"$\Phi$"}


def esc(s) -> str:
    return "".join(_ESPECIAIS.get(c, c) for c in str(s))


def br(x: float, casas: int = 3) -> str:
    """Texto simples: 1.234,567."""
    return f"{x:,.{casas}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def vazio(x) -> bool:
    return x is None or (isinstance(x, (float, np.floating)) and not np.isfinite(x))


def num(x, casas: int = 3) -> str:
    """Número para LaTeX, com o sinal de menos tipográfico."""
    if vazio(x):
        return "--"
    s = br(abs(float(x)), casas)
    return ("$-$" + s) if float(x) < 0 and any(c in "123456789" for c in s) else s


def mi(x) -> str:
    """R$ para R$ milhões."""
    return "--" if vazio(x) else num(float(x) / 1e6)


def inteiro(x) -> str:
    return "--" if vazio(x) else br(float(x), 0)


def pct(x, casas: int = 3) -> str:
    """Valor já em percentual."""
    return "--" if vazio(x) else num(x, casas) + r"\%"


def reais(x) -> str:
    """Valor em reais escrito no texto corrido."""
    return ("$-$" if x < 0 else "") + r"R\$~" + br(abs(x) / 1e6) + "~milhões"


def lista(itens: list[str]) -> str:
    itens = [i for i in itens if i]
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1]


def tabela(cabecalho: list[str], linhas: list[list[str]], legenda: str, alinhamento: str | None = None, nota: str = "", tamanho: str = "footnotesize",
           longa: bool = False, separadores: set[int] | None = None, sep: str = "4pt") -> str:
    """Células já em LaTeX. `separadores`: índices de linha antes dos quais vai um filete."""
    al = alinhamento or "l" + "r" * (len(cabecalho) - 1)
    sp = separadores or set()
    corpo = "\n".join((r"\midrule " if i in sp and i else "") + " & ".join(r) + r" \\" for i, r in enumerate(linhas))
    cab = " & ".join(cabecalho) + r" \\"
    nota_tex = (r"\par\smallskip{\footnotesize\raggedright " + nota + r"\par}") if nota else ""
    if longa:
        return "\n".join([r"{\%s\setlength{\tabcolsep}{%s}" % (tamanho, sep), r"\begin{longtable}{%s}" % al, r"\caption{%s}\\" % legenda, r"\toprule", cab, r"\midrule", r"\endfirsthead",
                          r"\caption[]{%s (continuação)}\\" % legenda, r"\toprule", cab, r"\midrule", r"\endhead", r"\midrule",
                          r"\multicolumn{%d}{r}{\footnotesize continua}\\" % len(cabecalho), r"\endfoot", r"\bottomrule", r"\endlastfoot", corpo, r"\end{longtable}", nota_tex, "}"])
    return "\n".join([r"\begin{table}[H]", r"\centering", r"\caption{%s}" % legenda, r"{\%s\setlength{\tabcolsep}{%s}" % (tamanho, sep), r"\begin{tabular}{%s}" % al, r"\toprule", cab,
                      r"\midrule", corpo, r"\bottomrule", r"\end{tabular}\par}", nota_tex, r"\end{table}"])


def figura(arquivo: str, legenda: str, nota: str = "", largura: str = r"\textwidth") -> str:
    nota_tex = (r"\par\smallskip{\footnotesize\raggedright " + nota + r"\par}") if nota else ""
    return "\n".join([r"\begin{figure}[H]", r"\centering", r"\caption{%s}" % legenda, r"\includegraphics[width=%s]{%s}" % (largura, arquivo), nota_tex, r"\end{figure}"])
