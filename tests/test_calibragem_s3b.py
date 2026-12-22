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
    q = pd.DataFrame({"celula": ["PF|X", "PF|Y"], "significativa": [True, False], "correcao_logit": [.5, .5]})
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


# ------------------------------------------------------------------ correlação de ativos PJ
def _painel_fatores(rng, T=400, por_secao=(25, 25, 25), beta=.5, gama=(.4, .2, 0.), falta=.3):
    F, z, s = rng.standard_normal(T), [], []
    for k, (n, g) in enumerate(zip(por_secao, gama)):
        G = rng.standard_normal(T)
        b = np.clip(rng.normal(beta, .05, n), 0, .8)
        z.append(F[:, None] * b + G[:, None] * g + rng.standard_normal((T, n)) * np.sqrt(1 - b ** 2 - g ** 2))
        s += [k] * n
    Z = np.hstack(z)
    for i in range(Z.shape[1]):  # entrada e saída de companhias: ausência em bloco
        a = int(rng.integers(0, int(T * falta) + 1))
        Z[:a, i] = np.nan
    return Z, np.array(s), F


def test_modelo_de_fatores_recupera_cargas_e_correlacao():
    from prismo.calibragem import correlacao_pj as cp
    Z, s, F = _painel_fatores(np.random.default_rng(1))
    m = cp.ajustar_fatores(cp.padronizar(Z, np.ones(len(Z))), s)
    assert m.beta.mean() == pytest.approx(.5, abs=.04) and abs(np.corrcoef(m.fatores[:, 0], F)[0, 1]) > .9
    t = cp.correlacoes(m, np.array(list("ABC"))[s], ["A", "B", "C"], np.isfinite(Z).sum(axis=0), 1.0).set_index("secao")
    assert t.rho["A"] == pytest.approx(.25 + .16, abs=.05) and t.rho["B"] == pytest.approx(.25 + .04, abs=.05)
    assert t.rho["C"] == pytest.approx(.25, abs=.05)


def test_secao_pequena_encolhe_para_o_agregado():
    from prismo.calibragem import correlacao_pj as cp
    Z, s, _ = _painel_fatores(np.random.default_rng(2), por_secao=(25, 25, 2), gama=(.4, .4, .4))
    m = cp.ajustar_fatores(cp.padronizar(Z, np.ones(len(Z))), np.where(s == 2, -1, s))
    t = cp.correlacoes(m, np.array(list("ABI"))[s], ["A", "B"], np.isfinite(Z).sum(axis=0), 2000.).set_index("secao")
    assert not t.fator_proprio["I"] and t.peso_proprio["I"] < .4 < .7 < t.peso_proprio["A"]
    assert abs(t.rho["I"] - t.rho["agregado"]) <= abs(t.rho_bruto["I"] - t.rho["agregado"]) + 1e-12


def test_pesos_por_regime_separam_correlacoes():
    from prismo.calibragem import correlacao_pj as cp
    rng = np.random.default_rng(3)
    a, s, _ = _painel_fatores(rng, 300, beta=.3, gama=(0., 0., 0.), falta=0.)
    b, _, _ = _painel_fatores(rng, 300, beta=.7, gama=(0., 0., 0.), falta=0.)
    Z, w = np.vstack([a, b]), np.repeat([0., 1.], 300)
    rho = [np.mean(cp.ajustar_fatores(cp.padronizar(Z, p), s, p).beta) ** 2 for p in (1 - w, w)]
    assert rho[0] == pytest.approx(.09, abs=.03) and rho[1] == pytest.approx(.49, abs=.06)


def test_faixa_de_basileia():
    from prismo.calibragem.correlacao_pj import faixa_basileia
    assert np.allclose(faixa_basileia([0., 1.]), [.24, .12]) and (np.diff(faixa_basileia([.001, .01, .1])) < 0).all()


# ------------------------------------------------------------------ correlação pelo filme
def _filme(rho, pd_, anos, rng, n=1):
    """x mensal de Vasicek cuja janela de 12 meses se sobrepõe: média móvel de 12 choques."""
    e = rng.standard_normal((n, 12 * anos + 11))
    y = np.apply_along_axis(lambda v: np.convolve(v, np.ones(12), "valid"), 1, e) / np.sqrt(12)
    from scipy.stats import norm
    return (norm.ppf(pd_) + np.sqrt(rho) * y) / np.sqrt(1 - rho)


def test_vasicek_mle_recupera_parametros_e_cobre():
    from prismo.calibragem import correlacao_filme as cf
    rng = np.random.default_rng(11)
    longo = cf.vasicek_mle(_filme(.08, .03, 600, rng)[0])
    assert longo["rho"] == pytest.approx(.08, abs=.012) and longo["pd_longo_prazo"] == pytest.approx(.03, rel=.08)
    curtos = [cf.vasicek_mle(x) for x in _filme(.08, .03, 15, rng, 300)]
    assert np.mean([r["ic_inf"] <= .08 <= r["ic_sup"] for r in curtos]) > .88
    assert all(r["ic_inf"] <= r["rho"] <= r["ic_sup"] and 3 <= r["n_ef"] <= 15 for r in curtos)


