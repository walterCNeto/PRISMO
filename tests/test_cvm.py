"""S2d sem rede: recortes reais dos arquivos abertos da CVM (tests/fixtures/cvm) e casos montados à mão."""
import io
import json
import zipfile
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from prismo.coleta import capital, cotahist_hist, cvm, eventos, ligacao, retornos
from prismo.coleta.__main__ import main
from prismo.coleta.comum import RAIZ, Cliente, Contexto

FX = Path(__file__).parent / "fixtures" / "cvm"
PETRO, TNLP, TMAR, ELET = "33000167", "02558134", "33000118", "00001180"


# ------------------------------------------------------------------ coleta
class Resposta:
    def __init__(self, status, conteudo=b""):
        self.status_code, self.content = status, conteudo

    def iter_content(self, n):
        yield self.content

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Sessao:
    """Serve o cadastro e zips montados com os recortes; o que não tem recorte responde 404."""

    def __init__(self):
        self.headers, self.urls = {}, []

    def request(self, metodo, url, **kw):
        self.urls.append(url)
        nome = url.rsplit("/", 1)[1]
        if nome == "cad_cia_aberta.csv":
            return Resposta(200, (FX / nome).read_bytes())
        tipo, ano = nome.split("_")[0], nome.rsplit("_", 1)[1][:4]
        membros = [a for a in FX.glob(f"{tipo}_cia_aberta_*{ano}.csv")]
        if not membros:
            return Resposta(404)
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for a in membros:
                z.write(a, a.name)
        return Resposta(200, b.getvalue())


@pytest.fixture(scope="module")
def cache(tmp_path_factory):
    ctx = Contexto(dir=tmp_path_factory.mktemp("cvm"), cliente=Cliente(sessao=Sessao(), backoff=0, tentativas=1))
    cvm.coletar_cadastro(ctx)
    for tipo, ano in (("fca", 2012), ("fca", 2020), ("fre", 2012), ("fre", 2020), ("dfp", 2020), ("itr", 2020)):
        cvm.coletar_zip(ctx, tipo, ano, hoje=date(2026, 12, 22))
    return ctx


def test_cadastro_com_canceladas_e_manifesto(cache):
    cad = cache.ler("cvm", "cadastro")
    r = cvm.resumo_cadastro(cad)
    assert r["companhias"] == r["ativas"] + r["canceladas"] + r["suspensas"] and r["canceladas"] >= 3
    c = cvm.companhias(cad)
    assert not c.cnpj_raiz.duplicated().any()
    assert c.set_index("cnpj_raiz").loc[TNLP, "data_cancelamento"] == "2012-02-27"
    assert cache.manifesto("cvm", "cadastro")["url"] == cvm.URL_CADASTRO
    assert not list(Path(cache.dir).rglob("*.zip"))  # o bruto não fica no cache


def test_tabelas_e_cache_por_ano(cache):
    fca = cvm.ler_anos(cache, "fca_valores")
    assert set(fca.ano) == {2012, 2020} and "PETR4" in set(fca.codneg.dropna())
    assert set(cvm.ler_anos(cache, "capital_itr").ano) == {2020}
    n = len(cache.cliente.sessao.urls)
    cvm.coletar_zip(cache, "fca", 2012, hoje=date(2026, 12, 22))
    assert len(cache.cliente.sessao.urls) == n


def test_depara_de_setor_cobre_o_cadastro_e_marca_ambiguos():
    m = cvm.depara_setor_cvm()
    assert not m.setor_cvm.duplicated().any() and m.secao_cnae.str.fullmatch("[A-U]").all()
    assert set(m.ambiguo) == {"sim", "nao"} and (m[m.ambiguo == "sim"].observacao != "").all()
    assert set(cvm.ler_csv(FX / "cad_cia_aberta.csv", cvm.CADASTRO).setor_cvm.dropna()) <= set(m.setor_cvm)


