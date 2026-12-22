# Origem: adaptado de DadosBancoSafra (src/safra_dados/connectors/bcb_sgs.py), generalizado.
"""Séries temporais do SGS/BCB listadas em catalogo_sgs.yaml.

A API JSON não devolve nome nem periodicidade; a conferência usa o webservice SOAP do SGS
(getUltimoValorXML). O BCB anunciou a desativação do SOAP a partir de 15/01/2027.
"""
from __future__ import annotations

import html
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import pandas as pd
import yaml

from prismo.coleta.comum import Contexto, ErroColeta, log

FONTE = "sgs"
URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json&dataInicial={ini}&dataFinal={fim}"
URL_SOAP = "https://www3.bcb.gov.br/wssgs/services/FachadaWSSGS"
CATALOGO = Path(__file__).parent / "catalogo_sgs.yaml"
INICIO = date(2000, 1, 1)


def catalogo() -> list[dict]:
    return yaml.safe_load(CATALOGO.read_text(encoding="utf-8"))["series"]


def metadados(ctx: Contexto, codigo: int) -> dict:
    """Nome, periodicidade e unidade oficiais da série."""
    corpo = (
        '<soapenv:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        'xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        'xmlns:pub="http://publico.ws.casosdeuso.sgs.pec.bcb.gov.br"><soapenv:Body><pub:getUltimoValorXML>'
        f'<in0 xsi:type="xsd:long">{codigo}</in0></pub:getUltimoValorXML></soapenv:Body></soapenv:Envelope>')
    r = ctx.rede(f"SGS {codigo}").post(URL_SOAP, corpo.encode(), {"Content-Type": "text/xml; charset=utf-8",
                                                                 "SOAPAction": ""})
    texto = html.unescape(r.content.decode("utf-8", "replace"))
    campos = {}
    for tag in ("NOME", "PERIODICIDADE", "UNIDADE"):
        m = re.search(f"<{tag}>(.*?)</{tag}>", texto, re.S)
        if not m:
            raise ErroColeta(f"SGS {codigo}: sem metadados no webservice (HTTP {r.status_code})")
        campos[tag.lower()] = m.group(1).strip()
    return campos


def confirmar_catalogo(ctx: Contexto) -> list[str]:
    """Divergências de nome/periodicidade entre o catálogo e a API."""
    def conferir(s):
        try:
            m = metadados(ctx, s["codigo"])
        except ErroColeta as exc:
            return f"{s['codigo']}: não confirmado ({exc})"
        if (m["nome"], m["periodicidade"]) != (s["nome"], s["periodicidade"]):
            return f"{s['codigo']}: catálogo '{s['nome']}'/{s['periodicidade']} != API '{m['nome']}'/{m['periodicidade']}"

    with ThreadPoolExecutor(6) as ex:
        return [e for e in ex.map(conferir, catalogo()) if e]


def janelas(periodicidade: str, hoje: date) -> list[tuple[date, date]]:
    """A API limita séries diárias a 10 anos por requisição."""
    if periodicidade != "D":
        return [(INICIO, hoje)]
    return [(date(a, 1, 1), min(date(a + 9, 12, 31), hoje)) for a in range(INICIO.year, hoje.year + 1, 10)]


def baixar_serie(ctx: Contexto, codigo: int, periodicidade: str, hoje: date | None = None) -> pd.DataFrame:
    linhas = []
    for ini, fim in janelas(periodicidade, hoje or date.today()):
        url = URL.format(codigo=codigo, ini=ini.strftime("%d/%m/%Y"), fim=fim.strftime("%d/%m/%Y"))
        r = ctx.rede(url).get(url)
        if r.status_code == 404:  # "Value(s) not found": janela sem observações
            continue
        if r.status_code != 200 or not r.content.lstrip().startswith(b"["):
            raise ErroColeta(f"SGS {codigo}: HTTP {r.status_code}: {r.text[:120]}")
        linhas += r.json()
    df = pd.DataFrame(linhas, columns=["data", "valor"])
    df["data"] = pd.to_datetime(df["data"], format="%d/%m/%Y")
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
    df.insert(0, "codigo", codigo)
    return df.dropna(subset=["valor"])


def coletar(ctx: Contexto) -> list[str]:
    if ctx.em_cache(FONTE, "series") and ctx.offline:
        return []
    ctx.rede("séries SGS")
    falhas = [f"SGS {e}" for e in confirmar_catalogo(ctx)]

    def um(s):
        try:
            df = baixar_serie(ctx, s["codigo"], s["periodicidade"])
            return df, None if len(df) else f"SGS {s['codigo']}: série sem observações"
        except ErroColeta as exc:
            return None, f"SGS {s['codigo']}: {exc}"

    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(um, catalogo()))
    falhas += [f for _, f in res if f]
    df = pd.concat([d for d, _ in res if d is not None and len(d)], ignore_index=True)
    ctx.salvar(df, FONTE, "series", URL, df["data"].max().strftime("%Y-%m-%d"),
               n_series=int(df["codigo"].nunique()), falhas=falhas)
    log.info("SGS: %d séries, %d falhas", df["codigo"].nunique(), len(falhas))
    return falhas
