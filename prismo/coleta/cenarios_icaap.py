"""B4. Cenários do ICAAP (DadosMercadoEstr) como trajetórias mensais nas variáveis do simulador de regimes.

Entrada: cenarios/output/cenarios_<data>.csv, anual (2027–2029), base e estresse. De-para:

| simulador | origem | âncora no mês | conta |
| --- | --- | --- | --- |
| atividade | pib_real_aa (média do ano) | junho | a própria taxa; PIB no lugar do IBC-Br em 12 meses |
| desemprego | desemprego (média do ano) | junho | o próprio nível; o histórico é dessazonalizado |
| selic_real | selic_meta (fim) e ipca (composta) | dezembro | (1 + selic) / (1 + ipca) - 1 |
| ipca | ipca (composta = acumulado no ano) | dezembro | a própria taxa em 12 meses |
| cambio | ptax (fim) | dezembro | nível mensal interpolado -> variação em 12 meses (log) |
| icbr | crb (IC-Br em R$, média do ano) | junho | nível mensal interpolado -> variação em 12 meses (log) |
| imoveis | não há no cenário | - | último valor observado, constante |
| spread | não há no cenário | - | último valor observado, constante |

Do último mês observado até a primeira âncora, e entre âncoras, a interpolação é linear (nas variáveis em 12 meses
de câmbio e IC-Br, no nível); depois da última âncora, constante. São trajetórias determinísticas: não têm regime
nem choque aleatório. Nas colunas `origem_<variável>`: observado, cenario ou constante.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from prismo.calibragem import macro
from prismo.coleta import sgs
from prismo.coleta.comum import Contexto, ErroColeta, SemCache, log

FONTE = "cenarios_icaap"
CENARIOS = ("base", "estresse")
FIM = "2029-12"
# variável do simulador -> (indicador do cenário, mês da âncora)
ANCORAS = {"atividade": ("pib_real_aa", 6), "desemprego": ("desemprego", 6), "ipca": ("ipca", 12),
           "selic": ("selic_meta", 12), "cambio": ("ptax", 12), "icbr": ("crb", 6)}
CONSTANTES = ("imoveis", "spread")


def _interpolar(historico: pd.Series, ancoras: pd.Series, meses: pd.PeriodIndex) -> pd.Series:
    """Observado até o último mês do histórico; linear até as âncoras; constante depois da última."""
    h = historico.dropna()
    futuro = ancoras[ancoras.index > h.index[-1]]
    pontos = h if futuro.empty else pd.concat([h, futuro])
    x = np.array([p.ordinal for p in pontos.index])
    return pd.Series(np.interp([m.ordinal for m in meses], x, pontos.to_numpy(float)), index=meses)


def trajetorias(cen: pd.DataFrame, hist: pd.DataFrame, niveis: dict[str, pd.Series]) -> pd.DataFrame:
    """`hist`: variáveis do simulador observadas (macro.montar); `niveis`: cambio e icbr em nível, mais selic."""
    tab = cen.set_index("indicador")
    faltam = [i for i, _ in ANCORAS.values() if i not in tab.index]
    if faltam:
        raise ErroColeta(f"cenários sem os indicadores {faltam}")
    anos = sorted({int(c.split("_")[0]) for c in tab.columns if c.endswith("_base") and c[:4].isdigit()})
    series = {"atividade": hist.atividade, "desemprego": hist.desemprego, "ipca": hist.ipca, **niveis}
    ultimo_comum = min(hist[v].dropna().index[-1] for v in macro.NUCLEO)
    meses = pd.period_range(ultimo_comum + 1, FIM, freq="M")
    cheio = pd.period_range(ultimo_comum - 24, FIM, freq="M")
    partes = []
    for cenario in CENARIOS:
        traj, origem = {}, {}
        for var, (ind, mes) in ANCORAS.items():
            anc = pd.Series({pd.Period(f"{a}-{mes:02d}", "M"): float(tab.loc[ind, f"{a}_{cenario}"]) for a in anos})
            traj[var] = _interpolar(series[var], anc, cheio)
            ult = series[var].dropna().index[-1]
            origem[var] = np.where(meses <= ult, "observado", "cenario")
        d = pd.DataFrame(index=meses)
        for var in ("atividade", "desemprego", "ipca"):
            d[var] = traj[var].reindex(meses)
        d["selic_real"] = (100 * ((1 + traj["selic"] / 100) / (1 + traj["ipca"] / 100) - 1)).reindex(meses)
        for var in ("cambio", "icbr"):
            d[var] = (100 * np.log(traj[var]).diff(12)).reindex(meses)
        for var in ("atividade", "desemprego", "ipca", "cambio", "icbr"):
            d[f"origem_{var}"] = origem[var]
        d["origem_selic_real"] = np.where((origem["selic"] == "observado") & (origem["ipca"] == "observado"),
                                          "observado", "cenario")
        for var in CONSTANTES:
            d[var] = _interpolar(hist[var], pd.Series(dtype=float), meses)
            d[f"origem_{var}"] = np.where(meses <= hist[var].dropna().index[-1], "observado", "constante")
        partes.append(d.assign(cenario=cenario, mes=meses.astype(str)))
    d = pd.concat(partes, ignore_index=True)
    return d[["mes", "cenario", *macro.NUCLEO, *[f"origem_{v}" for v in macro.NUCLEO]]]


def coletar(ctx: Contexto, snap: Path) -> pd.DataFrame:
    arquivos = sorted(Path(snap).glob("cenarios_2*.csv"))
    if not arquivos:
        raise ErroColeta(f"sem cenarios_*.csv em {snap}")
    try:
        s = ctx.ler(sgs.FONTE, "series")
    except SemCache as exc:
        raise ErroColeta("sem as séries do SGS no cache: rode `python -m prismo.coleta bcb`") from exc
    hoje = pd.Timestamp.today().normalize()
    hist, _ = macro.montar(s, hoje)
    nivel = lambda c: macro._mensal(s, c, hoje)  # noqa: E731
    d = trajetorias(pd.read_csv(arquivos[-1]), hist,
                    {"selic": nivel(macro.SELIC), "cambio": nivel(macro.CAMBIO), "icbr": nivel(macro.ICBR)})
    data = arquivos[-1].stem.rsplit("_", 1)[1]
    ctx.salvar(d, FONTE, "trajetorias", arquivos[-1].as_posix(), data)
    d.to_csv(ctx.caminho(FONTE, "trajetorias").with_suffix(".csv"), index=False, encoding="utf-8-sig",
             float_format="%.6f")
    log.info("cenários ICAAP de %s: %d meses", data, d.mes.nunique())
    return d
