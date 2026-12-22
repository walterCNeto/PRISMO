"""Retornos mensais por companhia e índices setoriais por seção CNAE, dos preços COTAHIST guardados pelo KMV.

- Retorno de PREÇO (proventos em dinheiro não são somados), ajustado por desdobramentos/grupamentos do log de
  eventos do KMV. Salto sem evento registrado e com cara de evento societário é neutralizado e contado.
- Uma classe de ação por companhia: a de maior volume financeiro (com o código anterior emendado).
- Peso: valor de mercado no fim do mês anterior, aproximado pelo valor de mercado atual × (preço ajustado do mês
  anterior / preço ajustado atual), ou seja, sem considerar emissões e recompras no período.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from prismo.coleta.comum import Contexto, ErroColeta

SALTO_COM_DISTRIBUICAO = np.log(1.6)     # razão diária > 1,6x com mudança do nº de distribuição
SALTO_SEM_MARCA = np.log(4.0)            # razão diária > 4x sem qualquer marca
LACUNA_MAXIMA_DIAS = 45                  # sem negócio por mais que isso: o retorno do mês é descartado


def precos(snap: Path) -> pd.DataFrame:
    arqs = sorted(Path(snap).glob("COTAHIST_*.parquet"))
    if not arqs:
        raise ErroColeta(f"nenhum COTAHIST no snapshot {snap}")
    p = pd.concat([pd.read_parquet(a, columns=["date", "ticker", "preco_fech", "voltot", "codisi", "dismes"])
                   for a in arqs], ignore_index=True)
    p["date"] = pd.to_datetime(p.date)
    return p[p.preco_fech > 0].drop_duplicates(["ticker", "date"], keep="last")


def _eventos(snap: Path) -> dict[tuple[str, pd.Timestamp], float]:
    arq = Path(snap) / "eventos.csv"
    if not arq.is_file():
        return {}
    e = pd.read_csv(arq, dtype={"ticker": str})
    return {(t, pd.Timestamp(d)): float(f) for t, d, f in zip(e.ticker, e.data, e.fator)}


def _depara(snap: Path) -> dict[str, tuple[str, pd.Timestamp]]:
    arq = Path(snap) / "depara_tickers.csv"
    if not arq.is_file():
        return {}
    d = pd.read_csv(arq, dtype=str)
    return {n: (v, pd.Timestamp(t)) for v, n, t in zip(d.ticker_antigo, d.ticker_novo, d.data_troca)}


def serie_companhia(tickers: list[str], p_por_ticker: dict, p_por_codisi: dict, depara: dict) -> pd.DataFrame | None:
    """Série diária da classe mais negociada, emendada para trás com o código anterior (mesmo ISIN ou de-para)."""
    disponiveis = [t for t in tickers if t in p_por_ticker]
    if not disponiveis:
        return None
    t = max(disponiveis, key=lambda x: (p_por_ticker[x].voltot.sum(), x))
    g = p_por_ticker[t]
    mesmo = p_por_codisi.get(g.codisi.iloc[-1])
    if mesmo is not None:
        ant = mesmo[(mesmo.ticker != t) & (mesmo.date < g.date.min())]
        g = pd.concat([ant, g])
    novo, visto = t, {t}
    while novo in depara and depara[novo][0] not in visto:
        velho, troca = depara[novo]
        visto.add(velho)
        if velho in p_por_ticker and not (g.date < troca).any():
            v = p_por_ticker[velho]
            g = pd.concat([v[v.date < troca], g])
        novo = velho
    return g.drop_duplicates("date", keep="last").sort_values("date").assign(principal=t)


def retornos_diarios(g: pd.DataFrame, eventos: dict) -> pd.DataFrame:
    """Log-retorno diário ajustado. `neutralizado` marca o salto zerado por parecer evento não registrado."""
    t = g.principal.iloc[0]
    fator = np.array([eventos.get((tk, d), eventos.get((t, d), np.nan)) for tk, d in zip(g.ticker, g.date)])
    r = np.log(g.preco_fech / g.preco_fech.shift()).to_numpy() + np.log(np.where(np.isnan(fator), 1.0, fator))
    mudou = (g.dismes.ne(g.dismes.shift()) & g.dismes.shift().notna()).to_numpy()
    suspeito = np.isnan(fator) & ((mudou & (np.abs(r) > SALTO_COM_DISTRIBUICAO)) | (np.abs(r) > SALTO_SEM_MARCA))
    r = np.where(suspeito, 0.0, r)
    return g.assign(r=r, neutralizado=suspeito, lacuna=g.date.diff().dt.days)


def mensal(cad: pd.DataFrame, p: pd.DataFrame, eventos: dict, depara: dict) -> pd.DataFrame:
    """Uma linha por companhia × mês. O primeiro mês de cada série não entra (não há fechamento anterior)."""
    por_ticker = {t: g.sort_values("date") for t, g in p.groupby("ticker")}
    por_codisi = {c: g for c, g in p[p.codisi.astype(str) != ""].groupby("codisi")}
    ultimo_pregao = p.date.max()
    linhas = []
    for c in cad.itertuples():
        g = serie_companhia([t for t in str(c.tickers).split(",") if t], por_ticker, por_codisi, depara)
        if g is None:
            continue
        d = retornos_diarios(g, eventos)
        d["mes"] = d.date.dt.strftime("%Y-%m")
        d["indice"] = np.exp(d.r.fillna(0.0).cumsum())
        m = d.groupby("mes").agg(r=("r", "sum"), indice=("indice", "last"), lacuna=("lacuna", "max"),
                                 neutralizados=("neutralizado", "sum"), pregoes=("r", "size"),
                                 ultima=("date", "max"))
        m["retorno"] = np.expm1(m.r)
        m.loc[m.lacuna > LACUNA_MAXIMA_DIAS, "retorno"] = np.nan
        # valor de mercado no fim do mês anterior; companhia parada há muito tempo não é ponderada
        atual = (ultimo_pregao - d.date.iloc[-1]).days <= LACUNA_MAXIMA_DIAS
        m["vm_anterior"] = c.valor_mercado * m.indice.shift() / m.indice.iloc[-1] if atual else np.nan
        m = m.iloc[1:]
        for mes, x in m.iterrows():
            if pd.isna(x.retorno):
                continue
            linhas.append({"mes": mes, "cnpj_raiz": c.cnpj_raiz, "ticker": g.principal.iloc[0],
                           "secao_cnae": c.secao_cnae, "retorno": x.retorno, "vm_anterior": x.vm_anterior,
                           "pregoes": int(x.pregoes), "dias_neutralizados": int(x.neutralizados),
                           "parcial": mes == f"{ultimo_pregao:%Y-%m}"
                           and ultimo_pregao < ultimo_pregao + pd.offsets.BMonthEnd(0)})
    return pd.DataFrame(linhas)


def indices(m: pd.DataFrame) -> pd.DataFrame:
    """Índice por seção × mês: retorno ponderado por valor de mercado, mediana e cobertura."""
    linhas = []
    for (secao, mes), g in m.dropna(subset=["secao_cnae"]).groupby(["secao_cnae", "mes"]):
        w = g[g.vm_anterior.gt(0)]
        linhas.append({"secao_cnae": secao, "mes": mes,
                       "retorno_vw": np.average(w.retorno, weights=w.vm_anterior) if len(w) else np.nan,
                       "retorno_mediano": g.retorno.median(), "n_companhias": len(g), "n_ponderadas": len(w),
                       "maior_peso": w.vm_anterior.max() / w.vm_anterior.sum() if len(w) else np.nan,
                       "parcial": bool(g.parcial.any())})
    idx = pd.DataFrame(linhas)
    idx["nivel_vw"] = 100 * idx.groupby("secao_cnae").retorno_vw.transform(lambda s: (1 + s.fillna(0)).cumprod())
    return idx


def resumo(m: pd.DataFrame, idx: pd.DataFrame) -> pd.DataFrame:
    """Por seção: companhias com retorno em algum mês, meses completos de índice e cobertura no último mês completo."""
    cheio = idx[~idx.parcial]
    ult = cheio[cheio.mes == cheio.mes.max()].set_index("secao_cnae").n_companhias
    r = m.dropna(subset=["secao_cnae"]).groupby("secao_cnae").cnpj_raiz.nunique().rename("companhias").to_frame()
    r["meses"] = cheio.groupby("secao_cnae").mes.nunique()
    r["no_ultimo_mes"] = ult
    return r.fillna(0).astype(int)


def coletar(ctx: Contexto, snap: Path, cad: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    m = mensal(cad, precos(snap), _eventos(snap), _depara(snap))
    idx = indices(m)
    url = Path(snap).as_posix()
    ctx.salvar(m, "retornos", "companhias_mensal", url, m.mes.max())
    ctx.salvar(idx, "retornos", "indices_setoriais", url, idx.mes.max())
    return m, idx
