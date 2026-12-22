"""Calibragem: conjunto versionado, taxas de default, PD de mercado, escala e visões da base."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from prismo.base import escala_rating
from prismo.calibragem import conjunto, escala, pd_mercado, taxas_default, visao
from prismo.calibragem.config import Escala, Taxas

DB = date(2026, 9, 30)


# ------------------------------------------------------------------ conjunto
def test_parametro_sem_incerteza_recusado():
    c = conjunto.ConjuntoParametros(DB, 1)
    with pytest.raises(conjunto.SemIncerteza):
        c.parametro("m", "x", "c", 1.0, 10, "mqo")
    with pytest.raises(ValueError):
        c.parametro("m", "x", "c", np.nan, 10, "mqo", erro_padrao=0.1)
    c.parametro("m", "x", "c", 1.0, 10, "mqo", erro_padrao=0.1)
    assert c.parametros.ic_inf[0] == pytest.approx(1 - 0.196, abs=1e-4)


def test_conjunto_salva_carrega_e_arquiva_versao_anterior(tmp_path):
    def novo(semente):
        c = conjunto.ConjuntoParametros(DB, semente, {"a": 1}, tmp_path)
        c.parametro("m", "x", "c", 0.5, 10, "mqo", erro_padrao=0.1)
        c.tabelas["t"] = pd.DataFrame({"a": [semente]})
        c.premissa("p")
        c.premissa("p")
        c.salvar()
        return c

    a = novo(1)
    lido = conjunto.carregar(DB, tmp_path)
    pd.testing.assert_frame_equal(lido.parametros, a.parametros)
    assert lido.premissas == ["p"] and lido.manifesto["codigo"]["sha256_calibragem"]
    b = novo(2)
    assert a.versao != b.versao
    assert (tmp_path / DB.isoformat() / "versoes" / a.versao / "manifesto.json").is_file()
    assert conjunto.carregar(DB, tmp_path).tabelas["t"].a[0] == 2


# ------------------------------------------------------------------ taxas
def _pj(taxas: dict, meses=36, carteira=1e10, operacoes=1e4):
    ms = pd.period_range("2023-10", periods=meses, freq="M")
    return pd.DataFrame([{"mes": m, "cnae_secao": s, "porte": p, "carteira_ativa": carteira if v[1] is None else v[1],
                          "carteira_inadimplida": v[0] * (carteira if v[1] is None else v[1]), "n_operacoes": operacoes}
                         for m in ms for (s, p), v in taxas.items()])


def test_agrupamento_cobre_tudo_e_respeita_minimo():
    pj = _pj({("C", "Grande"): (.01, None), ("I", "Grande"): (.02, 3e9), ("S", "Grande"): (.02, 3e9), ("U", "Grande"): (.02, 1e8),
              ("C", "Indisponível"): (.05, 1e8)})
    m = taxas_default.agrupar_pj(pj, Taxas())
    assert len(m) == 5 and not m.duplicated(["cnae_secao", "porte"]).any()
    g = m.set_index(["cnae_secao", "porte"]).celula
    assert g[("I", "Grande")] == g[("S", "Grande")] and g[("C", "Indisponível")] == "PJ|*|Indisponível"
    tam = m[m.porte == "Grande"].groupby("celula").carteira_ativa.sum()
    assert (tam >= Taxas().min_carteira).all()


def test_ancoragem_recupera_fator_e_encolhe():
    """EDF = 3x a taxa em C e 1x em G, com ruído: a PD média da célula Grande bate com a EDF."""
    rng = np.random.default_rng(0)
    pj = _pj({("C", "Grande"): (.01, None), ("G", "Grande"): (.02, None), ("C", "Micro"): (.05, None), ("K", "Grande"): (.01, None)})
    mapa = taxas_default.agrupar_pj(pj, Taxas())
    pf = pd.DataFrame({"mes": pj.mes.unique(), "modalidade": "PF - Veículos", "carteira_ativa": 1e10, "carteira_inadimplida": 5e8,
                       "n_operacoes": 1e4})
    est = taxas_default.series_estoque(pf, pj, mapa)
    datas = pd.date_range("2023-12-31", periods=11, freq=pd.offsets.QuarterEnd())
    edf = pd.DataFrame([{"data": d, "secao_cnae": s, "edf": v * np.exp(rng.normal(0, .05)), "usar": True}
                        for d in datas for s, v in (("C", .03), ("G", .02)) for _ in range(9)])
    a = taxas_default.ancorar(est, mapa, edf, Taxas(), 1)
    f = taxas_default.fatores_por_celula(mapa, a).set_index("celula").fator
    assert f["PJ|C|Grande"] == pytest.approx(3, rel=.05) and f["PJ|G|Grande"] == pytest.approx(1, rel=.05)
    pares = a.pares[a.pares.celula == "PJ|C|Grande"]
    assert (pares.taxa * f["PJ|C|Grande"]).mean() == pytest.approx(pares.edf_mediana.mean())
    assert a.fator < f["PJ|C|Micro"] <= f["PJ|C|Grande"]        # puxado para o agregado
    assert f["PJ|K|Grande"] == pytest.approx(a.fator)            # sem âncora: agregado


# ------------------------------------------------------------------ PD de mercado
MAPA = {"coef": np.array([-2.5, -0.55]), "ep": np.array([.17, .065]), "piso": 5e-4, "dd": (-2.0, 10.0)}


def test_edf_piso_e_monotonia():
    e = pd_mercado.edf_de_dd([-5, 0, 3, 40, np.nan], MAPA)
    assert e[3] == 5e-4 and np.isnan(e[4]) and (np.diff(e[:4]) < 0).all()


def test_estrutura_a_termo_reproduz_12m_e_nao_cai():
    V, DP, s, mu = np.array([100., 100.]), np.array([40., 80.]), np.array([.3, .25]), .1
    dd = pd_mercado.dd_horizonte(V, DP, s, mu, 1)
    d = pd.DataFrame({"data": pd.Timestamp(DB), "cnpj_raiz": ["1", "2"], "ticker": "X", "secao_cnae": "C", "usar": True, "V": V,
                      "DP": DP, "sigma_V": s, "DD": dd, "edf": pd_mercado.edf_de_dd(dd, MAPA)})
    t = pd_mercado.estrutura_a_termo(d, MAPA, np.diag(MAPA["ep"] ** 2))
    assert np.allclose(t[t.horizonte_anos == 1].edf_acumulada, d.edf)
    assert np.allclose(t[t.horizonte_anos == 4].dd_T, pd_mercado.dd_horizonte(V, DP, s, mu, 4))
    for _, g in t.groupby("cnpj_raiz"):
        assert (np.diff(g.edf_acumulada) >= 0).all()
    assert (t.ic_inf <= t.edf_acumulada).all() and (t.edf_acumulada <= t.ic_sup).all()


# ------------------------------------------------------------------ escala
@pytest.mark.parametrize("semente", range(6))
def test_escala_monotonica(semente):
    rng = np.random.default_rng(semente)
    n = int(rng.integers(150, 6000))
    edf = np.maximum(np.exp(rng.normal(-4.7, rng.uniform(.6, 1.6), n)), 5e-4).clip(max=.6)
    t = escala.niveis(edf, rng.uniform(1e-4, .2, 200), Escala())
    assert len(t) == 20 and (np.diff(t.pd_12m) > 0).all() and (np.diff(t.corte_sup) > 0).all()
    assert t.pd_12m[0] == pytest.approx(Escala().piso_pd) and t.pd_12m.iloc[-1] < 1


def test_isotonica():
    assert np.allclose(escala.isotonica(np.array([1., 3., 2., 4.]), np.ones(4)), [1, 2.5, 2.5, 4])


def test_fatiar_por_ordem_conserva_perda():
    massa, pds, part = np.array([50., 30., 20.]), np.array([.02, .01, 1.]), np.array([.3, .4, .3])
    f = escala.fatiar_por_ordem(massa, pds, part)
    assert f @ part == pytest.approx((massa @ pds) / 100) and (np.diff(f) >= 0).all()
    assert f[0] == pytest.approx(.01)


def test_escala_publicada_coerente():
    e = escala_rating.escala_prismo()
    v = e.set_index("nivel").pd_12m.astype(float)
    assert len(v) == 21 and (np.diff(v) > 0).all() and v["D"] == 1
    assert e.origem.str.startswith("calibragem").all()
    a = escala_rating.aah_para_prismo()
    p = a.pd_implicita.astype(float)
    assert (np.diff(p[["AA", "A", "B", "C", "D", "E"]]) > 0).all() and set(a.nivel) <= set(v.index)
    assert (p[["E", "F", "G", "H"]] == 1).all() and (a.nivel[["E", "F", "G", "H"]] == "D").all()


# ------------------------------------------------------------------ visões
def test_visao_usa_celula_estagio_atraso_e_pd_do_banco():
    c = conjunto.ConjuntoParametros(DB, 1)
    c.tabelas["agrupamentos"] = pd.DataFrame({"cnae_secao": ["C"], "porte": ["Pequeno"], "celula": ["PJ|C|Pequeno"]})
    linhas = [(cel, e, p) for cel, b in (("PF|Veículos", .04), ("PJ|C|Pequeno", .06), ("PJ|TOTAL", .05))
              for e, p in ((1, b), (2, 3 * b), (3, 1.0))]
    c.tabelas["pd_estagio"] = pd.DataFrame(linhas, columns=["celula", "estagio", "pd_12m"])
    c.tabelas["escala"] = pd.DataFrame({"nivel": ["P01", "P02", "D"], "pd_12m": [.03, .15, 1.0]})
    base = pd.DataFrame({"id_operacao": list("abcd"), "tipo_pessoa": ["PF", "PJ", "PJ", "PF"],
                         "modalidade_bcb": ["PF - Veículos", "PJ - Capital de giro", "PJ - Capital de giro", "PF - Veículos"],
                         "cnae": [None, "1011201", "1011201", None], "porte": ["PF", "EPP", "GRANDE", "PF"],
                         "dias_atraso": [0, 45, 0, 120], "estagio_4966": [1, 1, 1, 1], "saldo_devedor": [1., 1., 1., 1.],
                         "rating_interno": ["A", "A", "B", "B"]})
    v = visao.atribuir_pd(base, c, pd.DataFrame({"rating_interno": ["A", "B"], "pd_12m": ["0.02", "0.08"]}))
    assert v.pd_prismo.tolist() == pytest.approx([.04, .18, .05, 1.0])
    assert v.pd_interna.tolist() == [.02, .02, .08, .08] and v.nivel_prismo.tolist() == ["P01", "P02", "P01", "D"]
    assert visao.atribuir_pd(base, c).pd_interna.isna().all()
    assert (visao.comparar_visoes(v).razao > 0).all()