def test_cotahist_guarda_o_nome_de_pregao():
    linha = list(" " * 245)

    def por(ini, texto):
        linha[ini:ini + len(texto)] = texto

    for ini, texto in ((0, "01"), (2, "20080102"), (10, "02"), (12, "PETR4"), (24, "010"), (27, "PETROBRAS"),
                       (39, "PN"), (108, "0000000001000"), (147, "00001"), (152, "0" * 15 + "100"),
                       (170, "0" * 15 + "100"), (210, "0000001"), (230, "BRPETRACNPR6"), (242, "101")):
        por(ini, texto)
    d = cotahist_hist.ler_linhas(["".join(linha)])
    assert d.nomres.iloc[0] == "PETROBRAS" and d.preco_fech.iloc[0] == 10.0


# ------------------------------------------------------------------ ligação
def _cad(*linhas):
    cols = ["cnpj_raiz", "denom_social", "denom_comercial", "data_registro", "data_cancelamento"]
    return pd.DataFrame(linhas, columns=cols)


def _papel(ticker, nomres, ini="2005-01-03", fim="2009-12-30", emissor=None, vol=1.0):
    return {"ticker": ticker, "emissor": emissor or ticker[:4], "primeiro": pd.Timestamp(ini),
            "ultimo": pd.Timestamp(fim), "voltot": vol, "pregoes": 100, "nomres": nomres, "nomres_todos": [nomres]}


def test_semelhanca_e_normalizacao():
    n = ligacao.normalizar
    assert n("CIA. SIDERÚRGICA NACIONAL S/A - EM RECUPERAÇÃO JUDICIAL") == ["SIDERURGICA", "NACIONAL"]
    assert ligacao.semelhanca(n("VIVO"), n("VIVO PARTICIPAÇÕES SA")) == 0.97
    assert ligacao.semelhanca(n("LOJAS MARISA"), n("MARISA LOJAS SA")) == 0.96
    assert ligacao.semelhanca(n("TELEMAR N L"), n("TELEMAR NORTE LESTE SA")) == 0.95
    assert ligacao.semelhanca(n("TRACTEBEL"), n("TRACTEBEL ENERGIA")) == 0.93
    assert ligacao.semelhanca(n("GUARANI"), n("GUARANIANA S.A.")) < ligacao.SEMELHANCA_MINIMA


def test_ligacao_regras_limite_e_revisao():
    cad = _cad(("1", "ALFA S.A.", None, "1990-01-01", None), ("2", "BETA ENERGIA S.A.", "BETA", "1990-01-01", None),
               ("3", "GAMA ALIMENTOS S.A.", None, "1990-01-01", "2010-03-01"),
               ("4", "DELTA S.A.", None, "2015-01-01", None),
               ("5", "TELE NORTE LESTE PARTICIPAÇÕES SA", "TELEMAR", "1998-01-01", "2012-02-27"),
               ("6", "TELEMAR NORTE LESTE SA", "TELEMAR", "1979-01-01", "2012-05-11"))
    fca = pd.DataFrame({"cnpj": ["00000001000100"], "codneg": ["ALFA3"], "nome": ["ALFA"], "ano": [2020]})
    papeis = pd.DataFrame([
        _papel("ALFA3", "ALFA", "2005-01-03", "2026-12-18"),
        _papel("ALFA4", "ALFA PN", "2005-01-03", "2009-12-30"),             # mesmo emissor ISIN
        _papel("BETA3", "BETA ENERGIA"),
        _papel("GAMA3", "GAMA ALIMENT", vol=9.0),
        _papel("DELT3", "DELTA"),                                           # companhia ainda não registrada
        _papel("TMAR5", "TELEMAR N L"),
        _papel("TNLP4", "TELEMAR"),                                         # empate resolvido pelo outro emissor
        _papel("ZZZZ3", "OMEGA"),
    ])
    lig, rev = ligacao.ligar(papeis, fca, cad, ligacao.nomes_cvm(cad, fca))
    r = lig.set_index("ticker")
    cnpj = {k: (v if isinstance(v, str) else None) for k, v in r.cnpj_raiz.items()}
    assert cnpj == {"ALFA3": "00000001", "ALFA4": "00000001", "BETA3": "2", "GAMA3": "3", "DELT3": None,
                    "TMAR5": "6", "TNLP4": "5", "ZZZZ3": None}
    assert r.regra["ALFA3"] == "fca" and r.regra["ALFA4"] == "isin" and r.regra["BETA3"] == "nome_exato"
    assert r.regra["GAMA3"] == "nome_aproximado" and r.semelhanca["GAMA3"] >= ligacao.SEMELHANCA_MINIMA
    assert set(rev.decisao) <= {"aceito", "abaixo do limite", "ambíguo", "sem candidato"}
    assert rev.iloc[0].ticker == "GAMA3"  # ordenada por volume
    # com o limite acima da semelhança, o caso fica só na revisão
    lig2, rev2 = ligacao.ligar(papeis, fca, cad, ligacao.nomes_cvm(cad, fca), minimo=0.99)
    assert pd.isna(lig2.set_index("ticker").cnpj_raiz["GAMA3"])
    assert rev2.set_index("ticker").decisao["GAMA3"] == "abaixo do limite"


