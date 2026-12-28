"""Fumaça do app em modo de publicação: cada página abre para os três bancos lendo só app/dados_publicacao/."""
import re
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
pytest.importorskip("plotly")
from streamlit.testing.v1 import AppTest  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
BANCOS = ["Banco S1", "Banco S3", "Banco S5"]
PAGINAS = ["visao_geral", "carteira", "cauda", "cenarios", "sensibilidades", "validacao", "calibragem"]
AVISO = "Resultados ilustrativos sobre bases hipotéticas, calibrados com dados públicos. Uso mediante autorização de WCN Softwares."

pytestmark = pytest.mark.lento


def tudo(at) -> str:
    partes = []

    def andar(no):
        proto = getattr(no, "proto", None)
        if proto is not None:
            partes.append(no.value.to_csv(index=False) if type(no).__name__ == "Dataframe" else str(proto))
        for filho in getattr(no, "children", {}).values():
            andar(filho)

    andar(at._tree)
    return "\n".join(re.sub(r"(?:\\[0-7]{3})+", lambda m: bytes(int(o, 8) for o in m[0].split("\\")[1:]).decode("utf-8", "replace"), p) for p in partes)


@pytest.mark.parametrize("pagina", PAGINAS)
def test_pagina_publicada(pagina, monkeypatch):
    monkeypatch.setenv("PRISMO_PUBLICACAO", "1")
    at = AppTest.from_file(str(RAIZ / "app" / "prismo_app.py"), default_timeout=120)
    at.switch_page(f"paginas/{pagina}.py")
    at.run()
    assert at.selectbox(key="instituicao").options == BANCOS
    for banco in BANCOS:
        at.selectbox(key="instituicao").set_value(banco)
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        assert not at.error, [e.value for e in at.error]
        assert AVISO in [w.value for w in at.warning]
        assert not [t for t in at.toggle if t.key == "normalizar"] and not at.get("file_uploader")
        texto = tudo(at)
        assert banco in texto
        for proibido in ["R$", "R\\$", "milhões", "patrimônio de referência", "Instituição S", "não está gravada", "não estão gravadas"]:
            assert proibido not in texto, (banco, proibido)


def test_filtros_publicados(monkeypatch):
    monkeypatch.setenv("PRISMO_PUBLICACAO", "1")
    at = AppTest.from_file(str(RAIZ / "app" / "prismo_app.py"), default_timeout=120)
    at.run()
    at.radio(key="evolucao").set_value("runoff")
    at.radio(key="leitura").set_value("incondicional")
    at.select_slider(key="anos").set_value(5)
    at.radio(key="perda").set_value("contabil")
    at.run()
    assert not at.exception, [e.value for e in at.exception]
