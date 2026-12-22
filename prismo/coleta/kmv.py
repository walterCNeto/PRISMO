"""Snapshot do Merton/KMV das companhias da B3: histórico de EDF/DD/volatilidade, marcas de qualidade e cadastro.

Lê só os arquivos de saída do repositório KMV (copiados para o cache). Duas origens no histórico:
- `rodada_diaria`: saida/historico/resultado_<pregão>.csv (tem EDF a partir das rodadas que a calculam);
- `painel_trimestral`: saida/historico/kmv_painel.parquet (DD e σ_V desde 2010; o painel não grava EDF).
"""
from __future__ import annotations

import re
from datetime import datetime
from importlib.resources import files
from pathlib import Path

import pandas as pd

from prismo.coleta import snapshot
from prismo.coleta.comum import Contexto, ErroColeta

PADROES = [
    "saida/historico/resultado_2*.csv", "saida/historico/kmv_painel.parquet", "work/empresas.csv",
    "work/tickers.csv", "work/fundamentus.csv", "data/cotahist/eventos.csv", "src/precos/depara_tickers.csv",
    "data/cotahist/raw/COTAHIST_*.parquet", "saida/historico/anbima_debentures.parquet",
    "saida/historico/anbima_ettj.parquet", "saida/historico/snd_cadastro.parquet",
    "src/aplicacoes/emissores_override.csv",
    "saida/historico/defaults.csv", "saida/historico/eventos_credito.csv",
]
OBRIGATORIOS = ["saida/historico/resultado_2*.csv", "work/fundamentus.csv", "data/cotahist/raw/COTAHIST_*.parquet"]
MARCAS = ["preco_defasado", "edf_congelada", "sigmaE_pouco_confiavel"]


def snapshot_kmv(ctx: Contexto, origem: Path | None = None, agora: datetime | None = None) -> Path:
    return snapshot.copiar(ctx, "kmv", origem or snapshot.DIR_KMV, PADROES, OBRIGATORIOS, agora)


def cnpj_raiz(serie: pd.Series) -> pd.Series:
    d = serie.astype("string").str.replace(r"\.0$", "", regex=True).str.replace(r"\D", "", regex=True)
    return d.where(d.str.len() > 0).str.zfill(14).str[:8]


def _rodadas(snap: Path) -> list[tuple[str, pd.DataFrame]]:
    out = []
    for arq in sorted(Path(snap).glob("resultado_*.csv")):
        m = re.fullmatch(r"resultado_(\d{4}-\d{2}-\d{2})\.csv", arq.name)
        if m:
            out.append((m.group(1), pd.read_csv(arq, dtype={"cnpj": str, "ticker": str})))
    if not out:
        raise ErroColeta(f"nenhum resultado_<data>.csv no snapshot {snap}")
    return out


def _marca(d: pd.DataFrame, nome: str) -> pd.Series:
    """A marca vale se estiver na coluna booleana (quando existe) ou na lista de flags."""
    flags = d.get("flags", pd.Series(index=d.index, dtype=str)).fillna("")
    v = flags.str.split(";").map(lambda xs: nome in [x.strip() for x in xs])
    if nome in d:
        v = v | d[nome].astype(str).str.lower().eq("true")
    return v.astype(bool)


def historico_edf(snap: Path) -> pd.DataFrame:
    """Uma linha por companhia (CNPJ raiz) × data × origem."""
    cols = ["data", "cnpj_raiz", "ticker", "status", "EDF", "edf_ultima", "data_edf_ultima", "DD", "sigma_V",
            "sigma_E", "PD_RN", "E", *MARCAS, "flags", "origem"]

    def padroniza(d: pd.DataFrame) -> pd.DataFrame:
        d = d.assign(cnpj_raiz=cnpj_raiz(d.cnpj), **{m: _marca(d, m) for m in MARCAS})
        return d.reindex(columns=cols)

    partes = [padroniza(d.assign(data=data, origem="rodada_diaria")) for data, d in _rodadas(snap)]
    painel = Path(snap) / "kmv_painel.parquet"
    if painel.is_file():
        p = pd.read_parquet(painel)
        p = p[p.DD.notna()].assign(data=lambda x: pd.to_datetime(x.data).dt.strftime("%Y-%m-%d"),
                                   origem="painel_trimestral")
        partes.append(padroniza(p))
    partes = [p.dropna(axis=1, how="all") for p in partes]
    h = pd.concat(partes, ignore_index=True).reindex(columns=cols)
    for m in MARCAS:
        h[m] = h[m].fillna(False).astype(bool)
    return h.dropna(subset=["cnpj_raiz"]).sort_values(["data", "cnpj_raiz"]).reset_index(drop=True)


