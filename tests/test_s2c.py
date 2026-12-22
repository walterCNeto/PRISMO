"""Sessão 2c, sem rede: COTAHIST histórico e emenda, estágios por aproximação, provisão doméstica, concentração."""
import io
import zipfile
from datetime import date

import numpy as np
import pandas as pd
import pytest

from prismo.base.gerador import alvos_concentracao, gerar_base
from prismo.base.validador import validar
from prismo.coleta import cotahist_hist, macro_ext, perfil_ifdata, retornos, sgs
from prismo.coleta.comum import Cliente, Contexto
from prismo.config.rodada import Concentracao
from tests.test_coleta import DAYCOVAL, Resposta, Sessao, _ctx
from prismo.coleta import scrdata


def _linha(data, ticker, preco, tpmerc="010", codbdi="02", fatcot=1, negocios=7, isin="BRAAAAACNOR1", dismes=100):
    l = [" "] * 245

    def poe(ini, fim, v):
        l[ini - 1:fim] = str(v).ljust(fim - ini + 1)[:fim - ini + 1]

    def num(v, n):
        return str(int(round(v))).zfill(n)

    poe(1, 2, "01"); poe(3, 10, data.replace("-", "")); poe(11, 12, codbdi); poe(13, 24, ticker)
    poe(25, 27, tpmerc); poe(40, 49, "ON      NM"); poe(109, 121, num(preco * 100, 13)); poe(148, 152, num(negocios, 5))
    poe(153, 170, num(1000, 18)); poe(171, 188, num(preco * 1000 * 100 / fatcot, 18)); poe(211, 217, num(fatcot, 7))
    poe(231, 242, isin); poe(243, 245, num(dismes, 3))
    return "".join(l) + "\n"


def test_cotahist_so_vista_lote_padrao_e_fator_de_cotacao():
    d = cotahist_hist.ler_linhas([
        "00COTAHIST\n",
        _linha("2004-03-01", "AAAA3", 2500.0, fatcot=1000),
        _linha("2004-03-01", "AAAAC12", 1.0, tpmerc="070"),      # opção
        _linha("2004-03-01", "AAAA3F", 2.5, codbdi="96", tpmerc="020"),  # fracionário
        _linha("2004-03-01", "BBBB4", 10.0, codbdi="08"),        # em recuperação judicial: entra
    ])
    assert list(d.ticker) == ["AAAA3", "BBBB4"]
    a = d.iloc[0]
    assert a.preco_fech == pytest.approx(2.5) and a.negocios == 7 and a.fatcot == 1000
    assert a.date == pd.Timestamp("2004-03-01") and a.voltot == pytest.approx(2500.0)


def test_cotahist_baixa_agrega_e_apaga_o_bruto(tmp_path):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("COTAHIST_A2004.TXT", _linha("2004-12-30", "AAAA3", 10.0).encode("latin-1"))

    class S:
        headers: dict = {}

        def request(self, metodo, url, **kw):
            return Resposta(200, b.getvalue()) if "A2004" in url else Resposta(404, b"")

    ctx = Contexto(dir=tmp_path, cliente=Cliente(sessao=S(), backoff=0))
    assert cotahist_hist.coletar(ctx, anos=[2004]) == []
    assert not list(tmp_path.rglob("*.zip"))
    assert ctx.manifesto("cotahist_hist", "diario_2004")["n_papeis"] == 1
    assert len(cotahist_hist.ler(ctx)) == 1
    assert "COTAHIST 2005" in cotahist_hist.coletar(ctx, anos=[2005])[0]


def _precos(ticker, datas, valores, isin="X", dismes="1"):
    return pd.DataFrame({"date": pd.to_datetime(datas), "ticker": ticker, "preco_fech": valores, "voltot": 1.0,
                         "codisi": isin, "dismes": dismes})


