"""Leitura das saídas do motor, da calibragem e do perfil público. Nada é recalculado além de somas e razões sobre o que está gravado."""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import pandas as pd

from prismo.coleta.comum import DIR_PUBLICOS, RAIZ
from prismo.relatorio import rotulos

RODADAS = {("constante", "condicional"): "estocastico_constante_mercado", ("constante", "incondicional"): "estocastico_constante_mercado_incondicional",
           ("runoff", "condicional"): "estocastico_runoff_mercado", ("runoff", "incondicional"): "estocastico_runoff_mercado_incondicional"}


def pasta_insumos(cnpj: str, data_base: str) -> Path:
    """Onde `prismo.relatorio.insumos` grava. Fica aqui para o app ler sem carregar o motor."""
    return RAIZ / "saida" / "relatorio" / "insumos" / f"{cnpj}_{data_base}"


def csv(caminho: Path) -> pd.DataFrame:
    return pd.read_csv(caminho, encoding="utf-8-sig", keep_default_na=False, na_values=[""], dtype={"cenario": str, "cnpj": str})


def ler_json(caminho: Path):
    return json.loads(caminho.read_text(encoding="utf-8"))


@dataclass
class Calibragem:
    data_base: str

    @property
    def pasta(self) -> Path:
        return RAIZ / "saida" / "calibragem" / self.data_base / "tabelas"

    def __getitem__(self, nome: str) -> pd.DataFrame:
        return csv(self.pasta / f"{nome}.csv")


@dataclass
class Banco:
    cnpj: str
    data_base: str
    anonimo: bool = True
    sufixo: str = ""

    @property
    def pasta(self) -> Path:
        return RAIZ / "saida" / "motor" / f"{self.cnpj}_{self.data_base}"

    def tem(self, nome: str) -> bool:
        return (self.pasta / nome).exists()

    def csv(self, nome: str) -> pd.DataFrame:
        return csv(self.pasta / f"{nome}.csv")

    def json(self, nome: str):
        return ler_json(self.pasta / f"{nome}.json")

    @cached_property
    def info(self) -> dict[tuple[str, str], dict]:
        return {k: self.json(f"rodada_{v}") for k, v in RODADAS.items()}

    @property
    def principal(self) -> dict:
        return self.info["constante", "condicional"]

    @property
    def segmento(self) -> str:
        return self.principal["segmento"]

    @property
    def nome(self) -> str:
        return f"Instituição {self.segmento}{self.sufixo}" if self.anonimo else self.principal["banco"]

    @property
    def arquivo(self) -> str:
        return f"relatorio_instituicao_{self.segmento.lower()}{self.sufixo.strip().lower()}" if self.anonimo else f"relatorio_{self.cnpj}"

    @property
    def saldo(self) -> float:
        return self.principal["resumo_carteira"]["saldo"]

    @property
    def pr(self) -> float:
        return float(self.principal["capital"].get("pr") or float("nan"))

    @cached_property
    def medidas(self) -> dict[tuple[str, str], pd.DataFrame]:
        return {k: self.csv(f"medidas_{v}") for k, v in RODADAS.items()}

    def m(self, anos: int, perda: str, evolucao: str = "constante", leitura: str = "condicional", nivel: float = 0.999) -> pd.Series:
        t = self.medidas[evolucao, leitura]
        return t[(t.horizonte_anos == anos) & (t.perda == perda) & ((t.nivel - nivel).abs() < 1e-9)].iloc[0]

    def distribuicao(self, rodada: str = "estocastico_constante_mercado") -> pd.DataFrame:
        return pd.read_parquet(self.pasta / f"distribuicao_{rodada}.parquet")

    @cached_property
    def carteira(self) -> pd.DataFrame:
        return pd.read_parquet(self.pasta / "carteira_mercado.parquet")

    @cached_property
    def cauda(self) -> pd.DataFrame:
        return self.csv("cauda_estocastico_constante_mercado")

    @cached_property
    def perfil(self) -> dict:
        return ler_json(DIR_PUBLICOS / "perfis" / f"{self.cnpj}_{self.data_base}.json")

    @cached_property
    def conciliacao(self) -> pd.DataFrame:
        return csv(DIR_PUBLICOS / "perfis" / f"{self.cnpj}_{self.data_base}_conciliacao.csv")

    @property
    def insumos(self) -> Path:
        return pasta_insumos(self.cnpj, self.data_base)