def depara_setor() -> pd.DataFrame:
    with files("prismo.coleta").joinpath("dominios/setor_b3_cnae.csv").open(encoding="utf-8") as f:
        return pd.read_csv(f, dtype=str, keep_default_na=False)


def _tickers(texto) -> list[str]:
    return [t.strip() for t in str(texto).split(",") if re.fullmatch(r"[A-Z0-9]{4}\d{1,2}", t.strip())]


def cadastro(snap: Path) -> pd.DataFrame:
    """Companhias da última rodada: CNPJ raiz, tickers, setor B3 (classificação lida do Fundamentus pelo KMV),
    valor de mercado e seção CNAE pelo de-para."""
    data, r = _rodadas(snap)[-1]
    fund = pd.read_csv(Path(snap) / "fundamentus.csv", dtype={"ticker": str}).drop_duplicates("ticker")
    fund = fund.set_index("ticker")
    extra: dict[str, list[str]] = {}
    arq = Path(snap) / "tickers.csv"
    if arq.is_file():
        t = pd.read_csv(arq, dtype=str, encoding_errors="replace")
        for raiz, g in t.assign(raiz=cnpj_raiz(t.cnpj)).groupby("raiz"):
            extra[raiz] = [x for v in g.ticker for x in _tickers(v)]

    linhas = []
    for x in r.assign(raiz=cnpj_raiz(r.cnpj)).to_dict("records"):
        raiz = x["raiz"]
        principal = x.get("ticker") if isinstance(x.get("ticker"), str) else None
        tickers = list(dict.fromkeys(([principal] if principal else []) + _tickers(x.get("tickers_fca"))
                                     + extra.get(raiz, [])))
        achados = [t for t in tickers if t in fund.index and isinstance(fund.at[t, "subsetor"], str)]
        f = fund.loc[achados[0]] if achados else None
        vm = f["valor_mercado"] if f is not None and pd.notna(f["valor_mercado"]) else x.get("E")
        linhas.append({
            "cnpj_raiz": raiz, "cnpj": x["cnpj"], "empresa": x.get("empresa"), "ticker": principal or
            (tickers[0] if tickers else None), "tickers": ",".join(tickers), "status_kmv": x.get("status"),
            "setor_cvm": x.get("setor"), "setor_b3": None if f is None else f["setor"],
            "subsetor_b3": None if f is None else f["subsetor"], "valor_mercado": vm,
            "data_referencia": data,
        })
    cad = pd.DataFrame(linhas).dropna(subset=["cnpj_raiz"]).drop_duplicates("cnpj_raiz")
    m = depara_setor().rename(columns={"observacao": "observacao_cnae"})
    cad = cad.merge(m, on=["setor_b3", "subsetor_b3"], how="left")
    cad["ambiguo"] = cad.ambiguo.map({"sim": True, "nao": False})
    cad["valor_mercado"] = pd.to_numeric(cad.valor_mercado, errors="coerce")
    return cad.reset_index(drop=True)


def coletar(ctx: Contexto, snap: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    h, c = historico_edf(snap), cadastro(snap)
    url = Path(snap).as_posix()
    ctx.salvar(h, "kmv", "edf_historico", url, h.data.max())
    ctx.salvar(c, "kmv", "cadastro", url, c.data_referencia.max())
    return h, c


def resumo(h: pd.DataFrame) -> dict:
    """Contagens na última data das rodadas diárias. `edf_congelada` costuma aparecer em companhia sem cotação,
    que não tem EDF na data (só `edf_ultima`): por isso as marcas são contadas sobre todas e sobre as com EDF."""
    d = h[h.origem == "rodada_diaria"]
    ult = d[d.data == d.data.max()]
    com = ult[ult.EDF.notna()]
    return {"data": ult.data.iloc[0], "companhias_com_edf": len(com),
            "marcas": {m: int(com[m].sum()) for m in MARCAS},
            "marcas_todas": {m: int(ult[m].sum()) for m in MARCAS},
            "datas_com_edf": int(d[d.EDF.notna()].data.nunique())}


def cobertura_depara(cad: pd.DataFrame) -> dict:
    mapeada = cad.secao_cnae.notna()
    vm = cad.valor_mercado.fillna(0.0)
    return {"companhias": len(cad), "pct_companhias": 100 * mapeada.mean(),
            "pct_valor_mercado": 100 * vm[mapeada].sum() / vm.sum() if vm.sum() else float("nan"),
            "ambiguas": int(cad.ambiguo.eq(True).sum()), "sem_valor_mercado": int(cad.valor_mercado.isna().sum()),
            "nao_mapeadas_sem_valor": int((~mapeada & cad.valor_mercado.isna()).sum())}