def test_universo_e_cobertura():
    u = pd.DataFrame({"date": pd.to_datetime(["2008-01-02"] * 4), "ticker": ["AAAA3", "BBBB11", "BOVA11", "AAAA34"],
                      "especi": ["ON NM", "UNT N2", "CI", "DR3"], "codisi": ["BRAAAAACNOR0"] * 4,
                      "voltot": [30.0, 10.0, 5.0, 5.0], "nomres": ["A", "B", "C", "D"]})
    v = ligacao.universo(u)
    assert sorted(v.ticker) == ["AAAA3", "BBBB11"] and set(v.emissor) == {"AAAA"}
    c = ligacao.cobertura(v, pd.DataFrame({"ticker": ["AAAA3", "BBBB11"], "emissor": ["AAAA", "AAAA"],
                                           "cnpj_raiz": ["1", None]}))
    assert c.pct_papeis.iloc[0] == 50 and c.pct_volume.iloc[0] == 75


# ------------------------------------------------------------------ ações e valor de mercado
def test_observacoes_usam_itr_dfp_e_completam_com_fre(cache):
    o = capital.observacoes(cache)
    p = o[o.cnpj_raiz == PETRO]
    assert set(p.fonte) == {"itr", "dfp", "fre"} and p[p.fonte == "fre"].data.max() < p[p.fonte != "fre"].data.min()
    assert p.total.between(1.2e10, 1.4e10).all() and not p.data.duplicated().any()
    e = o[o.cnpj_raiz == ELET]
    assert e.total.between(1e9, 2e9).all() and not e.escala_corrigida.any()


def test_entrega_em_milhares_e_multiplicada():
    d = pd.DataFrame({"cnpj_raiz": "1", "data": pd.to_datetime(["2020-03-31", "2020-06-30", "2008-01-31"]),
                      "on": [2_915_428.0, 2_915_428_717.0, 1.0e12], "pn": 0.0})
    r = capital.corrigir_escala(d)
    assert r.on.tolist() == pytest.approx([2.915428e9, 2_915_428_717.0, 1.0e12])
    assert r.escala_corrigida.tolist() == [True, False, False]  # antes de 2012 há grupamentos de lote de mil
    ref = pd.DataFrame({"cnpj_raiz": "1", "data": pd.to_datetime(["2021-12-31"]), "on": [2.9e9], "pn": [0.0]})
    assert capital.corrigir_escala(d.iloc[:1], ref).escala_corrigida.all()


def test_acoes_por_unit_e_paridade():
    fca = pd.DataFrame({"ano": 2020, "codneg": ["TAEE11", "KLBN11", "XPTO11"],
                        "composicao_unit": ["1 ON / 2 PN", "1 KLBN3 + 4 KLBN4", "recibos diversos"]})
    assert capital.acoes_por_unit(fca) == {"TAEE11": 3, "KLBN11": 5}
    assert capital.paridades()["06164253"][1] == 35


def _precos(ticker, datas, precos, vol=100.0):
    return pd.DataFrame({"date": pd.to_datetime(datas), "ticker": ticker, "preco_fech": precos, "voltot": vol,
                         "codisi": "BR" + ticker[:4] + "ACNOR0", "dismes": "101"})


