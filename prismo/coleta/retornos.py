"""Retornos mensais por companhia e índices setoriais por seção CNAE, dos preços COTAHIST.

- Até 2024: anuais da B3 no cache do PRISMO (cotahist_hist). De 2025 em diante: o que o KMV guardou.
- O setor é o das companhias do cadastro atual do KMV: quem saiu da bolsa antes não entra (viés de sobrevivência).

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

from prismo.coleta import cotahist_hist
from prismo.coleta.comum import Contexto, ErroColeta, log

SALTO_COM_DISTRIBUICAO = np.log(1.6)     # razão diária > 1,6x com mudança do nº de distribuição
SALTO_SEM_MARCA = np.log(4.0)            # razão diária > 4x sem qualquer marca
LACUNA_MAXIMA_DIAS = 45                  # sem negócio por mais que isso: o retorno do mês é descartado
LACUNA_OUTRO_EMISSOR = 365               # código parado há mais que isso e com outro ISIN: não emenda
MINIMO_SETOR = 5                         # companhias para o índice setorial ser considerado utilizável
COLUNAS_PRECO = ["date", "ticker", "preco_fech", "voltot", "codisi", "dismes"]


def precos(snap: Path, historico: pd.DataFrame | None = None) -> pd.DataFrame:
    """Histórico próprio antes de ANO_KMV emendado com o COTAHIST do snapshot do KMV."""
    arqs = sorted(Path(snap).glob("COTAHIST_*.parquet"))
    if not arqs:
        raise ErroColeta(f"nenhum COTAHIST no snapshot {snap}")
    p = pd.concat([pd.read_parquet(a, columns=COLUNAS_PRECO) for a in arqs], ignore_index=True)
    p["date"] = pd.to_datetime(p.date).astype("datetime64[ns]")
    if historico is not None and len(historico):
        antigo = historico[historico.date < min(p.date.min(), pd.Timestamp(cotahist_hist.ANO_KMV, 1, 1))]
        antigo = antigo[COLUNAS_PRECO].assign(date=antigo.date.astype("datetime64[ns]"))  # parquet volta em ms
        p = pd.concat([antigo, p], ignore_index=True)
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


def _sem_outro_emissor(g: pd.DataFrame) -> pd.DataFrame:
    """Corta o que vier antes de uma parada longa com troca de ISIN (código reaproveitado)."""
    g = g.sort_values("date")
    corte = (g.date.diff().dt.days > LACUNA_OUTRO_EMISSOR) & g.codisi.ne(g.codisi.shift())
    return g.loc[g.date >= g.date[corte].max()] if corte.any() else g


def _emendada(t: str, p_por_ticker: dict, p_por_codisi: dict, depara: dict) -> pd.DataFrame:
    """Série de um código emendada para trás com os códigos anteriores (mesmo ISIN ou de-para)."""
    g = _sem_outro_emissor(p_por_ticker[t])
    visto = {t}
    while True:
        mesmo = p_por_codisi.get(g.codisi.iloc[0])
        if mesmo is None:
            break
        ant = mesmo[~mesmo.ticker.isin(visto) & (mesmo.date < g.date.min())]
        if ant.empty:
            break
        visto |= set(ant.ticker)
        g = pd.concat([ant, g]).sort_values("date")
    novo = t
    while novo in depara and depara[novo][0] not in visto:
        velho, troca = depara[novo]
        visto.add(velho)
        if velho in p_por_ticker and not (g.date < troca).any():
            v = p_por_ticker[velho]
            g = pd.concat([v[v.date < troca], g])
        novo = velho
    return g.drop_duplicates("date", keep="last").sort_values("date")


def serie_companhia(tickers: list[str], p_por_ticker: dict, p_por_codisi: dict, depara: dict) -> pd.DataFrame | None:
    """Série diária da classe mais negociada nos últimos 12 meses. Antes de ela existir, usa a classe mais negociada
    que já existia (ex.: companhia que migrou de PN para ON); `segmento` separa os trechos, que não têm retorno
    calculado entre si."""
    disponiveis = [t for t in tickers if t in p_por_ticker]
    if not disponiveis:
        return None
    fim = max(p_por_ticker[t].date.max() for t in disponiveis)

    def volume(t):
        g = p_por_ticker[t]
        return g.voltot[g.date > fim - pd.Timedelta(days=365)].sum(), g.voltot.sum(), t

    ordem = sorted(disponiveis, key=volume, reverse=True)
    partes, inicio = [], None
    for t in ordem:
        g = _emendada(t, p_por_ticker, p_por_codisi, depara)
        if inicio is not None:
            g = g[g.date < inicio]
        if g.empty:
            continue
        partes.append(g.assign(segmento=len(partes)))
        inicio = g.date.min()
    return pd.concat(partes[::-1], ignore_index=True).assign(principal=ordem[0])


def retornos_diarios(g: pd.DataFrame, eventos: dict) -> pd.DataFrame:
    """Log-retorno diário ajustado. `neutralizado` marca o salto zerado por parecer evento não registrado."""
    t = g.principal.iloc[0]
    fator = np.array([eventos.get((tk, d), eventos.get((t, d), np.nan)) for tk, d in zip(g.ticker, g.date)])
    r = np.log(g.preco_fech / g.preco_fech.shift()).to_numpy() + np.log(np.where(np.isnan(fator), 1.0, fator))
    trecho = g.segmento if "segmento" in g else pd.Series(0, index=g.index)
    troca_classe = (trecho.ne(trecho.shift()) & trecho.shift().notna()).to_numpy()
    r = np.where(troca_classe, 0.0, r)  # preços de classes diferentes não se comparam
    mudou = (g.dismes.ne(g.dismes.shift()) & g.dismes.shift().notna()).to_numpy() & ~troca_classe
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


def resumo(m: pd.DataFrame, idx: pd.DataFrame, anos: tuple[int, ...] = (2008, 2015, 2020, 2026)) -> pd.DataFrame:
    """Por seção: companhias com retorno em cada ano de `anos`, primeiro mês com ao menos MINIMO_SETOR e meses
    completos de índice."""
    d = m.dropna(subset=["secao_cnae"])
    ano = d.mes.str[:4].astype(int)
    r = pd.DataFrame(index=pd.Index(sorted(d.secao_cnae.unique()), name="secao_cnae"))
    for a in anos:
        r[str(a)] = d[ano == a].groupby("secao_cnae").cnpj_raiz.nunique()
    r = r.fillna(0).astype(int)
    cheio = idx[~idx.parcial]
    r["primeiro_mes_5"] = cheio[cheio.n_companhias >= MINIMO_SETOR].groupby("secao_cnae").mes.min()
    r["meses"] = cheio.groupby("secao_cnae").mes.nunique()
    return r.fillna({"primeiro_mes_5": "-", "meses": 0}).astype({"meses": int})


def neutralizados_por_ano(m: pd.DataFrame) -> dict[str, int]:
    return {a: int(v) for a, v in m.groupby(m.mes.str[:4]).dias_neutralizados.sum().items()}


def coletar(ctx: Contexto, snap: Path, cad: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """(retornos mensais, índices, conferência do histórico)."""
    historico = cotahist_hist.ler(ctx)
    if historico.empty:
        log.warning("histórico do COTAHIST ausente no cache: retornos só com o período do KMV")
        historico = cotahist_hist.ler_linhas([])
    kmv = pd.concat([pd.read_parquet(a, columns=["date", "ticker", "preco_fech"])
                     for a in sorted(Path(snap).glob("COTAHIST_*.parquet"))], ignore_index=True)
    kmv["date"] = pd.to_datetime(kmv.date).astype("datetime64[ns]")
    historico = historico.assign(date=historico.date.astype("datetime64[ns]"))
    emenda, divergencias = cotahist_hist.conferir(historico, kmv)
    m = mensal(cad, precos(snap, historico), _eventos(snap), _depara(snap))
    idx = indices(m)
    url = Path(snap).as_posix()
    conf = {"anos": sorted(int(a) for a in historico.date.dt.year.unique()) if len(historico) else [],
            "papeis": int(historico.ticker.nunique()),
            "acoes_units": int(historico.ticker[historico.ticker.str.fullmatch(r"[A-Z0-9]{4}([3-8]|11)")].nunique()),
            "emenda": emenda}
    ctx.salvar(divergencias, "retornos", "divergencias_emenda", url, m.mes.max())
    ctx.salvar(m, "retornos", "companhias_mensal", url, m.mes.max())
    ctx.salvar(idx, "retornos", "indices_setoriais", url, idx.mes.max())
    return m, idx, conf
