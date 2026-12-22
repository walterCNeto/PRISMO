import pytest
from pydantic import ValidationError

from prismo.config import RodadaConfig, carregar_config


def test_exemplo_carrega():
    c = carregar_config("config/exemplo.yaml")
    assert c.cnpj_banco == "62232889" and c.segmento == "S3" and c.niveis_confianca == [0.99, 0.999]


def test_modelo_sem_cnpj_falha_com_mensagem_clara():
    with pytest.raises(ValidationError, match="cnpj_banco não preenchido"):
        carregar_config("config/modelo.yaml")


def test_validacoes():
    base = dict(cnpj_banco="12345678", nome_banco="x", segmento="S1", data_base="2025-12-31",
                horizonte_anos=1, evolucao_carteira="runoff", semente=1)
    assert RodadaConfig(**base).n_operacoes_hipoteticas == 20000
    for ruim in ({"cnpj_banco": "123"}, {"segmento": "S6"}, {"horizonte_anos": 6}, {"evolucao_carteira": "x"}):
        with pytest.raises(ValidationError):
            RodadaConfig(**{**base, **ruim})
