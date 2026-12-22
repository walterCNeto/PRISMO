"""Coleta BCB sem rede: respostas reais gravadas (e recortadas) em tests/fixtures."""
import io
import json
import re
import zipfile
from datetime import date
from pathlib import Path
from urllib.parse import unquote

import pandas as pd
import pytest
import requests

from prismo.base import layout
from prismo.base.gerador import gerar_base
from prismo.base.perfil import PerfilBanco
from prismo.base.validador import validar
from prismo.coleta import focus, ifdata, perfil_ifdata, scrdata, sgs
from prismo.coleta.__main__ import main
from prismo.coleta.comum import Cliente, Contexto, ErroColeta, SemCache, olinda_url

FX = Path(__file__).parent / "fixtures"
DAYCOVAL = "62232889"


def _zip_scr() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("planilha_202609.csv", (FX / "scr_202609.csv").read_bytes())
    return buf.getvalue()


class Resposta:
    def __init__(self, status, conteudo: bytes):
        self.status_code, self.content = status, conteudo
        self.text = conteudo.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.content)

    def iter_content(self, n):
        yield self.content

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Sessao:
    """Substitui requests.Session, respondendo a partir das fixtures."""

    def __init__(self):
        self.headers, self.pedidos = {}, []

    def request(self, metodo, url, **kw):
        self.pedidos.append(url)
        u = unquote(url)
        arq = None
        if "IfDataCadastro" in u:
            arq = f"ifdata_cadastro_{re.search(r'@AnoMes=(\d+)', u)[1]}.json"
        elif "IfDataValores" in u:
            a, r = re.search(r"@AnoMes=(\d+)", u)[1], re.search(r"@Relatorio='(\d+)'", u)[1]
            arq = f"ifdata_{a}_r{r}.json"
        elif "planilha_2026" in u:
            return Resposta(200, _zip_scr())
        elif "bcdata.sgs.432/" in u:
            arq = "sgs_432.json"
        elif "package_search" in u:
            arq = "sgs_portal.json"
        elif "rest/odata/Series" in u:
            arq = "sgs_odata.json"
        elif "FachadaWSSGS" in u:
            arq = "sgs_432_meta.xml"
        elif "Expectativas" in u and "'IPCA'" in u:
            arq = "focus_ipca.json"
        if arq and (FX / arq).is_file():
            return Resposta(200, (FX / arq).read_bytes())
        if "IfDataValores" in u:
            return Resposta(200, b'{"value":[]}')  # trimestre não publicado
        return Resposta(404, b'{"error":"Value(s) not found"}')


def _ctx(dir_, **kw):
    return Contexto(dir=dir_, cliente=Cliente(sessao=Sessao(), backoff=0), **kw)


@pytest.fixture(scope="module")
def cache(tmp_path_factory):
    d = tmp_path_factory.mktemp("publicos")
    assert scrdata.coletar(_ctx(d), anos=[2026]) == []
    return d


@pytest.fixture(scope="module")
def resultado(cache):
    return perfil_ifdata.construir(DAYCOVAL, date(2026, 12, 31), _ctx(cache))


def test_url_olinda_mantem_chaves_literais():
    u = olinda_url("https://x/odata/", "F", {"AnoMes": 202609, "R": "8"}, filter="A eq 'B C'")
    assert "F(AnoMes=@AnoMes,R=@R)?@AnoMes=202609&@R='8'&$filter=A%20eq%20'B%20C'&$format=json" in u
    assert "%40" not in u and "%24" not in u


def test_trimestres():
    assert ifdata.anomes_de(date(2025, 12, 31)) == 202512
    assert ifdata.anomes_de(date(2026, 3, 30)) == 202512
    assert ifdata.anomes_de(date(2026, 12, 22)) == 202609
    assert ifdata.anterior(202603) == 202512
    assert ifdata.tipo_instituicao(202412) == 2 and ifdata.tipo_instituicao(202503) == 1
    assert 8 in ifdata.relatorios(202412) and 8 not in ifdata.relatorios(202503)


def test_resolve_conglomerado_e_segmento(cache):
    cad = ifdata.cadastro(_ctx(cache), 202609)
    b = ifdata.resolver(cad, DAYCOVAL, 202609)
    assert b.codigo == "C0081744" and b.segmento == "S3" and "DAYCOVAL" in b.nome
    with pytest.raises(ErroColeta):
        ifdata.resolver(cad, "99999999", 202609)


def test_recua_ate_data_base_publicada(tmp_path):
    ctx = _ctx(tmp_path)
    assert ifdata.ultimo_disponivel(ctx, 202612) == 202609
    assert not ctx.caminho("ifdata", "valores_202612").exists()


def test_manifesto_e_offline(cache, resultado):
    ctx = _ctx(cache, offline=True)
    m = ctx.manifesto("ifdata", "valores_202609")
    assert {"fonte", "url", "coletado_em", "data_base", "n_linhas", "sha256"} <= set(m)
    assert m["n_linhas"] == len(ctx.ler("ifdata", "valores_202609"))
    r = perfil_ifdata.construir(DAYCOVAL, date(2026, 9, 30), ctx)
    assert r.perfil.saldo_total == resultado.perfil.saldo_total
    assert not ctx.cliente.sessao.pedidos
    with pytest.raises(SemCache):
        ifdata.cadastro(ctx, 201909)


