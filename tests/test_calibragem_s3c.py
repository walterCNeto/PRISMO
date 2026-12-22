"""Sessão 3c: índice de crédito, fator residual pela cobertura e LGD de recessão, com dados sintéticos."""
import numpy as np
import pandas as pd
import pytest

from prismo.calibragem import indice_credito as ic
from prismo.calibragem import macro, regimes
from prismo.calibragem.config import Regimes

MESES = pd.period_range("2004-01", periods=273, freq="M")


def _macro(rng):
    x = np.zeros((len(MESES), len(macro.NUCLEO)))
    for t in range(1, len(x)):
        x[t] = .9 * x[t - 1] + rng.normal(size=x.shape[1])
    d = pd.DataFrame(x, index=MESES, columns=macro.NUCLEO)
    return d.assign(spread_PF=d.spread, spread_PJ=d.spread)


# ------------------------------------------------------------------ Parte 1
def _coefs(*linhas):
    return pd.DataFrame([{"celula": c, "variavel": v, "defasagem": l, "coeficiente": b, "erro_padrao": .01,
                          "serie_macro": "" if v == "constante" else v} for c, v, l, b in linhas])


def test_indice_de_credito_e_a_media_ponderada_dos_satelites():
    m = _macro(np.random.default_rng(0))
    co = _coefs(("PF|a", "constante", 0, -5.), ("PF|a", "ipca", 2, .3), ("PJ|b", "constante", 0, -5.), ("PJ|b", "atividade", 0, -.2),
                ("PF|TOTAL", "ipca", 0, 9.))
    pdc = pd.DataFrame({"celula": ["PF|a", "PJ|b", "PF|TOTAL"], "carteira": [3., 1., 3.]})
    y, t = ic.indice(m, co, pdc, "2004-01", 129600)
    z = (.75 * .3 * m.ipca.shift(2) - .25 * .2 * m.atividade).dropna()
    assert np.allclose(y, (z - z.mean()) / z.std(ddof=0))
    t = t.set_index("variavel")
    assert t.carga["ipca@2"] > 0 > t.carga["atividade@0"] and "ipca@0" not in t.index
    assert np.corrcoef(ic.pd_agregada(co, ic.pesos_celulas(pdc), m).reindex(y.index), y)[0, 1] > .9


def test_ciclo_tira_a_tendencia_so_dos_niveis():
    m = _macro(np.random.default_rng(1))
    m["selic_real"] += np.linspace(12, 2, len(m))
    c = ic.ciclo(m, 129600)
    assert np.allclose(c.ipca, m.ipca) and abs(np.polyfit(np.arange(len(c)), c.selic_real, 1)[0]) < .005


