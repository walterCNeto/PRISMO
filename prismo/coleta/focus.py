"""Relatório Focus (API Olinda Expectativas): expectativas anuais de Selic, IPCA, PIB e câmbio.

Guarda todo o histórico de datas de pesquisa (para backtest) com todos os anos de referência publicados.
"""
from __future__ import annotations

import pandas as pd

from prismo.coleta.comum import Contexto, log, olinda_url

BASE = "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata"
FONTE = "focus"
INDICADORES = ["Selic", "IPCA", "PIB Total", "Câmbio"]
PAGINA = 10000


def url_pagina(indicador: str, skip: int) -> str:
    return olinda_url(BASE, "ExpectativasMercadoAnuais", filter=f"Indicador eq '{indicador}'",
                      orderby="Data asc", top=PAGINA, skip=skip)


def baixar_indicador(ctx: Contexto, indicador: str) -> list[dict]:
    linhas, skip = [], 0
    while True:
        url = url_pagina(indicador, skip)
        pagina = ctx.rede(url).json(url)["value"]
        linhas += pagina
        if len(pagina) < PAGINA:
            return linhas
        skip += PAGINA


def coletar(ctx: Contexto) -> list[str]:
    if ctx.em_cache(FONTE, "expectativas_anuais") and ctx.offline:
        return []
    linhas, falhas = [], []
    for ind in INDICADORES:
        dados = baixar_indicador(ctx, ind)
        if not dados:
            falhas.append(f"Focus: sem expectativas para {ind}")
        linhas += dados
    df = pd.DataFrame(linhas)
    df["Data"] = pd.to_datetime(df["Data"])
    df["DataReferencia"] = df["DataReferencia"].astype(int)
    ctx.salvar(df, FONTE, "expectativas_anuais", [url_pagina(i, 0) for i in INDICADORES],
               df["Data"].max().strftime("%Y-%m-%d"), falhas=falhas)
    log.info("Focus: %d linhas até %s", len(df), df["Data"].max().date())
    return falhas


def vigentes(df: pd.DataFrame, data_ref) -> pd.DataFrame:
    """Última pesquisa de cada indicador/ano até `data_ref` (amostra de 30 dias, baseCalculo 0)."""
    d = df[(df["Data"] <= pd.Timestamp(data_ref)) & (df["baseCalculo"] == 0)]
    d = d[d["Data"] == d.groupby("Indicador")["Data"].transform("max")]
    return d[d["DataReferencia"] >= pd.Timestamp(data_ref).year].sort_values(["Indicador", "DataReferencia"])
