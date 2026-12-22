"""B5. Choques de PD dos cenários de curto prazo do NGFS (CLIMACRED), por seção CNAE, cenário e ano.

Entrada: CLIMACRED_IIASA_*.xlsx, região Brasil: `pd_adjustment|<setor>` (ΔPD em p.p. sobre o cenário sem choque) e
`baseline_pd|<setor>`. De-para classe CNAE 2.0 -> setor CLIMACRED em dominios/cnae_climacred.csv (o mesmo do ClimaCred).
Por seção CNAE, média simples entre as classes da seção.

Como sobrepor: a base do CLIMACRED é uma PD de mercado (dezenas de %), muito acima da PD de uma carteira de crédito,
e somar o ΔPD em p.p. a uma PD de 1% distorce. Por isso há também `delta_probit` = Φ⁻¹(base + Δ) - Φ⁻¹(base), para
PD_clima = Φ(Φ⁻¹(PD) + delta_probit). A aplicação é da calibragem, não daqui.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

from prismo.coleta.comum import Contexto, ErroColeta, log

FONTE = "climatico"
REGIAO = "Brazil - BRA"
DEPARA = Path(__file__).parent / "dominios" / "cnae_climacred.csv"
PISO, TETO = 1e-4, 0.9999


def _longo(base: pd.DataFrame, variavel: str, nome: str) -> pd.DataFrame:
    x = base[base.Variable.str.startswith(variavel + "|")]
    anos = [c for c in x.columns if str(c).isdigit()]
    x = x.assign(setor_climacred=x.Variable.str.split("|").str[1])
    x = x.melt(id_vars=["Scenario", "setor_climacred"], value_vars=anos, var_name="ano", value_name=nome)
    return x.assign(ano=x.ano.astype(int)).rename(columns={"Scenario": "cenario"})


def choques(base: pd.DataFrame, depara: pd.DataFrame) -> pd.DataFrame:
    base = base[base.Region == REGIAO]
    if base.empty:
        raise ErroColeta(f"base NGFS sem a região {REGIAO}")
    d = _longo(base, "pd_adjustment", "delta_pd_pp").merge(
        _longo(base, "baseline_pd", "pd_base_pct"), on=["cenario", "setor_climacred", "ano"], how="left")
    sem = set(depara.setor_climacred) - set(d.setor_climacred)
    if sem:
        raise ErroColeta(f"setores do de-para ausentes da base NGFS: {sorted(sem)}")
    pb = np.clip(d.pd_base_pct / 100, PISO, TETO)
    d["delta_probit"] = norm.ppf(np.clip(pb + d.delta_pd_pp / 100, PISO, TETO)) - norm.ppf(pb)
    x = depara[["classe", "secao", "setor_climacred"]].merge(d, on="setor_climacred")
    g = x.groupby(["cenario", "secao", "ano"])
    out = g[["delta_pd_pp", "pd_base_pct", "delta_probit"]].mean()
    out["classes"] = g.classe.size()
    out["setores_climacred"] = g.setor_climacred.agg(lambda s: "; ".join(sorted(set(s))))
    return out.reset_index()


def coletar(ctx: Contexto, snap: Path) -> pd.DataFrame:
    arquivos = sorted(Path(snap).glob("CLIMACRED*.xlsx"))
    if not arquivos:
        raise ErroColeta(f"sem base CLIMACRED em {snap}")
    base = pd.read_excel(arquivos[-1], sheet_name="data")
    base.columns = [str(c) for c in base.columns]
    d = choques(base, pd.read_csv(DEPARA, dtype=str))
    ctx.salvar(d, FONTE, "choques_secao", arquivos[-1].as_posix(), str(d.ano.max()))
    d.to_csv(ctx.caminho(FONTE, "choques_secao").with_suffix(".csv"), index=False, encoding="utf-8-sig",
             float_format="%.6f")
    log.info("NGFS: %d cenários, %d seções", d.cenario.nunique(), d.secao.nunique())
    return d
