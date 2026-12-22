"""Variáveis macro mensais usadas nos satélites e nos regimes, a partir do cache do SGS.

Transformações (todas em % ou pontos percentuais, com a data de referência da série; não são vintages em tempo real):
- atividade: variação em 12 meses do IBC-Br com ajuste sazonal (log);
- desemprego: PNADC (24369) desde 03/2012; antes, PME (10777) deslocada pela diferença média no período comum
  (03/2012 a 02/2016), que preserva a dinâmica e elimina o degrau de metodologia. A série é dessazonalizada por média
  móvel de 12 meses do componente mensal fixo (médias por mês do ano em torno da média móvel centrada);
- selic_real: Selic acumulada no mês anualizada, deflacionada pelo IPCA em 12 meses (ex-post);
- ipca: IPCA em 12 meses; cambio: variação em 12 meses do dólar médio (log); icbr: idem do IC-Br (log);
- imoveis: variação em 12 meses do IVG-R menos o IPCA em 12 meses;
- spread: taxa do crédito pessoal total PF (20748) menos a Selic do mês, série longa usada no VAR;
- spread_*: taxa média da modalidade menos a Selic do mês (desde 03/2011), só nos satélites.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

IBCBR, PNADC, PME, SELIC, IPCA, IPCA12, CAMBIO, ICBR, IVGR = 24364, 24369, 10777, 4189, 433, 13522, 3698, 27574, 21340
SPREAD_LONGO = 20748
NUCLEO = ["atividade", "desemprego", "selic_real", "ipca", "cambio", "icbr", "imoveis", "spread"]
# taxa média de juros (SGS) mais próxima de cada modalidade do SCR.data
SPREAD_MODALIDADE = {
    "PF - Cartão de crédito": 22024, "PF - Empréstimo com consignação em folha": 20747,
    "PF - Empréstimo sem consignação em folha": 20742, "PF - Habitacional": 20774, "PF - Veículos": 20749,
    "PF - Rural e agroindustrial": 20771, "PF - Outros créditos": 20740,
}
SPREAD_PESSOA = {"PF": 20716, "PJ": 20715}


def _mensal(sgs: pd.DataFrame, codigo: int, ate: pd.Timestamp) -> pd.Series:
    d = sgs[(sgs.codigo == codigo) & (sgs.data <= ate)]
    if d.empty:
        raise ValueError(f"SGS {codigo} ausente do cache")
    s = d.set_index(pd.PeriodIndex(d.data, freq="M")).valor.sort_index()
    return s[~s.index.duplicated(keep="last")].astype(float)


def _dessazonalizar(s: pd.Series) -> pd.Series:
    mm = s.rolling(13, center=True).apply(lambda x: (x[0] / 2 + x[1:-1].sum() + x[-1] / 2) / 12, raw=True)
    fator = (s - mm).groupby(s.index.month).mean()
    fator -= fator.mean()
    return s - fator.reindex(s.index.month).to_numpy()


def desemprego_emendado(sgs: pd.DataFrame, ate: pd.Timestamp) -> tuple[pd.Series, dict]:
    nova, velha = _mensal(sgs, PNADC, ate), _mensal(sgs, PME, ate)
    comum = nova.index.intersection(velha.index)
    dif = nova[comum] - velha[comum]
    s = pd.concat([_dessazonalizar(velha[velha.index < nova.index[0]].add(dif.mean())), _dessazonalizar(nova)])
    return s, {"serie": "desemprego", "antes": PME, "depois": PNADC, "emenda": str(nova.index[0]),
               "periodo_comum": f"{comum[0]} a {comum[-1]}", "deslocamento_pp": float(dif.mean()),
               "desvio_padrao_pp": float(dif.std()), "correlacao": float(nova[comum].corr(velha[comum]))}


def montar(sgs: pd.DataFrame, data_base) -> tuple[pd.DataFrame, list[dict]]:
    """(variáveis mensais até a data-base, emendas documentadas)."""
    ate = pd.Timestamp(data_base)
    m = lambda c: _mensal(sgs, c, ate)  # noqa: E731
    var12 = lambda s: 100 * np.log(s).diff(12)  # noqa: E731
    desemprego, emenda = desemprego_emendado(sgs, ate)
    selic, ipca = m(SELIC), m(IPCA12)
    d = pd.DataFrame({
        "atividade": var12(m(IBCBR)), "desemprego": desemprego,
        "selic_real": 100 * ((1 + selic / 100) / (1 + ipca / 100) - 1), "ipca": ipca, "cambio": var12(m(CAMBIO)),
        "icbr": var12(m(ICBR)), "imoveis": var12(m(IVGR)) - ipca, "spread": m(SPREAD_LONGO) - selic,
    })
    for nome, cod in [*SPREAD_MODALIDADE.items(), *SPREAD_PESSOA.items()]:
        d[f"spread_{nome}"] = m(cod) - selic
    d.index.name = "mes"
    return d[d.index <= pd.Period(ate, "M")], [emenda]
