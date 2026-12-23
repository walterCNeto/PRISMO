"""Conjunto calibrado de fato (data-base 30/09/2026), quando está no cache, e pisos nas bases com a escala nova."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from prismo.base import provisao_regulatoria as pr
from prismo.base.escala_rating import tabela_escala_prismo
from prismo.calibragem import conjunto
from prismo.coleta.comum import DIR_PUBLICOS, RAIZ

DB = date(2026, 9, 30)
tem_conjunto = pytest.mark.skipif(not (DIR_PUBLICOS / "calibragem" / DB.isoformat() / "manifesto.json").is_file(),
                                  reason="conjunto calibrado ausente do cache")


@pytest.fixture(scope="module")
def conj():
    return conjunto.carregar(DB)


@tem_conjunto
def test_nenhum_parametro_sem_incerteza(conj):
    p = conj.parametros
    assert len(p) and np.isfinite(p.estimativa).all() and (p.metodo.str.len() > 0).all() and p.n_obs.notna().all()
    assert (np.isfinite(p.erro_padrao) | (np.isfinite(p.ic_inf) & np.isfinite(p.ic_sup))).all()
    assert ((p.ic_inf <= p.estimativa + 1e-12) & (p.estimativa <= p.ic_sup + 1e-12)).all()
    assert conjunto.hash_quadro(p) == conj.manifesto["sha256_parametros"]


@tem_conjunto
def test_escala_transicao_e_crises(conj):
    e = conj.tabelas["escala"]
    assert (np.diff(e.pd_12m) > 0).all()
    t = conj.tabelas["regimes_transicao"]
    assert np.allclose(t.drop(columns=["de", "duracao_meses"]).sum(axis=1), 1)
    v = conj.tabelas["variantes_resumo"].set_index("variante").crises_identificadas
    assert v["3var"] == 3  # o índice da 3a continua disponível, com as três crises
    assert (conj.tabelas["cobertura_12m"].cobertura_90 >= .70).all()  # nominal 0,90; imóveis fica perto de 0,72


@tem_conjunto
def test_aceite_do_pior_regime_de_credito(conj):
    """Parte 1 da 3c: na história e na simulação com o regime imposto."""
    m = conj.tabelas["regimes_medias_credito"].query("indice == 'credito'").set_index("regime")
    c = m.loc["crise"]
    assert m.pd_prevista.idxmax() == "crise"  # a observada fica perto da do regime normal, que inclui 2025-26
    assert c.desemprego_d12 > 0 and c.spread_d12 > 0 and c.atividade < 0
    assert conj.tabelas["regimes_crises"].set_index("crise").identificada["2015-16"]
    s = conj.tabelas["regimes_simulados"].set_index("regime")
    hoje = conj.tabelas["macro_mensal"].iloc[-1]
    assert s.pd_ano_2.idxmax() == s.pd_ano_3.idxmax() == s.atividade.idxmin() == "crise"
    assert s.desemprego["crise"] > hoje.desemprego and s.atividade["crise"] < 0 and s.spread["crise"] > s.spread["normal"]


@tem_conjunto
def test_cobertura_condicional_atinge_o_alvo(conj):
    """Parte 2 da 3c."""
    c = conj.tabelas["fator_residual_cobertura"]
    assert (c.depois >= .95).all() and (c.antes < c.depois).all() and set(c.janela) == {"2015-2016", "2020-2021"}
    m = conj.tabelas["correlacao_motor"]
    assert m.rho_condicional.between(0, 1, inclusive="neither").all() and (m.rho_residual_cobertura >= m.rho_residual_amostra - 1e-9).all()
    q = conj.tabelas["quebra_2025"]
    assert np.allclose(q.correcao_logit, q.salto_local_logit) and "satelites_coeficientes_salto_estimado" in conj.tabelas


@tem_conjunto
def test_parte_0_da_4a(conj):
    """residual_amostra (padrão até a 4a) = filme anterior à 3c com o piso dos retornos de ativo; as duas sensibilidades no conjunto; PD do satélite = média."""
    t = conj.tabelas
    m, f = t["correlacao_motor"], t["fator_residual"].set_index("celula").rho_antes
    g = m[m.porte == "Grande"]
    assert np.allclose(g.rho_residual_amostra, np.maximum(g.rho_retornos_de_ativo, f.reindex(g.celula).to_numpy()))
    r = m[m.porte != "Grande"]
    assert np.allclose(r.rho_residual_amostra, f.reindex(r.celula).to_numpy())
    e = t["elasticidade_encolhida"]
    assert e.fator.between(.25, 1).all() and np.allclose(e.fator, e.razao.clip(.25, 1)) and (e.variacao_prevista > e.variacao_realizada).all()
    a, b = (t[k][lambda d: d.variavel != "constante"] for k in ("satelites_coeficientes", "satelites_coeficientes_elasticidade_encolhida"))
    assert np.allclose(b.coeficiente, a.coeficiente * a.celula.str[:2].map(e.set_index("tipo_pessoa").fator))
    assert any("MÉDIA condicional" in p for p in conj.premissas)


@tem_conjunto
def test_correlacao_implicita_no_motor(conj):
    """Parte 2 da 4b: a implícita no motor reproduz a total do filme; piso nas grandes; persistência anual registrada."""
    t = conj.tabelas
    r, c, m = t["correlacao_implicita_resumo"], t["correlacao_implicita"], t["correlacao_motor"]
    assert r.aceite_depois.all() and (r.agregada_depois.between(r.agregada_ic_inf, r.agregada_ic_sup)).all()
    x = c[c.porte != "Grande"]
    assert np.allclose(x.implicita_depois, x.alvo, atol=3e-3)
    g = m[m.porte == "Grande"]
    assert (g.rho_condicional >= g.rho_retornos_de_ativo - 1e-12).all() and np.allclose(m.rho_condicional, np.maximum(m.rho_calibrada_no_motor, m.rho_retornos_de_ativo.fillna(0)))
    assert t["persistencia_anual"].phi.between(0, .95).all() and set(t["amortecimento"].fonte) >= {"sem_ancora", "var_sem_encolhimento", "regime_sem_persistencia"}


@tem_conjunto
def test_horizonte_e_leituras(conj):
    """Parte 1 da 4c: agregada acumulada dentro do limite do filme de 1 a 5 anos, nas duas leituras; setores_total é o padrão."""
    from prismo.motor import simulacao as S
    h, m = conj.tabelas["correlacao_horizonte"], conj.tabelas["correlacao_motor"]
    assert len(h) == 20 and h.dentro_depois.all() and h.kappa.between(0, 1).all()
    assert (m.rho_incondicional <= m.rho_condicional + 1e-9).mean() > .95         # o macro responde por parte da total
    pf = lambda s: S.correlacao_setores(conj, s)[1]  # noqa: E731
    assert pf("padrao").mean() > pf("setores_residual").mean() and (pf("residual_amostra") == pf("setores_residual")).all()


@tem_conjunto
def test_aceite_da_lgd_de_recessao(conj):
    """Parte 3 da 3c: LGD no pior regime de crédito acima da base, exceto aplicação financeira."""
    t = conj.tabelas["lgd"]
    d = t[t.tipo_garantia != "APLICACAO_FINANCEIRA"]
    assert (d.lgd_crise > d.lgd_base).all() and (d.lgd_icaap > d.lgd_base).all() and (t.lgd_crise >= t.lgd_base).all()
    assert t[["lgd_base", "lgd_crise", "lgd_icaap"]].stack().between(0, 1).all()
    assert conj.tabelas["lgd_checagem_debentures"].dentro_do_intervalo_base.all()


@tem_conjunto
def test_sensibilidades_obrigatorias(conj):
    """Parte 4 da 3c."""
    s = conj.tabelas["sensibilidade_correlacao_pf"].set_index("celula")
    assert s.rho_basileia["PF|Habitacional"] == .15 and s.rho_basileia["PF|Cartão de crédito"] == .04 and s.rho_basileia.between(.03, .16).all()
    assert set(conj.tabelas["variantes_resumo"].variante) == {"credito", "nivel", "d12", "d12_spread", "3var", "todas_d12", "todas_nivel"}
    assert (conj.parametros.modulo == "sensibilidades").sum() == len(s)


@tem_conjunto
def test_satelites_com_sinal_e_ate_quatro_variaveis(conj):
    from prismo.calibragem.satelites import sinais_da_celula
    c = conj.tabelas["satelites_coeficientes"]
    c = c[c.variavel != "constante"]
    assert c.groupby("celula").size().max() <= 4
    proprio = c[c.origem == "próprio"]
    assert all(r.coeficiente * sinais_da_celula(r.celula)[r.variavel] > 0 for r in proprio.itertuples())
    assert (c[c.variavel.isin(["desemprego", "selic_real"])].coeficiente > 0).all()


@tem_conjunto
def test_nada_posterior_a_data_base(conj):
    assert conj.tabelas["edf"].data.max().date() <= DB
    assert conj.tabelas["pd_celula_mensal"].mes.max() == "2026-09" and conj.tabelas["macro_mensal"].mes.max() == "2026-09"


BASES = {"60872504": "S1", "62232889": "S3", "37395399": "S5"}


@pytest.mark.parametrize("cnpj", BASES)
def test_pisos_nas_bases_da_prova_real(cnpj):
    """Bases geradas por scripts/prova_real.py com a escala calibrada."""
    arq = RAIZ / "dados" / "hipoteticos" / f"base_hipotetica_{cnpj}_{DB.isoformat()}.csv"
    if not arq.is_file():
        pytest.skip("base da prova real ausente")
    df = pd.read_csv(arq, dtype={"cnae": str, "cnpj_raiz": str})
    c = pr.classificar_carteira(df.modalidade_bcb, df.tipo_garantia, DB)
    piso = pr.piso_provisao(c, df.dias_atraso, df.estagio_4966, df.modalidade_bcb, BASES[cnpj])
    assert (df.provisao >= np.minimum(piso * df.saldo_devedor, df.saldo_devedor) - 0.011).all()  # CSV em centavos
    escala = pd.read_csv(arq.with_name(arq.stem + "_escala_rating.csv")).set_index("rating_interno").pd_12m
    assert np.allclose(escala, tabela_escala_prismo().set_index("rating_interno").pd_12m.astype(float).reindex(escala.index))
