"""Motor (sessão 4a): peças, com dados sintéticos."""
import numpy as np
import pandas as pd
import pytest
from scipy.special import ndtr, ndtri

from prismo.motor import inclinacao, migracao, nucleo, perdas, preparacao, simulacao

NIV = pd.DataFrame({"nivel": [f"P{i:02d}" for i in range(1, 21)] + ["D"], "pd_12m": [*np.geomspace(.0003, .18, 20), 1.]})


def test_normal_do_nucleo():
    x, p = np.linspace(-8, 8, 201), np.r_[1e-9, np.linspace(1e-6, 1 - 1e-6, 301)]
    assert np.allclose([nucleo.cdf(v) for v in x], ndtr(x), atol=1e-12)
    assert np.allclose([nucleo.ppf(v) for v in p], ndtri(p), rtol=1e-7, atol=1e-7)


def test_cronograma_por_tipo():
    B = preparacao.cronograma([100.] * 4, [.12] * 4, [24] * 4, ["PRICE", "SAC", "BULLET", "ROTATIVO"], 30)
    assert np.allclose(B[:, 0], 100) and (B[:, 24:] == 0).all() and (np.diff(B, axis=1) <= 1e-9).all()
    r = 1.12 ** (1 / 12)
    pmt = B[0, :24] * r - B[0, 1:25]
    assert np.allclose(pmt, pmt[0]) and np.allclose(np.diff(B[1, :25]), -100 / 24) and (B[2:, :24] == 100).all()


def test_migracao_neutra_e_limiares():
    rng, linhas = np.random.default_rng(0), []
    for c in range(60):
        x = rng.normal(-4.5, 1)
        for t in pd.date_range("2015-03-31", periods=24, freq="Q"):
            x = -4.5 + .9 * (x + 4.5) + rng.normal(0, .3)
            linhas.append((c, t, np.exp(x), True))
    e = pd.DataFrame(linhas, columns=["cnpj_raiz", "data", "edf", "usar"])
    M = migracao.matriz_base(e, NIV, 1.5)
    assert np.allclose(M.sum(axis=1), 1) and (M >= 0).all()
    C, p = migracao.limiares(M), NIV.pd_12m.to_numpy()[:20]
    N = migracao.neutralizar(C, p)
    Q = -np.diff(np.column_stack([np.ones(20), ndtr(N), np.zeros(20)]), axis=1)
    assert np.allclose((Q @ p)[1:19], p[1:19], rtol=1e-6) and Q[19, 19] == pytest.approx(1)
    S = np.zeros((2, 20, 20))
    nucleo.matrizes(N, np.array([0., 0.]), np.array([[0., 1.], [-.8, 1.1]]), S)      # sem choque: a própria matriz; fator ruim: PD esperada maior
    assert np.allclose(S[0], Q, atol=1e-9) and np.allclose(S.sum(axis=2), 1) and ((S[1] @ p)[1:19] > p[1:19]).all()


def test_medidas_e_referencia_de_vasicek():
    z = ndtri((np.arange(200000) + .5) / 200000)
    m = perdas.medidas(z, .99)
    assert m["var"] == pytest.approx(ndtri(.99), abs=1e-3) and m["es"] == pytest.approx(2.6652, abs=5e-3) and m["capital"] == pytest.approx(m["var"] - m["perda_esperada"])
    assert m["var_ic_inf"] < m["var"] < m["var_ic_sup"]
    x = ndtr((ndtri(.02) - np.sqrt(.15) * z) / np.sqrt(.85))
    assert x.mean() == pytest.approx(.02, rel=1e-3) and np.quantile(x, .999) == pytest.approx(perdas.quantil_vasicek(.02, .15, .999), rel=1e-2)


def test_sobol_reprodutivel_e_uniforme():
    a, b, c = (simulacao.sobol(1024, 50, s) for s in (1, 1, 2))
    assert np.array_equal(a, b) and not np.array_equal(a, c) and np.allclose(a.mean(axis=0), .5, atol=.01)


def test_pd_do_ano():
    a, f = simulacao.pd_do_ano(np.full((3, 2, 24), np.log(.01 / .99)), 2)
    assert a.shape == (3, 2, 2) and np.allclose(a, 1 - .99 ** 12) and np.allclose(f, a)


