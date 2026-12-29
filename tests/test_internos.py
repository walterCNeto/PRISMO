"""v2-1: sinônimos do CreditLens, arquivo de definições, validações dos campos internos e conciliação da provisão."""
import pandas as pd
import pytest

from prismo.base import internos, layout
from prismo.uso import execucao, layout_publico, segmentos


@pytest.fixture(scope="module")
def conj():
    return execucao.carregar_parametros()[0]


@pytest.fixture(scope="module")
def defs():
    return internos.ler_definicoes(layout_publico.modelo_definicoes())


@pytest.fixture
def base():
    return layout_publico.exemplos(com_internos=True)


def linha(b, estagio):
    return b.index[b.estagio_4966 == str(estagio)][0]


def erros(rel):
    return {(a.campo, a.regra) for a in rel.erros}


@pytest.mark.parametrize("segmento", segmentos.SEGMENTOS)
def test_bases_com_internos_aprovadas_e_conciliadas(segmento, conj, defs):
    df = execucao.ler_arquivo(execucao.base_exemplo(segmento, com_internos=True), "b.csv")
    curva = execucao.ler_curva(layout_publico.modelo_curva(), "c.csv")
    rel = execucao.validar_base(df, conj, defs, curva)
    assert rel.ok and {a.campo for a in rel.alertas} <= set(layout.DESCONTINUADOS), rel.to_dataframe()
    original = pd.read_csv(execucao.BASES / f"base_exemplo_{segmento.lower()}.csv", dtype=str, keep_default_na=False)
    com = pd.read_csv(execucao.BASES / f"base_exemplo_{segmento.lower()}_internos.csv", dtype=str, keep_default_na=False)
    pd.testing.assert_frame_equal(com[original.columns], original)
    assert (com.cnpj_tomador == "").all()
    t = internos.conciliar(df)
    assert (t.cobertura_pct.round(6) == 100).all() and t.iloc[-1].operacoes == len(df)


def test_motor_recebe_o_mesmo_que_na_v1(base):
    """Os campos internos não chegam ao motor: a base tipada é a mesma com e sem eles."""
    sem = base.drop(columns=layout.nomes_internos())
    pd.testing.assert_frame_equal(execucao.tipar(base), execucao.tipar(sem))


def test_conciliacao_na_mao():
    b = pd.DataFrame({"modalidade_bcb": ["PF - Veículos"] * 4, "estagio_4966": ["1", "2", "3", "1"], "saldo_devedor": ["1000", "1000", "1000", "500"],
                      "limite_disponivel": ["1000", "0", "0", "0"], "provisao": ["10", "100", "600", "5"], "pd_12m": ["0.02", "0.02", "1", ""],
                      "pd_lifetime": ["0.1", "0.2", "1", ""], "lgd": ["0.5", "0.5", "", ""], "lgd_default_atual": ["", "", "0.7", ""], "ccf": ["0.5", "", "", ""]})
    t = internos.conciliar(b).set_index(["modalidade", "estagio"])
    assert t.loc[("Total", "1"), "provisao_parametros_pct"] == pytest.approx(100 * 0.02 * 0.5 * 1500 / 1000)
    assert t.loc[("Total", "2"), "provisao_parametros_pct"] == pytest.approx(10.0)
    assert t.loc[("Total", "3"), "provisao_parametros_pct"] == pytest.approx(70.0)
    assert t.loc[("Total", "1"), "conciliadas"] == 1 and t.loc[("Total", "1"), "cobertura_pct"] == pytest.approx(100 * 1000 / 1500)
    assert t.loc[("Total", "1"), "provisao_informada_pct"] == pytest.approx(1.0)


@pytest.mark.parametrize("estagio,campo,valor,esperado", [
    (1, "pd_12m", "1.5", ("pd_12m", "valor > 1")),
    (1, "pd_lifetime", "0.0000001", ("pd_12m", "pd_12m <= pd_lifetime")),
    (1, "pd_lifetime", "1", ("pd_lifetime", "estágios 1 e 2 exigem pd_lifetime < 1")),
    (3, "pd_12m", "0.9", ("pd_12m", "estágio 3 exige pd_12m = 1")),
    (3, "meses_em_default", "", ("meses_em_default", "estágio 3 exige meses_em_default")),
    (1, "lgd", "-0.1", ("lgd", "valor < 0")),
    (3, "lgd_default_atual", "2", ("lgd_default_atual", "valor > 1")),
    (1, "ccf", "1.2", ("ccf", "valor > 1")),
    (1, "tipo_lgd", "media", ("tipo_lgd", "valor fora do domínio")),
    (1, "maturidade_meses", "0", ("maturidade_meses", "maturidade_meses > 0")),
    (1, "maturidade_meses", "", ("maturidade_meses", "pd_lifetime exige maturidade_meses")),
    (1, "cnpj_tomador", "11222333000182", ("cnpj_tomador", "CNPJ inválido (14 caracteres e dígito verificador)")),
])
def test_validacoes(base, conj, defs, estagio, campo, valor, esperado):
    i = linha(base, estagio)
    base.loc[i, campo] = valor
    rel = execucao.validar_base(base, conj, defs)
    assert esperado in erros(rel), rel.to_dataframe()
    po = rel.por_operacao()
    assert ((po.id_operacao == base.id_operacao[i]) & (po.campo == esperado[0])).any()


def test_cnpj():
    assert internos.cnpj_valido("11222333000181") and internos.cnpj_valido("00000000000191")
    assert not any(map(internos.cnpj_valido, ["11222333000182", "1122233300018", "00000000000000", "abcdefghijklmn"]))
    assert internos.cnpj_valido("12ABC34501DE35") and internos.cnpj_com_dv("12ABC34501DE") == "12ABC34501DE35"    # exemplo da Receita
    assert not any(map(internos.cnpj_valido, ["12ABC34501DE36", "12ABC34501DEAA", "12abc34501de35"]))


