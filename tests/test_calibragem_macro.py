"""Calibragem: recuperação de parâmetros com dados sintéticos nos satélites, no Markov switching e no VAR."""
import numpy as np
import pandas as pd
import pytest

from prismo.calibragem import macro, regimes, satelites
from prismo.calibragem.config import Regimes, Satelites

MESES = pd.period_range("2004-01", periods=273, freq="M")


def _macro(rng, n=273):
    def ar(rho=.9):
        x = np.zeros(n)
        for t in range(1, n):
            x[t] = rho * x[t - 1] + rng.normal()
        return x
    d = pd.DataFrame({v: ar() for v in macro.NUCLEO}, index=MESES[:n])
    d["spread_PF"], d["spread_PJ"] = ar(), ar()
    return d


# ------------------------------------------------------------------ satélites
def test_satelite_recupera_coeficientes_e_defasagens():
    rng = np.random.default_rng(3)
    m = _macro(rng)
    y = (-5 + .15 * m.desemprego.shift(3) + .10 * m.selic_real.shift(6) + rng.normal(0, .08, len(m))).dropna()
    r = satelites.calibrar_celula("PF|Teste", y, m, Satelites())
    b = dict(zip(r["modelo"]["colunas"], r["modelo"]["coef"][1:]))
    assert r["diag"]["aceito"] and {"desemprego@3", "selic_real@6"} <= set(b)
    assert b["desemprego@3"] == pytest.approx(.15, abs=.02) and b["selic_real@6"] == pytest.approx(.10, abs=.02)
    assert r["diag"]["r2_fora"] > .7


def test_satelite_impoe_sinal_e_maximo_de_variaveis():
    rng = np.random.default_rng(4)
    m = _macro(rng)
    y = (-5 - .3 * m.desemprego - .3 * m.selic_real + .2 * m.ipca + .2 * m.cambio - .2 * m.atividade + .2 * m.icbr
         - .2 * m.imoveis + rng.normal(0, .1, len(m)))
    X, s = satelites.desenho(m, "PF|Teste", 12)
    d = X.join(y.rename("y")).dropna()
    r = satelites.ajustar(d.pop("y"), d, s, Satelites())
    v = [c.split("@")[0] for c in r["colunas"]]
    assert len(v) <= 4 and len(set(v)) == len(v)
    assert all(b * s[x] > 0 for b, x in zip(r["coef"][1:], v))


def test_satelite_ruido_puro_herda_do_agregado():
    from datetime import date

    from prismo.calibragem.conjunto import ConjuntoParametros
    rng = np.random.default_rng(5)
    m = _macro(rng)
    bom = 1 / (1 + np.exp(5 - .2 * m.desemprego))
    ruim = np.exp(rng.normal(-5, .5, len(m)))
    est = pd.concat([pd.DataFrame({"celula": c, "mes": m.index, "pd_mensal": np.asarray(v)})
                     for c, v in (("PF|TOTAL", bom * np.exp(rng.normal(0, .05, len(m)))), ("PF|X", ruim))])
    c = ConjuntoParametros(date(2026, 9, 30), 1)
    co = satelites.calibrar(Satelites(), est, m, c)
    x, t = co[co.celula == "PF|X"], co[co.celula == "PF|TOTAL"]
    assert (x.origem == "herdado de PF|TOTAL").all()
    assert np.allclose(x.coeficiente[1:], t.coeficiente[1:]) and x.coeficiente.iloc[0] != t.coeficiente.iloc[0]
    assert np.isfinite(c.parametros[["ic_inf", "ic_sup"]].to_numpy()).all()


# ------------------------------------------------------------------ Markov switching
P2 = np.array([[.97, .03], [.08, .92]])


def _cadeia(P, n, rng):
    s = np.zeros(n, dtype=int)
    for t in range(1, n):
        s[t] = rng.choice(len(P), p=P[s[t - 1]])
    return s


def test_markov_recupera_parametros_e_e_reprodutivel():
    rng = np.random.default_rng(7)
    s = _cadeia(P2, 900, rng)
    y = pd.Series(np.where(s == 1, 3 + .8 * rng.standard_normal(900), -.5 + .5 * rng.standard_normal(900)),
                  index=pd.period_range("1950-01", periods=900, freq="M"))
    m = regimes.ajustar_markov(y, 2, 42, buscas=5)
    assert m.mu == pytest.approx([-.5, 3], abs=.15) and m.sigma == pytest.approx([.5, .8], abs=.1)
    assert np.abs(m.P - P2).max() < .04 and np.allclose(m.P.sum(axis=1), 1)
    assert ((m.suavizadas["crise"] > .5) == (s == 1)).mean() > .97
    assert np.isfinite([*m.ep_mu, *m.ep_sigma]).all()
    np.random.seed(999)  # o estado global não interfere
    m2 = regimes.ajustar_markov(y, 2, 42, buscas=5)
    assert np.array_equal(m.P, m2.P) and np.array_equal(m.mu, m2.mu)