def test_pontos_unit_paridade_e_desdobramento():
    datas = pd.bdate_range("2020-01-01", "2020-06-30")
    obs = pd.DataFrame({"data": pd.to_datetime(["2020-01-31"]), "on": [100.0], "pn": [200.0], "fonte": ["itr"]})
    unit = capital.pontos(_precos("UUUU11", datas, 30.0), obs, {"UUUU11": 3})
    assert unit.vm.iloc[0] == pytest.approx(300 * 10.0)
    par = capital.pontos(_precos("PPPP4", datas, 35.0), obs, {}, (pd.Timestamp("2015-01-01"), 35.0))
    assert par.vm.iloc[0] == pytest.approx(100 * 1.0 + 200 * 35.0)
    # desdobramento 1:10 aprovado em março e só no preço em maio: a quantidade nova vale a partir do pregão do salto
    preco = np.where(datas < pd.Timestamp("2020-05-04"), 100.0, 10.0)
    obs = pd.DataFrame({"data": pd.to_datetime(["2020-01-31", "2020-03-31"]), "on": [100.0, 1000.0], "pn": 0.0,
                        "fonte": "itr"})
    d = capital.pontos(_precos("SSSS3", datas, preco), obs, {})
    assert d.vm.tolist() == pytest.approx([1e4, 1e4]) and d.data.iloc[1] == pd.Timestamp("2020-05-04")


def test_interpolacao_em_degrau_e_ponto_isolado():
    diario = pd.DataFrame({"date": pd.bdate_range("2020-01-01", "2020-12-31")})
    diario["indice"] = 1.0
    diario.loc[diario.date >= "2020-07-01", "indice"] = 2.0
    pts = pd.DataFrame({"data": pd.to_datetime(["2020-02-28", "2020-04-30", "2020-05-29", "2020-09-30"]),
                        "vm": [100.0, 100.0, 5000.0, 260.0], "fonte": "itr"})
    pts.loc[len(pts)] = [pd.Timestamp("2020-06-30"), 110.0, "itr"]
    fins = pd.Series(pd.to_datetime([None, "2020-01-31", "2020-03-31", "2020-05-29", "2020-08-31", "2020-12-31"]))
    v = capital.interpolar(fins, diario, pts)
    assert np.isnan(v.vm.iloc[0])
    # 5000 é isolado e sai; k é o da última divulgação e o preço dá o caminho
    assert v.vm.iloc[1:].tolist() == pytest.approx([100, 100, 100, 220, 260])
    assert v.extrapolado.tolist() == [False, True, False, False, False, True]


def _cad_amplo(*cnpjs, secao="C"):
    return pd.DataFrame({"cnpj_raiz": list(cnpjs), "secao_cnae": secao, "valor_mercado": np.nan})


def test_retornos_incluem_cancelada_e_iliquida_nao_pondera():
    datas = pd.bdate_range("2008-01-01", "2009-12-31")
    viva = _precos("VIVA3", datas, np.linspace(10, 20, len(datas))).assign(cnpj_raiz="1")
    morta = _precos("MORT3", datas[:200], 5.0).assign(cnpj_raiz="2")
    rara = _precos("RARA3", datas[::15], 5.0).assign(cnpj_raiz="3")
    p = pd.concat([viva, morta, rara])
    acoes = pd.DataFrame({"cnpj_raiz": ["1", "2", "3"], "data": pd.Timestamp("2008-01-31"), "on": 10.0, "pn": 0.0,
                          "fonte": "itr"})
    m = retornos.mensal(_cad_amplo("1", "2", "3"), p, {}, {}, acoes, {})
    assert m[m.cnpj_raiz == "2"].mes.max() == f"{datas[199]:%Y-%m}"  # até o último negócio
    assert set(m[m.cnpj_raiz == "3"].vm_fonte) == {"iliquido"} and m[m.cnpj_raiz == "3"].vm_anterior.isna().all()
    idx = retornos.indices(m)
    assert idx.n_companhias.max() == 3 and idx.n_ponderadas.max() == 2
    c = retornos.comparar(m[m.cnpj_raiz == "1"], m, anos=(2008, 2009))
    assert (c.loc["C", "2008_antes"], c.loc["C", "2008_depois"], c.loc["C", "sairam"]) == (1, 3, 1)
    cob = retornos.cobertura_acoes(m)
    assert cob.pct_companhias_com_acoes.iloc[0] == pytest.approx(100)


