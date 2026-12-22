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
    assert conj.tabelas["regimes_crises"].identificada.all()
    assert (conj.tabelas["cobertura_12m"].cobertura_90 >= .8).all()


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
