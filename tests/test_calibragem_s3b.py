"""Sessão 3b, Parte 0: AA–H, quebra de 2025, teste condicional, variantes do índice e cenários completos."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from prismo.calibragem import cenarios, escala, macro, quebra, regimes, satelites
from prismo.calibragem.config import Escala, Quebra, Regimes, Satelites
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.estat import expit

MESES = pd.period_range("2012-03", periods=175, freq="M")


def _macro(rng, meses=MESES, rho=.9):
    def ar():
        x = np.zeros(len(meses))
        for t in range(1, len(x)):
            x[t] = rho * x[t - 1] + rng.normal()
        return x
    d = pd.DataFrame({v: ar() for v in macro.NUCLEO}, index=meses)
    d["spread_PF"], d["spread_PJ"] = ar(), ar()
    return d


# ------------------------------------------------------------------ AA–H
def test_mistura_conserva_media_e_ordena():
    massa, p, s = np.array([60., 40.]), np.array([.01, .05]), np.array([.8, 1.2])
    part = np.array([.4, .3, .2, .1])
    f = escala.fatiar_mistura(massa, p, s, part)
    assert (np.diff(f) > 0).all() and f @ part == pytest.approx(massa @ p / 100, rel=.01)
    assert np.allclose(escala.fatiar_mistura(massa, p, s * 0, np.array([.6, .4])), [.01, .05])


def test_mapa_aah_default_de_e_a_h_e_rolagem_no_d():
    meses = pd.period_range("2020-03", periods=8, freq="Q").asfreq("M")
    aah = pd.DataFrame([[.36, .30, .17, .08, .03, .015, .01, .005, .03]] * 8, index=meses, columns=escala.RATINGS)
    cel = pd.DataFrame([{"celula": c, "mes": m, "carteira_ativa": 100., "carteira_inadimplida": 4., "pd_anual": p}
                        for m in meses for c, p in (("PF|X", .06), ("PJ|C|Grande", .01))])
    esc = pd.DataFrame({"nivel": [f"P{i:02d}" for i in range(1, 21)], "pd_12m": np.geomspace(3e-4, .18, 20)})
    m, _ = escala.mapear_aah(aah, cel, esc, {"PJ|C|Grande": 1.2}, Escala(), (.3, .05, 100))
    m = m.set_index("aah")
    assert (m.loc[["E", "F", "G", "H"], "nivel"] == "D").all() and (m.loc[["E", "F", "G", "H"], "pd_implicita"] == 1).all()
    assert m.pd_implicita["D"] == .3 and (np.diff(m.pd_implicita[["AA", "A", "B", "C"]]) > 0).all()
    assert ((m.ic_inf <= m.pd_implicita) & (m.pd_implicita <= m.ic_sup)).all()


def test_rolagem_recupera_fluxo_sobre_estoque():
    meses = pd.period_range("2015-01", periods=40, freq="M")
    e = pd.concat([pd.DataFrame({"mes": meses, "tipo_pessoa": p, "carteira_inadimplida": 100 + 2. * np.arange(40),
                                 "vencido_15_90_piso": 20.}) for p in ("PF", "PJ")])
    r = escala.rolagem(e, {"PF": 9, "PJ": 12}).set_index(["carteira", "metodo"]).rolagem
    assert r["sistema", "líquido, não negativo"] == pytest.approx(.3) and r["PF", "bruto de saídas"] == 1


# ------------------------------------------------------------------ quebra de 2025
def _estoque(m, salto, rng, celula="PF|X"):
    y = -5 + .15 * m.desemprego + rng.normal(0, .05, len(m)) + salto * (m.index >= pd.Period("2025-01", "M"))
    return pd.DataFrame({"celula": celula, "mes": m.index, "pd_mensal": expit(y.to_numpy())})


def test_quebra_recupera_o_salto_e_nao_inventa():
    rng = np.random.default_rng(2)
    m = _macro(rng)
    est = pd.concat([_estoque(m, .4, rng), _estoque(m, 0., rng, "PF|Y"), _estoque(m, .2, rng, "PF|TOTAL")])
    t = quebra.testar(est, m, Quebra(), Satelites()).set_index("celula")
    assert t.significativa["PF|X"] and t.delta_logit["PF|X"] == pytest.approx(.4, abs=.05)
    assert abs(t.delta_logit["PF|Y"]) < .06 and t.salto_pp["PF|X"] > 0
    assert t.salto_local_logit["PF|X"] == pytest.approx(.4, abs=.4)


def test_correcao_da_quebra_refaz_agregados():
    from prismo.calibragem import taxas_default as td
    meses = pd.period_range("2024-11", periods=4, freq="M")
    s = pd.concat([pd.DataFrame({"tipo_pessoa": "PF", "celula": c, "mes": meses, "carteira_ativa": a, "carteira_inadimplida": i,
                                 "n_operacoes": 1., "taxa": i / a}) for c, a, i in (("PF|X", 100., 5.), ("PF|Y", 100., 3.),
                                                                                     ("PF|TOTAL", 200., 8.))], ignore_index=True)
    q = pd.DataFrame({"celula": ["PF|X", "PF|Y"], "significativa": [True, False], "delta_logit": [.5, .5]})
    r = td.aplicar_quebra(s, q, s.taxa / 12, "2025-01").set_index(["celula", "mes"]).carteira_inadimplida.unstack()
    antes, depois = meses[1], meses[2]
    assert r.loc["PF|X", antes] == 5 and r.loc["PF|X", depois] < 5 * .65 and r.loc["PF|Y", depois] == 3
    assert np.allclose(r.loc["PF|TOTAL"], r.loc["PF|X"] + r.loc["PF|Y"])


# ------------------------------------------------------------------ teste condicional
def test_condicional_usa_so_o_treino_e_acerta_modelo_verdadeiro():
    rng = np.random.default_rng(6)
    m = _macro(rng)
    est = _estoque(m, 0., rng).assign(carteira_ativa=1.)
    a, _ = satelites.teste_condicional(Satelites(), est, m)
    outro = est.assign(pd_mensal=np.where(est.mes > pd.Period("2019-12", "M"), .5, est.pd_mensal))
    b, _ = satelites.teste_condicional(Satelites(), outro, m)
    assert np.allclose(a.pd_prevista, b.pd_prevista)            # nada depois do corte entra na estimação
    f = a.set_index("janela").loc["2020-2021"]
    assert abs(f.erro_medio_pp) < .3 and f.cobertura_95 > .8


# ------------------------------------------------------------------ variantes e cenários
@pytest.fixture(scope="module")
def estimado():
    m = _macro(np.random.default_rng(8), pd.period_range("2004-01", periods=273, freq="M"))
    return m, regimes.estimar(Regimes(variaveis_indice=["atividade", "desemprego", "cambio"]), m, 42)


def test_variante_gravada_e_recarregada(estimado):
    _, e = estimado
    c = ConjuntoParametros(date(2026, 9, 30), 42)
    t = regimes.tabelas_variantes({"a": e}, {"a": regimes.registrar(c, "regimes", e)}, "a")
    var, P, prob = regimes.carregar_variante(t, "a")
    assert np.allclose(var.A, e["var"].A) and np.allclose(var.c, e["var"].c) and np.allclose(var.S, e["var"].S)
    assert np.allclose(P, e["m"].P) and np.allclose(prob, e["m"].suavizadas) and np.allclose(var.A_media, e["var"].A_media)
    with pytest.raises(KeyError):
        regimes.carregar_variante(t, "inexistente")


def test_cenario_completo_e_a_esperanca_condicional(estimado):
    """Com só o último mês faltando em uma variável, vale a regressão usual da normal condicional."""
    m, e = estimado
    var, r = e["var"], len(e["m"].nomes) - 1
    h = m[var.variaveis].to_numpy()[-var.p:]
    Y = np.random.default_rng(0).normal(size=(3, 8))
    k, fixas = 6, [0, 1, 2, 3, 4, 5, 7]
    falta = Y.copy()
    falta[2, k] = np.nan
    Z, dp = cenarios.completar(var, r, h, falta)
    hist = np.vstack([h, Y])
    lag = np.concatenate([hist[len(h) + 2 - l] for l in range(1, var.p + 1)])
    mu, S = var.c[r] + var.A[r] @ lag, var.S[r]
    w = np.linalg.solve(S[np.ix_(fixas, fixas)], S[fixas, k])
    assert Z[2, k] == pytest.approx(mu[k] + w @ (Y[2, fixas] - mu[fixas]), abs=1e-6)
    assert dp[2, k] == pytest.approx(np.sqrt(S[k, k] - w @ S[fixas, k]), rel=1e-4)
    assert np.allclose(np.delete(Z.ravel(), 2 * 8 + k), np.delete(Y.ravel(), 2 * 8 + k))
