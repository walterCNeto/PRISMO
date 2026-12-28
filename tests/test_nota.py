"""Nota técnica: redação, números do exemplo, PDF publicado e página do app."""
import json
import re
from pathlib import Path

import pytest

from prismo import nota
from tests.test_publicacao_dados import CNPJ, lista, normal, texto_pdf

RAIZ = Path(__file__).resolve().parents[1]
PROIBIDOS = r"(?i)\b(calibração|mas|porém|contudo|entretanto|todavia|no entanto|triunfa\w*)\b"


def prosa() -> list[str]:
    """Parágrafos, itens e células da nota, sem fórmulas, endereços e referências."""
    out = []
    for titulo, blocos in nota.capitulos():
        out.append(titulo)
        referencias = False
        for tipo, x in blocos:
            if tipo == "sub":
                referencias = x == "Referências"
            if referencias:
                continue
            if tipo in ("sub", "p"):
                out.append(x)
            elif tipo == "lista":
                out += x
            elif tipo == "tabela":
                out += [x.titulo, *x.colunas, *[c for linha in x.linhas for c in linha]]
    return [re.sub(r"\$[^$]+\$|https?://\S+", "", s) for s in out]


def anonimo(texto: str) -> None:
    codigos, nomes = lista()
    assert "R$" not in texto and "R\\$" not in texto
    assert not CNPJ.findall(texto)
    assert not {p.strip() for p in re.split(r"[\s,;\"{}\[\]:()]+", texto)} & codigos
    corrido = normal(texto)
    assert not [n for n in nomes if n in corrido]


def test_estrutura():
    assert [t for t, _ in nota.capitulos()] == ["Sumário executivo", "Visão geral", "Dados públicos e calibragem", "Metodologia", "Validação e limitações",
                                                 "Guia de uso do app", "Leitura dos resultados", "Referencial teórico"]


def test_redacao():
    for s in prosa():
        assert not re.search(PROIBIDOS, s), s
        assert ": " not in s, s
        assert "<<" not in s, s


def test_numeros_do_exemplo():
    m = json.loads(nota.EXEMPLO.read_text(encoding="utf-8"))["medidas"]["economica"]
    assert m["capital"] == pytest.approx(m["var"] - m["perda_esperada"], abs=1e-5)
    assert nota.num(m["capital"]) in " ".join(prosa())


def test_pdf():
    texto = " ".join(texto_pdf(nota.PDF).split())
    for trecho in ["Public-data Risk Integrated Scenario MOdel", "Nota técnica", "Walter C. Neto", "Todos os direitos reservados", "Data-base 30/09/2026",
                   f"Versão {nota.VERSAO}", "Sumário", "Referências", nota.num(nota.exemplo()["medidas"]["economica"]["capital"])]:
        assert trecho in texto, trecho
    assert not re.search(PROIBIDOS, texto)
    anonimo(texto)


@pytest.mark.lento
@pytest.mark.parametrize("publicacao", ["1", "0"])
def test_pagina(publicacao, monkeypatch):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("PRISMO_PUBLICACAO", publicacao)
    at = AppTest.from_file(str(RAIZ / "app" / "prismo_app.py"), default_timeout=120)
    at.switch_page("paginas/nota_tecnica.py")
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error and not at.selectbox
    assert len(at.tabs) == len(nota.capitulos()) and len(at.latex) > 5 and len(at.table) > 15
    botao = at.get("download_button")
    assert [b.proto.label for b in botao] == ["Baixar a nota técnica (PDF)"]
    assert botao[0].proto.url.endswith(".pdf")
    assert nota.PDF.read_bytes().startswith(b"%PDF")
    textos = [e.value for tipo in ("title", "header", "subheader", "markdown", "caption", "latex", "warning") for e in at.get(tipo)]
    textos += [t.value.reset_index().to_csv(sep=";", index=False) for t in at.table]
    anonimo("\n".join(textos + [t.label for t in at.tabs]))


@pytest.mark.lento
def test_exemplo_reproduz():
    """O exemplo gravado continua saindo do motor e da base de exemplo publicados."""
    from prismo.nota.__main__ import calcular_exemplo
    novo, gravado = calcular_exemplo(), nota.exemplo()
    assert novo["operacoes"] == gravado["operacoes"]
    for perda, m in gravado["medidas"].items():
        for k, v in m.items():
            assert novo["medidas"][perda][k] == pytest.approx(v, abs=0.002), (perda, k)
