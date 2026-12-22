"""Sessão 3a, Parte 0: pisos da Res. BCB 352, carteiras C1–C5 e estágios pelo config."""
from datetime import date

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from prismo.base import layout, provisao_regulatoria as pr
from prismo.base.gerador import gerar_base, gravar_base
from prismo.base import escala_rating
from prismo.config.rodada import Estagios
from tests.conftest import PERFIS

GIRO, CARTAO, CONSIG = "PJ - Capital de giro", "PF - Cartão de crédito", pr.CONSIGNADO_PF


def test_dominios_normativos_citam_artigo_e_anexo():
    for nome in ("carteiras_352", "pisos_perda_incorrida_352", "provisao_adicional_simplificada_352"):
        t = layout.tabela_dominio(f"dominios/{nome}.csv")
        assert t[["norma", "artigo", "anexo"]].notna().all().all(), nome
    t = layout.tabela_dominio("dominios/pisos_perda_incorrida_352.csv")
    v = t[pr.CARTEIRAS].astype(float)
    assert len(t) == 22 and (v.diff().dropna() >= -1e-12).all().all() and (v.iloc[-1] == 1).all()


def test_carteiras_cobrem_todo_par_do_gerador():
    from prismo.base import _tabelas_gerador as tb
    pares = [(m, g) for m, p in tb.MODALIDADES.items() for g in [*p["garantia"], "SEM_GARANTIA"]]
    c = pr.classificar_carteira([m for m, _ in pares], [g for _, g in pares], "2026-09-30")
    assert set(c) == set(pr.CARTEIRAS)


def test_fundo_garantidor_muda_de_carteira_com_a_res_571():
    assert pr.classificar_carteira([GIRO], ["FGI"], "2026-05-31")[0] == "C3"
    assert pr.classificar_carteira([GIRO], ["FGI"], "2026-06-01")[0] == "C1"
    with pytest.raises(ValueError):
        pr.classificar_carteira([GIRO], ["FGI"], "2024-12-31")


@pytest.mark.parametrize("carteira,atraso,estagio,modalidade,segmento,esperado", [
    ("C5", 90, 3, CARTAO, "S1", 0.0),        # não inadimplido: sem piso na metodologia completa
    ("C5", 91, 3, CARTAO, "S1", 0.500),      # Anexo I, menos de um mês
    ("C5", 121, 3, CARTAO, "S1", 0.534),
    ("C1", 91, 3, "PF - Habitacional", "S3", 0.055),
    ("C4", 0, 1, GIRO, "S4", 0.019),         # Anexo II
    ("C5", 75, 2, CARTAO, "S5", 0.38),
    ("C2", 40, 3, "PF - Veículos", "S5", 0.334),  # problemático não inadimplido
    ("C2", 91, 3, "PF - Veículos", "S5", 0.334),  # 30,0% + 3,4%
    ("C5", 14, 1, CONSIG, "S5", 0.005),      # art. 78, § 6º
    ("C5", 15, 1, CONSIG, "S5", 0.075),
    ("C5", 2000, 3, CARTAO, "S5", 1.0),
])
def test_piso_por_operacao(carteira, atraso, estagio, modalidade, segmento, esperado):
    assert pr.piso_provisao([carteira], [atraso], [estagio], [modalidade], segmento)[0] == pytest.approx(esperado)


@pytest.mark.parametrize("nome", PERFIS)
def test_bases_geradas_respeitam_os_pisos(nome, bases, perfis, cfg):
    df = bases[nome]
    c = pr.classificar_carteira(df.modalidade_bcb, df.tipo_garantia, cfg.data_base)
    piso = pr.piso_provisao(c, df.dias_atraso, df.estagio_4966, df.modalidade_bcb, perfis[nome].segmento)
    assert (df.provisao >= np.minimum(piso * df.saldo_devedor, df.saldo_devedor) - 1e-6).all()
    assert not ((df.dias_atraso > 30) & (df.estagio_4966 == 1)).any()


def test_estagios_do_config_prevalecem(perfis, cfg):
    e = Estagios(pct_estagio1=88, pct_estagio2=7, pct_estagio3=5, fonte="nota 9")
    p = perfis["banco_s3_ficticio"].model_copy(update={"estagio": {"1": 0.9, "2": 0.05, "3": 0.05}})
    df = gerar_base(p, cfg.model_copy(update={"estagios": e}))
    obs = df.groupby("estagio_4966").saldo_devedor.sum() / df.saldo_devedor.sum()
    assert obs.to_dict() == pytest.approx({1: 0.88, 2: 0.07, 3: 0.05}, abs=0.01)
    q = p.com_estagios_do_config(cfg.model_copy(update={"estagios": e}))
    assert q.estagio_origem == "config: nota 9" and any("nota 9" in x for x in q.premissas)
    with pytest.raises(ValidationError):
        Estagios(pct_estagio1=50, pct_estagio2=7, pct_estagio3=5, fonte="x")


def test_gravar_base_acompanha_escala(bases, tmp_path):
    df = bases["banco_s5_ficticio"].head(50)
    destino, escala = gravar_base(df, tmp_path / "b.csv")
    e = escala_rating.carregar(escala)
    assert not escala_rating.problemas(e) and set(df.rating_interno) <= set(e.rating_interno)
    assert len(pd.read_csv(destino)) == 50
