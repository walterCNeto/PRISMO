"""Cenários, visões e sensibilidades (sessão 4d)."""
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from prismo.base import escala_rating
from prismo.calibragem.estat import expit, logit, pd_mensal
from prismo.motor import comparacoes, tornado


def test_escala_de_exemplo_tem_o_vies_em_toda_a_carteira():
    r = np.random.default_rng(0)
    n, e = 3000, escala_rating.escala_prismo()
    ops = pd.DataFrame({"estagio": np.where(r.random(n) < .1, 3, 1), "saldo": r.lognormal(0, 1, n), "pd_inicial": np.exp(r.uniform(np.log(.002), np.log(.3), n)), "pf": r.random(n) < .5})
    x, rating = comparacoes.exemplo(pd.DataFrame(index=range(n)), SimpleNamespace(ops=ops))
    q, v = rating.map(x.set_index("rating_interno").pd_12m), ops.estagio < 3
    assert not escala_rating.problemas(x) and (rating[~v] == "D").all() and x.observacao.str.startswith("EXEMPLO").all()
    for i in (v, v & ops.pf, v & ~ops.pf):
        assert np.average(q[i], weights=ops.saldo[i]) == pytest.approx(.8 * np.average(ops.pd_inicial[i], weights=ops.saldo[i]), rel=.02)
    assert np.average(q[v], weights=ops.saldo[v]) == pytest.approx(.8 * np.average(ops.pd_inicial[v], weights=ops.saldo[v]))


def _conj():
    lgd = {"garantias": {"IMOVEL": {"haircut": [.3, .2, .4], "workout": [18., 12., 30.], "residual": 0.}}, "recessao": {"venda_forcada": [.1, .05, .2]}, "sem_garantia": {"PF": [.75, .6, .9]}, "premio_desconto": [.03, 0., .06]}
    p = pd.DataFrame({"celula": ["PF|a", "PJ|b"], "tipo_pessoa": ["PF", "PJ"], "pd_12m": [.1, .05], "pd_residencia_6m": [.15, .2], "pd_residencia_18m": [.05, .01]})
    s = pd.DataFrame({"celula": ["PF|a", "PF|a", "PJ|b"], "variavel": ["constante", "ipca@1", "constante"], "coeficiente": [-4., .1, -5.]})
    return SimpleNamespace(tabelas={"pd_celula": p, "satelites_coeficientes": s}, config={"lgd": lgd, "ccf": {"maximo": [.9, .75, 1.]}})


def test_extremos_da_faixa_nao_alteram_o_original():
    c = _conj()
    a, b = tornado.garantias("haircut", tornado.MAX)(c), tornado.lgd_ccf("lgd.recessao", ["venda_forcada"], tornado.MIN)(c)
    assert a.config["lgd"]["garantias"]["IMOVEL"]["haircut"][0] == .4 and b.config["lgd"]["recessao"]["venda_forcada"][0] == .05
    assert c.config["lgd"]["garantias"]["IMOVEL"]["haircut"][0] == .3 and c.config["lgd"]["recessao"]["venda_forcada"][0] == .1


def test_permanencia_desloca_a_pd_e_o_satelite_so_da_pf():
    c = tornado.permanencia(6)(_conj())
    p, s = c.tabelas["pd_celula"].set_index("celula").pd_12m, c.tabelas["satelites_coeficientes"]
    assert p["PF|a"] == .15 and p["PJ|b"] == .05 and s.coeficiente[2] == -5 and s.coeficiente[1] == .1
    assert s.coeficiente[0] == pytest.approx(-4 + logit(pd_mensal(.15)) - logit(pd_mensal(.1))) and expit(s.coeficiente[0]) > expit(-4)