def test_perfil_e_conciliacao(cache, resultado):
    p, c = resultado.perfil, resultado.conciliacao.set_index("abertura")
    assert p.origem == "IF.data 2026-09-30" and p.segmento == "S3"
    # carteira total 57.814.431.799,23 menos 5.151.411.573,63 no exterior
    assert p.saldo_total == pytest.approx(57814431799.23 - 5151411573.63, abs=1)
    assert p.saldo_exterior_excluido == pytest.approx(5151411573.63, abs=1)
    assert p.pct_exterior_excluido == pytest.approx(8.910, abs=0.001)
    assert p.data_base_rating == "2024-12-31" and p.rating_defasado
    assert any("outras operações" in x for x in p.premissas)
    assert 0 < p.provisao_total < 0.2 * p.saldo_total
    assert resultado.n_imputadas == 0
    assert c.loc["rating", "data_base"] == "2024-12-31"
    assert c.loc["tipo_pessoa", "diferenca_pct"] == pytest.approx(0, abs=0.01)
    for nome in ("modalidade_PF", "modalidade_PJ", "faixa_prazo", "indexador"):
        assert abs(c.loc[nome, "diferenca_pct"]) < 0.1, nome  # sem o exterior, fecham
    assert -5 < c.loc["regiao_uf", "diferenca_pct"] < 0  # "Região não Informada"
    assert (c["alerta"] == (c["diferenca_pct"].abs() > 5)).all()
    assert set(c["soma_original"] - c["total_referencia"] - c["diferenca_valor"] < 1) == {True}
    assert PerfilBanco.carregar(resultado.arquivo).saldo_total == p.saldo_total
    assert resultado.arquivo.name == f"{DAYCOVAL}_2026-09-30.json"
    assert resultado.arquivo.with_name(f"{DAYCOVAL}_2026-09-30_conciliacao.csv").is_file()


def test_abertura_ausente_vem_do_segmento(cache, tmp_path):
    import shutil

    d = tmp_path / "c"
    shutil.copytree(cache, d)
    perfil_ifdata.construir(DAYCOVAL, date(2026, 9, 30), _ctx(d))  # garante o cache
    ctx = _ctx(d, offline=True)
    v = ctx.ler("ifdata", "valores_202609")
    v.loc[(v["cod_inst"] == "C0081744") & (v["relatorio"] == 14), "saldo"] = 0.0
    v.to_parquet(ctx.caminho("ifdata", "valores_202609"), index=False)
    r = perfil_ifdata.construir(DAYCOVAL, date(2026, 9, 30), ctx)
    assert r.n_imputadas == 1
    assert r.perfil.procedencia["porte"].startswith("imputada pelo segmento")
    assert r.maior_desvio["abertura"] != "porte"


def test_base_hipotetica_do_perfil_real_valida(resultado, cfg):
    c = cfg.model_copy(update={"data_base": resultado.data_base, "n_operacoes_hipoteticas": 4000})
    rel = validar(gerar_base(resultado.perfil, c), c)
    assert rel.ok, rel.to_dataframe().to_string()


def test_scr_agregado(cache):
    ctx = _ctx(cache)
    m = scrdata.ler_corte(ctx, "modalidade", 202609)
    assert set(m["modalidade"]) <= set(layout.dominio("modalidade_bcb"))
    assert set(m["segmento"]) <= {"S3", "S5"}
    bruto = pd.read_csv(FX / "scr_202609.csv", sep=";", decimal=",", encoding="utf-8-sig")
    assert m["carteira_ativa"].sum() == pytest.approx(bruto["carteira_ativa"].sum())
    pj = scrdata.ler_corte(ctx, "pj_cnae", 202612)  # recua para o último mês
    assert set(pj["cnae_secao"]) - {""} <= set("ABCDEFGHIJKLMNOPQRSTU")
    assert {"ocupacao", "porte"} <= set(scrdata.ler_corte(ctx, "pf_renda", 202609).columns)
    with pytest.raises(ErroColeta):
        scrdata.ler_corte(ctx, "modalidade", 202603)


def test_scr_secoes_e_modalidade_desconhecida(tmp_path):
    assert scrdata.secao_por_nome("PJ - Água, esgoto, atividades de gestão") == "E"
    assert scrdata.secao_por_nome("PJ - Indústrias de transformação") == "C"
    assert scrdata.secao_por_nome("-") == ""
    csv = (FX / "scr_202609.csv").read_text(encoding="utf-8-sig").replace("PF - Veículos", "PF - Novidade")
    with zipfile.ZipFile(tmp_path / "z.zip", "w") as z:
        z.writestr("a.csv", csv)
    with pytest.raises(ErroColeta, match="Novidade"):
        scrdata.agregar_zip(tmp_path / "z.zip")


