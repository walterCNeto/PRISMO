"""Fumaça da página "Use o PRISMO", no modo de publicação: exemplo guiado nos cinco segmentos, upload do modelo de 20 linhas e de uma base inválida."""
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

pytest.importorskip("streamlit")
pytest.importorskip("plotly")
from streamlit.testing.v1 import AppTest  # noqa: E402

from prismo.base import layout  # noqa: E402
from prismo.uso import execucao, layout_publico, pacote, segmentos  # noqa: E402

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
    assert rotulos() == ["Perda esperada", "VaR 99,9%"] * 3 + ["Capital 99,9%"]
    titulos = [x.value for x in at.markdown]
    assert all(f"**{t}**" in titulos for t in ("Bruta", "Líquida do estágio 3 (perda econômica)", "Líquida de toda a provisão"))
    assert sum(c.value.startswith("IC 95%: ") for c in at.caption) == 4          # um por leitura e a explicação
    assert all(len(x.value.split(",")[1]) == 3 for x in at.metric)
    assert at.selectbox(key="recorte_uso") and len(at.info) >= 4
    formato, r = at.session_state["uso_res"]["Base de exemplo do segmento", segmento]
    m = r.medidas.set_index("perda")
    assert (m.capital > 0).all() and ((m["var"] - m.perda_esperada - m.capital).abs() < 1e-9).all()
    e = r.euler[(r.euler.perda == "economica") & (r.euler.recorte == "modalidade")]
    assert e.capital_alocado.sum() == pytest.approx(m.capital["economica"])
    conta = m.loc[["economica", "contabil"]]
    assert ((conta.perda_esperada_bruta - conta.perda_esperada_total - r.provisao).abs() < 1e-9).all() and (conta.perda_esperada_bruta > 0).all()
    assert (conta.perda_esperada_bruta >= conta.perda_esperada).all() and (m.var_ic_inf <= m["var"]).all() and (m["var"] <= m.var_ic_sup).all()
    at.radio(key="perda_uso").set_value("contabil").run()
    sem_erro(at)
    assert rotulos() == ["Perda esperada", "VaR 99,9%"] * 3 + ["Capital 99,9%"]
    assert "**Perda contábil (como nas demais páginas)**" in [x.value for x in at.markdown]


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
    assert at.session_state["uso_res"]["Minha base validada", "S3"][1].operacoes == 20


def test_campos_internos_na_tela():
    at = abrir(modo="Validar minha base")
    at.button(key="validar_exemplo_internos").click().run()
    sem_erro(at)
    assert "APROVADA" in at.success[0].value
    aviso = "Campos internos validados e conciliados. Entram no cálculo só no modo interno, escolhido em \"Rodar\"; o modo mercado não os usa."
    assert aviso in [x.value for x in at.info]
    tabela = at.dataframe[-1].value                             # a primeira é a dos alertas de campo descontinuado
    assert "Diferença, p.p." in tabela.columns and (tabela.Modalidade == "Total").sum() == 4


def test_modo_interno_na_tela():
    at = abrir(modo="Validar minha base")
    enviar(at, layout_publico.modelo_csv(), "v1.csv")
    at.radio(key="modo_uso").set_value("Rodar").run()
    assert not [r for r in at.radio if r.key == "modo_parametros"]                # sem campo interno, sem seletor
    at.radio(key="modo_uso").set_value("Validar minha base").run()
    at.button(key="validar_exemplo_internos").click().run()
    at.radio(key="modo_uso").set_value("Rodar").run()
    at.radio(key="modo_parametros").set_value("interno").run()
    assert any(w.value.startswith("Use apenas bases hipotéticas.") for w in at.warning)
    at.button(key="rodar").click().run()
    sem_erro(at)
    r = at.session_state["uso_res"]["Minha base validada", "S3", "interno"][1]
    assert r.modo == "interno" and any("fator da instituição desligado" in p for p in r.premissas)
    assert not any(r.fontes.fonte == "Fator do banco") and (r.medidas.capital > 0).all()
    at.radio(key="modo_parametros").set_value("mercado").run()
    at.button(key="rodar").click().run()
    sem_erro(at)
    m = at.session_state["uso_res"]["Minha base validada", "S3"][1]
    assert m.modo == "mercado" and any(m.fontes.fonte == "Fator do banco")


def test_deslocamento_ttc_pit_na_tela():
    at = abrir(modo="Validar minha base")
    enviar(at, layout_publico.modelo_csv(com_internos=True), "m.csv")
    at.file_uploader(key="definicoes_uso").upload("d.yaml", layout_publico.modelo_definicoes().replace(b"tipo_pd: PIT", b"tipo_pd: TTC"), "application/yaml")
    at.run()
    at.radio(key="modo_uso").set_value("Rodar").run()
    at.radio(key="modo_parametros").set_value("interno").run()
    at.button(key="rodar").click().run()
    sem_erro(at)
    assert "Deslocamento TTC → PIT por célula" in [x.value for x in at.subheader]
    assert at.session_state["uso_res"]["Minha base validada", "S3", "interno"][1].ttc_pit is not None


def test_internos_sem_definicoes():
    at = abrir(modo="Validar minha base")
    enviar(at, layout_publico.modelo_csv(com_internos=True), "m.csv")
    assert "REPROVADA" in at.error[0].value and "definicoes" in set(at.dataframe[0].value.campo)
    assert at.session_state["uso_base"] is None
    at.file_uploader(key="definicoes_uso").upload("d.yaml", layout_publico.modelo_definicoes(), "application/yaml")
    at.run()
    sem_erro(at)
    assert "APROVADA" in at.success[0].value and len(at.session_state["uso_base"]) == 20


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


@pytest.mark.parametrize("guardado", ["antigo", "outra_versao"])
def test_resultado_de_formato_antigo_e_descartado(guardado):
    """Sessão aberta antes de uma atualização: o resultado sem perda_esperada_bruta não pode derrubar a página."""
    medidas = pd.DataFrame([{"perda": p, "perda_esperada": 1.0, "var": 2.0, "es": 2.5, "capital": 1.0} for p in ("economica", "contabil", "default")])
    antigo = SimpleNamespace(segmento="S3", operacoes=2000, medidas=medidas, distribuicao=None, provisao=1.0, euler=None, fontes=None, top10=10.0, segundos=1.0)
    chave = ("Base de exemplo do segmento", "S3")
    at = abrir()
    at.session_state["uso_res"] = {chave: antigo if guardado == "antigo" else (1, antigo)}
    at.run()
    sem_erro(at)
    assert "O app foi atualizado; rode de novo." in [w.value for w in at.warning]
    assert not at.metric and chave not in at.session_state["uso_res"]


@pytest.mark.parametrize("segmento", segmentos.SEGMENTOS)
def test_piso_de_saldo_das_bases(segmento):
    b = pacote.base_exemplo(segmento, execucao.data_base())
    assert (b.saldo_devedor >= b.modalidade_bcb.map(b.attrs["piso_saldo"])).all() and (b.saldo_devedor >= 100).all()
    top10 = 100 * b.groupby("id_grupo_economico").saldo_devedor.sum().nlargest(10).sum() / b.saldo_devedor.sum()
    assert abs(top10 - b.attrs["concentracao_alvo"]["pct_top10"]) <= 1
    gravada = pd.read_csv(execucao.BASES / f"base_exemplo_{segmento.lower()}.csv")
    assert gravada.saldo_devedor.to_numpy() == pytest.approx(b.saldo_devedor.to_numpy())
