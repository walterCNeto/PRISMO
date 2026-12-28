"""Leitura com cache, filtros da barra lateral, formatação e gráficos comuns às páginas. Leitura, rótulos e números vêm de prismo.relatorio."""
from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from prismo.coleta.comum import RAIZ
from prismo.relatorio import dados, formato, rotulos

MARINHO, AZUL, MEDIO, CLARO, PALIDO = "#0B2A5B", "#2F5FAE", "#5B8AD0", "#8FB2E0", "#BFD3EE"
CORES = [MARINHO, AZUL, MEDIO, CLARO, PALIDO]
PERDA = rotulos.PERDA
TRAVA = threading.RLock()
TRAVA_MOTOR = threading.Lock()          # um cálculo por vez no servidor, pela memória
RELATORIOS = RAIZ / "saida" / "relatorio"
PUBLICACAO = Path(__file__).resolve().parent / "dados_publicacao"
RODAPE = ("Copyright (c) 2026 Walter C. Neto / WCN Softwares (CNPJ 65.990.200/0001-84). Todos os direitos reservados. "
          "Uso, cópia, modificação ou distribuição somente com autorização prévia e por escrito.")
AVISO_PUBLICACAO = "Resultados ilustrativos sobre bases hipotéticas, calibrados com dados públicos. Uso mediante autorização de WCN Softwares."


def publicacao() -> bool:
    """PRISMO_PUBLICACAO=1, no ambiente ou nos secrets: lê só app/dados_publicacao/, já normalizado."""
    valor = os.environ.get("PRISMO_PUBLICACAO")
    if valor is None:
        try:
            valor = st.secrets.get("PRISMO_PUBLICACAO")
        except FileNotFoundError:  # sem secrets.toml
            valor = None
    return str(valor).strip() == "1"


# ------------------------------------------------------------------ leitura
@st.cache_data(show_spinner=False)
def ler_csv(caminho: str, mtime: float) -> pd.DataFrame:
    return dados.csv(Path(caminho))


@st.cache_data(show_spinner=False)
def ler_json(caminho: str, mtime: float):
    return dados.ler_json(Path(caminho))


@st.cache_data(show_spinner=False)
def ler_parquet(caminho: str, mtime: float) -> pd.DataFrame:
    return pd.read_parquet(caminho)


@st.cache_data(show_spinner=False)
def ler_bytes(caminho: str, mtime: float) -> bytes:
    return Path(caminho).read_bytes()


def ler(funcao, caminho: Path):
    """O mtime entra na chave para o cache acompanhar uma saída regravada."""
    return funcao(str(caminho), caminho.stat().st_mtime)


class BancoApp(dados.Banco):
    """O mesmo `Banco` do relatório, com as leituras em cache."""

    def csv(self, nome: str) -> pd.DataFrame:
        return ler(ler_csv, self.pasta / f"{nome}.csv")

    def json(self, nome: str):
        return ler(ler_json, self.pasta / f"{nome}.json")

    def distribuicao(self, rodada: str = "estocastico_constante_mercado") -> pd.DataFrame:
        return ler(ler_parquet, self.pasta / f"distribuicao_{rodada}.parquet")

    @property
    def carteira(self) -> pd.DataFrame:
        return ler(ler_parquet, self.pasta / "carteira_mercado.parquet")


class CalibragemApp(dados.Calibragem):
    def __getitem__(self, nome: str) -> pd.DataFrame:
        return ler(ler_csv, self.pasta / f"{nome}.csv")


class BancoPublicado(BancoApp):
    """Lê a exportação de prismo.app_export. O identificador é o segmento e o saldo da carteira vale 100."""

    @property
    def pasta(self) -> Path:
        return PUBLICACAO / "motor" / self.cnpj

    @property
    def nome(self) -> str:
        return f"Banco {self.cnpj}"

    @cached_property
    def perfil(self) -> dict:
        return ler(ler_json, PUBLICACAO / "perfis" / f"{self.cnpj}.json")

    @cached_property
    def conciliacao(self) -> pd.DataFrame:
        return ler(ler_csv, PUBLICACAO / "perfis" / f"{self.cnpj}_conciliacao.csv")

    @property
    def insumos(self) -> Path:
        return PUBLICACAO / "insumos" / self.cnpj


class CalibragemPublicada(CalibragemApp):
    @property
    def pasta(self) -> Path:
        return PUBLICACAO / "calibragem"


def data_base() -> str:
    """A data-base mais recente com rodada gravada."""
    datas = [p.name.split("_")[1] for p in (RAIZ / "saida" / "motor").glob("*_*") if (p / "rodada_estocastico_constante_mercado.json").exists()]
    return max(datas, default="")