def test_cnpj_alfanumerico_na_base(base, conj, defs):
    i = base.index[base.tipo_pessoa == "PJ"][0]
    base.loc[i, "cnpj_tomador"], base.loc[i, "cnpj_raiz"] = "12.abc.345/01de-35", "12ABC345"
    rel = execucao.validar_base(base, conj, defs)
    assert rel.ok, rel.to_dataframe()


def test_descontinuados_preenchem_o_campo_novo():
    b = pd.DataFrame({"estagio_4966": ["1", "2", "3"], "pd_interna": ["0.02", "0.03", "0.5"], "lgd_interna": ["0.4", "", "0.6"], "pd_12m": ["", "0.09", "1"]})
    u = layout.unificar_descontinuados(b)
    assert u.pd_12m.tolist() == ["0.02", "0.09", "1"] and u.lgd.fillna("").tolist() == ["0.4", "", ""]


def test_tipo_lgd_vazio(base, conj, defs):
    base["tipo_lgd"] = ""
    rel = execucao.validar_base(base, conj, defs)
    assert rel.ok and any(a.campo == "tipo_lgd" for a in rel.alertas)
    assert ("tipo_lgd", "lgd exige tipo_lgd") in erros(execucao.validar_base(base, conj))


def test_definicoes(base, conj, defs):
    rel = execucao.validar_base(base, conj)
    assert ("definicoes", "arquivo de definições obrigatório quando há parâmetro interno") in erros(rel)
    ruim = {**defs, "tipo_pd": "X", "horizonte_pd_meses": 0, "extra": 1, "regra_sicr": {"limiar": 1}}
    del ruim["definicao_default"]
    campos = {c for c, _ in erros(execucao.validar_base(base, conj, ruim))}
    assert {f"definicoes.{k}" for k in ("tipo_pd", "definicao_default", "horizonte_pd_meses", "extra", "regra_sicr")} <= campos
    for conteudo in (b"a: [", b"- 1", b"\xff\xfe", b"x" * (internos.MAX_DEFINICOES + 1)):
        with pytest.raises(ValueError):
            internos.ler_definicoes(conteudo)


def test_base_v1_nao_pede_definicoes(conj):
    """pd_interna e lgd_interna são da v1: não exigem o arquivo."""
    b = layout_publico.exemplos()
    assert b.pd_interna.ne("").any() and execucao.validar_base(b, conj).ok


def test_curva(base, conj, defs):
    curva = pd.DataFrame({"modalidade": ["todos", "todos"], "mes_em_default": ["0", "6"], "lgd": ["0.8", "0.5"]})
    rel = execucao.validar_base(base, conj, defs, curva)
    assert rel.ok and any(a.campo == "curva_lgd" and "monótona" in a.regra for a in rel.alertas)
    assert not execucao.validar_base(base, conj, defs, curva.assign(lgd="2")).ok
    assert not execucao.validar_base(layout_publico.exemplos(), conj, None, curva).ok          # curva é parâmetro interno
    cl = execucao.ler_curva(b"segmento_irb;meses;lgd_elbe\ntodos;0;0,55\ntodos;6;0,65\n", "c.csv")
    assert list(cl.columns) == ["modalidade", "mes_em_default", "lgd"] and cl.lgd.tolist() == ["0.55", "0.65"]
    assert not internos.problemas_curva(cl)


def test_nomes_do_creditlens(conj, defs):
    b = layout_publico.exemplos()
    b = b.drop(columns=["pd_interna", "lgd_interna"]).rename(columns={
        "id_operacao": "id_contrato", "id_cliente": "id_contraparte", "saldo_devedor": "exposicao", "estagio_4966": "estagio", "rating_interno": "rating",
        "tipo_garantia": "garantia_tipo", "valor_garantia": "garantia_valor"})
    b["garantia_tipo"] = b.garantia_tipo.replace({"SEM_GARANTIA": "", "AVAL": "fidejussoria", "APLICACAO_FINANCEIRA": "financeira"})
    b.loc[b.garantia_tipo == "", "garantia_valor"] = ""
    b["pd"], b["lgd"], b["prazo_anos"] = "0.02", "0,45", "2,5"
    b.loc[b.estagio == "3", "pd"] = "1"
    b["meses_em_default"] = b.estagio.map({"3": "4"}).fillna("")
    lida = execucao.ler_arquivo(b.assign(exposicao=b.exposicao.str.replace(".", ",", regex=False), pd=b.pd.str.replace(".", ",", regex=False))
                                .to_csv(index=False, sep=";").encode("utf-8"), "cl.csv")
    assert {"id_operacao", "id_cliente", "saldo_devedor", "pd_12m", "lgd", "maturidade_meses", "tipo_garantia"} <= set(lida.columns)
    assert float(lida.maturidade_meses.iloc[0]) == 30 and lida.lgd.iloc[0] == "0.45"
    rel = execucao.validar_base(lida, conj, defs)
    assert rel.ok, rel.to_dataframe()


def test_creditlens_sem_contrato():
    b = layout.aplicar_sinonimos(pd.DataFrame({"ID_Contraparte": ["A", "B"], "exposicao": ["1", "2"]}))
    assert b.id_operacao.tolist() == ["A", "B"] and list(b.id_cliente) == ["A", "B"]
    assert layout.aplicar_sinonimos(pd.DataFrame({"pd": ["1"], "pd_12m": ["2"]})).pd_12m.tolist() == ["2"]
