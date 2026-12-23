"""Validação do núcleo com o conjunto e a base hipotética reais (Parte 5 da sessão 4a). Pulado sem o cache."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from prismo.calibragem import conjunto
from prismo.coleta.comum import DIR_PUBLICOS, RAIZ
from prismo.motor import inclinacao, perdas, preparacao, simulacao, validacao as V
from prismo.motor.config import MotorConfig

DB, CNPJ = date(2026, 9, 30), "37395399"
BASE = RAIZ / "dados" / "hipoteticos" / f"base_hipotetica_{CNPJ}_{DB}.csv"
pytestmark = pytest.mark.skipif(not (BASE.exists() and (DIR_PUBLICOS / "calibragem" / str(DB) / "manifesto.json").exists()), reason="sem conjunto ou base no cache")


@pytest.fixture(scope="module")
def conj():
    return conjunto.carregar(DB)


@pytest.fixture(scope="module")
def montar(conj):
    toda = pd.read_csv(BASE, dtype={"cnpj_raiz": str, "cnae": str})
    amostra = toda.sample(5000, random_state=1).reset_index(drop=True)
    e = pd.read_csv(BASE.with_name(BASE.stem + "_escala_rating.csv"))
    curva, ettj = pd.read_parquet(DIR_PUBLICOS / "spreads" / "curva.parquet"), pd.read_parquet(DIR_PUBLICOS / "anbima" / "ettj_vertices.parquet")

    def f(n, anos, visao="mercado", cenario=None, inteira=False, **k):
        b = toda if inteira else amostra
        mc = MotorConfig(cenarios=n, **k)
        ng = pd.read_parquet(DIR_PUBLICOS / "climatico" / "choques_secao.parquet") if cenario else None
        return preparacao.preparar(b, conj, CNPJ, "S5", DB, anos, mc, visao, e, curva, ettj), simulacao.gerar_cenarios(conj, mc, anos, 42, cenario, ng), conj, mc
    return f


def test_perda_esperada_bate_com_a_analitica(montar):
    r = V.esperada_analitica(*montar(4000, 1))
    assert r["ok"], r


def test_reproduz_vasicek(conj):
    r = V.vasicek(conj, MotorConfig(cenarios=8192), 5000)
    assert r["ok"], r


def test_modos_concordam_ate_o_999(montar):
    t, r = V.comparar_modos(*montar(10000, 1))
    assert r["ok"], t[~t.ok].to_string()


def test_cobertura_sinais_e_reprodutibilidade(montar):
    cart, cen, conj, mc = montar(512, 5)
    a, b, c = (simulacao.simular(cart, cen, conj, mc, True, s) for s in (42, 42, 43))
    assert np.array_equal(a.saida, b.saida) and not np.array_equal(a.saida, c.saida)
    assert np.array_equal(cen.Y, montar(512, 5)[1].Y)
    t, r = V.cobertura_pd(cart, a)
    assert r["ok"], t[~t.coberta].to_string()
    d = perdas.distribuicao(a)
    assert V.sinais(a, d, cart)["ok"]
    assert (d.groupby("cenario").default.diff().dropna() >= 0).all()
    # carteira constante: saldo vivo igual ao saldo inicial dos estágios 1 e 2; runoff só cai
    o = cart.ops
    assert np.allclose(a.saida[:, :, perdas.POS["saldo_vivo"]], o.saldo[o.estagio < 3].sum(), rtol=1e-9)
    s = simulacao.simular(cart, cen, conj, mc, False, 42).saida[:, :, perdas.POS["saldo_vivo"]]
    assert (np.diff(s, axis=1) < 0).all()


def test_cenarios_deterministicos_e_ngfs(montar):
    def media(**k):
        c, n, j, m = montar(256, 1, **k)
        return simulacao.simular(c, n, j, m, True, 42).saida[:, 0, perdas.POS["default_media"]].mean()
    base, est, sem, ngfs = media(cenario="icaap_base"), media(cenario="icaap_estresse"), media(), media(cenario="ngfs_DAPS_SAM")
    assert est > base and ngfs > sem
    with pytest.raises(ValueError, match="cenário desconhecido"):
        montar(16, 1, cenario="ngfs_nada")


def test_visao_interna_parte_da_escala_do_banco(montar):
    o = montar(16, 1, visao="interna")[0].ops
    v = o[o.estagio < 3]
    assert v.pd_inicial.max() <= .18 and v.pd_inicial.nunique() <= 20


def test_leitura_incondicional_parte_do_estado_sorteado(montar, conj):
    cart, cen, _, mc = montar(512, 1)
    inc = simulacao.gerar_cenarios(conj, mc, 1, 42, leitura="incondicional")
    sat, s = simulacao.Satelites(conj), slice(0, 512)
    a, b = sat.pd_partida(cen, s), sat.pd_partida(inc, s)
    assert np.allclose(a, sat.pd_base) and (b.std(axis=0) > 0).mean() > .9
    x, y = simulacao.simular(cart, cen, conj, mc, True, 42), simulacao.simular(cart, inc, conj, mc, True, 42)
    assert np.ndim(x.provisao_inicial) == 0 and y.provisao_inicial.shape == (512,) and y.provisao_inicial.std() > 0
    z = np.log(b).mean(axis=1)                                      # provisão de partida segue a PD do estado sorteado
    assert np.corrcoef(z, y.provisao_inicial)[0, 1] > .5


@pytest.mark.parametrize("leitura", ["condicional", "incondicional"])
def test_inclinacao_reduz_o_erro_do_var(montar, conj, leitura):
    """Aceite da 4c, na base inteira: erro-padrão do VaR de 99,9% pelo menos pela metade, com a mesma perda esperada; pesos limitados pela parcela sem inclinação.
    Em carteira pequena o ganho é menor (razão de 0,6 a 0,8 com 5.000 operações): a parte de cada nome não é inclinada."""
    cart, _, _, mc = montar(2000, 1, inteira=True)
    inc = inclinacao.escolher(cart, conj, mc, True, 42, leitura, 1)
    r = {}
    for nome, i in (("simples", None), ("inclinada", inc)):
        d = perdas.distribuicao(simulacao.simular(cart, simulacao.gerar_cenarios(conj, mc, 1, 43, leitura=leitura, inclinacao=i), conj, mc, True, 43))
        x, w, k = d.economica.to_numpy(), d.peso.to_numpy(), d.estrato.to_numpy()
        r[nome] = perdas.medidas(x, .999, w) | perdas.erros(x, .999, w, k)
        assert w.mean() == pytest.approx(1) and w.max() < 1.2 / mc.parcela_neutra
    a, b = r["simples"], r["inclinada"]
    assert b["ep_var"] < a["ep_var"] / 2, (a, b)
    assert abs(a["perda_esperada"] - b["perda_esperada"]) < 4 * np.hypot(a["ep_perda_esperada"], b["ep_perda_esperada"])


def test_contribuicoes_de_euler_somam_a_perda_e_o_es(montar):
    from prismo.motor import cauda
    for anos, constante in ((1, True), (2, False)):
        cart, cen, conj, mc = montar(1000, anos)
        t, R = cauda.recortes(cart.ops)
        r = simulacao.simular(cart, cen, conj, mc, constante, 42, R)
        assert np.array_equal(r.saida, simulacao.simular(cart, cen, conj, mc, constante, 42).saida)          # pedir as contribuições não muda a rodada
        d = perdas.distribuicao(r)
        e = cauda.euler(r, d, t, .99, 20)                                                                    # confere a soma por cenário
        g = e.groupby(["perda", "recorte"])[["contribuicao_es", "capital_alocado", "es", "capital"]].agg({"contribuicao_es": "sum", "capital_alocado": "sum", "es": "first", "capital": "first"})
        assert np.allclose(g.contribuicao_es, g.es) and np.allclose(g.capital_alocado, g.capital)
        assert (e[(e.recorte == "grupo")].groupby("perda").size() == 21).all()


def test_fontes_desligadas(montar):
    """Sem macro, fatores e grupos só sobra o risco de cada nome; a LGD fixa não varia entre cenários e quase não muda a perda esperada."""
    from prismo.motor import cauda
    cart, cen, conj, mc = montar(1000, 1)
    ref = simulacao.simular(cart, cen, conj, mc, True, 42).saida[:, 0, perdas.POS["default_media"]]
    fixo, so_nome = mc.model_copy(update={"lgd_estocastica": False}), mc.model_copy(update={"fatores_setoriais": False, "ligar_grupos": False, "fracao_sorteada": 0.0})
    x = simulacao.simular(cart, cen, conj, fixo, True, 42).saida[:, 0, perdas.POS["default_media"]]
    assert x.mean() == pytest.approx(ref.mean(), rel=.03) and x.std() < ref.std()
    y = simulacao.simular(cart, simulacao.macro_medio(cen, cen), conj, so_nome, True, 42).saida[:, 0, perdas.POS["default_media"]]
    assert np.ptp(y) < 1e-6 * y.mean() and y.mean() == pytest.approx(ref.mean(), rel=.05)
    from prismo.calibragem import regimes
    d = perdas.distribuicao(simulacao.simular(cart, cen, conj, mc, True, 42))
    t = cauda.trajetorias(cen, d, list(regimes.carregar_variante(conj.tabelas, "credito")[2].columns), 1, nivel=.95)
    maiores = t[t.cenario.str.isdigit()]
    assert len(t) == 22 and (t[t.cenario.str.startswith("E")].perda >= perdas.medidas(d.economica.to_numpy(), .95)["var"]).all() and len(maiores) == 10 and maiores.perda.is_monotonic_decreasing and maiores.perda.iloc[0] == d.economica.max() and t[t.cenario == "média de todos"].perda.iloc[0] == pytest.approx(d.economica.mean())


def test_multiplicador_do_estagio_2(montar):
    a, b = montar(16, 1)[0].ops, montar(16, 1, multiplicador_estagio2=3.0)[0].ops
    i = a.estagio == 2
    assert np.allclose(a.pd_inicial[a.estagio == 3], b.pd_inicial[a.estagio == 3]) and i.any()
    alvo = np.clip(a.fator * a.pd_celula, 1e-6, .95)
    assert (b.pd_inicial[i] > a.pd_inicial[i]).all() and np.allclose(np.clip(1 / (1 + (1 - alvo) / alvo * np.exp(-b.delta)), 0, 1), b.pd_inicial)
