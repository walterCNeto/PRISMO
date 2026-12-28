"""Fumaça da página "Use o PRISMO", no modo de publicação: exemplo guiado nos cinco segmentos, upload do modelo de 20 linhas e de uma base inválida."""
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("streamlit")
pytest.importorskip("plotly")
from streamlit.testing.v1 import AppTest  # noqa: E402

from prismo.base import layout  # noqa: E402
from prismo.uso import execucao, layout_publico, segmentos  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.lento


@pytest.fixture(autouse=True)
def publicacao(monkeypatch):
    monkeypatch.setenv("PRISMO_PUBLICACAO", "1")


def abrir(segmento="S3", modo="Exemplo guiado"):
    at = AppTest.from_file(str(RAIZ / "app" / "prismo_app.py"), default_timeout=600)
    at.switch_page("paginas/usar.py")
    at.run()
    at.selectbox(key="segmento_uso").set_value(segmento)
    at.radio(key="modo_uso").set_value(modo)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def enviar(at, conteudo: bytes, nome: str):
    at.file_uploader(key="arquivo_uso").upload(nome, conteudo, "text/csv")
    at.run()
    assert not at.exception, [e.value for e in at.exception]


def sem_erro(at):
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]


@pytest.mark.parametrize("segmento", segmentos.SEGMENTOS)
def test_exemplo_guiado(segmento):
    at = abrir(segmento)
    assert any(segmentos.AVISO_GENERICO in w.value for w in at.warning) == segmentos.generico(segmento)
    at.button(key="rodar_exemplo").click().run()
    sem_erro(at)
    rotulos = lambda: [x.label.removesuffix(", % da exposição") for x in at.metric]  # noqa: E731
    assert rotulos() == ["Perda esperada bruta", "Perda esperada líquida", "VaR 99,9% líquido", "Capital 99,9%"]
    assert all(len(x.value.split(",")[1]) == 3 for x in at.metric)
    assert at.selectbox(key="recorte_uso") and len(at.info) >= 4
    r = at.session_state["uso_res"]["Base de exemplo do segmento", segmento]
    m = r.medidas.set_index("perda")
    assert (m.capital > 0).all() and ((m["var"] - m.perda_esperada - m.capital).abs() < 1e-9).all()
    e = r.euler[(r.euler.perda == "economica") & (r.euler.recorte == "modalidade")]
    assert e.capital_alocado.sum() == pytest.approx(m.capital["economica"])
    conta = m.loc[["economica", "contabil"]]
    assert ((conta.perda_esperada_bruta - conta.perda_esperada - r.provisao).abs() < 1e-9).all() and (conta.perda_esperada_bruta > 0).all()
    at.radio(key="perda_uso").set_value("contabil").run()
    sem_erro(at)
    assert rotulos() == [f"{n} {s}" for n, a in (("Perda esperada", "a"), ("VaR 99,9%", "o"), ("Capital 99,9%", "o")) for s in (f"brut{a}", f"líquid{a}")]
    assert at.metric[4].value == at.metric[5].value


def test_modelo_de_20_linhas():
    modelo = layout_publico.modelo_csv()
    at = abrir(modo="Validar minha base")
    assert any(w.value.startswith("Use apenas bases hipotéticas.") for w in at.warning)
    enviar(at, modelo, "modelo.csv")
    sem_erro(at)
    assert "APROVADA" in at.success[0].value and len(at.session_state["uso_base"]) == 20
    at.radio(key="modo_uso").set_value("Rodar")
    at.run()
    assert at.radio(key="origem_uso").value == "Minha base validada"
    at.button(key="rodar").click().run()
    sem_erro(at)
    assert at.session_state["uso_res"]["Minha base validada", "S3"].operacoes == 20


def test_base_invalida():
    b = layout_publico.exemplos()
    b.loc[0, "saldo_devedor"] = "-1"
    b.loc[1, "uf"] = "XX"
    b.loc[2, "data_concessao"] = "31/12/2025"
    b.loc[b.index[b.tipo_pessoa == "PJ"][0], "cnae"] = "0400000"        # divisão sem seção
    b = b.drop(columns="provisao")
    at = abrir(modo="Validar minha base")
    enviar(at, b.to_csv(index=False).encode(), "ruim.csv")
    assert not at.exception and "REPROVADA" in at.error[0].value
    achados = at.dataframe[0].value
    assert {"saldo_devedor", "uf", "data_concessao", "cnae", "provisao"} <= set(achados.campo)
    assert at.session_state["uso_base"] is None


@pytest.mark.parametrize("conteudo", [b"", b"a,b\n", b'"aspas sem fim\n1,2', b"\x00\x01\x02"])
def test_arquivo_ilegivel(conteudo):
    at = abrir(modo="Validar minha base")
    enviar(at, conteudo, "x.csv")
    assert not at.exception and at.error and at.session_state["uso_base"] is None


def test_limite_de_linhas():
    b = layout_publico.exemplos()
    b = pd.concat([b] * (execucao.MAX_LINHAS // len(b) + 1))
    with pytest.raises(ValueError, match="5.000 linhas"):
        execucao.ler_arquivo(b.to_csv(index=False).encode(), "grande.csv")


def test_ponto_e_virgula_com_virgula_decimal():
    b = layout_publico.exemplos()
    br = b.copy()
    for c in (c["nome"] for c in layout.campos() if c["tipo"] == "float"):
        br[c] = br[c].str.replace(".", ",", regex=False)
    lida = execucao.ler_arquivo(br.to_csv(index=False, sep=";").encode("latin-1"), "br.csv")
    assert execucao.tipar(lida).saldo_devedor.sum() == pytest.approx(b.saldo_devedor.astype(float).sum())


def test_bases_sem_documentos_reais():
    for s in segmentos.SEGMENTOS:
        b = pd.read_csv(execucao.BASES / f"base_exemplo_{s.lower()}.csv", dtype=str)
        assert len(b) <= 2000 and set(b.tipo_pessoa) == {"PF", "PJ"}
        assert b.cnpj_raiz.isna().all() and b.ticker.isna().all()


@pytest.mark.parametrize("pessoa,linhas", [("PF", 1), ("PJ", 1), ("PF", 10)])
def test_base_minima(pessoa, linhas):
    b = layout_publico.exemplos()
    b = b[b.tipo_pessoa == pessoa].head(linhas)
    conj = execucao.carregar_parametros()[0]
    assert execucao.validar_base(b.reset_index(drop=True), conj).ok
    r = execucao.executar(execucao.tipar(b.reset_index(drop=True)), "S4")
    assert r.operacoes == linhas


def test_amostra_do_aquecimento_roda():
    """A página ignora falha no aquecimento; aqui ela aparece."""
    b = layout_publico.exemplos()
    a = pd.concat([b[b.tipo_pessoa == "PF"].head(5), b[b.tipo_pessoa == "PJ"].head(5)], ignore_index=True)
    assert execucao.executar(execucao.tipar(a), "S3", cenarios=50).operacoes == 10