def test_sgs(tmp_path):
    ctx = _ctx(tmp_path)
    df = sgs.baixar_serie(ctx, 432, "D", hoje=date(2026, 12, 10))
    assert len(df) and (df["codigo"] == 432).all()
    assert sgs.baixar_serie(ctx, 999, "M").empty  # 404 = sem observações
    assert len(sgs.janelas("D", date(2026, 12, 22))) == 3


SELIC = {"codigo": 432, "nome": "Taxa de juros - Meta Selic definida pelo Copom", "periodicidade": "D"}
IPCA = {"codigo": 433, "nome": "Índice nacional de preços ao consumidor-amplo (IPCA)", "periodicidade": "M"}


def test_conferencia_sgs_portal_e_odata(tmp_path):
    ctx = _ctx(tmp_path)
    assert sgs.confirmar_catalogo(ctx, [SELIC]) == []
    assert not any("odata" in u or "Fachada" in u for u in ctx.cliente.sessao.pedidos)
    assert sgs.confirmar_catalogo(ctx, [SELIC, IPCA]) == []  # 433 não está no portal: vem do OData
    assert any("rest/odata/Series" in u for u in ctx.cliente.sessao.pedidos)
    assert not any("Fachada" in u for u in ctx.cliente.sessao.pedidos)


def test_conferencia_sgs_soap_so_ate_a_desativacao(tmp_path, caplog):
    errada = {**SELIC, "nome": "Outro nome"}
    ctx = _ctx(tmp_path)
    erros = sgs.confirmar_catalogo(ctx, [errada], hoje=date(2026, 12, 31))
    assert len(erros) == 1 and "Outro nome" in erros[0]
    assert any("Fachada" in u for u in ctx.cliente.sessao.pedidos) and "SOAP" in caplog.text
    ctx = _ctx(tmp_path)
    assert sgs.confirmar_catalogo(ctx, [errada], hoje=date(2027, 1, 15))
    assert not any("Fachada" in u for u in ctx.cliente.sessao.pedidos)


def test_catalogo_sgs():
    cat = sgs.catalogo()
    codigos = [s["codigo"] for s in cat]
    assert len(codigos) == len(set(codigos))
    assert all({"codigo", "nome", "periodicidade", "grupo"} <= set(s) for s in cat)
    for grupo in ("inadimplencia", "taxa_juros"):
        assert {"PF", "PJ"} <= {s["tipo_pessoa"] for s in cat if s["grupo"] == grupo}
    grupos = {s["grupo"] for s in cat}
    assert {"selic", "ipca", "pib", "desemprego", "cambio", "preco_imoveis"} <= grupos


def test_focus(tmp_path):
    ctx = _ctx(tmp_path)
    df = pd.DataFrame(focus.baixar_indicador(ctx, "IPCA"))
    df["Data"] = pd.to_datetime(df["Data"])
    df["DataReferencia"] = df["DataReferencia"].astype(int)
    v = focus.vigentes(df, "2026-12-31")
    assert v["Data"].nunique() == 1 and v["DataReferencia"].is_monotonic_increasing and len(v) >= 3


def test_retry(monkeypatch):
    class Falha:
        headers: dict = {}
        n = 0

        def request(self, *a, **k):
            self.n += 1
            if self.n < 3:
                raise requests.ConnectionError("x")
            return Resposta(200, b"{}")

    s = Falha()
    assert Cliente(sessao=s, backoff=0).json("http://x") == {} and s.n == 3
    s.n = -10
    with pytest.raises(ErroColeta):
        Cliente(sessao=s, backoff=0, tentativas=2).json("http://x")


def test_cli_perfil_e_status(cache, resultado, tmp_path, capsys):
    cfg = tmp_path / "c.yaml"
    cfg.write_text(f'cnpj_banco: "{DAYCOVAL}"\nnome_banco: x\nsegmento: S1\ndata_base: 2026-09-30\n'
                   "horizonte_anos: 1\nevolucao_carteira: constante\nsemente: 1\n", encoding="utf-8")
    assert main(["perfil", "--config", str(cfg), "--dir", str(cache), "--offline"]) == 0
    assert main(["status", "--dir", str(cache)]) == 0
    saida = capsys.readouterr().out
    assert "segmento do config (S1) difere do cadastro (S3)" in saida
    assert "ifdata:" in saida and "202609" in saida


@pytest.mark.rede
def test_fumaca_rede(tmp_path):
    ctx = Contexto(dir=tmp_path)
    assert len(ifdata.cadastro(ctx, 202609)) > 1000
    assert sgs.metadados_odata(ctx, [433])[433]["periodicidade"] == "M"
    assert sgs.confirmar_catalogo(ctx) == []  # 168 séries: portal + OData
    assert len(sgs.baixar_serie(ctx, 433, "M"))
    url = focus.olinda_url(focus.BASE, "ExpectativasMercadoAnuais", top=1)
    assert ctx.cliente.json(url)["value"]