def test_setor_do_kmv_prevalece_sobre_o_da_cvm(cache):
    cad_kmv = pd.DataFrame({"cnpj_raiz": [PETRO], "secao_cnae": ["B"], "valor_mercado": [1.0]})
    d = retornos.cadastro_ampliado(cad_kmv, cache.ler("cvm", "cadastro"), [PETRO, TNLP]).set_index("cnpj_raiz")
    assert d.secao_fonte.to_dict() == {PETRO: "kmv", TNLP: "cvm"} and d.secao_cnae[TNLP] == "J"


def test_precos_ligados_separa_codigo_reaproveitado():
    p = pd.concat([_precos("XXXX3", ["2008-01-02"], 1.0), _precos("XXXX3", ["2020-01-02"], 2.0).assign(
        codisi="BRYYYYACNOR0")])
    lig = pd.DataFrame({"ticker": "XXXX3", "emissor": ["XXXX", "YYYY"], "cnpj_raiz": ["1", "2"]})
    assert retornos.precos_ligados(p, lig).sort_values("date").cnpj_raiz.tolist() == ["1", "2"]


# ------------------------------------------------------------------ eventos
def test_eventos_das_fontes_conciliados_com_edf():
    cad = pd.DataFrame({"cnpj": ["11111111000100", "22222222000100"], "cnpj_raiz": ["11111111", "22222222"],
                        "situacao_emissor": ["EM RECUPERAÇÃO JUDICIAL OU EQUIVALENTE", "FASE OPERACIONAL"],
                        "data_situacao_emissor": ["2020-03-10", "2000-01-01"],
                        "motivo_cancelamento": [None, "LIQUIDAÇÃO EXTRAJUDICIAL"],
                        "data_cancelamento": [None, "2015-05-05"]})
    defaults = pd.DataFrame({"cnpj": ["11.111.111/0001-00", "33.333.333/0001-00", "33.333.333/0001-00"],
                             "data_evento": ["2020-03-01", "2019-01-01", "2019-02-01"],
                             "tipo": ["pedido_rj", "falencia", "inadimplemento"], "link": ["a", "b", "c"]})
    docs = pd.DataFrame({"cnpj": "33.333.333/0001-00", "link": ["b", "d", "e"], "situacao": "continuacao",
                         "terceiro": "False", "revisao": "", "data_entrega": ["2019-01-01", "2019-06-01", "2022-01-01"],
                         "categorias": ["falencia", "falencia", "pedido_rj"],
                         "assunto": ["Suspensão de Falência", "Decretação de falência", "Pedido de Recuperação"]})
    k, fora = eventos.do_kmv(defaults, docs)
    assert set(fora.assunto) == {"Suspensão de Falência"} and len(fora) == 2
    brutos = pd.concat([eventos.de_situacao(cad, "cvm_cadastro"), eventos.de_cancelamento(cad), k])
    d = eventos.consolidar(brutos)
    r = d.set_index(["cnpj_raiz", "tipo"])
    rj = r.loc[("11111111", "recuperacao_judicial")]
    assert rj.data == pd.Timestamp("2020-03-01") and rj.conciliacao == "ambas" and rj.fontes == "cvm_cadastro+kmv"
    assert r.loc[("22222222", "liquidacao_extrajudicial")].conciliacao == "so_cvm"
    assert r.loc[("33333333", "falencia")].data == pd.Timestamp("2019-06-01")
    assert r.loc[("33333333", "recuperacao_judicial")].conciliacao == "so_kmv"
    edf = pd.DataFrame({"cnpj_raiz": "11111111", "data": pd.to_datetime(["2018-12-31", "2019-03-31", "2019-12-31"]),
                        "edf": [0.01, 0.02, 0.30], "tipo_edf": "EDF derivada", "usar": [True, True, True]})
    x = eventos.ligar_edf(d, edf).set_index("cnpj_raiz").loc["11111111"]
    assert x.edf_ultima == 0.30 and x.edf_12m == 0.01  # 03/2019 é a menos de um ano do evento
    s = eventos.resumo(eventos.ligar_edf(d, edf))
    assert s["com_edf"] == 1 and s["mediana_edf_12m"] == pytest.approx(0.01)