def test_var_converge_a_media_do_regime():
    m = _macro(np.random.default_rng(2))
    s = (np.arange(len(m)) // 40) % 2
    prob = pd.DataFrame({"normal": 1. - s, "crise": 1. * s}, index=m.index)
    d = m[macro.NUCLEO].copy()
    d.loc[s == 1, "atividade"] -= 4
    v = regimes.convergir_a_media(regimes.ajustar_var(d, prob, Regimes()))
    h = np.broadcast_to(d.to_numpy()[-v.p:], (3000, v.p, 8))
    Y, _ = regimes.simular(v, np.eye(2), h, np.broadcast_to([0., 1.], (3000, 2)), 240, np.random.default_rng(0))
    longe = np.array([x != "desemprego" for x in v.variaveis])  # o desemprego tem piso de 2% no simulador
    assert np.allclose(Y[:, -1].mean(axis=0)[longe & (np.array(v.variaveis) == "atividade")], v.medias[1, 0], atol=.35)


def test_criterio_de_aceite():
    prob = pd.DataFrame({"normal": 0., "crise": 1.}, index=pd.period_range("2015-01", "2016-12", freq="M"))
    m = pd.DataFrame({"regime": ["normal", "crise"], "pd_prevista": [3., 5.], "desemprego_d12": [-1., 1.], "atividade": [2., -1.],
                      "spread_d12": [0., 1.]})
    assert all(ic.aceite(m, prob).values())
    assert not ic.aceite(m.assign(pd_prevista=[5., 3.]), prob)["pd_mais_alta"]
    assert not ic.aceite(m, prob.assign(crise=0.))["inclui_2015_16"]


# ------------------------------------------------------------------ Parte 2
def _erros(rng, celulas=30, desvio=.4, comum=.5):
    linhas = []
    for j, ano in (("2015-2016", 2015), ("2020-2021", 2020)):
        meses = pd.period_range(f"{ano}-01", periods=24, freq="M").astype(str)
        g = rng.normal()
        for c in range(celulas):
            e = desvio * (np.sqrt(comum) * g + np.sqrt(1 - comum) * rng.normal()) + rng.normal(0, .05, 24)
            linhas.append(pd.DataFrame({"celula": f"{'PF' if c < 10 else 'PJ'}|{c}", "janela": j, "mes": meses, "erro": e, "previsto": -1.8}))
    return pd.concat(linhas, ignore_index=True).assign(pessoa=lambda d: d.celula.str[:2])


def test_multiplicador_e_o_menor_que_atinge_a_cobertura():
    from prismo.calibragem import fator_residual as fr
    e = _erros(np.random.default_rng(3))
    s, lam = fr.encolher(np.sqrt((e.erro ** 2).groupby(e.celula).mean()), 4)
    k = fr.multiplicador(e, s, .95)
    assert 0 <= lam <= 1 and fr.cobertura(e, k * s).min() >= .95
    assert k == pytest.approx(1, abs=1e-6) or fr.cobertura(e, .999 * k * s).min() < .95
    assert fr.multiplicador(e, s, .99) >= k


def test_encolhimento_aproxima_da_media_do_grupo():
    from prismo.calibragem import fator_residual as fr
    s = pd.Series([.1, .2, .4, 3.])
    r, lam = fr.encolher(s, 4)
    m = np.log(s).mean()
    assert 0 < lam < 1 and (np.abs(np.log(r) - m) < np.abs(np.log(s) - m)).all() and r.is_monotonic_increasing


def test_correlacao_dos_erros_e_cobertura_simulada():
    from prismo.calibragem import fator_residual as fr
    e = _erros(np.random.default_rng(3))
    cel = [*e.celula.unique(), "PJ|sem teste"]
    C, b = fr.correlacao_erros(e, cel, 4)
    assert np.linalg.eigvalsh(C).min() > 0 and np.allclose(np.diag(C), 1) and len(b) == 3 and C.loc["PJ|sem teste", "PJ|11"] > 0
    s = pd.Series(1.2, index=cel)
    a, d = (fr.simular_cobertura(e, s, C, pd.Series(1., index=cel), 2000, k) for k in (1, 1))
    assert a.equals(d) and np.allclose(a.cobertura_simulada, 1) and (a.cobertura_agregada > .9).all()


# ------------------------------------------------------------------ Parte 3
def _cenarios(n=4, T=100, pd_crise=.06):
    from prismo.calibragem import lgd as L
    cam = {c: {"desconto": np.full((n, T), .05), "indices": {k: np.zeros((n, T)) for k in L.INDICE.values()}} for c in ("base", "crise")}
    return cam, {"base": {"PF": .04, "PJ": .04, "total": .04, "crise": 0.}, "crise": {"PF": pd_crise, "PJ": pd_crise, "total": pd_crise, "crise": 1.}}


def _cfg_lgd():
    from prismo.calibragem.config import carregar
    from prismo.coleta.comum import RAIZ
    return carregar(RAIZ / "config" / "calibragem.yaml").lgd


def test_lgd_de_recessao_sobe_com_a_pd_e_com_o_regime():
    from prismo.calibragem import lgd as L
    cfg = _cfg_lgd()
    for tipo in cfg.garantias:
        v = []
        for p in (.04, .05, .08, .15):
            cam, pds = _cenarios(pd_crise=p)
            pds["crise"]["crise"] = 0.
            v.append(L.calcular(cfg, cam, pds, tipo, "crise", None)[0])
        base = L.calcular(cfg, cam, pds, tipo, "base", None)[0]
        assert v[0] == pytest.approx(base) and (np.diff(v) > 0).all() and 0 <= v[0] and v[-1] <= 1, tipo
    cam, pds = _cenarios(pd_crise=.04)   # só o regime muda
    for tipo in L.INDICE:
        assert L.calcular(cfg, cam, pds, tipo, "crise", None)[0] > L.calcular(cfg, cam, pds, tipo, "base", None)[0]


def test_lgd_nao_cai_quando_a_garantia_sobe_na_crise():
    """Piso de consistência: mesmo com o preço da garantia em alta no cenário, a LGD segue a PD."""
    from prismo.calibragem import lgd as L
    cfg = _cfg_lgd()
    cam, pds = _cenarios()
    cam["crise"]["indices"] = {k: np.full((4, 100), .5) for k in L.INDICE.values()}
    for tipo in L.INDICE:
        base, sem, com = (L.calcular(cfg, cam, pds, tipo, c, None, consistencia=k)[0] for c, k in (("base", True), ("crise", False), ("crise", True)))
        assert sem < base < com


def test_indices_de_garantia_sao_reais():
    from prismo.calibragem import lgd as L
    ponte = pd.DataFrame({"termo": ["constante", "ipca", "cambio"], "coeficiente": [0., 1., 0.]})
    v = ["imoveis", "ipca", "cambio"]
    a, b = (L.indices(np.broadcast_to([2., i, 0.], (1, 24, 3)), v, ponte) for i in (3., 12.))
    assert all(np.allclose(a[k], b[k]) for k in a)      # inflação maior não valoriza a garantia
    assert a["imovel"][0, 11] == pytest.approx(.02)


# ------------------------------------------------------------------ Parte 4
def test_correlacao_de_varejo_de_basileia():
    from prismo.calibragem.sensibilidades import demais_varejo
    v = demais_varejo(np.array([0., .01, .05, .2, 1.]))
    assert v[0] == pytest.approx(.16) and v[-1] == pytest.approx(.03) and (np.diff(v) < 0).all()


def test_modulos_da_3c_sao_reprodutiveis():
    m = _macro(np.random.default_rng(5))
    co = _coefs(("PF|a", "constante", 0, -4.), ("PF|a", "desemprego", 1, .2), ("PF|a", "atividade", 0, -.2))
    pdc = pd.DataFrame({"celula": ["PF|a"], "carteira": [1.]})
    y, _ = ic.indice(m, co, pdc, "2004-01", 129600)
    a, b = (regimes.ajustar_markov(y, 2, 42, buscas=5) for _ in range(2))
    assert np.array_equal(a.suavizadas, b.suavizadas) and a.bic == b.bic


def test_elasticidade_encolhida_preserva_o_nivel_medio():
    from prismo.calibragem import satelites
    m = _macro(np.random.default_rng(5))
    co = _coefs(("PF|a", "constante", 0, -4.), ("PF|a", "desemprego", 1, .2), ("PF|a", "atividade", 0, -.2)).assign(n=100, erro_padrao=.1)
    e = satelites.encolher_elasticidade(co, m, {"PF": .25, "PJ": .5})
    z = [np.log(p / (1 - p)).iloc[-100:] for p in (satelites.prever_pd(c, m, "PF|a") for c in (co, e))]
    assert z[0].mean() == pytest.approx(z[1].mean()) and z[1].std() == pytest.approx(.25 * z[0].std())
