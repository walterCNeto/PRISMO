"""B1. Curva de spread de crédito por nível da escala PRISMO (P01–P20) e prazo, das saídas do KMV.

Mapeamento de escalas (mesma construção da "curva híbrida" do KMV, src/aplicacoes/curvas.py daquele repositório):
1. o nível PRISMO, de PD de 12 meses p, cai no grau KMV g com edf_min <= p < edf_max (src/escala_mestra.csv);
2. o formato da estrutura a termo é o da matriz de migração do grau: M_g(T) = CPD de migração pura, lida das curvas
   publicadas (coluna cpd_p_migracao, igual para todas as companhias do grau);
3. o nível é o do PRISMO: CPD_P(T) = 1 - (1 - M_g(T))^f, com f = ln(1 - p) / ln(1 - M_g(1)); logo CPD_P(1) = p;
4. P -> Q: probit(CPD_Q(T)) = α + β·probit(CPD_P(T)). α e β são os da rodada do KMV, recuperados das próprias curvas
   publicadas (a relação é exata), o que dá a série por data sem reestimar nada;
5. spread de crédito (contínuo, ao ano) = LGD · h_Q(T), h_Q = -ln(1 - CPD_Q(T))/T, com a LGD quirografária do KMV
   (recuperada das curvas); spread total = expm1(ℓ + LGD·h_Q), em que ℓ é o prêmio não creditício das debêntures DI.

Onde a PD acumulada de um nível ficaria abaixo da do nível melhor (troca de grau, prazos longos), vale a do nível
melhor (coluna `monotonia_imposta`). Não há calibragem própria de prazos: a curva herda as premissas do KMV.
O KMV só publica curvas desde 10/12/2026: não há spread histórico anterior nem na data-base da carteira.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

from prismo.base import layout
from prismo.coleta.comum import Contexto, ErroColeta, log

FONTE = "spreads"
EPS = 1e-12


def escala_prismo() -> pd.DataFrame:
    d = pd.read_csv(layout.DIR_BASE / "dominios" / "escala_prismo.csv")
    return d[d.nivel != "D"].reset_index(drop=True)


def grau_kmv(pd_12m: float, escala_kmv: pd.DataFrame) -> str:
    i = np.searchsorted(escala_kmv.edf_min.to_numpy(), pd_12m, side="right") - 1
    return str(escala_kmv.grau.iloc[max(i, 0)])


def parametros_data(curvas: pd.DataFrame) -> dict:
    """α, β, LGD quirografária, prêmio não creditício DI por prazo e M_g(T) de um arquivo de curvas."""
    x = curvas[(curvas.grau != "D") & curvas.cpd_p_efetiva.between(EPS, 1 - 1e-9)
               & curvas.cpd_q.between(EPS, 1 - 1e-9)]
    if x.empty:
        raise ErroColeta("curvas do KMV sem linhas utilizáveis")
    zp, zq = norm.ppf(x.cpd_p_efetiva), norm.ppf(x.cpd_q)
    beta, alpha = np.polyfit(zp, zq, 1)
    erro = float(np.abs(alpha + beta * zp - zq).max())
    if erro > 1e-3:
        raise ErroColeta(f"a relação P->Q das curvas do KMV não é a esperada (erro {erro:.3g} no probit)")
    lgd = float((x.spread_quirografaria / x.hazard_q).median())
    mig = curvas[curvas.grau != "D"].groupby(["grau", "T"]).cpd_p_migracao.median()
    premio = curvas.groupby("T").l_di.median()
    return {"alpha": float(alpha), "beta": float(beta), "lgd": lgd, "migracao": mig, "premio_di": premio}


def curva(escala: pd.DataFrame, escala_kmv: pd.DataFrame, par: dict) -> pd.DataFrame:
    """Uma linha por nível x prazo, para uma data."""
    mig, linhas = par["migracao"], []
    prazos = sorted(mig.index.get_level_values("T").unique())
    anterior = np.zeros(len(prazos))
    for x in escala.sort_values("pd_12m").itertuples():
        g = grau_kmv(x.pd_12m, escala_kmv)
        if g not in mig.index.get_level_values("grau"):
            raise ErroColeta(f"curvas do KMV sem o grau {g}")
        m = mig.loc[g].reindex(prazos).to_numpy()
        fator = np.log1p(-x.pd_12m) / np.log1p(-float(mig.loc[(g, 1.0)]))
        p = -np.expm1(fator * np.log1p(-np.clip(m, 0, 1 - EPS)))
        imposta = p < anterior
        p = np.maximum(p, anterior)
        anterior = p
        q = norm.cdf(par["alpha"] + par["beta"] * norm.ppf(np.clip(p, EPS, 1 - EPS)))
        h = -np.log1p(-np.clip(q, 0, 1 - EPS)) / np.array(prazos)
        credito = par["lgd"] * h
        l = par["premio_di"].reindex(prazos).to_numpy()
        for i, T in enumerate(prazos):
            linhas.append({"nivel": x.nivel, "pd_12m": x.pd_12m, "grau_kmv": g, "prazo_anos": float(T),
                           "cpd_p": p[i], "cpd_q": q[i], "hazard_q": h[i], "lgd": par["lgd"],
                           "spread_credito_bps": 1e4 * credito[i], "spread_total_bps": 1e4 * np.expm1(l[i] + credito[i]),
                           "monotonia_imposta": bool(imposta[i])})
    return pd.DataFrame(linhas)


def observado(debentures: pd.DataFrame, curvas: pd.DataFrame, escala: pd.DataFrame) -> pd.DataFrame:
    """Spread de mercado mediano das debêntures DI+ por nível PRISMO do emissor (PD 12m efetiva do KMV)."""
    pd1 = curvas[(curvas["T"] == 1.0) & (curvas.grau != "D")].set_index("cnpj").cpd_p_efetiva
    d = debentures[(debentures.indexador == "DI+") & ~debentures.em_default.astype(bool)
                   & debentures.spread_mercado_bps.gt(0)]
    d = d.assign(p=d.cnpj_kmv.map(pd1)).dropna(subset=["p"])
    e = escala.sort_values("pd_12m")
    cortes = np.sqrt(e.pd_12m.to_numpy()[:-1] * e.pd_12m.to_numpy()[1:])
    d["nivel"] = e.nivel.to_numpy()[np.searchsorted(cortes, d.p)]
    g = d.groupby("nivel").agg(papeis=("papel", "size"), emissores=("cnpj_kmv", "nunique"),
                               spread_mercado_bps=("spread_mercado_bps", "median"),
                               duration_anos=("duration_anos", "median"))
    return g.reindex(e.nivel).reset_index()


def coletar(ctx: Contexto, snap: Path) -> dict[str, pd.DataFrame]:
    """Curvas de todas as datas publicadas, gravadas em <cache>/spreads/, e o observado da última."""
    arquivos = sorted(Path(snap).glob("curvas_credito_2*.parquet"))
    escala_arq = Path(snap) / "escala_mestra.csv"
    if not arquivos or not escala_arq.is_file():
        raise ErroColeta(f"sem curvas de crédito ou escala mestra do KMV em {snap}")
    escala_kmv, escala = pd.read_csv(escala_arq), escala_prismo()
    curvas, params = [], []
    for a in arquivos:
        data = a.stem.rsplit("_", 1)[1]
        par = parametros_data(pd.read_parquet(a))
        curvas.append(curva(escala, escala_kmv, par).assign(data=data))
        params.append({"data": data, "alpha": par["alpha"], "beta": par["beta"], "lgd": par["lgd"]})
    c = pd.concat(curvas, ignore_index=True)
    ultima = c.data.max()
    out = {"curva": c, "parametros": pd.DataFrame(params)}
    deb = Path(snap) / f"debentures_spread_{ultima}.csv"
    if deb.is_file():
        out["observado"] = observado(pd.read_csv(deb, dtype={"cnpj_kmv": str}),
                                     pd.read_parquet(Path(snap) / f"curvas_credito_{ultima}.parquet"), escala)
    depara = escala.assign(grau_kmv=[grau_kmv(p, escala_kmv) for p in escala.pd_12m])
    out["depara_escalas"] = depara[["nivel", "pd_12m", "grau_kmv"]]
    for nome, d in out.items():
        ctx.salvar(d, FONTE, nome, Path(snap).as_posix(), ultima)
    c.to_csv(ctx.caminho(FONTE, "curva").with_suffix(".csv"), index=False, encoding="utf-8-sig",
             float_format="%.6f")
    log.info("spreads: %d datas (%s a %s)", len(arquivos), c.data.min(), ultima)
    return out