def instituicoes() -> list[BancoApp]:
    """Sempre anônimas. O nome e o CNPJ não aparecem em tela."""
    if publicacao():
        m = dados.ler_json(PUBLICACAO / "manifesto.json")
        return [BancoPublicado(s, m["data_base"]) for s in m["instituicoes"]]
    d = data_base()
    return [BancoApp(b.cnpj, d, True, b.sufixo) for b in dados.bancos(d)] if d else []


@dataclass
class Filtros:
    b: BancoApp
    todos: list[BancoApp]
    cal: CalibragemApp
    evolucao: str
    leitura: str
    anos: int
    perda: str
    nivel: float

    @property
    def rodada(self) -> str:
        return dados.RODADAS[self.evolucao, self.leitura]


def filtros() -> Filtros:
    s, todos = st.session_state, instituicoes()
    b = next(x for x in todos if x.nome == s.instituicao)
    cal = CalibragemPublicada if publicacao() else CalibragemApp
    return Filtros(b, todos, cal(b.data_base), s.evolucao, s.leitura, s.anos, s.perda, s.nivel)


# ------------------------------------------------------------------ números e texto
def num(x, casas: int = 3) -> str:
    if formato.vazio(x) or pd.isna(x):
        return "–"
    s = formato.br(float(x), casas)
    return s.replace("-", "−") if any(c in "123456789" for c in s) else s.lstrip("-")


def inteiro(x) -> str:
    return num(x, 0)


def valor(x) -> str:
    """Valor em reais na unidade de exibição (R$ milhões ou % da exposição)."""
    return "–" if formato.vazio(x) or pd.isna(x) else num(formato.valor(x))


def escala() -> float:
    """Fator que leva reais à unidade de exibição, para séries de gráfico."""
    return formato.valor(1.0)


def unidade() -> str:
    return "% da exposição" if formato.normalizado() else "R$ milhões"


def unidade_md() -> str:
    return unidade().replace("$", "\\$")


def data_br(d: str) -> str:
    a, m, x = str(d).split("-")
    return f"{x}/{m}/{a}"


_TEX = [("$-$", "−"), ("$^2$", "²"), (r"$\times$", "×"), (r"$\geq$", "≥"), (r"$\leq$", "≤"), (r"$\rho$", "ρ"), (r"$\gamma$", "γ"), (r"$\kappa$", "κ"), (r"$\Phi$", "Φ"),
        (r"\textordmasculine{}", "º"), (r"\textasciitilde{}", "~"), ("~", " "), (r"\%", "%"), (r"\&", "&"), (r"\#", "#"), ("--", "–"),
        (r"\begin{itemize}", ""), (r"\end{itemize}", ""), (r"\item ", "- ")]


def md(tex: str) -> str:
    """Os textos de prismo.relatorio.textos saem em LaTeX; aqui viram Markdown (o cifrão continua escapado)."""
    tex = re.sub(r"\\textbf\{([^{}]*)\}", r"**\1**", tex)
    for velho, novo in _TEX:
        tex = tex.replace(velho, novo)
    return tex


def texto(tex: str) -> None:
    st.markdown(md(tex))


def tabela(linhas: list, colunas: list[str], **kw):
    return st.dataframe(pd.DataFrame(linhas, columns=colunas), hide_index=True, width="stretch", **kw)


def so_economica_e_contabil(perda: str) -> str:
    if perda == "default":
        st.info("Esta saída não é gravada para a perda por default. A página mostra a perda econômica.")
        return "economica"
    return perda


# ------------------------------------------------------------------ gráficos
def grafico(fig: go.Figure, altura: int = 420, topo: int = 40, **kw):
    fig.update_layout(template="plotly_white", height=altura, separators=",.", colorway=CORES, margin={"l": 10, "r": 10, "t": topo, "b": 10},
                      legend={"orientation": "h", "yanchor": "bottom", "y": 1 + (topo - 40) / altura + 0.02, "x": 0, "title": None})
    fig.update_xaxes(exponentformat="none", separatethousands=True)
    fig.update_yaxes(exponentformat="none", separatethousands=True)
    return st.plotly_chart(fig, width="stretch", theme=None, config={"locale": "pt-BR", "displaylogo": False}, **kw)


def barras_h(nomes: list[str], valores, eixo: str, cores=AZUL, altura: int | None = None) -> None:
    valores = list(valores)
    fig = go.Figure(go.Bar(y=nomes, x=valores, orientation="h", marker_color=cores, text=[num(v) for v in valores], textposition="outside", cliponaxis=False,
                           hovertemplate="%{y}<br>%{x:.3f}<extra></extra>"))
    lo, hi = min(0, *valores), max(0, *valores)
    folga = 0.18 * (hi - lo or 1)
    fig.update_xaxes(title=eixo, range=[lo - folga if lo < 0 else 0, hi + folga])
    fig.update_yaxes(autorange="reversed", automargin=True)
    grafico(fig, altura or 90 + 28 * len(nomes))