# ------------------------------------------------------------------ agregações que o relatório e o app mostram
def secoes(o: pd.DataFrame) -> pd.Series:
    """Seção CNAE de cada operação da carteira, com as pessoas físicas em uma categoria própria."""
    return o.setor.where(o.tipo_pessoa == "PJ", "PF").astype(str).str.replace("PJ|", "", regex=False)


def composicao(o: pd.DataFrame, chave: pd.Series, ordenar_por_chave: bool = False) -> pd.DataFrame:
    """Saldo, operações e provisão por categoria, em ordem de saldo."""
    g = o.groupby(chave).agg(saldo=("saldo", "sum"), n=("saldo", "size"), prov=("provisao", "sum")).sort_values("saldo", ascending=False)
    return g.sort_index() if ordenar_por_chave else g


def concentracao(o: pd.DataFrame) -> list[tuple[str, float]]:
    """Participação no saldo, em %, dos maiores grupos econômicos."""
    total = o.saldo.sum()
    grupos = o.groupby("grupo_economico").saldo.sum().sort_values(ascending=False)
    pj = o[o.tipo_pessoa == "PJ"].groupby("grupo_economico").saldo.sum().sort_values(ascending=False)
    return [("10 maiores grupos", 100 * grupos.head(10).sum() / total), ("50 maiores grupos", 100 * grupos.head(50).sum() / total),
            ("100 maiores grupos", 100 * grupos.head(100).sum() / total), ("20 maiores grupos PJ, na carteira PJ", 100 * pj.head(20).sum() / pj.sum())]


def fator_banco(cal: Calibragem, cnpj: str) -> pd.DataFrame:
    fb = cal["fator_banco"]
    return fb[fb.cnpj.astype(str).str.zfill(8) == cnpj.zfill(8)].sort_values("saldo", ascending=False)


def maiores_contribuintes(b: Banco, perda: str = "economica") -> tuple[pd.DataFrame, pd.Series]:
    """Devedores do recorte por grupo, em ordem de contribuição ao ES, e a linha com os demais."""
    e = b.csv("euler_1a")
    g = e[(e.perda == perda) & (e.recorte == "grupo")]
    resto = g.categoria.str.startswith("Demais")
    return g[~resto].sort_values("contribuicao_es", ascending=False), g[resto].iloc[0]


def lgd_por_garantia(cal: Calibragem) -> list[tuple[str, dict]]:
    """Uma linha por garantia, com o segmento separado só na operação sem garantia."""
    lg = cal["lgd"]
    lg = lg.drop_duplicates(["tipo_garantia", "segmento"] if "segmento" in lg else ["tipo_garantia"])
    linhas, vistos = [], set()
    for x in lg.to_dict("records"):
        sem = x["tipo_garantia"] == "SEM_GARANTIA"
        nome = rotulos.GARANTIAS.get(x["tipo_garantia"], x["tipo_garantia"]) + (f", {x['segmento']}" if sem else "")
        if nome not in vistos:
            vistos.add(nome)
            linhas.append((nome, x))
    return linhas


def reproducao_creditlens(b: Banco, todos: list[Banco]) -> tuple[Banco | None, list[tuple[str, str, pd.DataFrame]]]:
    """A instituição que tem a reprodução gravada (de preferência a própria) e as medidas comparadas por carteira e modo."""
    dono = next((x for x in [b, *todos] if x.tem("creditlens_base.csv")), None)
    if dono is None:
        return None, []
    grupos = []
    for arq in ("creditlens_sintetica", "creditlens_base"):
        t = dono.csv(arq)
        for (cart, modo), g in t[t.medida.isin(list(rotulos.MEDIDA_CREDITLENS))].groupby(["carteira", "modo_prismo"], sort=False):
            grupos.append((cart.capitalize() if cart.startswith("sint") else "Base hipotética", modo, g))
    return dono, grupos


def bancos(data_base: str, cnpjs: list[str] | None = None, anonimo: bool = True) -> list[Banco]:
    """Os bancos com rodada gravada na data-base, em ordem de segmento. Segmentos repetidos ganham um sufixo."""
    achados = sorted(p.name.split("_")[0] for p in (RAIZ / "saida" / "motor").glob(f"*_{data_base}") if (p / "rodada_estocastico_constante_mercado.json").exists())
    todos = sorted((Banco(c, data_base, anonimo) for c in achados), key=lambda b: (b.segmento, b.cnpj))
    for seg in {b.segmento for b in todos}:
        grupo = [b for b in todos if b.segmento == seg]
        if len(grupo) > 1:
            for letra, b in zip("ABCDEFGH", grupo):
                b.sufixo = f" {letra}"
    return [b for b in todos if not cnpjs or b.cnpj in cnpjs]
