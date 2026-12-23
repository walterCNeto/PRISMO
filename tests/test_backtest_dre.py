"""Backtest contra a DRE (4c): junção com a despesa publicada e medidas de erro."""
import numpy as np
import pandas as pd
import pytest

from prismo.benchmarks import backtest_dre as B
from prismo.coleta import ifdata


def _serie():
    q = ifdata.trimestres(202303, 202412)
    return pd.DataFrame({"anomes": q, "despesa": 1e6 * np.arange(1, 9), "despesa_ampla": 2e6 * np.arange(1, 9), "carteira_total": 1e9})


def test_comparar_junta_os_trimestres_anteriores_e_seguintes():
    d = B.comparar(pd.DataFrame({"anomes": [202312, 202412], "contabil": [20e6, 30e6], "saldo": [1e9, 1e9]}), _serie())
    assert d.dre_anteriores.tolist() == [10e6, 26e6] and d.dre_seguintes[0] == 26e6 and np.isnan(d.dre_seguintes[1])
    assert d.motor_pct.tolist() == pytest.approx([2., 3.]) and d.dre_seguintes_pct[0] == pytest.approx(2.6)
    assert d.erro_seguintes[0] == pytest.approx(-.6) and d.erro_anteriores_mi.tolist() == pytest.approx([10., 4.])     # carteiras iguais dos dois lados
    assert d.dre_anteriores_ampla[0] == 20e6
    r = B.resumo(d).set_index(["comparacao", "periodo"])
    assert r.loc[("seguintes", "toda a série"), "datas"] == 1 and r.loc[("anteriores", "toda a série"), "erro_medio"] == pytest.approx(.7)
    assert r.loc[("seguintes", "toda a série"), "erro_absoluto"] == pytest.approx(.6)
