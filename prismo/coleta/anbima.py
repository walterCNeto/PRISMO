"""ANBIMA (arquivos públicos): ETTJ prefixada e IPCA e taxas indicativas de debêntures; CNPJ do emissor pelo SND.

Os endereços públicos da ANBIMA guardam só os últimos dias úteis. O histórico é acumulado no cache do PRISMO a
cada coleta e completado com o que o KMV já acumulou. A série longa (ANBIMA Data / API) exige cadastro e não é usada.
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from prismo.coleta.comum import Contexto, ErroColeta

URL_DEB = "https://www.anbima.com.br/informacoes/merc-sec-debentures/arqs/db{d:%y%m%d}.txt"
URL_ETTJ = "https://www.anbima.com.br/informacoes/est-termo/CZ-down.asp"
URL_SND = ("https://www.debentures.com.br/exploreosnd/consultaadados/emissoesdedebentures/"
           "caracteristicas_e.asp?tip_deb=publicas&op_exc=Nada")
DIAS_UTEIS = 15                       # quantos dias úteis para trás tentar
PARAMS = ["b1", "b2", "b3", "b4", "l1", "l2"]
VERTICES_DU = [126, 252, 378, 504, 756, 1008, 1260, 1764, 2520]
COLS_DEB = ["data", "papel", "nome", "vencimento", "indice", "indexador", "taxa_indicativa", "duration_anos",
            "pu", "pct_par"]


def numero(x) -> float:
    m = re.search(r"-?\d[\d.]*(,\d+)?", str(x))
    return float(m.group(0).replace(".", "").replace(",", ".")) if m else float("nan")


def indexador(texto: str) -> str:
    t = str(texto).upper().strip()
    if re.match(r"^DI\s*\+", t):
        return "DI+"
    if re.search(r"%\s*(DO\s+)?DI\b", t):
        return "%DI"
    if re.match(r"^IPCA\s*\+", t):
        return "IPCA+"
    return "PRE" if t.startswith("PREFIX") else "outro"


def ler_debentures(texto: str) -> pd.DataFrame:
    """Arquivo db<AAMMDD>.txt (separado por @). Duration vem em dias úteis."""
    linhas = texto.splitlines()
    h = next((i for i, x in enumerate(linhas) if x.count("@") > 5), None)
    if h is None:
        raise ErroColeta("arquivo de debêntures da ANBIMA sem cabeçalho reconhecível")
    d = pd.read_csv(io.StringIO("\n".join(linhas[h:])), sep="@", dtype=str, quoting=3)
    d = d.iloc[:, [0, 1, 2, 3, 6, 12, 10, 11]]
    d.columns = ["papel", "nome", "vencimento", "indice", "taxa", "duration", "pu", "pct_par"]
    d = d.dropna(subset=["papel", "indice"]).copy()
    d["papel"] = d.papel.str.strip()
    d["nome"] = d.nome.str.replace(r"\s*\(\*+\)", "", regex=True).str.strip()
    d["indexador"] = d.indice.map(indexador)
    d["taxa_indicativa"] = d.taxa.map(numero)
    d["duration_anos"] = d.duration.map(numero) / 252.0
    d["pu"], d["pct_par"] = d.pu.map(numero), d.pct_par.map(numero)
    return d[COLS_DEB[1:]].reset_index(drop=True)


def ler_ettj(texto: str, dia: str) -> pd.DataFrame:
    linhas = texto.splitlines()
    if not texto.startswith(f"{pd.Timestamp(dia):%d/%m/%Y};"):
        raise ErroColeta(f"ETTJ de outra data no arquivo de {dia}")
    out = []
    for chave, curva in (("PREFIXADOS", "pre"), ("IPCA", "ipca")):
        linha = next((x for x in linhas if x.startswith(chave + ";")), None)
        if linha is None:
            raise ErroColeta(f"ETTJ de {dia} sem a curva {chave}")
        out.append([dia, curva, *(float(x.replace(",", ".")) for x in linha.split(";")[1:7])])
    return pd.DataFrame(out, columns=["data", "curva", *PARAMS])


def svensson(p, t):
    """Taxa efetiva anual (decimal) no prazo t em anos; p = (b1, b2, b3, b4, l1, l2)."""
    b1, b2, b3, b4, l1, l2 = p
    t = np.maximum(np.asarray(t, float), 126 / 252)  # abaixo do 1º vértice publicado vale a taxa dele

    def f(x):
        return (1 - np.exp(-x * t)) / (x * t)

    return b1 + b2 * f(l1) + b3 * (f(l1) - np.exp(-l1 * t)) + b4 * (f(l2) - np.exp(-l2 * t))


def vertices(ettj: pd.DataFrame) -> pd.DataFrame:
    partes = [pd.DataFrame({"data": x.data, "curva": x.curva, "prazo_du": VERTICES_DU,
                            "taxa": svensson([getattr(x, p) for p in PARAMS], np.array(VERTICES_DU) / 252)})
              for x in ettj.itertuples()]
    return pd.concat(partes, ignore_index=True)


def spread(idx: str, taxa: float, t: float, pre, ipca) -> float:
    """Spread efetivo anual (decimal) sobre a curva do indexador no prazo da duration.
    pre/ipca: parâmetros Svensson da data (ou None)."""
    x = taxa / 100.0
    if not np.isfinite(x) or not np.isfinite(t) or t <= 0:
        return float("nan")
    if idx == "DI+":
        return x
    if idx == "%DI" and pre is not None:
        i = float(svensson(pre, t))
        d = (1 + i) ** (1 / 252) - 1
        return (1 + d * x) ** 252 / (1 + i) - 1
    if idx == "IPCA+" and ipca is not None:
        return (1 + x) / (1 + float(svensson(ipca, t))) - 1
    if idx == "PRE" and pre is not None:
        return (1 + x) / (1 + float(svensson(pre, t))) - 1
    return float("nan")


def ler_snd(texto: str) -> pd.DataFrame:
    linhas = texto.splitlines()
    h = next((i for i, x in enumerate(linhas) if x.startswith("Codigo do Ativo")), None)
    if h is None:
        raise ErroColeta("cadastro do SND sem cabeçalho reconhecível")
    d = pd.read_csv(io.StringIO("\n".join(linhas[h:])), sep="\t", dtype=str, quoting=3, index_col=False,
                    on_bad_lines="skip")
    d.columns = [c.strip() for c in d.columns]
    cnpj = d["CNPJ"].fillna("").str.replace(r"\D", "", regex=True)
    out = pd.DataFrame({"papel": d["Codigo do Ativo"].str.strip(), "emissor": d["Empresa"].str.strip(),
                        "cnpj_emissor": [c.zfill(14) if c else "" for c in cnpj],
                        "situacao": d["Situacao"].str.strip()})
    out = out.assign(o=out.situacao.ne("Registrado")).sort_values("o", kind="stable").drop_duplicates("papel")
    return out.drop(columns="o").reset_index(drop=True)


def _guardado(ctx: Contexto, nome: str) -> pd.DataFrame | None:
    return ctx.ler("anbima", nome) if ctx.caminho("anbima", nome).is_file() else None


def _acumular(partes: list, chave: list[str]) -> pd.DataFrame:
    """Junta por (data, ...): a primeira parte da lista prevalece."""
    partes = [p for p in partes if p is not None and len(p)]
    if not partes:
        raise ErroColeta("nenhum dado de ANBIMA disponível (rede, cache ou KMV)")
    return (pd.concat(partes, ignore_index=True).drop_duplicates(chave, keep="first")
            .sort_values(chave).reset_index(drop=True))


def _baixar_dias(ctx: Contexto, hoje: date, ja_deb: set, ja_ettj: set, falhas: list[str]):
    deb, ettj = [], []
    for d in pd.bdate_range(end=pd.Timestamp(hoje), periods=DIAS_UTEIS):
        dia = f"{d:%Y-%m-%d}"
        try:
            if dia not in ja_deb:
                r = ctx.rede("debêntures da ANBIMA").get(URL_DEB.format(d=d))
                if r.status_code == 200 and r.content.count(b"@") > 100:
                    deb.append(ler_debentures(r.content.decode("latin-1")).assign(data=dia)[COLS_DEB])
            if dia not in ja_ettj:
                r = ctx.rede("ETTJ da ANBIMA").post(
                    URL_ETTJ, data=f"Idioma=PT&Dt_Ref={d:%d}%2F{d:%m}%2F{d:%Y}&saida=csv".encode(),
                    headers={"Content-Type": "application/x-www-form-urlencoded"})
                if r.status_code == 200 and b"PREFIXADOS;" in r.content:
                    ettj.append(ler_ettj(r.content.decode("latin-1"), dia))
        except ErroColeta as exc:
            falhas.append(f"ANBIMA {dia}: {exc}")
    return deb, ettj


def _snd(ctx: Contexto, snap: Path | None, falhas: list[str]) -> pd.DataFrame:
    if not ctx.offline and not (ctx.em_cache("anbima", "snd") and ctx.manifesto("anbima", "snd")["data_base"]
                                == date.today().isoformat()):
        try:
            r = ctx.rede("cadastro do SND").get(URL_SND)
            if r.status_code != 200:
                raise ErroColeta(f"HTTP {r.status_code} no SND")
            s = ler_snd(r.content.decode("latin-1"))
            ctx.salvar(s, "anbima", "snd", URL_SND, date.today().isoformat())
            return s
        except ErroColeta as exc:
            falhas.append(f"SND: {exc} (usando cache ou cópia do KMV)")
    if ctx.caminho("anbima", "snd").is_file():
        return ctx.ler("anbima", "snd")
    arq = None if snap is None else Path(snap) / "snd_cadastro.parquet"
    if arq is not None and arq.is_file():
        s = pd.read_parquet(arq, columns=["papel", "emissor", "cnpj_emissor", "situacao"])
        ctx.salvar(s, "anbima", "snd", arq.as_posix(), date.today().isoformat())
        return s
    raise ErroColeta("sem cadastro do SND (rede, cache ou KMV): não há como ligar debênture a CNPJ")


def montar_spreads(deb: pd.DataFrame, ettj: pd.DataFrame, snd: pd.DataFrame,
                   override: dict[str, str] | None = None) -> pd.DataFrame:
    curvas = {(x.data, x.curva): [getattr(x, p) for p in PARAMS] for x in ettj.itertuples()}
    d = deb.merge(snd[["papel", "emissor", "cnpj_emissor"]], on="papel", how="left")
    if override:
        d["cnpj_emissor"] = d.papel.map(override).fillna(d.cnpj_emissor)
    d["emissor"] = d.emissor.fillna(d.nome)
    d["spread_bps"] = [1e4 * spread(x.indexador, x.taxa_indicativa, x.duration_anos,
                                    curvas.get((x.data, "pre")), curvas.get((x.data, "ipca")))
                       for x in d.itertuples()]
    digitos = d.cnpj_emissor.fillna("").astype(str).str.replace(r"\D", "", regex=True)
    d["cnpj_raiz"] = digitos.where(digitos.str.len() > 0).str.zfill(14).str[:8]
    return d


def coletar(ctx: Contexto, snap: Path | None = None, hoje: date | None = None) -> tuple[dict, list[str]]:
    hoje = hoje or datetime.now().date()
    falhas: list[str] = []
    deb_c, ettj_c = _guardado(ctx, "debentures"), _guardado(ctx, "ettj")
    deb_n, ettj_n = [], []
    if not ctx.offline:
        ja_deb = set() if ctx.forcar or deb_c is None else set(deb_c.data)
        ja_ettj = set() if ctx.forcar or ettj_c is None else set(ettj_c.data)
        deb_n, ettj_n = _baixar_dias(ctx, hoje, ja_deb, ja_ettj, falhas)

    def do_kmv(nome):
        arq = None if snap is None else Path(snap) / nome
        return pd.read_parquet(arq) if arq is not None and arq.is_file() else None

    k = do_kmv("anbima_debentures.parquet")
    deb = _acumular([*deb_n, deb_c, None if k is None else k.reindex(columns=COLS_DEB)], ["data", "papel"])
    ettj = _acumular([*ettj_n, ettj_c, do_kmv("anbima_ettj.parquet")], ["data", "curva"])
    snd = _snd(ctx, snap, falhas)

    override = {}
    if snap is not None and (Path(snap) / "emissores_override.csv").is_file():
        o = pd.read_csv(Path(snap) / "emissores_override.csv", dtype=str)
        override = dict(zip(o.papel, o.cnpj))
    sp = montar_spreads(deb, ettj, snd, override)

    for nome, df, url in (("debentures", deb, URL_DEB), ("ettj", ettj, URL_ETTJ),
                          ("ettj_vertices", vertices(ettj), URL_ETTJ), ("spreads", sp, URL_DEB)):
        ctx.salvar(df, "anbima", nome, url, df.data.max())
    return {"debentures": deb, "ettj": ettj, "snd": snd, "spreads": sp}, falhas


def resumo(sp: pd.DataFrame) -> dict:
    """Na última data e no histórico: debêntures com spread e quantas ligadas a CNPJ."""
    com = sp[sp.spread_bps.notna()]
    ult = com[com.data == com.data.max()]
    return {"data": ult.data.iloc[0], "datas": sp.data.nunique(), "inicio": sp.data.min(),
            "papeis_com_spread": ult.papel.nunique(), "com_cnpj": ult[ult.cnpj_raiz.notna()].papel.nunique(),
            "emissores": ult.cnpj_raiz.nunique(), "historico_papeis": com.papel.nunique(),
            "historico_com_cnpj": com[com.cnpj_raiz.notna()].papel.nunique()}
