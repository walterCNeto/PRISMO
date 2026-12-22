"""Séries macro externas do DadosMercadoEstr que não estão no SGS.

O catálogo (catalogo_macro_ext.yaml) é gerado a partir do catálogo daquele repositório (`gerar_catalogo`): entram
o bloco externo e as séries de risco de mercado de fonte estrangeira usadas como proxy no bloco Brasil.
"""
from __future__ import annotations

from datetime import datetime
from importlib.resources import files
from pathlib import Path

import pandas as pd
import yaml

from prismo.coleta import snapshot
from prismo.coleta.comum import Contexto, ErroColeta

CATALOGO = Path(__file__).with_name("catalogo_macro_ext.yaml")
CAMPOS = ["id", "nome", "bloco", "fonte", "codigo", "frequencia", "unidade", "status"]
# Decisões do PRISMO sobre o catálogo de origem (reaplicadas a cada geração)
AJUSTES = {
    "embi_br": {"status": "descontinuado", "nota": "Descontinuado em 07/2024; só para histórico."},
    "cds_5a": {"papel": "risco_pais_principal",
               "nota": "Série principal de risco-país. É proxy: spread de corporativos da América Latina (%), "
                       "não o CDS soberano."},
}


def externa(x: dict) -> bool:
    return x.get("fonte") not in ("sgs", "derivada") and (x.get("bloco") == "EXT" or x.get("fonte") == "fred"
                                                          or x.get("id") == "embi_br")


def gerar_catalogo(indicadores: Path, export: Path, destino: Path = CATALOGO) -> list[dict]:
    bruto = yaml.safe_load(Path(indicadores).read_text(encoding="utf-8"))
    itens = bruto if isinstance(bruto, list) else bruto["indicators"]
    series = [{**{k: (None if x.get(k) is None else str(x[k])) for k in CAMPOS}, **AJUSTES.get(x.get("id"), {})}
              for x in itens if externa(x) and (Path(export) / f"{x['id']}.parquet").is_file()]
    if not series:
        raise ErroColeta(f"nenhuma série externa encontrada em {indicadores}")
    cab = ("# Gerado por prismo.coleta.macro_ext.gerar_catalogo a partir do catálogo do DadosMercadoEstr.\n"
           "# Não edite à mão: python -m prismo.coleta mercado --config <cfg> --gerar-catalogo\n")
    destino.write_text(cab + yaml.safe_dump({"series": series}, allow_unicode=True, sort_keys=False),
                       encoding="utf-8")
    return series


def catalogo() -> list[dict]:
    texto = files("prismo.coleta").joinpath("catalogo_macro_ext.yaml").read_text(encoding="utf-8")
    return yaml.safe_load(texto)["series"]


def coletar(ctx: Contexto, origem: Path | None = None, agora: datetime | None = None,
            series: list[dict] | None = None) -> pd.DataFrame:
    origem = Path(origem or snapshot.DIR_DADOS_MERCADO)
    series = series or catalogo()
    snap = snapshot.copiar(ctx, "macro_ext", origem,
                           [f"data/export/{s['id']}.parquet" for s in series] + ["catalog/indicators.yaml"],
                           [f"data/export/{s['id']}.parquet" for s in series], agora)
    partes = []
    for s in series:
        d = pd.read_parquet(snap / f"{s['id']}.parquet")
        # o export pode trazer várias vintages: fica a mais recente de cada data
        d = d.sort_values(["date", "vintage_ts"]).drop_duplicates("date", keep="last")
        partes.append(d.assign(id=s["id"], frequencia=s["frequencia"], unidade=s["unidade"]))
    out = pd.concat(partes, ignore_index=True)
    out["date"] = pd.to_datetime(out.date)
    out = out[["id", "date", "value", "frequencia", "unidade", "source", "vintage_ts"]]
    ctx.salvar(out, "macro_ext", "series", snap.as_posix(), f"{out.date.max():%Y-%m-%d}")
    return out


def risco_pais_principal(series: list[dict] | None = None) -> str:
    return next(s["id"] for s in series or catalogo() if s.get("papel") == "risco_pais_principal")


def resumo(d: pd.DataFrame) -> pd.DataFrame:
    r = d.groupby("id").date.agg(inicio="min", fim="max", n="size")
    meta = {s["id"]: s for s in catalogo()}
    r["status"] = [meta.get(i, {}).get("status", "") for i in r.index]
    r["papel"] = [meta.get(i, {}).get("papel", "") for i in r.index]
    return r
