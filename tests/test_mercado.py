"""Coleta de mercado sem rede e sem os repositórios de origem: recortes dos arquivos reais em tests/fixtures/mercado."""
import os
import shutil
import time
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from prismo.coleta import anbima, kmv, macro_ext, retornos, snapshot
from prismo.coleta.__main__ import main
from prismo.coleta.comum import RAIZ, Cliente, Contexto, ErroColeta, SemCache

FX = Path(__file__).parent / "fixtures" / "mercado"
MANHA = datetime(2026, 12, 22, 10, 0)
SERIES_EXT = ["embi_br", "cds_5a", "pib_eua", "sp500", "fed_funds", "ust10", "vix", "eurusd"]


def _envelhecer(raiz: Path):
    velho = time.time() - 3600
    for a in raiz.rglob("*"):
        if a.is_file():
            os.utime(a, (velho, velho))


@pytest.fixture(scope="module")
def repos(tmp_path_factory):
    """Recria a árvore dos dois repositórios de origem a partir dos recortes."""
    base = tmp_path_factory.mktemp("repos")
    k, d = base / "KMV", base / "DadosMercadoEstr"
    hist, work = k / "saida" / "historico", k / "work"
    cot = k / "data" / "cotahist" / "raw"
    for p in (hist, work, cot, k / "src" / "precos", d / "data" / "export", d / "catalog"):
        p.mkdir(parents=True, exist_ok=True)
    for a in FX.glob("resultado_*.csv"):
        shutil.copy(a, hist / a.name)
    shutil.copy(FX / "fundamentus.csv", work)
    shutil.copy(FX / "tickers.csv", work)
    shutil.copy(FX / "eventos.csv", k / "data" / "cotahist")
    shutil.copy(FX / "depara_tickers.csv", k / "src" / "precos")
    pd.read_csv(FX / "kmv_painel.csv", parse_dates=["data"]).to_parquet(hist / "kmv_painel.parquet")
    pd.read_csv(FX / "cotahist.csv", parse_dates=["date"], dtype={"codbdi": str}).to_parquet(
        cot / "COTAHIST_A2026.parquet")
    for s in SERIES_EXT:
        pd.read_csv(FX / f"{s}.csv").to_parquet(d / "data" / "export" / f"{s}.parquet")
    itens = [{"id": s, "nome": s, "bloco": "BRA" if s in ("embi_br", "cds_5a") else "EXT", "fonte": "fred",
              "frequencia": "D"} for s in SERIES_EXT]
    itens.append({"id": "ipca", "nome": "IPCA", "bloco": "BRA", "fonte": "sgs", "frequencia": "M"})
    (d / "catalog" / "indicators.yaml").write_text(
        "\n".join(f"- {{{', '.join(f'{k_}: {v}' for k_, v in x.items())}}}" for x in itens), encoding="utf-8")
    _envelhecer(base)
    return k, d


class Resposta:
    def __init__(self, status, conteudo=b""):
        self.status_code, self.content = status, conteudo


class Sessao:
    """ANBIMA e SND a partir dos recortes: só 21/12/2026 existe."""

    def __init__(self):
        self.headers, self.urls = {}, []

    def request(self, metodo, url, **kw):
        self.urls.append(url)
        if url.endswith("db261221.txt"):
            return Resposta(200, (FX / "anbima_db.txt").read_bytes())
        if url == anbima.URL_ETTJ and b"21%2F12%2F2026" in kw["data"]:
            return Resposta(200, (FX / "ettj.csv").read_bytes())
        if url == anbima.URL_SND:
            return Resposta(200, (FX / "snd.txt").read_bytes())
        return Resposta(404, b"nao encontrado")


@pytest.fixture(scope="module")
def cache(tmp_path_factory, repos):
    dir_ = tmp_path_factory.mktemp("cache")
    ctx = Contexto(dir=dir_, cliente=Cliente(sessao=Sessao(), backoff=0))
    snap = kmv.snapshot_kmv(ctx, repos[0], MANHA)
    h, cad = kmv.coletar(ctx, snap)
    m, idx, _ = retornos.coletar(ctx, snap, cad)
    dados, falhas = anbima.coletar(ctx, snap, hoje=date(2026, 12, 22))
    assert falhas == []
    macro = macro_ext.coletar(ctx, repos[1], MANHA)
    return dict(dir=dir_, h=h, cad=cad, m=m, idx=idx, anbima=dados, macro=macro)


