"""COTAHIST anual da B3 (layout de largura fixa): preços diários do mercado à vista, um parquet por ano.

Como no SCR.data, o bruto não é guardado: cada ano é baixado, filtrado e apagado. Mesmo recorte do KMV
(TPMERC 010 e os CODBDI de lote padrão, inclusive companhias em situação especial).
preco_fech = PREULT / 100 / FATCOT (preço por ação, sem ajuste de eventos).
"""
from __future__ import annotations

import io
import os
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

from prismo.coleta.comum import Contexto, ErroColeta, log

FONTE = "cotahist_hist"
PRIMEIRO_ANO = 2004
ANO_KMV = 2025          # deste ano em diante a série usa o COTAHIST guardado pelo KMV
URL = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_A{ano}.ZIP"
CODBDI = ("02", "05", "06", "07", "08", "09", "11")  # lote padrão; 05-11: sancionadas, em recuperação etc.
TPMERC_VISTA = "010"
COLUNAS = ["date", "codbdi", "ticker", "especi", "preco_fech", "negocios", "volume", "voltot", "fatcot",
           "codisi", "dismes", "nomres"]


def ler_linhas(linhas) -> pd.DataFrame:
    """Registros tipo 01 do mercado à vista. Posições do layout B3 (base 1): DATA 3-10, CODBDI 11-12,
    CODNEG 13-24, TPMERC 25-27, NOMRES 28-39, ESPECI 40-49, PREULT 109-121, TOTNEG 148-152, QUATOT 153-170,
    VOLTOT 171-188, FATCOT 211-217, CODISI 231-242, DISMES 243-245."""
    out = []
    for l in linhas:
        if l[24:27] != TPMERC_VISTA or l[0:2] != "01" or l[10:12] not in CODBDI:
            continue
        fatcot = int(l[210:217]) or 1
        out.append((l[2:10], l[10:12], l[12:24].strip(), " ".join(l[39:49].split()), int(l[108:121]) / 100 / fatcot,
                    int(l[147:152]), float(int(l[152:170])), int(l[170:188]) / 100, fatcot, l[230:242].strip(),
                    l[242:245].strip(), " ".join(l[27:39].split())))
    d = pd.DataFrame(out, columns=COLUNAS)
    d["date"] = pd.to_datetime(d.date, format="%Y%m%d")
    return d


def ler_zip(caminho: Path) -> pd.DataFrame:
    with zipfile.ZipFile(caminho) as z, z.open(z.namelist()[0]) as f:
        return ler_linhas(io.TextIOWrapper(f, "latin-1"))


def _desatualizado(ctx: Contexto, ano: int) -> bool:
    """Ano fechado não muda; o ano corrente (e o anterior, se coletado antes do fim) é rebaixado após 25 dias."""
    if ano < date.today().year - 1 or ctx.offline:
        return False
    m = ctx.manifesto(FONTE, f"diario_{ano}")
    idade = datetime.now(timezone.utc) - datetime.fromisoformat(m["coletado_em"])
    return m["data_base"] < f"{ano}-12-28" and idade.days > 25


def _tem_colunas(ctx: Contexto, ano: int) -> bool:
    """Cache gravado antes de uma coluna nova é rebaixado."""
    import pyarrow.parquet as pq

    return set(COLUNAS) <= set(pq.read_schema(ctx.caminho(FONTE, f"diario_{ano}")).names)


def coletar(ctx: Contexto, anos: list[int] | None = None) -> list[str]:
    """Baixa os anos que faltam (inclusive 2025+, usados para conferir a emenda com o KMV); devolve as falhas."""
    if ctx.offline:
        return []  # usa o que houver no cache
    anos = anos or list(range(PRIMEIRO_ANO, date.today().year + 1))
    falhas = []
    for ano in anos:
        if ctx.em_cache(FONTE, f"diario_{ano}") and not _desatualizado(ctx, ano) and _tem_colunas(ctx, ano):
            continue
        url = URL.format(ano=ano)
        tmp = Path(ctx.dir) / FONTE / "_tmp" / f"COTAHIST_A{ano}_{os.getpid()}.zip"
        try:
            sha = ctx.rede(url).baixar(url, tmp)
            d = ler_zip(tmp)
            if d.empty:
                raise ErroColeta("arquivo sem registros do mercado à vista")
            ctx.salvar(d, FONTE, f"diario_{ano}", url, f"{d.date.max():%Y-%m-%d}", sha256_bruto=sha,
                       n_papeis=int(d.ticker.nunique()))
            log.info("COTAHIST %s ok (%d papéis, até %s)", ano, d.ticker.nunique(), f"{d.date.max():%d/%m/%Y}")
        except (ErroColeta, OSError, zipfile.BadZipFile, ValueError) as exc:
            falhas.append(f"COTAHIST {ano}: {exc}")
            log.error(falhas[-1])
        finally:
            tmp.unlink(missing_ok=True)
    return falhas


def ler(ctx: Contexto, anos: list[int] | None = None) -> pd.DataFrame:
    """Histórico em cache (anos pedidos; default: todos)."""
    if anos is None:
        anos = sorted(int(p.stem.split("_")[1]) for p in (Path(ctx.dir) / FONTE).glob("diario_*.parquet"))
    partes = [ctx.ler(FONTE, f"diario_{a}") for a in anos]
    return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(columns=COLUNAS)


def conferir(proprio: pd.DataFrame, kmv: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    """Compara preços nas datas comuns (janela em que as duas fontes têm pregão). Divergência = preço diferente
    em mais de 1e-6 relativo, ou papel × data presente em só uma das fontes."""
    datas = sorted(set(proprio.date) & set(kmv.date))
    chave = ["ticker", "date"]
    a = proprio[proprio.date.isin(datas)].drop_duplicates(chave, keep="last")[chave + ["preco_fech"]]
    b = kmv[kmv.date.isin(datas)].drop_duplicates(chave, keep="last")[chave + ["preco_fech"]]
    j = a.merge(b, on=chave, how="outer", suffixes=("_prismo", "_kmv"), indicator=True)
    ambos = j[j._merge == "both"]
    dif = ambos[(ambos.preco_fech_prismo - ambos.preco_fech_kmv).abs() > 1e-6 * ambos.preco_fech_kmv.abs()]
    div = pd.concat([dif, j[j._merge != "both"]])
    r = {"datas_comuns": len(datas), "inicio": datas[0] if datas else None, "fim": datas[-1] if datas else None,
         "pares_comuns": len(ambos), "precos_diferentes": len(dif),
         "so_prismo": int((j._merge == "left_only").sum()), "so_kmv": int((j._merge == "right_only").sum())}
    return r, div.assign(_merge=div._merge.astype(str)).reset_index(drop=True)
