import openpyxl

from prismo.base import layout, template


def test_layout_campos_esperados():
    esperados = ["id_operacao", "id_cliente", "id_grupo_economico", "tipo_pessoa", "cnpj_raiz", "ticker", "cnae",
                 "porte", "uf", "modalidade_bcb", "produto", "data_concessao", "data_vencimento", "saldo_devedor",
                 "limite_disponivel", "taxa_aa", "indexador", "tipo_amortizacao", "rating_interno", "pd_interna",
                 "dias_atraso", "estagio_4966", "provisao", "tipo_garantia", "valor_garantia",
                 "data_avaliacao_garantia", "lgd_interna", "moeda"]
    assert layout.nomes() == esperados
    for c in layout.campos():
        assert {"nome", "tipo", "obrigatorio", "descricao"} <= set(c)
    assert "SEM_GARANTIA" in layout.dominio("tipo_garantia")


def test_template_coerente_com_layout(tmp_path):
    caminho = template.gerar_template(tmp_path / "t.xlsx")
    wb = openpyxl.load_workbook(caminho)
    assert wb.sheetnames == ["Dicionario", "Base", "Escala_rating", "Curva_lgd"]
    assert [r[0] for r in wb["Dicionario"].iter_rows(min_row=2, values_only=True)] == layout.nomes() + layout.nomes_internos()
    assert [c.value for c in wb["Base"][1]] == layout.nomes() + layout.nomes_internos()
    assert wb["Base"].max_row == 1
    assert [c.value for c in wb["Escala_rating"][1]] == ["rating_interno", "pd_12m"]
    assert layout.dominio("rating_interno") is None


def test_template_e_docs_versionados_em_dia():
    wb = openpyxl.load_workbook(template.CAMINHO_TEMPLATE)
    assert [c.value for c in wb["Base"][1]] == layout.nomes() + layout.nomes_internos()
    docs = template.CAMINHO_DOCS.read_text(encoding="utf-8")
    assert all(f"`{n}`" in docs for n in layout.nomes() + layout.nomes_internos())
