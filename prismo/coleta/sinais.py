"""B6. Z-score e sinais de mercado do KMV na base de eventos, sem criar eventos novos.

Nos eventos (colunas acrescentadas):
- z_altman_em, zona_z, rating_z, data_balanco_z, dt_receb_z: último balanço RECEBIDO antes da data do evento
  (Altman Z''-EM; o KMV não calcula para instituições financeiras);
- sinal_residuo_bps, sinal_gap_pd_pp, data_sinal: sinal_emissor (spread de mercado acima do modelo) mais recente
  anterior ao evento e a até um ano dele; o KMV só o publica desde 12/2026.

Na tabela eventos/sinais (o que não é evento desta base):
- `sinal_emissor`: a foto mais recente por emissor;
- `default_snd_sem_fato`: debênture com juros ou amortização não liquidados no SND, sem fato relevante;
- `documento_kmv`: vencimento antecipado, inadimplemento e Chapter 11.
`evento_na_base` diz se o CNPJ já tem evento a até 730 dias (vazio quando a fonte não traz CNPJ).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from prismo.coleta import cvm

ARQUIVOS_KMV = ["saida/historico/escores_painel.parquet", "saida/historico/sinal_emissor_2*.csv",
                "saida/historico/default_snd_sem_ipe_2*.csv"]
FORA_DA_BASE = ("vencimento_antecipado", "inadimplemento", "chapter_11")
VALIDADE_SINAL = pd.Timedelta(days=365)
JANELA = pd.Timedelta(days=730)
COLUNAS_Z = ["z_altman_em", "zona_z", "rating_z", "data_balanco_z", "dt_receb_z"]
COLUNAS_SINAL = ["sinal_residuo_bps", "sinal_gap_pd_pp", "data_sinal"]


def _antes(eventos: pd.DataFrame, fonte: pd.DataFrame, coluna_data: str, validade=None) -> pd.DataFrame:
    """Para cada evento, a última linha de `fonte` do mesmo CNPJ com data anterior à do evento."""
    esquerda = eventos[["cnpj_raiz", "data"]].reset_index().sort_values("data")
    direita = fonte.dropna(subset=["cnpj_raiz", coluna_data]).sort_values(coluna_data)
    esquerda["data"] = esquerda.data.astype("datetime64[ns]")
    esquerda["cnpj_raiz"] = esquerda.cnpj_raiz.astype(str)
    direita["cnpj_raiz"] = direita.cnpj_raiz.astype(str)
    direita[coluna_data] = direita[coluna_data].astype("datetime64[ns]")
    m = pd.merge_asof(esquerda, direita, left_on="data", right_on=coluna_data, by="cnpj_raiz",
                      allow_exact_matches=False, tolerance=validade)
    return m.set_index("index").sort_index()


def ler_sinal_emissor(snap: Path) -> pd.DataFrame:
    partes = [pd.read_csv(a, dtype={"cnpj_kmv": str}).assign(data_sinal=a.stem.rsplit("_", 1)[1])
              for a in sorted(Path(snap).glob("sinal_emissor_2*.csv"))]
    if not partes:
        return pd.DataFrame(columns=["cnpj_raiz", "data_sinal", "residuo_medio_bps", "gap_pd_pp"])
    d = pd.concat(partes, ignore_index=True)
    return d.assign(cnpj_raiz=cvm.raiz(d.cnpj_kmv), data_sinal=pd.to_datetime(d.data_sinal))


def enriquecer(eventos: pd.DataFrame, snap: Path) -> pd.DataFrame:
    """Acrescenta as colunas de Z-score e de sinal; o número de eventos não muda."""
    d = eventos.drop(columns=[c for c in COLUNAS_Z + COLUNAS_SINAL if c in eventos]).reset_index(drop=True)
    arq = Path(snap) / "escores_painel.parquet"
    if arq.is_file():
        z = pd.read_parquet(arq, columns=["cnpj", "data_balanco", "dt_receb", "altman_zem", "zona_altman_zem",
                                          "rating_altman_zem"])
        z = z.dropna(subset=["altman_zem"])
        z = z.assign(cnpj_raiz=cvm.raiz(z.cnpj), dt_receb_z=pd.to_datetime(z.dt_receb, errors="coerce"),
                     data_balanco_z=pd.to_datetime(z.data_balanco, errors="coerce"))
        z = z.rename(columns={"altman_zem": "z_altman_em", "zona_altman_zem": "zona_z",
                              "rating_altman_zem": "rating_z"})[["cnpj_raiz", *COLUNAS_Z]]
        d = d.join(_antes(d, z, "dt_receb_z")[COLUNAS_Z])
    s = ler_sinal_emissor(snap).rename(columns={"residuo_medio_bps": "sinal_residuo_bps",
                                                "gap_pd_pp": "sinal_gap_pd_pp"})
    s = s[["cnpj_raiz", *COLUNAS_SINAL]]
    if len(s):
        d = d.join(_antes(d, s, "data_sinal", VALIDADE_SINAL)[COLUNAS_SINAL])
    return d


def tabela_sinais(eventos: pd.DataFrame, snap: Path) -> pd.DataFrame:
    snap, partes = Path(snap), []
    s = ler_sinal_emissor(snap)
    if len(s):
        u = s[s.data_sinal == s.data_sinal.max()]
        partes.append(pd.DataFrame({"sinal": "sinal_emissor", "cnpj_raiz": u.cnpj_raiz, "nome": u.empresa,
                                    "data": u.data_sinal, "valor": u.residuo_medio_bps,
                                    "detalhe": "resíduo médio de spread (p.b.)"}))
    snd = sorted(snap.glob("default_snd_sem_ipe_2*.csv"))
    if snd:
        u = pd.read_csv(snd[-1], dtype=str)
        data = u.default_evento.str.extract(r"(\d{4}-\d{2}-\d{2})")[0]
        partes.append(pd.DataFrame({"sinal": "default_snd_sem_fato", "cnpj_raiz": None, "nome": u.emissor,
                                    "data": pd.to_datetime(data), "valor": float("nan"),
                                    "detalhe": u.papel + ": " + u.default_evento}))
    arq = snap / "defaults.csv"
    if arq.is_file():
        u = pd.read_csv(arq, dtype=str)
        u = u[u.tipo.isin(FORA_DA_BASE)]
        partes.append(pd.DataFrame({"sinal": "documento_kmv", "cnpj_raiz": cvm.raiz(u.cnpj), "nome": None,
                                    "data": pd.to_datetime(u.data_evento, errors="coerce"), "valor": float("nan"),
                                    "detalhe": u.tipo}))
    partes = [p for p in partes if len(p)]
    if not partes:
        return pd.DataFrame(columns=["sinal", "cnpj_raiz", "nome", "data", "valor", "detalhe", "evento_na_base"])
    t = pd.DataFrame([r for p in partes for r in p.to_dict("records")]).drop_duplicates(["sinal", "cnpj_raiz", "nome", "data", "detalhe"])
    datas = eventos.groupby("cnpj_raiz").data.apply(list).to_dict()
    t["evento_na_base"] = [None if not isinstance(c, str) else
                           any(abs(x - q) <= JANELA for x in datas.get(c, [])) for c, q in zip(t.cnpj_raiz, t.data)]
    return t.sort_values(["sinal", "data"]).reset_index(drop=True)
