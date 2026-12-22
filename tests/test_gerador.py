import numpy as np
import pandas as pd
import pytest

from prismo.base import escala_rating, layout
from prismo.base.gerador import gerar_base
from prismo.base.perfil import comparar
from prismo.base.validador import carregar_base, validar
from tests.conftest import PERFIS


@pytest.mark.parametrize("nome", PERFIS)
def test_base_passa_no_validador(nome, bases, cfg):
    df = bases[nome]
    assert list(df.columns) == layout.nomes() and len(df) == cfg.n_operacoes_hipoteticas
    rel = validar(df, cfg)
    assert rel.ok, rel.to_dataframe().to_string()


@pytest.mark.parametrize("nome", PERFIS)
def test_marginais_dentro_da_tolerancia(nome, bases, perfis, cfg):
    comp = comparar(bases[nome], perfis[nome], cfg.data_base)
    assert comp.desvio_rel.max() <= 0.01, comp.sort_values("desvio_rel").tail(5).to_string()


@pytest.mark.parametrize("nome", PERFIS)
def test_coerencias_internas(nome, bases, perfis):
    df = bases[nome]
    assert not df.attrs["avisos"]
    # rating na escala do PRISMO, default = estágio 3
    ordem = escala_rating.escala_prismo().nivel.tolist()
    assert set(df.rating_interno) <= set(ordem)
    assert ((df.rating_interno == "D") == (df.estagio_4966 == 3)).all()
    adimp = df[df.rating_interno != "D"]
    pior = adimp.rating_interno.map(ordem.index) >= 14
    assert (adimp.dias_atraso[pior] > 0).mean() > (adimp.dias_atraso[~pior] > 0).mean()
    assert (df.loc[df.dias_atraso > 90, "estagio_4966"] == 3).all()
    from prismo.base import _tabelas_gerador as tb
    mapa = {tb.PF_HABITACIONAL: "IMOVEL", tb.PF_VEICULOS: "VEICULO", tb.PJ_HABITACIONAL: "IMOVEL",
            tb.PF_CONSIGNADO: "CONSIGNACAO"}
    for mod, g in mapa.items():
        sub = df[df.modalidade_bcb == mod]
        assert (sub.tipo_garantia == g).all()
    # concentração e grupos
    pj = df[df.tipo_pessoa == "PJ"]
    for c, alvo in df.attrs["concentracao_alvo"].items():
        assert abs(df.attrs["concentracao"][c] - alvo) <= 2.0, c
    g = pj.groupby("id_cliente").id_grupo_economico.first()
    em_grupo = g.str.startswith("GE")
    assert 0.08 <= em_grupo.mean() <= 0.12
    tam = g[em_grupo].value_counts()
    assert tam.min() >= 2 and tam.max() <= 8


def test_mesma_semente_mesma_base(perfis, cfg):
    cfg_p = cfg.model_copy(update={"n_operacoes_hipoteticas": 3000})
    p = perfis["banco_s3_ficticio"]
    a, b = gerar_base(p, cfg_p), gerar_base(p, cfg_p)
    pd.testing.assert_frame_equal(a, b)
    c = gerar_base(p, cfg_p.model_copy(update={"semente": cfg.semente + 1}))
    assert not a.equals(c)


def test_roundtrip_csv_xlsx_validacao(bases, cfg, tmp_path):
    df = bases["banco_s5_ficticio"].head(500)
    df.to_csv(tmp_path / "b.csv", index=False)
    df.to_excel(tmp_path / "b.xlsx", sheet_name="Base", index=False)
    assert validar(carregar_base(tmp_path / "b.csv"), cfg).ok
    assert validar(carregar_base(tmp_path / "b.xlsx"), cfg).ok


def test_perfis_marcados_ficticios(perfis):
    assert all("FICTICIO" in p.origem for p in perfis.values())