# ------------------------------------------------------------------ snapshot
@pytest.mark.parametrize("hora", [20, 21])
def test_janela_das_rodadas_bloqueia_leitura(tmp_path, repos, hora):
    with pytest.raises(ErroColeta, match="bloqueada entre 20h e 22h"):
        kmv.snapshot_kmv(Contexto(dir=tmp_path), repos[0], datetime(2026, 12, 22, hora, 30))
    assert not list(tmp_path.rglob("*.parquet"))


@pytest.mark.parametrize("sinal", ["tmp", "recente"])
def test_arquivo_sendo_escrito_falha_com_mensagem(tmp_path, repos, sinal):
    k = tmp_path / "KMV"
    shutil.copytree(repos[0], k)
    alvo = k / "work" / "fundamentus.csv"
    if sinal == "tmp":
        alvo.with_name(alvo.name + ".tmp").write_text("x")
    else:
        os.utime(alvo)
    with pytest.raises(ErroColeta, match="sendo escrito"):
        kmv.snapshot_kmv(Contexto(dir=tmp_path / "cache"), k, MANHA)
    assert not list((tmp_path / "cache").rglob("*.csv"))  # nada é copiado pela metade


def test_snapshot_com_manifesto_e_offline(tmp_path, cache, repos):
    snap = Path(cache["dir"]) / "snapshot_kmv"
    assert (snap / "fundamentus.csv.manifest.json").is_file()
    ctx = Contexto(dir=cache["dir"], offline=True)
    assert kmv.snapshot_kmv(ctx, Path("nao-existe")) == snap
    with pytest.raises(SemCache):
        kmv.snapshot_kmv(Contexto(dir=tmp_path, offline=True))


# ------------------------------------------------------------------ KMV
def test_historico_de_edf_e_marcas(cache):
    h = cache["h"]
    d = h[h.origem == "rodada_diaria"]
    assert set(d.data) == {"2026-12-17", "2026-12-18"}
    assert h[h.origem == "painel_trimestral"].EDF.isna().all()
    assert h.cnpj_raiz.str.fullmatch(r"\d{8}").all()
    r = kmv.resumo(h)
    assert r["data"] == "2026-12-18" and r["companhias_com_edf"] >= 3
    assert r["marcas_todas"]["edf_congelada"] == 1 and r["marcas"]["edf_congelada"] <= 1


def test_marca_vem_da_coluna_ou_das_flags():
    d = pd.DataFrame({"flags": ["ilíquido; sigmaE_pouco_confiavel", None, "preco_defasado"],
                      "preco_defasado": [False, True, False]})
    assert kmv._marca(d, "sigmaE_pouco_confiavel").tolist() == [True, False, False]
    assert kmv._marca(d, "preco_defasado").tolist() == [False, True, True]


def test_cadastro_e_depara(cache):
    cad = cache["cad"].set_index("ticker")
    assert cad.loc["MRVE3", "secao_cnae"] == "F" and bool(cad.loc["MRVE3", "ambiguo"])
    assert cad.loc["PETR4", "secao_cnae"] == "B"
    assert cad.loc["BBAS3", "secao_cnae"] == "K"
    assert kmv.cobertura_depara(cache["cad"])["pct_valor_mercado"] > 99


def test_depara_tem_uma_linha_por_subsetor():
    m = kmv.depara_setor()
    assert not m.duplicated(["setor_b3", "subsetor_b3"]).any()
    assert m.secao_cnae.str.fullmatch("[A-U]").all()
    assert set(m.ambiguo) == {"sim", "nao"}
    assert (m[m.ambiguo == "sim"].observacao != "").all()


# ------------------------------------------------------------------ retornos
def test_retornos_e_indices(cache):
    m, idx = cache["m"], cache["idx"]
    assert m.mes.min() == "2026-09"  # agosto não tem fechamento anterior
    assert m[m.cnpj_raiz == "33000167"].ticker.nunique() == 1  # uma classe por companhia
    out = m[(m.ticker == "MRVE3") & (m.mes == "2026-10")].retorno.iloc[0]
    p = pd.read_csv(FX / "cotahist.csv", parse_dates=["date"])
    fim = p[p.ticker == "MRVE3"].set_index("date").preco_fech.resample("M").last()
    assert out == pytest.approx(fim["2026-10"].iloc[0] / fim["2026-09"].iloc[0] - 1)
    b = idx[(idx.secao_cnae == "B") & (idx.mes == "2026-10")].iloc[0]
    assert b.n_companhias == 1 and b.maior_peso == pytest.approx(1.0)
    assert (idx[idx.mes == "2026-12"].parcial).all()
    assert retornos.resumo(m, idx).loc["F", "meses"] == 3  # set, out e nov; dezembro é parcial