# ------------------------------------------------------------------ VAR e simulador
@pytest.fixture(scope="module")
def var_sintetico():
    rng = np.random.default_rng(11)
    n = 2500
    s = _cadeia(P2, n, rng)
    A = np.array([[[.6, .1], [0, .5]], [[.8, 0], [.2, .4]]])
    c = np.array([[1., 0.], [-1., 1.]])
    Y = np.zeros((n, 2))
    for t in range(1, n):
        Y[t] = c[s[t]] + A[s[t]] @ Y[t - 1] + (.5 + s[t]) * rng.standard_normal(2)
    ix = pd.period_range("1800-01", periods=n, freq="M")
    prob = pd.DataFrame({"normal": 1. - s, "crise": s * 1.}, index=ix)
    v = regimes.ajustar_var(pd.DataFrame(Y, columns=["atividade", "ipca"], index=ix), prob, Regimes(encolhimento_var=0))
    return v, A, c, Y


def test_var_recupera_coeficientes_por_regime(var_sintetico):
    v, A, c, _ = var_sintetico
    assert v.p == 1 and np.abs(v.A - A).max() < .1 and np.abs(v.c - c).max() < .25
    assert np.sqrt(v.S[0, 0, 0]) == pytest.approx(.5, abs=.05) and np.sqrt(v.S[1, 0, 0]) == pytest.approx(1.5, abs=.1)


def test_simulador_reprodutivel_e_cobre_a_historia(var_sintetico):
    v, _, _, Y = var_sintetico
    h, p0 = np.broadcast_to(Y[-1:], (4000, 1, 2)), np.broadcast_to([1., 0.], (4000, 2))
    sim = lambda k: regimes.simular(v, P2, h, p0, 60, np.random.default_rng(k))  # noqa: E731
    a, s = sim(1)
    assert np.array_equal(a, sim(1)[0]) and not np.array_equal(a, sim(2)[0])
    assert (s[:, -1] == 1).mean() == pytest.approx(3 / 11, abs=.03)  # distribuição estacionária
    lo, hi = np.quantile(a[:, -1], [.05, .95], axis=0)
    assert np.allclose(((Y > lo) & (Y < hi)).mean(axis=0), .9, atol=.05)


def test_ancora_focus_acerta_alvos_e_decai(var_sintetico):
    v, _, _, Y = var_sintetico
    a, _ = regimes.simular(v, P2, np.broadcast_to(Y[-1:], (500, 1, 2)), np.broadcast_to([1., 0.], (500, 2)), 60,
                           np.random.default_rng(1))
    base = pd.Period("2026-09", "M")
    alvos = pd.DataFrame({"mes": [base + 3, base + 15], "variavel": "ipca", "alvo": [5., 4.]})
    b, d = regimes.ancorar(a, v, alvos, base)
    assert b[:, 2, 1].mean() == pytest.approx(5) and b[:, 14, 1].mean() == pytest.approx(4)
    assert np.array_equal(b[:, :, 0], a[:, :, 0]) and abs(d[59, 1]) < abs(d[14, 1])
    assert np.allclose(b.std(axis=0), a.std(axis=0))  # só a média muda


def test_raio_limitado():
    A = np.array([[1.1, 0, .1, 0], [0, .5, 0, 0]])
    assert regimes.raio(regimes._limitar(A, .985)) == pytest.approx(.985)


def test_emenda_do_desemprego_sem_degrau():
    ate = pd.Timestamp("2016-12-31")
    nova, velha = pd.date_range("2012-03-01", "2016-12-01", freq="MS"), pd.date_range("2003-01-01", "2016-02-01", freq="MS")
    sgs = pd.concat([pd.DataFrame({"codigo": macro.PNADC, "data": nova, "valor": 8.}),
                     pd.DataFrame({"codigo": macro.PME, "data": velha, "valor": 6.})])
    s, e = macro.desemprego_emendado(sgs, ate)
    assert e["deslocamento_pp"] == pytest.approx(2) and np.allclose(s.dropna(), 8)
