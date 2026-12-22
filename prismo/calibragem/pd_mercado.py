"""PD de mercado das companhias listadas (saídas do repositório KMV, somente leitura).

Como o KMV obtém a EDF (src/merton.py, src/kmv_nucleo.py e src/edf.py daquele repositório):
1. DD = [ln(V/DP) + (r - σ_V²/2)·T] / (σ_V·√T), com T = 1 ano, DP = passivo circulante + 0,5 x não circulante, V e σ_V
   do Merton iterativo e r = CDI contínuo. A DD usa a deriva NEUTRA AO RISCO; PD_RN = N(-DD) é neutra ao risco.
2. EDF = max{expit(a + b·DD), 0,05%}, com a DD limitada a [-2, 10]. O logit é estimado sobre defaults OBSERVADOS em 12
   meses (painel trimestral, erro-padrão agrupado por companhia). A EDF é, portanto, uma probabilidade REAL (física):
   a deriva neutra da DD só ordena as companhias; o nível vem da frequência observada.

As rodadas diárias trazem a EDF direta; o painel trimestral (desde 03/2011) só traz a DD: aplica-se o mesmo
mapeamento e a linha é marcada "EDF derivada".

Marcas de qualidade: `edf_congelada` (no painel, "preço parado") e `sigmaE_pouco_confiavel` (no painel, que não grava a
marca, a mesma regra do KMV: menos de 60% dos pregões com negócio) ficam na tabela e fora de toda mediana, quantil e
ancoragem (`usar` = False). `preco_defasado` é aceito, como no KMV. Também saem as companhias com solução degenerada
do Merton ("σ_V≈0: verificar dados").

Estrutura a termo: DD_T pela fórmula do Merton com horizonte T (deriva recuperada da DD de 12 meses) e PD_RN(T) =
N(-DD_T). A PD real acumulada é 1 - (1 - EDF(DD_T))^T: o mapa DD→EDF, estimado em 12 meses, é lido como taxa anualizada
do prazo T (premissa; não há calibragem a prazos maiores) e reproduz a EDF em T = 1. Toma-se o máximo acumulado em T,
porque a fórmula terminal do Merton pode cair com o prazo e a PD acumulada não.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.stats import norm

from prismo.calibragem.estat import expit, logit
from prismo.coleta import kmv, snapshot
from prismo.coleta.comum import Contexto

ARQ_CALIBRAGEM = "edf_calibragem.json"
COBERTURA_MIN = 0.60
HORIZONTES = [1, 2, 3, 4, 5]


def obter_mapeamento(ctx: Contexto, origem: Path | None = None) -> dict:
    """Coeficientes DD→EDF do KMV, copiados uma vez para o snapshot."""
    arq = Path(ctx.dir) / "snapshot_kmv" / ARQ_CALIBRAGEM
    if not arq.is_file():
        snapshot.copiar(ctx, "kmv", origem or snapshot.DIR_KMV, [f"src/{ARQ_CALIBRAGEM}"], [f"src/{ARQ_CALIBRAGEM}"])
    j = json.loads(arq.read_text(encoding="utf-8"))
    a = j["modelos"]["A"]
    return {"coef": np.array(a["coef"]), "ep": np.array(a["erro_padrao"]), "piso": j["edf_piso"],
            "dd": tuple(j["dd_winsor"]), "n": j["n"], "defaults": j["defaults"], "periodo": j["periodo"],
            "estimado_em": j["data_estimacao"]}


def edf_de_dd(dd, mapa: dict) -> np.ndarray:
    dd = np.asarray(dd, dtype=float)
    p = np.maximum(expit(mapa["coef"][0] + mapa["coef"][1] * np.clip(dd, *mapa["dd"])), mapa["piso"])
    return np.where(np.isfinite(dd), p, np.nan)


def covariancia_mapa(painel: pd.DataFrame, mapa: dict) -> np.ndarray:
    """Covariância de (a, b): correlação do logit reestimado no painel, com os erros-padrão publicados pelo KMV."""
    d = painel[(painel.status == "analisada") & painel.default_12m.notna() & painel.DD.notna()]
    X = sm.add_constant(d.DD.clip(*mapa["dd"]).astype(float).to_numpy())
    r = sm.Logit(d.default_12m.astype(float).to_numpy(), X).fit(
        disp=0, cov_type="cluster", cov_kwds={"groups": pd.factorize(d.cnpj)[0]})
    c = np.asarray(r.cov_params())
    cor = c[0, 1] / np.sqrt(c[0, 0] * c[1, 1])
    ep = mapa["ep"]
    return np.array([[ep[0] ** 2, cor * ep[0] * ep[1]], [cor * ep[0] * ep[1], ep[1] ** 2]])


def ep_logit(dd, mapa: dict, cov: np.ndarray) -> np.ndarray:
    x = np.clip(np.asarray(dd, dtype=float), *mapa["dd"])
    return np.sqrt(np.maximum(cov[0, 0] + 2 * x * cov[0, 1] + x ** 2 * cov[1, 1], 0))


def _raiz(cnpj: pd.Series) -> pd.Series:
    return kmv.cnpj_raiz(cnpj)


def tabela_edf(ctx: Contexto, mapa: dict) -> pd.DataFrame:
    """Uma linha por companhia e data (painel e rodadas): EDF direta ou derivada, marcas, seção CNAE e insumos."""
    h = ctx.ler("kmv", "edf_historico")
    cad = ctx.ler("kmv", "cadastro")[["cnpj_raiz", "secao_cnae", "empresa"]]
    snap = Path(ctx.dir) / "snapshot_kmv"
    painel = pd.read_parquet(snap / "kmv_painel.parquet")
    rodadas = [pd.read_csv(a, dtype={"cnpj": str}).assign(data=a.stem.split("_")[1])
               for a in sorted(snap.glob("resultado_2*.csv"))]
    extras = pd.concat([painel.assign(data=pd.to_datetime(painel.data).dt.strftime("%Y-%m-%d"),
                                      origem="painel_trimestral")] + [r.assign(origem="rodada_diaria") for r in rodadas],
                       ignore_index=True)
    extras["cnpj_raiz"] = _raiz(extras["cnpj"])
    extras = extras[["data", "cnpj_raiz", "origem", "V", "DP", "pct_pregoes"]].dropna(subset=["cnpj_raiz"])
    extras = extras.drop_duplicates(["data", "cnpj_raiz", "origem"])
    d = h[(h.status == "analisada") & h.DD.notna()].merge(extras, on=["data", "cnpj_raiz", "origem"], how="left")
    d = d.merge(cad, on="cnpj_raiz", how="left")
    marcas = d["flags"].fillna("")
    d["edf_congelada"] |= marcas.str.contains("preço parado", regex=False)
    d["sigmaE_pouco_confiavel"] |= d.pct_pregoes.astype(float) < COBERTURA_MIN
    d["merton_degenerado"] = marcas.str.contains("σ_V≈0", regex=False)
    d["edf"] = d.EDF.where(d.EDF.notna(), edf_de_dd(d.DD, mapa))
    d["tipo_edf"] = np.where(d.EDF.notna(), "EDF direta", "EDF derivada")
    d["edf_conferida"] = edf_de_dd(d.DD, mapa)
    d["usar"] = ~(d.edf_congelada | d.sigmaE_pouco_confiavel | d.merton_degenerado)
    d["data"] = pd.to_datetime(d.data)
    return d[["data", "cnpj_raiz", "empresa", "ticker", "secao_cnae", "DD", "sigma_V", "V", "DP", "PD_RN", "edf",
              "tipo_edf", "edf_conferida", "edf_congelada", "sigmaE_pouco_confiavel", "preco_defasado",
              "merton_degenerado", "usar", "origem"]].sort_values(["data", "cnpj_raiz"]).reset_index(drop=True)


def dd_horizonte(V, DP, sigma, deriva, T):
    return (np.log(V / DP) + (deriva - sigma ** 2 / 2) * T) / (sigma * np.sqrt(T))


def estrutura_a_termo(d: pd.DataFrame, mapa: dict, cov: np.ndarray) -> pd.DataFrame:
    """PD acumulada de 1 a 5 anos por companhia: neutra ao risco (Merton puro) e real (EDF)."""
    d = d.dropna(subset=["V", "DP", "sigma_V", "DD", "edf"])
    V, DP, s = d.V.to_numpy(float), d.DP.to_numpy(float), d.sigma_V.to_numpy(float)
    deriva = d.DD.to_numpy(float) * s - np.log(V / DP) + s ** 2 / 2
    partes, acum = [], {"edf_acumulada": 0.0, "ic_inf": 0.0, "ic_sup": 0.0}
    for T in HORIZONTES:
        dd = dd_horizonte(V, DP, s, deriva, T)
        linha = {"data": d.data, "cnpj_raiz": d.cnpj_raiz, "ticker": d.ticker, "secao_cnae": d.secao_cnae,
                 "usar": d.usar, "horizonte_anos": T, "dd_T": dd, "pd_rn_acumulada": norm.cdf(-dd)}
        anual, ep = edf_de_dd(dd, mapa), ep_logit(dd, mapa, cov)
        for nome, z in (("edf_acumulada", 0.0), ("ic_inf", -1.96), ("ic_sup", 1.96)):
            taxa = np.maximum(expit(logit(anual) + z * ep), mapa["piso"])
            acum[nome] = np.maximum(acum[nome], 1 - (1 - taxa) ** T)
            linha[nome] = acum[nome]
        partes.append(pd.DataFrame(linha))
    return pd.concat(partes, ignore_index=True).sort_values(["cnpj_raiz", "horizonte_anos"]).reset_index(drop=True)
