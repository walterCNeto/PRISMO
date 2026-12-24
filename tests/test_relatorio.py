"""Relatório em PDF: gera para todas as instituições com rodada gravada, confere uma amostra de tabelas contra os CSVs e a anonimização.

Depende das saídas do motor em saida/motor/ (fora do git) e do LaTeX. A leitura e a formatação da conferência são próprias do teste.
"""
import json
import shutil
from pathlib import Path

import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parents[1]
DATA_BASE = "2026-09-30"
PASTAS = sorted((RAIZ / "saida" / "motor").glob(f"*_{DATA_BASE}"))

pytestmark = pytest.mark.skipif(not PASTAS or not shutil.which("pdflatex"), reason="sem saídas do motor ou sem LaTeX")


def ler(pasta, nome):
    return pd.read_csv(pasta / f"{nome}.csv", encoding="utf-8-sig", dtype={"cenario": str})


def br(x, casas=3):
    s = f"{abs(x):,.{casas}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return ("−" if x < 0 and any(c in "123456789" for c in s) else "") + s


def mi(x):
    return br(x / 1e6)


def linhas_do_pdf(arq):
    """Linhas visuais de todas as páginas (também as em paisagem), com as células separadas por um espaço."""
    import fitz
    linhas = []
    with fitz.open(arq) as doc:
        for pagina in doc:
            palavras = []
            for x0, y0, x1, y1, t, *_ in pagina.get_text("words"):
                r = fitz.Rect(x0, y0, x1, y1) * pagina.rotation_matrix
                palavras.append(((r.y0 + r.y1) / 2, r.x0, t))
            atual, y = [], None
            for yc, x, t in sorted(palavras):
                if y is not None and yc - y > 2.5:
                    linhas.append(" ".join(t for _, t in sorted(atual)))
                    atual = []
                atual.append((x, t))
                y = yc
            if atual:
                linhas.append(" ".join(t for _, t in sorted(atual)))
    return [ln.replace("- ", "−").replace("– ", "−").replace("−−", "−") for ln in linhas]


def texto_completo(arq):
    import fitz
    with fitz.open(arq) as doc:
        return "\n".join(p.get_text() for p in doc) + "\n" + json.dumps(doc.metadata, ensure_ascii=False) + "\n" + (doc.get_xml_metadata() or "")


def nomes_proibidos():
    out = []
    for p in PASTAS:
        info = json.loads((p / "rodada_estocastico_constante_mercado.json").read_text(encoding="utf-8"))
        c = p.name.split("_")[0]
        out += [info["banco"], c, f"{c[:2]}.{c[2:5]}.{c[5:]}"]
    return out + ["daycoval", "itaú", "itau ", "unibanco", "centro brasileira"]


@pytest.fixture(scope="module")
def gerados(tmp_path_factory):
    from prismo.relatorio.__main__ import gerar
    from prismo.relatorio.dados import bancos
    destino = tmp_path_factory.mktemp("relatorio")
    saidas = gerar(str(RAIZ / "config" / "exemplo.yaml"), True, destino=destino)
    todos = bancos(DATA_BASE)
    return {b.cnpj: saidas[i] for i, b in enumerate(todos)}, saidas[-1]


def test_gera_todos(gerados):
    bancos, metodologia = gerados
    assert len(bancos) == len(PASTAS)
    for arq in [*bancos.values(), metodologia]:
        assert arq.exists() and arq.stat().st_size > 50_000


@pytest.mark.parametrize("pasta", PASTAS, ids=lambda p: p.name)
def test_numeros_iguais_aos_do_motor(gerados, pasta):
    linhas = linhas_do_pdf(gerados[0][pasta.name.split("_")[0]])
    compacto = [ln.replace("− ", "−") for ln in linhas]
    esperadas = []
    nomes = {"economica": "Econômica", "contabil": "Contábil"}
    for rodada in ["constante_mercado", "constante_mercado_incondicional", "runoff_mercado", "runoff_mercado_incondicional"]:
        m = ler(pasta, f"medidas_estocastico_{rodada}")
        for r in m[m.horizonte_anos.isin([1, 5]) & m.perda.isin(nomes)].itertuples():
            esperadas.append([nomes[r.perda], f"{br(100 * r.nivel)}%", mi(r.perda_esperada), mi(r.var), mi(r.es), mi(r.capital)])
    f = ler(pasta, "fontes_1a")
    for r in f[f.fonte.isin(["Fatores setoriais", "LGD estocástica"])].itertuples():
        esperadas.append([r.fonte, mi(r.capital_sem), mi(r.efeito), mi(r.ep_efeito), br(r.pct_capital)])
    t = ler(pasta, "tornado")
    t = t[t.perda == "economica"]
    for r in t.loc[t.dif_capital.abs().sort_values(ascending=False).index].head(8).itertuples():
        esperadas.append([mi(r.capital), mi(r.dif_capital), mi(r.ep_dif_capital), br(r.dif_capital_pct)])
    c = ler(pasta, "cenarios")
    for r in c[c.cenario == "icaap_estresse"].itertuples():
        esperadas.append(["ICAAP estresse", mi(r.perda_esperada), mi(r.var_999), mi(r.capital_999), br(r.percentil_da_esperada)])
    a = ler(pasta, "asrf")
    for r in a.itertuples():
        esperadas.append([br(r.motor_pct), br(r.motor_pct_incondicional), br(r.vasicek_filme_pct), br(r.asrf_pct)])
    faltam = [e for e in esperadas if not any(_em_ordem(e, ln) for ln in compacto)]
    assert not faltam, f"{len(faltam)} de {len(esperadas)} linhas ausentes do PDF, como {faltam[:3]}"


def _em_ordem(partes, linha):
    i = 0
    for p in partes:
        i = linha.find(p, i)
        if i < 0:
            return False
        i += len(p)
    return True


def test_anonimizado(gerados):
    bancos, metodologia = gerados
    for arq in [*bancos.values(), metodologia]:
        texto = texto_completo(arq).lower()
        achados = [n for n in nomes_proibidos() if n.lower() in texto or n.lower() in arq.name.lower()]
        assert not achados, f"{arq.name}: {achados}"
        assert "calibração" not in texto


def test_aviso_na_capa(gerados):
    import fitz
    for arq in gerados[0].values():
        with fitz.open(arq) as doc:
            capa = " ".join(doc[0].get_text().split())
        assert "Carteira hipotética construída a partir do perfil público da instituição." in capa
        assert "Instituição S" in capa


def test_normalizado(tmp_path_factory):
    from prismo.relatorio.__main__ import gerar
    saidas = gerar(str(RAIZ / "config" / "exemplo.yaml"), True, destino=tmp_path_factory.mktemp("normalizado"), volume=False, normalizar=True)
    assert len(saidas) == len(PASTAS)
    for arq in saidas:
        texto = " ".join(texto_completo(arq).split())
        for proibido in ["milhões", "R$", "patrimônio de referência", "% PR"]:
            assert proibido not in texto, f"{arq.name}: {proibido}"
        assert "Valores normalizados" in texto
