"""Fumaça do app: cada página abre para cada instituição, com e sem Normalizar, e os cartões conferem com os CSVs do motor."""
import json
import re
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("streamlit")
pytest.importorskip("plotly")
from streamlit.testing.v1 import AppTest  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
DATA_BASE = "2026-09-30"
PASTAS = sorted((RAIZ / "saida" / "motor").glob(f"*_{DATA_BASE}"))
PAGINAS = ["visao_geral", "carteira", "cauda", "cenarios", "sensibilidades", "validacao", "calibragem", "documentos"]

pytestmark = pytest.mark.skipif(not PASTAS, reason="sem saídas do motor")


def rodada(pasta):
    return json.loads((pasta / "rodada_estocastico_constante_mercado.json").read_text(encoding="utf-8"))


INSTITUICOES = sorted(f"Instituição {rodada(p)['segmento']}" for p in PASTAS)


def br(x):
    s = f"{abs(x):,.3f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return ("−" if x < 0 and any(c in "123456789" for c in s) else "") + s


def abrir(pagina, instituicao=None, **filtros):
    at = AppTest.from_file(str(RAIZ / "app" / "prismo_app.py"), default_timeout=120)
    at.switch_page(f"paginas/{pagina}.py")
    at.run()
    if instituicao:
        at.selectbox(key="instituicao").set_value(instituicao)
    for chave, v in filtros.items():
        if chave == "normalizar":
            at.toggle(key=chave).set_value(v)
        elif chave == "anos":
            at.select_slider(key=chave).set_value(v)
        else:
            at.radio(key=chave).set_value(v)
    if instituicao or filtros:
        at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def tudo(at) -> str:
    """Todo o texto enviado à tela, incluindo gráficos (especificação em JSON) e tabelas."""
    partes = []

    def andar(no):
        proto = getattr(no, "proto", None)
        if proto is not None:
            partes.append(str(proto) if type(no).__name__ != "Dataframe" else no.value.to_csv(index=False))
        for filho in getattr(no, "children", {}).values():
            andar(filho)

    andar(at._tree)
    # o str de um proto escapa os acentos em octal
    return "\n".join(re.sub(r"(?:\\[0-7]{3})+", lambda m: bytes(int(o, 8) for o in m[0].split("\\")[1:]).decode("utf-8", "replace"), p) for p in partes)


def nomes_proibidos():
    return [rodada(p)["banco"] for p in PASTAS] + [p.name.split("_")[0] for p in PASTAS]


@pytest.mark.parametrize("normalizar", [True, False], ids=["normalizado", "em_reais"])
@pytest.mark.parametrize("instituicao", INSTITUICOES)
@pytest.mark.parametrize("pagina", PAGINAS)
def test_pagina_abre(pagina, instituicao, normalizar):
    at = abrir(pagina, instituicao, normalizar=normalizar)
    assert not at.error, [e.value for e in at.error]
    texto = tudo(at)
    assert instituicao in texto
    assert any(c.value.startswith("Copyright (c) 2026 Walter C. Neto") for c in at.caption)
    assert not [n for n in nomes_proibidos() if n.lower() in texto.lower()]
    assert "calibração" not in texto
    if normalizar:
        for proibido in ["R$", "R\\$", "R\\\\$", "milhões", "patrimônio de referência"]:
            assert proibido not in texto, proibido
        assert not re.search(r"% (do )?PR\b", texto)


def test_varredura_enxerga_reais():
    """Sem Normalizar a mesma varredura encontra os valores em reais nas tabelas e nos gráficos."""
    assert "milhões" in tudo(abrir("cenarios", normalizar=False))


@pytest.mark.parametrize("filtros", [{"evolucao": "runoff", "leitura": "incondicional", "anos": 3, "perda": "default", "nivel": 0.99},
                                     {"evolucao": "constante", "anos": 5, "perda": "contabil"}], ids=["runoff", "contabil_5"])
@pytest.mark.parametrize("pagina", PAGINAS)
def test_outros_filtros(pagina, filtros):
    abrir(pagina, **filtros)


@pytest.mark.parametrize("pasta", PASTAS, ids=lambda p: p.name)
@pytest.mark.parametrize("normalizar", [True, False], ids=["normalizado", "em_reais"])
@pytest.mark.parametrize("rod,evolucao,leitura,anos,perda,nivel", [("constante_mercado", "constante", "condicional", 1, "economica", 0.999),
                                                                    ("runoff_mercado_incondicional", "runoff", "incondicional", 5, "contabil", 0.99)])
def test_cartoes(pasta, normalizar, rod, evolucao, leitura, anos, perda, nivel):
    info = rodada(pasta)
    at = abrir("visao_geral", f"Instituição {info['segmento']}", normalizar=normalizar, evolucao=evolucao, leitura=leitura, anos=anos, perda=perda, nivel=nivel)
    m = pd.read_csv(pasta / f"medidas_estocastico_{rod}.csv", encoding="utf-8-sig")
    m = m[(m.horizonte_anos == anos) & (m.perda == perda) & ((m.nivel - nivel).abs() < 1e-9)].iloc[0]
    fator = 100 / info["resumo_carteira"]["saldo"] if normalizar else 1e-6
    assert [x.value for x in at.metric] == [br(m[k] * fator) for k in ("perda_esperada", "var", "es", "capital")]
    if not normalizar:
        legendas = [c.value for c in at.caption]
        assert all(f"{br(m[f'{k}_pct_pr'])}% do PR" in legendas for k in ("perda_esperada", "var", "es", "capital"))