def test_evento_registrado_ajusta_e_salto_sem_registro_e_neutralizado():
    g = pd.DataFrame({"date": pd.to_datetime(["2026-01-05", "2026-01-06", "2026-01-07"]), "ticker": "XXXX3",
                      "preco_fech": [100.0, 10.0, 10.5], "voltot": 1.0, "codisi": "X", "dismes": ["1", "2", "2"],
                      "principal": "XXXX3"})
    com = retornos.retornos_diarios(g, {("XXXX3", pd.Timestamp("2026-01-06")): 10.0})
    assert com.r.iloc[1] == pytest.approx(0.0) and not com.neutralizado.any()
    sem = retornos.retornos_diarios(g, {})
    assert sem.r.iloc[1] == 0.0 and sem.neutralizado.iloc[1]
    assert sem.r.iloc[2] == pytest.approx(np.log(1.05))


# ------------------------------------------------------------------ ANBIMA
def test_anbima_curvas_spreads_e_cnpj(cache):
    d = cache["anbima"]
    sp = d["spreads"]
    assert set(sp.indexador) == {"DI+", "IPCA+", "%DI", "PRE"}
    assert sp.cnpj_raiz.str.fullmatch(r"\d{8}").all()
    di = sp[sp.indexador == "DI+"].iloc[0]
    assert di.spread_bps == pytest.approx(100 * di.taxa_indicativa)
    ipca = sp[sp.indexador == "IPCA+"].iloc[0]
    curva = d["ettj"].set_index("curva").loc["ipca", anbima.PARAMS].tolist()
    esperado = (1 + ipca.taxa_indicativa / 100) / (1 + anbima.svensson(curva, ipca.duration_anos)) - 1
    assert ipca.spread_bps == pytest.approx(1e4 * float(esperado))
    r = anbima.resumo(sp)
    assert r["papeis_com_spread"] == r["com_cnpj"] == len(sp)
    v = pd.read_parquet(Path(cache["dir"]) / "anbima" / "ettj_vertices.parquet")
    # vértice de 252 du da curva prefixada, conferido com a tabela publicada no mesmo arquivo
    assert v[(v.curva == "pre") & (v.prazo_du == 252)].taxa.iloc[0] == pytest.approx(0.134919, abs=5e-4)


def test_anbima_acumula_o_que_saiu_da_janela_publica(tmp_path, cache):
    ctx = Contexto(dir=tmp_path, cliente=Cliente(sessao=Sessao(), backoff=0))
    antigo = cache["anbima"]["debentures"].assign(data="2026-09-01")
    ctx.salvar(antigo, "anbima", "debentures", "x", "2026-09-01")
    dados, _ = anbima.coletar(ctx, None, hoje=date(2026, 12, 22))
    assert set(dados["debentures"].data) == {"2026-09-01", "2026-12-21"}
    assert dados["spreads"][dados["spreads"].data == "2026-09-01"].query("indexador == 'IPCA+'").spread_bps.isna().all()


# ------------------------------------------------------------------ macro externo, catálogo e CLI
def test_macro_externo_e_catalogo(tmp_path, cache, repos):
    assert set(cache["macro"].id) == set(SERIES_EXT)
    assert {s["id"] for s in macro_ext.catalogo()} == set(SERIES_EXT)
    g = macro_ext.gerar_catalogo(repos[1] / "catalog" / "indicators.yaml", repos[1] / "data" / "export",
                                 tmp_path / "c.yaml")
    assert "ipca" not in {s["id"] for s in g}  # série do SGS fica de fora


def test_cli_mercado_offline_e_status(cache, capsys):
    cfg = str(RAIZ / "config" / "exemplo.yaml")
    dir_ = str(cache["dir"])
    assert main(["mercado", "--config", cfg, "--dir", dir_, "--offline"]) == 0
    assert main(["status", "--dir", dir_]) == 0
    saida = capsys.readouterr().out
    for trecho in ("companhias com EDF", "de-para B3", "Retornos setoriais", "ligadas a CNPJ", "Macro externo",
                   "snapshot_kmv", "retornos", "anbima", "macro_ext"):
        assert trecho in saida


# ------------------------------------------------------------------ rede
@pytest.mark.rede
def test_anbima_publica_na_rede():
    falhas: list[str] = []
    deb, ettj = anbima._baixar_dias(Contexto(), date.today(), set(), set(), falhas)
    assert deb and ettj, falhas
    assert len(deb[-1]) > 100 and deb[-1].taxa_indicativa.notna().mean() > 0.5
