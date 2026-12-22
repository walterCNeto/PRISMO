"""Régua ASRF: fórmula de Basileia."""
import numpy as np
import pytest

from prismo.benchmarks import asrf


def test_correlacao_e_prazo():
    assert asrf.correlacao_corporativa(1e-9, 50) == pytest.approx(.24, abs=1e-6) and asrf.correlacao_corporativa(1., 50) == pytest.approx(.12, abs=1e-6)
    assert asrf.correlacao_corporativa(.01, 50) - asrf.correlacao_corporativa(.01, 5) == pytest.approx(.04)
    assert asrf.ajuste_prazo(.01, 1.) == pytest.approx(1.) and asrf.ajuste_prazo(.01, 5) > asrf.ajuste_prazo(.01, 2.5) > 1


def test_capital_conhecido():
    # corporativo, PD 1%, LGD 45%, M 2,5: RWA de 92,32% na tabela de Basileia II (12,5 x 1,06 x K)
    k = asrf.capital(.01, .45, asrf.correlacao_corporativa(.01, 50), ajuste=asrf.ajuste_prazo(.01, 2.5))
    assert 12.5 * k * 100 == pytest.approx(92.32, abs=.01)
    assert asrf.capital(.03, .45, .092) == pytest.approx(.059, abs=.001)      # o exemplo do diagnóstico da 4b
    assert (np.diff(asrf.capital(.02, .5, np.array([.01, .05, .1, .2]))) > 0).all()
