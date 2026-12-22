"""Inventário sem rede, sobre uma árvore mínima de pastas irmãs."""
import pandas as pd
import pytest

from prismo.coleta import inventario, snapshot


@pytest.fixture
def irmas(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot, "verificar_janela", lambda agora=None: None)
    repo = tmp_path / "KMV" / "saida" / "historico"
    repo.mkdir(parents=True)
    for dia in ("2026-12-17", "2026-12-18"):
        (repo / f"sinal_emissor_{dia}.csv").write_text("cnpj_kmv,ticker,grau\n00000000000191,XXXX3,G1\n",
                                                       encoding="utf-8")
    (tmp_path / "KMV" / "tests").mkdir()
    (tmp_path / "KMV" / "tests" / "x.csv").write_text("a\n1\n", encoding="utf-8")
    (tmp_path / "Adicionais").mkdir()
    (tmp_path / "Adicionais" / "cliente_secreto.csv").write_text("nome\nfulano\n", encoding="utf-8")
    return tmp_path


def test_familia_troca_datas_e_entidades():
    assert inventario.familia("saida/historico/resultado_2026-12-18.csv") == "saida/historico/resultado_<data>.csv"
    assert inventario.familia("work/kmv_painel/00001180000126.parquet") == "work/kmv_painel/<id>.parquet"
    assert inventario.familia("data/silver/bcb_cosif/202401.parquet") == "data/silver/bcb_cosif/<data>.parquet"


def test_inventario_classifica_e_nao_grava_valores(irmas, tmp_path_factory):
    d, outras = inventario.inventariar(irmas)
    sinal = d[d.arquivo.str.contains("sinal_emissor")]
    assert len(sinal) == 2 and set(sinal.prioridade) == {"alta"} and sinal.justificativa.str.len().gt(0).all()
    assert sinal.periodo_inicio.iloc[0] == "2026-12-17" and sinal.periodo_fim.iloc[0] == "2026-12-18"
    assert sinal.chave.iloc[0] == "CNPJ, ticker, grau"
    assert d.set_index("arquivo").loc["tests/x.csv", "uso_proposto"] == "não usar"
    assert outras.pasta.tolist() == ["Adicionais"] and "não aberta" in outras.tratamento.iloc[0]
    md, csv = inventario.gravar(d, outras, tmp_path_factory.mktemp("docs"))
    texto = md.read_text(encoding="utf-8") + csv.read_text(encoding="utf-8-sig")
    assert "cliente_secreto" not in texto and "fulano" not in texto and "XXXX3" not in texto
    assert len(pd.read_csv(csv)) == len(d)
