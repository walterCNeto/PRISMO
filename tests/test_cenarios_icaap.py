import numpy as np
import pandas as pd
import pytest

from prismo.calibragem import macro
from prismo.coleta import cenarios_icaap as ci


def entradas():
    meses = pd.period_range("2022-01", "2026-10", freq="M")
    hist = pd.DataFrame({v: 1.0 for v in macro.NUCLEO}, index=meses)
    niveis = {"selic": pd.Series(10.0, index=meses), "cambio": pd.Series(5.0, index=meses),
              "icbr": pd.Series(400.0, index=meses)}
    linhas = []
    for ind, base, estresse in [("pib_real_aa", 2.0, -3.0), ("desemprego", 6.0, 11.0), ("ipca", 4.0, 8.0),
                                ("selic_meta", 10.0, 16.0), ("ptax", 5.0, 9.0), ("crb", 400.0, 400.0)]:
        linhas.append({"indicador": ind, **{f"{a}_base": base for a in (2027, 2028, 2029)},
                       **{f"{a}_estresse": estresse for a in (2027, 2028, 2029)}})
    return pd.DataFrame(linhas), hist, niveis


def test_trajetorias_nas_unidades_do_simulador():
    d = ci.trajetorias(*entradas())
    assert d.cenario.unique().tolist() == ["base", "estresse"]
    assert (d.mes.min(), d.mes.max()) == ("2026-11", "2029-12")
    e = d[d.cenario == "estresse"].set_index("mes")
    assert e.loc["2027-06", "atividade"] == pytest.approx(-3.0)
    assert e.loc["2027-12", "selic_real"] == pytest.approx(100 * (1.16 / 1.08 - 1))
    assert e.loc["2027-12", "cambio"] == pytest.approx(100 * np.log(9.0 / e_nivel_dez26()))
    assert (e.spread == 1.0).all() and e.origem_spread.eq("constante").all()
    assert d[d.cenario == "base"].icbr.abs().max() < 1e-9


def e_nivel_dez26():
    """Câmbio interpolado em 12/2026: 5 observado em 10/2026, 9 na âncora de 12/2027."""
    return 5.0 + 4.0 * 2 / 14