def test_visao_de_mercado_preserva_media_e_ordem():
    rng = np.random.default_rng(0)
    q, w, c = np.exp(rng.normal(-4, 1, 300)), rng.lognormal(0, 1, 300), np.repeat(["a", "b", "c"], 100)
    alvo = np.repeat([.02, .1, .4], 100)
    d = preparacao._nivel_mercado(q, alvo, w, c)
    p = 1 / (1 + np.exp(-(np.log(alvo / (1 - alvo)) + d)))
    for k in "abc":
        i = c == k
        assert np.average(p[i], weights=w[i]) == pytest.approx(alvo[i][0], rel=1e-8) and (np.argsort(p[i]) == np.argsort(q[i])).all()


def test_perda_economica_liquida_e_abertura_contabil():
    s = np.zeros((4, 2, nucleo.N_S))
    P = perdas.POS
    s[:, :, P["economica_media"]], s[:, :, P["estoque_economica"]] = 10., 50.
    s[:, :, P["contabil_media"]] = [[20., 30.]] * 4
    s[:, 1, P["baixas"]], s[:, :, P["estoque_baixas"]] = 12., 5.
    r = simulacao.Resultado(s, np.zeros((4, 1, 2)), 3., np.zeros((4, 2)), np.zeros((4, 1, 2)), True, provisao_estoque=70., saldo_estoque=100.)
    d = perdas.distribuicao(r)
    assert np.allclose(d.economica, 10 + 50 - 70) and np.allclose(d.despesa_provisao + d.baixas, d.contabil)
    e = perdas.estoque_inadimplido(r)
    assert e["perda_liquida"] == pytest.approx(-20) and e["saldo"] == 100
    t = perdas.contabil_por_ano(d).query("cenarios == 'média'").set_index("ano")
    assert np.allclose(t.contabil, [17, 10]) and np.allclose(t.baixas, [5, 12]) and np.allclose(t.despesa_provisao, [12, -2])


def _sortear(p, gama, preserva, ent, n=40000):
    """Mês do default de um grupo de duas operações, n repetições como n grupos."""
    import numba as nb

    @nb.njit
    def semear():
        np.random.seed(1)
    semear()
    ordem, ini = np.arange(2 * n), np.arange(0, 2 * n + 1, 2)
    mes = np.full(2 * n, -1)
    nucleo._defaults_dos_grupos(ordem, ini, ent, np.tile(p, n), np.ones(2 * n), np.ones((2 * n, 1)), 0, gama, preserva, mes)
    return mes.reshape(n, 2)


def test_grupos_default_conjunto_e_arrasto():
    from scipy.stats import multivariate_normal
    n, p = 40000, np.array([.05, .05])
    op, cli = np.arange(2 * n), np.repeat(np.arange(n), 2)
    m = _sortear(p, .8, True, op)                                     # sem arrasto: marginal e conjunta da normal bivariada
    d, k = m >= 0, ndtri(.05)
    conj_ = multivariate_normal([0, 0], [[1, .8], [.8, 1]]).cdf([k, k])
    assert np.allclose(d.mean(axis=0), .05, atol=.004) and d.all(axis=1).mean() == pytest.approx(conj_, abs=.004)
    assert _sortear(p, 0., True, op).__ge__(0).all(axis=1).mean() == pytest.approx(.0025, abs=.001)
    h = np.bincount(m[m >= 0], minlength=12) / d.sum()                # hazard constante dentro do ano
    assert np.allclose(h, .95 ** (np.arange(12) / 12) * (1 - .95 ** (1 / 12)) / .05, atol=.02)
    a = _sortear(np.array([.02, .08]), .8, True, cli)                 # arrasto: juntos, no mesmo mês, com a PD média
    assert (a[:, 0] == a[:, 1]).all() and (a[:, 0] >= 0).mean() == pytest.approx(.05, abs=.004)
    s = _sortear(p, .8, False, cli)                                   # somado: união dos defaults
    assert (s[:, 0] == s[:, 1]).all() and (s[:, 0] >= 0).mean() == pytest.approx(.10 - conj_, abs=.005)