def test_situacoes_do_emissor():
    s = pd.Series(["Em Recuperação Extrajudicial", "Falida", "Em Falência", "Em liquidação judicial", "Paralisada"])
    assert eventos._tipo_situacao(s).tolist()[:4] == ["recuperacao_extrajudicial", "falencia", "falencia",
                                                     "liquidacao_ordinaria"]
    assert pd.isna(eventos._tipo_situacao(s).iloc[4])


# ------------------------------------------------------------------ CLI de ponta a ponta, offline
def test_cli_cvm_offline_e_status(cache, capsys):
    datas = pd.bdate_range("2012-01-02", "2012-12-28")
    h = pd.concat([_precos("PETR4", datas, 20.0).assign(especi="PN", nomres="PETROBRAS", codisi="BRPETRACNPR6"),
                   _precos("TNLP4", datas[:60], 30.0).assign(especi="PN", nomres="TELE NORTE", codisi="BRTNLPACNPR0")])
    cache.salvar(h.assign(codbdi="02", negocios=1, volume=1.0, fatcot=1)[cotahist_hist.COLUNAS], "cotahist_hist",
                 "diario_2012", "x", "2012-12-28")
    snap = Path(cache.dir) / "snapshot_kmv"
    snap.mkdir(exist_ok=True)
    _precos("PETR4", ["2025-01-02"], 20.0).to_parquet(snap / "COTAHIST_A2025.parquet")
    (snap / "resultado_2026-12-18.csv").write_text(
        "empresa,cnpj,ticker,status,EDF,E,flags\nPETROBRAS,33000167000101,PETR4,analisada,0.001,1000,\n",
        encoding="utf-8")
    (snap / "fundamentus.csv").write_text("ticker,setor,subsetor,valor_mercado\n", encoding="utf-8")
    (snap / "snapshot.manifest.json").write_text("{}")
    (snap / "edf_calibragem.json").write_text(json.dumps({
        "modelos": {"A": {"coef": [-3.0, -0.5], "erro_padrao": [0.1, 0.05]}}, "edf_piso": 0.0005, "dd_winsor": [-2, 10],
        "n": 1, "defaults": 1, "periodo": "x", "data_estimacao": "x"}), encoding="utf-8")
    pd.DataFrame({"cnpj": ["33.000.167/0001-01"], "data": pd.to_datetime(["2025-09-30"]), "V": 2.0, "DP": 1.0,
                  "pct_pregoes": 1.0, "DD": 3.0, "sigma_V": 0.2, "PD_RN": 0.01, "status": "analisada",
                  "ticker": "PETR4"}).to_parquet(snap / "kmv_painel.parquet")
    (snap / "defaults.csv").write_text("cnpj,data_evento,tipo,link\n02.558.134/0001-58,2012-03-01,pedido_rj,u\n",
                                       encoding="utf-8")
    cfg, dir_ = str(RAIZ / "config" / "exemplo.yaml"), str(cache.dir)
    assert main(["cvm", "--config", cfg, "--dir", dir_, "--offline"]) == 0
    saida = capsys.readouterr().out
    for trecho in ("Cadastro CVM", "Ligação ticker -> CNPJ: 2 de 2", "Ações em circulação", "seção CNAE",
                   "Eventos de default"):
        assert trecho in saida
    (snap / "snapshot.manifest.json").unlink()
    assert main(["status", "--dir", dir_]) == 0
    saida = capsys.readouterr().out
    for fonte in ("cvm:", "ligacao:", "retornos:", "eventos:"):
        assert fonte in saida
