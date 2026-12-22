# Origem: adaptado de DadosBancoSafra (src/safra_dados/connectors/bcb_sgs.py), generalizado.
"""Séries temporais do SGS/BCB listadas em catalogo_sgs.yaml.

A API JSON não devolve nome nem periodicidade; a conferência usa os metadados do portal de dados
abertos do BCB e, para o que o portal não lista, a interface OData do SGS. O webservice SOAP
(desativado pelo BCB a partir de 15/01/2027) é só o último recurso, até essa data.
"""
from __future__ import annotations

import html
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import yaml

from prismo.coleta.comum import Contexto, ErroColeta, log

FONTE = "sgs"
URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json&dataInicial={ini}&dataFinal={fim}"
URL_PORTAL = ("https://dadosabertos.bcb.gov.br/api/3/action/package_search"
              "?rows=1000&sort=name+asc&start={inicio}")
URL_ODATA = "https://www3.bcb.gov.br/sgspub/rest/odata/Series"
URL_SOAP = "https://www3.bcb.gov.br/wssgs/services/FachadaWSSGS"
FIM_SOAP = date(2027, 1, 15)
CATALOGO = Path(__file__).parent / "catalogo_sgs.yaml"
INICIO = date(2000, 1, 1)


def catalogo() -> list[dict]:
    return yaml.safe_load(CATALOGO.read_text(encoding="utf-8"))["series"]


def _periodicidade(texto: str) -> str:
    """'mensal' / 'Diária' / 'Trimestral' -> 'M' / 'D' / 'T'."""
    return (texto or "").strip()[:1].upper()


def metadados_portal(ctx: Contexto) -> dict[int, dict]:
    """Título e periodicidade de todas as séries publicadas no portal de dados abertos."""
    out, inicio = {}, 0
    while True:
        url = URL_PORTAL.format(inicio=inicio)
        for n in range(3):  # o portal responde HTML esporadicamente
            try:
                res = ctx.rede(url).json(url)["result"]
                break
            except ErroColeta:
                if n == 2 or ctx.offline:
                    raise
        for x in res["results"]:
            codigo = str(x.get("codigo_sgs") or "").strip()
            if codigo.isdigit():
                out[int(codigo)] = {"nome": (x.get("title") or "").strip(),
                                    "periodicidade": _periodicidade(x.get("periodicidade"))}
        inicio += len(res["results"])
        if not res["results"] or inicio >= res["count"]:
            return out


def metadados_odata(ctx: Contexto, codigos: list[int]) -> dict[int, dict]:
    """Interface OData do SGS (recurso indicado pelo próprio portal no lugar do SOAP)."""
    out = {}
    for i in range(0, len(codigos), 40):
        filtro = "Codigo in (%s)" % ",".join(map(str, codigos[i:i + 40]))
        url = f"{URL_ODATA}?$filter={quote(filtro)}&$top=100&$format=json"
        for x in ctx.rede(url).json(url)["value"]:
            out[x["Codigo"]] = {"nome": x["Nome"].strip(), "periodicidade": _periodicidade(x["Periodicidade"])}
    return out


def metadados_soap(ctx: Contexto, codigo: int) -> dict:
    """Webservice antigo; o BCB o desativa a partir de 15/01/2027."""
    corpo = (
        '<soapenv:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        'xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        'xmlns:pub="http://publico.ws.casosdeuso.sgs.pec.bcb.gov.br"><soapenv:Body><pub:getUltimoValorXML>'
        f'<in0 xsi:type="xsd:long">{codigo}</in0></pub:getUltimoValorXML></soapenv:Body></soapenv:Envelope>')
    r = ctx.rede(f"SGS {codigo}").post(URL_SOAP, corpo.encode(), {"Content-Type": "text/xml; charset=utf-8",
                                                                 "SOAPAction": ""})
    texto = html.unescape(r.content.decode("utf-8", "replace"))
    campos = {}
    for tag in ("NOME", "PERIODICIDADE"):
        m = re.search(f"<{tag}>(.*?)</{tag}>", texto, re.S)
        if not m:
            raise ErroColeta(f"SGS {codigo}: sem metadados no webservice (HTTP {r.status_code})")
        campos[tag.lower()] = m.group(1).strip()
    return campos


def _bate(serie: dict, meta: dict | None) -> bool:
    return bool(meta) and (meta["nome"], meta["periodicidade"]) == (serie["nome"], serie["periodicidade"])


def confirmar_catalogo(ctx: Contexto, series: list[dict] | None = None, hoje: date | None = None) -> list[str]:
    """Confere nome e periodicidade: portal de dados abertos, depois OData do SGS, depois SOAP (até a
    desativação). Devolve as divergências e as séries que nenhuma fonte confirmou."""
    pendentes = series if series is not None else catalogo()
    vistos: dict[int, dict] = {}
    for nome, buscar in (("portal de dados abertos", lambda p: metadados_portal(ctx)),
                         ("OData do SGS", lambda p: metadados_odata(ctx, [s["codigo"] for s in p]))):
        if not pendentes:
            break
        try:
            metas = buscar(pendentes)
        except ErroColeta as exc:
            log.warning("conferência SGS: %s indisponível: %s", nome, exc)
            continue
        vistos.update({s["codigo"]: metas[s["codigo"]] for s in pendentes if s["codigo"] in metas})
        pendentes = [s for s in pendentes if not _bate(s, metas.get(s["codigo"]))]
    if pendentes and (hoje or date.today()) < FIM_SOAP:
        log.warning("conferência SGS: usando o webservice SOAP (desativado em %s) para %d séries",
                    FIM_SOAP.strftime("%d/%m/%Y"), len(pendentes))
        for s in list(pendentes):
            try:
                vistos[s["codigo"]] = metadados_soap(ctx, s["codigo"])
            except ErroColeta:
                continue
            if _bate(s, vistos[s["codigo"]]):
                pendentes.remove(s)
    erros = []
    for s in pendentes:
        m = vistos.get(s["codigo"])
        erros.append(f"{s['codigo']}: não confirmado em nenhuma fonte" if not m else
                     f"{s['codigo']}: catálogo '{s['nome']}'/{s['periodicidade']} != API "
                     f"'{m['nome']}'/{m['periodicidade']}")
    return erros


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
    if falhas and ctx.caminho(FONTE, "series").is_file():  # série que falhou agora mantém o que já havia
        antes = ctx.ler(FONTE, "series")
        df = pd.concat([df, antes[~antes.codigo.isin(df.codigo)]], ignore_index=True)
    ctx.salvar(df, FONTE, "series", URL, df["data"].max().strftime("%Y-%m-%d"),
               n_series=int(df["codigo"].nunique()), falhas=falhas)
    log.info("SGS: %d séries, %d falhas", df["codigo"].nunique(), len(falhas))
    return falhas