def test_emenda_reporta_divergencias():
    a = pd.concat([_precos("AAAA3", ["2025-01-02", "2025-01-03"], [10.0, 11.0]),
                   _precos("BBBB3", ["2025-01-02"], [1.0])])
    k = pd.concat([_precos("AAAA3", ["2025-01-02", "2025-01-03", "2025-01-06"], [10.0, 11.5, 12.0]),
                   _precos("CCCC3", ["2025-01-02"], [1.0])])
    r, d = cotahist_hist.conferir(a, k)
    assert (r["datas_comuns"], r["pares_comuns"], r["precos_diferentes"], r["so_prismo"], r["so_kmv"]) == (2, 2, 1, 1, 1)
    assert len(d) == 3


def test_serie_longa_emenda_classe_anterior_e_corta_codigo_reaproveitado():
    pn = _precos("AAAA4", ["2010-01-04", "2010-01-05", "2010-01-06"], [5.0, 5.5, 5.5], isin="PN")
    on = _precos("AAAA3", ["2010-01-06", "2025-01-07"], [50.0, 55.0], isin="ON")
    por_ticker = {"AAAA3": on, "AAAA4": pn}
    g = retornos.serie_companhia(["AAAA3", "AAAA4"], por_ticker, {"PN": pn, "ON": on}, {})
    # o ISIN antigo, parado há 15 anos com outro ISIN, não é emendado dentro de um mesmo código
    assert g.principal.iloc[0] == "AAAA3"
    d = retornos.retornos_diarios(g, {})
    assert d.r.fillna(0).abs().max() < np.log(1.2)  # a troca de classe não vira retorno de 10x
    velho = pd.concat([_precos("BBBB3", ["2005-01-03"], [1.0], isin="OUTRA"),
                       _precos("BBBB3", ["2020-01-03", "2020-01-06"], [9.0, 9.0], isin="ATUAL")])
    g = retornos.serie_companhia(["BBBB3"], {"BBBB3": velho}, {}, {})
    assert g.date.min() == pd.Timestamp("2020-01-03")


def test_resumo_setorial_com_primeiro_mes_de_cinco():
    m = pd.DataFrame([{"mes": mes, "cnpj_raiz": str(i), "secao_cnae": "C", "retorno": 0.01, "vm_anterior": 1.0,
                       "parcial": False, "dias_neutralizados": int(i == 0)}
                      for mes, n in (("2008-01", 4), ("2008-02", 5), ("2015-03", 6)) for i in range(n)])
    r = retornos.resumo(m, retornos.indices(m))
    assert (r.loc["C", "2008"], r.loc["C", "2015"], r.loc["C", "2020"], r.loc["C", "primeiro_mes_5"]) == (5, 6, 0, "2008-02")
    assert retornos.neutralizados_por_ano(m) == {"2008": 2, "2015": 1}


@pytest.fixture(scope="module")
def perfil_dc(tmp_path_factory):
    d = tmp_path_factory.mktemp("publicos_s2c")
    assert scrdata.coletar(_ctx(d), anos=[2026]) == []
    return d, perfil_ifdata.construir(DAYCOVAL, date(2026, 12, 31), _ctx(d))


def test_estagios_por_aproximacao(perfil_dc):
    d, r = perfil_dc
    p = r.perfil
    assert p.estagio_origem == "aproximação" and sum(p.estagio.values()) == pytest.approx(1.0)
    # estágio 3: ativos problemáticos do relatório 16 sobre a carteira doméstica
    assert p.estagio["3"] == pytest.approx(2.404502e9 / p.saldo_total, rel=1e-5)
    scr = scrdata.ler_corte(_ctx(d), "modalidade", 202609)
    scr = scr[scr.segmento == "S3"].groupby("tipo_pessoa")[
        ["carteira_ativa", "carteira_inadimplida", "ativo_problematico", "vencido_15_90_piso"]].sum()
    taxa = scr.vencido_15_90_piso / scr.carteira_ativa
    assert p.estagio["2"] == pytest.approx(sum(p.tipo_pessoa[k] * taxa[k] for k in ("PF", "PJ")))
    assert p.estagio_marcas == {"2": "piso por atraso; não inclui SICR"}
    for texto in (perfil_ifdata.FORMULA_ESTAGIO_2, perfil_ifdata.FORMULA_ESTAGIO_3):
        assert texto in p.premissas


