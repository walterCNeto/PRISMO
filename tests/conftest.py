import pytest

from prismo.base.perfil import PerfilBanco
from prismo.config import carregar_config
from prismo.base import layout

PERFIS = ["banco_s1_ficticio", "banco_s3_ficticio", "banco_s5_ficticio"]


@pytest.fixture(scope="session")
def cfg():
    return carregar_config("config/exemplo.yaml")


@pytest.fixture(scope="session")
def perfis():
    return {n: PerfilBanco.carregar(layout.DIR_BASE / "perfis_exemplo" / f"{n}.json") for n in PERFIS}


@pytest.fixture(scope="session")
def bases(cfg, perfis):
    from prismo.base.gerador import gerar_base
    return {n: gerar_base(p, cfg) for n, p in perfis.items()}