def test_macro_mais_residual_reproduz_a_total(estimado):
    """Macro simulado pelo satélite + fator residual tem de devolver a correlação total usada para gerar os dados."""
    from prismo.calibragem import correlacao_filme as cf
    m, e = estimado
    rng = np.random.default_rng(12)
    coefs = pd.DataFrame([{"celula": "PF|X", "variavel": v, "defasagem": d, "coeficiente": b, "serie_macro": v, "origem": "próprio"}
                          for v, d, b in (("constante", 0, -5.), ("desemprego", 3, .12))])
    p = satelites.prever_pd(coefs, m, "PF|X").dropna()
    u = np.zeros(len(p))
    for t in range(1, len(u)):
        u[t] = .9 * u[t - 1] + rng.normal(0, .06 * np.sqrt(1 - .81))
    from scipy.stats import norm
    from prismo.calibragem.estat import pd_anual, pd_mensal
    est = pd.DataFrame({"celula": "PF|X", "mes": p.index, "pd_mensal": pd_mensal(norm.cdf(norm.ppf(pd_anual(p.to_numpy())) + u))})
    X, P = cf.residuos(est, coefs, m, 3e-4)
    assert np.allclose((X - P)["PF|X"], u, atol=1e-6)
    reg = {"var": e["var"], "modelo": e["m"], "pontes": regimes.pontes_spread(m)}
    sim = cf.simular_celulas(reg, m, coefs, X - P, 3e-4, 400, 1)["PF|X"]
    # cada trajetória faz o papel dos dados: o intervalo do MLE tem de cobrir a correlação total do modelo
    macro_, total = sim
    alvo = (macro_.var() + (X - P)["PF|X"].var(ddof=0)) / (1 + macro_.var() + (X - P)["PF|X"].var(ddof=0))
    mles = [cf.vasicek_mle(x) for x in total[:200]]
    assert np.mean([r["ic_inf"] <= np.median(cf.rho_de_trajetorias(total)) <= r["ic_sup"] for r in mles]) > .85
    assert total.var() / (1 + total.var()) == pytest.approx(alvo, rel=.1)
    assert np.median(cf.rho_de_trajetorias(macro_)) < np.median(cf.rho_de_trajetorias(total))


def test_correlacao_entre_celulas_encolhida_e_positiva():
    from prismo.calibragem import correlacao_filme as cf
    rng = np.random.default_rng(13)
    f = rng.standard_normal(170)
    u = pd.DataFrame({f"{p}|{i}": .6 * f + .8 * rng.standard_normal(170) for p in ("PF", "PJ") for i in range(6)})
    C, R, b = cf.correlacao_entre_celulas(u)
    assert np.linalg.eigvalsh(C).min() > 0 and np.allclose(np.diag(C), 1) and np.allclose(C, C.T)
    assert b.correlacao_media.between(.2, .5).all() and b.intensidade.between(0, 1).all()
    fora = ~np.eye(12, dtype=bool)
    assert C.to_numpy()[fora].std() < R.to_numpy()[fora].std()


# ------------------------------------------------------------------ LGD
def test_lgd_entre_0_e_1_e_monotona():
    from prismo.calibragem import lgd as L
    rng = np.random.default_rng(5)
    a = dict(cobertura=rng.uniform(0, 3, 3000), custo=rng.uniform(0, .3, 3000), fator_desconto=1 + rng.uniform(0, 1.5, 3000),
             indice=rng.uniform(.4, 1.6, 3000), depreciacao=rng.uniform(0, .3, 3000), meses_default=24, residual=.5, lgd_sem=.6)
    X = np.array([L.lgd(haircut=h, **a) for h in np.linspace(0, 1, 21)])
    assert (X >= 0).all() and (X <= 1).all() and (np.diff(X, axis=0) >= -1e-12).all() and X[-1].mean() > X[0].mean()
    assert (np.diff([L.lgd(c, .3, .05, 1.2) for c in np.linspace(0, 3, 30)]) <= 1e-12).all()
    assert L.lgd(1., 0., 0., 1.) == 0 and L.lgd(0., .3, 0., 1.2) == 1
    assert L.lgd(.5, .2, .06, 1.2) == pytest.approx(1 - .4 / 1.2 + .06 / 1.2)


def test_frye_jacobs_preserva_o_par_base_e_sobe_com_a_pd():
    from prismo.calibragem.lgd import frye_jacobs
    assert frye_jacobs(.45, .04, .04) == pytest.approx(.45)
    assert (np.diff(frye_jacobs(.45, .04, np.array([.02, .04, .08, .2]))) > 0).all()