def test_indice_de_grupos():
    from prismo.motor.config import MotorConfig
    o = pd.DataFrame({"grupo_economico": ["a", "b", "a", "c", "c", "a"], "cliente": ["1", "2", "3", "4", "4", "1"], "estagio": [1, 1, 2, 1, 3, 1]})
    ordem, ini, ent = simulacao.indice_grupos(o, MotorConfig())
    assert sorted(ordem) == [0, 2, 5] and list(ini) == [0, 3] and ent[0] == ent[5] != ent[2]      # c só tem uma operação viva
    assert len(simulacao.indice_grupos(o, MotorConfig(ligar_grupos=False))[0]) == 0


def test_fatores_setoriais_reducao_e_persistencia():
    E = np.random.default_rng(0).standard_normal((200000, 3, 2))
    R = np.full((3, 3), .6) + .4 * np.eye(3)
    N = simulacao.fatores_setoriais(E, R, np.full(3, .3), np.array([[1., .25]] * 3))
    assert np.allclose(N.var(axis=0), 1, atol=.02)
    c0, c1 = np.corrcoef(N[..., 0].T), np.corrcoef(N[..., 1].T)
    assert c0[0, 1] == pytest.approx(.6, abs=.01) and c1[0, 1] == pytest.approx(.09 * .6 + .91 * .25 * .6, abs=.01)
    assert np.corrcoef(N[:, 0, 0], N[:, 0, 1])[0, 1] == pytest.approx(.3, abs=.01)


def test_ponto_de_sela_reproduz_a_distribuicao_exata():
    """Quantis da soma de defaults independentes de tamanhos diferentes contra a convolução; a normal erra na cauda."""
    rng = np.random.default_rng(0)
    x, p = np.rint(np.exp(rng.normal(2, 1, 300)).clip(1, 400)), rng.uniform(.005, .2, 300)
    f = np.zeros(int(x.sum()) + 1)
    f[0] = 1
    for a, b in zip(p, x.astype(int)):
        g = f * (1 - a)
        g[b:] += a * f[:-b]
        f = g
    F, m, s = np.cumsum(f), p @ x, np.sqrt((p * (1 - p)) @ x ** 2)
    for e in (-2.5, -1., 0., 1., 2., 3.09, 3.7):
        exato = np.searchsorted(F, ndtr(e))
        assert m + s * nucleo.choque_sela(p.copy(), x.copy(), len(x), e) == pytest.approx(exato, rel=.006, abs=1.5)
    assert abs(m + s * 3.09 - np.searchsorted(F, ndtr(3.09))) > .05 * np.searchsorted(F, ndtr(3.09))
    assert nucleo.choque_sela(np.zeros(3), np.ones(3), 0, 1.7) == 1.7                       # carteira toda sorteada: nada granular


def test_medidas_ponderadas_e_inclinacao():
    x = np.random.default_rng(3).normal(size=10000)
    w = np.where(np.arange(10000) % 2 == 0, 1 + 1e-9, 1.)                                   # pesos quase iguais = estatística de ordem
    a, b = perdas.medidas(x, .999), perdas.medidas(x, .999, w)
    assert all(a[k] == pytest.approx(b[k], rel=1e-6, abs=1e-6) for k in ("perda_esperada", "var", "es", "capital"))
    # soma de 20 normais: mistura com 25% sem inclinação e deslocamento até o quantil de 99,9%
    d, n = np.full(20, 3.09 / np.sqrt(20)), 4000
    inc, rng, var = inclinacao.Inclinacao.mistura(.25, [d]), np.random.default_rng(1), []
    assert inc.tamanhos(n).tolist() == [1000, 3000]
    for _ in range(20):
        xi, _, w = inc.aplicar(rng.normal(size=(n, 20)), np.zeros((n, 0, 1)), None, None, np.repeat([0, 1], inc.tamanhos(n)))
        assert w.mean() == pytest.approx(1) and w.max() < 4.4
        y = xi.sum(axis=1) / np.sqrt(20)
        m, e = perdas.medidas(y, .999, w), perdas.erros(y, .999, w, np.repeat([0, 1], inc.tamanhos(n)), 100)
        var.append((m["var"], e["ep_var"], m["perda_esperada"]))
    v = np.array(var)
    assert v[:, 0].mean() == pytest.approx(ndtri(.999), abs=.03) and v[:, 2].mean() == pytest.approx(0, abs=.02)
    assert .5 < v[:, 1].mean() / v[:, 0].std(ddof=1) < 1.8                                   # o bootstrap mede a dispersão entre sementes
    simples = perdas.erros(rng.normal(size=n), .999, reamostragens=200)["ep_var"]
    assert v[:, 1].mean() < simples / 2