def test_provisao_pela_taxa_sobre_o_saldo_domestico(perfil_dc):
    d, r = perfil_dc
    ctx = _ctx(d, offline=True)
    v = ctx.ler("ifdata", "valores_202609")
    ativo = v[(v.cod_inst == "C0081744") & (v.relatorio == 2) & v.grupo.isin(perfil_ifdata.OPERACOES_CREDITO)]
    taxa = abs(ativo[ativo.coluna == "Perda Esperada"].saldo.sum()) / ativo[ativo.coluna == "Valor Contábil Bruto"].saldo.sum()
    assert r.perfil.provisao_total == pytest.approx(taxa * r.perfil.saldo_total, rel=1e-6)
    assert any("x saldo doméstico" in x for x in r.perfil.premissas)


def test_gerador_respeita_estagio_e_concentracao(perfil_dc, cfg):
    _, r = perfil_dc
    c = cfg.model_copy(update={"data_base": r.data_base})
    df = gerar_base(r.perfil, c)
    assert validar(df, c).ok
    por_estagio = df.groupby("estagio_4966").saldo_devedor.sum() / df.saldo_devedor.sum()
    for k, alvo in r.perfil.estagio.items():
        assert abs(por_estagio.get(int(k), 0.0) - alvo) <= 0.01, k
    for campo, alvo in df.attrs["concentracao_alvo"].items():
        assert abs(df.attrs["concentracao"][campo] - alvo) <= 2.0, campo


def test_override_de_concentracao_pelo_config(perfis, cfg):
    p = perfis["banco_s3_ficticio"].model_copy(update={"pct_top10": 9.0})
    c = cfg.model_copy(update={"concentracao": Concentracao(pct_top50=20.0, pct_top100=27.0)})
    valores, origem = alvos_concentracao(p, c)
    assert (valores["pct_top10"], origem["pct_top10"]) == (9.0, "perfil")
    assert (valores["pct_top50"], origem["pct_top50"]) == (20.0, "config")
    assert origem["pct_top20_pj"] == "default do segmento"
    df = gerar_base(p, c)
    for campo in ("pct_top10", "pct_top50", "pct_top100"):
        assert abs(df.attrs["concentracao"][campo] - valores[campo]) <= 2.0, campo


def test_icbr_no_catalogo_e_marcas_do_macro():
    codigos = {s["codigo"] for s in sgs.catalogo()}
    assert {27574, 27575, 27576, 27577} <= codigos
    meta = {s["id"]: s for s in macro_ext.catalogo()}
    assert meta["embi_br"]["status"] == "descontinuado"
    assert macro_ext.risco_pais_principal() == "cds_5a" and "proxy" in meta["cds_5a"]["nota"].lower()


def test_sgs_falha_temporaria_nao_apaga_o_cache(tmp_path, monkeypatch):
    ctx = _ctx(tmp_path, forcar=True)
    antes = pd.DataFrame({"codigo": [999], "data": pd.to_datetime(["2026-01-01"]), "valor": [1.0]})
    ctx.salvar(antes, "sgs", "series", "x", "2026-01-01")
    monkeypatch.setattr(sgs, "catalogo", lambda: [{"codigo": 432, "periodicidade": "D", "nome": "a"},
                                                  {"codigo": 999, "periodicidade": "M", "nome": "b"}])
    monkeypatch.setattr(sgs, "confirmar_catalogo", lambda c: [])
    assert any("999" in f for f in sgs.coletar(ctx))
    assert set(ctx.ler("sgs", "series").codigo) == {432, 999}