def test_config_da_lgd_tem_faixas_coerentes():
    from prismo.calibragem.config import carregar
    from prismo.calibragem import lgd as L
    from prismo.coleta.comum import RAIZ
    c = carregar(RAIZ / "config" / "calibragem.yaml").lgd
    assert set(c.garantias) == set(L.REFERENCIA) == set(L.tg.VALOR_GARANTIA) and c.sem_garantia["Grande"][0] == .45
    for g in c.garantias.values():
        for f in (g.haircut, g.custo, g.workout, g.depreciacao):
            assert f[1] <= f[0] <= f[2]
    u = L._sortear([.3, .2, .6], np.linspace(0, 1, 5001))
    assert u.min() == pytest.approx(.2) and u.max() == pytest.approx(.6) and u.mean() == pytest.approx(1.1 / 3, abs=1e-3)


# ------------------------------------------------------------------ CCF
def test_ccf_entre_0_e_1_e_crescente():
    from prismo.calibragem import ccf
    r = np.array([.1, 1, 2, 5, 20, 1e4])
    for c0 in (0., .1, .4, 1.):
        X = np.array([ccf.ccf(c0, .9, s, r, .3, [0., .5, 1.]) for s in (1, 2, 3)])
        assert (X >= c0 - 1e-12).all() and (X <= 1).all() and (np.diff(X, axis=0) >= -1e-12).all() and (np.diff(X, axis=1) >= -1e-12).all()
        assert X[0, 0] == X[0, 1] == pytest.approx(c0) and X[2, 0] == pytest.approx(max(c0, .9))
    assert np.allclose(ccf.ead([100., 0.], [50., 10.], .4), [120., 4.])


# ------------------------------------------------------------------ validação da EDF
def test_auc_e_roc():
    from prismo.calibragem import validacao as v
    y = np.array([0, 0, 1, 1])
    assert v.auc([1, 2, 3, 4], y) == 1 and v.auc([4, 3, 2, 1], y) == 0 and v.auc([1, 1, 1, 1], y) == .5
    rng = np.random.default_rng(0)
    e, y = np.round(rng.normal(size=400), 1), rng.random(400) < .2
    r = v.curva_roc(e, y)
    assert np.trapz(r.verdadeiro_positivo, r.falso_positivo) == pytest.approx(v.auc(e, y))


def test_hosmer_lemeshow_aceita_calibrado_e_rejeita_o_dobro():
    from prismo.calibragem import validacao as v
    rng = np.random.default_rng(1)
    p = rng.uniform(.005, .1, 4000)
    y, g = rng.random(4000) < p, np.digitize(p, [.02, .04, .06, .08])
    assert v.hosmer_lemeshow(p, y, g, 0, 2000)["p_valor"] > .05 > v.hosmer_lemeshow(p / 2, y, g, 0, 2000)["p_valor"]
    assert v.clopper_pearson(0, 10)[0] == 0 and v.clopper_pearson(10, 10)[1] == 1


def test_amostra_estrita_separa_eventos_da_estimacao():
    from prismo.calibragem import validacao as v
    datas = pd.to_datetime(["2015-12-31", "2016-12-31", "2017-12-31", "2026-06-30"])
    edf = pd.DataFrame([{"data": d, "cnpj_raiz": c, "edf": .02} for d in datas for c in "abc"])
    ev = pd.DataFrame({"cnpj_raiz": ["a", "b"], "data": ["2016-05-01", "2017-05-01"], "rotulou_painel": [True, False]})
    d = v.montar(edf, ev, "2026-09-30").set_index(["cnpj_raiz", "ano"])
    assert d.contaminada["a", 2016] and not d.default_estrito["a", 2016]
    assert d.default_estrito["b", 2017] and not d.default["b", 2016]
    assert ("a", 2017) not in d.index and ("b", 2018) not in d.index and ("c", 2018) in d.index  # em default: fora da população


# ------------------------------------------------------------------ reprodutibilidade
def test_modulos_novos_sao_reprodutiveis_pela_semente(estimado):
    from prismo.calibragem import correlacao_pj as cp, lgd as L, validacao as v
    m, e = estimado
    reg = {"var": e["var"], "modelo": e["m"]}
    a, b, c = (L.trajetorias(reg, m, "crise", 30, 20, s) for s in (1, 1, 2))
    assert np.array_equal(a, b) and not np.array_equal(a, c)
    Z, s, _ = _painel_fatores(np.random.default_rng(4), 120, (8, 8, 8))
    arg = (Z, np.array(list("ABC"))[s], ["A", "B", "C"], [np.ones(120)], 100., [(np.full(24, .5), np.full(24, .3))], [20], 12)
    x, y, w = (cp._reamostrar(*arg, k)[0] for k in (1, 1, 2))
    assert x.equals(y) and not x.equals(w)
    esc, d = np.random.default_rng(0).normal(size=(60, 1)), np.arange(60) % 10 == 0
    assert np.array_equal(v.reamostrar_auc(esc, d, np.arange(60) // 3, 20, 5), v.reamostrar_auc(esc, d, np.arange(60) // 3, 20, 5))