def test_gradiente_do_macro_por_caminho_de_regimes():
    """O índice Σ c_m·Y_m é linear nos choques, dado o caminho: gradiente contra diferenças finitas, e a perda esperada com os pesos bate com a simples."""
    from types import SimpleNamespace
    from prismo.calibragem import regimes
    rng, K, T = np.random.default_rng(5), 3, 15
    S = np.stack([np.eye(K) + .3, 4 * (np.eye(K) + .1)])
    var = SimpleNamespace(variaveis=["a", "b", "c"], p=2, c=rng.normal(size=(2, K)), S=S, A=np.stack([np.hstack([.6 * np.eye(K), .1 * np.eye(K)]), np.hstack([.8 * np.eye(K) + .05, 0 * np.eye(K)])]))
    P, p0, n = np.array([[.8, .2], [.3, .7]]), np.array([.5, .5]), 6
    u, z, c, h = rng.random((n, T + 1)), rng.normal(size=(n, T, K)), rng.normal(size=(T, K)), np.zeros((n, 2, K))
    f = lambda q: np.einsum("nmk,mk->n", regimes.simular(var, P, h, np.broadcast_to(p0, (n, 2)), T, None, (u, q))[0], c)  # noqa: E731
    reg = regimes.caminho(P, np.broadcast_to(p0, (n, 2)), u)
    assert np.array_equal(reg, regimes.simular(var, P, h, np.broadcast_to(p0, (n, 2)), T, None, (u, z))[1])
    g, d = inclinacao.gradiente(var, reg, c), rng.normal(size=(n, T, K))
    assert np.allclose(f(z + d) - f(z), (g * d).sum(axis=(1, 2)))
    n, inc = 20000, inclinacao.Inclinacao.mistura(.25, [np.full(4, .5)], [.3 * c / np.abs(c).max()])
    u, z, e = rng.random((n, T + 1)), rng.normal(size=(n, T, K)), rng.normal(size=(n, 4))
    reg, h = regimes.caminho(P, np.broadcast_to(p0, (n, 2)), u), np.zeros((n, 2, K))
    e2, z2, w = inc.aplicar(e, z, reg, var, np.repeat([0, 1], inc.tamanhos(n)))
    y = lambda q: regimes.simular(var, P, h, np.broadcast_to(p0, (n, 2)), T, None, (u, q))[0][:, -1, 0]  # noqa: E731
    assert w.max() < 4.5 and np.average(y(z2), weights=w) == pytest.approx(y(z).mean(), abs=.2) and np.average(e2, axis=0, weights=w) == pytest.approx(0, abs=.05)


def test_problematico_nao_inadimplido_na_config():
    from prismo.motor.config import MotorConfig
    assert MotorConfig().estoque_problematico == "piso_atual"                               # adotada na 4d


def test_taxa_real_volta_a_media_depois_do_horizonte():
    """Sem macro novo, o fator de desconto depois do último mês segue m + (r - m)·φ^k; com ultimo_mes, repete a taxa."""
    from types import SimpleNamespace
    m = pd.DataFrame({"mes": [str(p) for p in pd.period_range("2010-01", periods=120, freq="M")], "selic_real": 5 + 3 * np.sin(np.arange(120) / 12)})
    c = SimpleNamespace(tabelas={"macro_mensal": m})
    media, phi = simulacao.reversao_taxa_real(c)
    assert media == pytest.approx(m.selic_real.mean() / 100) and phi == pytest.approx(m.selic_real.autocorr(12) ** (1 / 12))
    assert simulacao.reversao_taxa_real(c, 24)[1] ** 24 == pytest.approx(.5)


def test_medidas_por_ano():
    d = pd.DataFrame({"horizonte_anos": np.repeat([1, 2], 500), "peso": 1., "estrato": 0, **{k: np.r_[np.arange(500.), 2 * np.arange(500.)] for k in perdas.MEDIDAS}})
    t = perdas.tabela_medidas(d, [.99], {}).set_index(["horizonte_anos", "perda"])
    assert t.loc[(2, "economica"), "var_anual"] == pytest.approx(t.loc[(1, "economica"), "var"]) and (t.perda_esperada_anual * t.index.get_level_values(0) == t.perda_esperada).all()
