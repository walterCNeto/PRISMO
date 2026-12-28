"""Anonimização de app/dados_publicacao/: nenhum CNPJ, valor em reais ou nome de instituição real.

A lista em dados/instituicoes_s1_s5.csv são as instituições S1 a S5 do cadastro do IF.data (09/2026), com o código (raiz do CNPJ) e o nome.
"""
import json
import re
import unicodedata
from pathlib import Path

import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parents[1]
PUBLICACAO = RAIZ / "app" / "dados_publicacao"
LISTA = Path(__file__).with_name("dados") / "instituicoes_s1_s5.csv"
# nomes de uso corrente, que a razão social do cadastro não cobre
MARCAS = ["Itaú", "Bradesco", "Santander", "Banco do Brasil", "Caixa Econômica", "BTG", "Banco Safra", "Daycoval", "Nubank", "Sicoob", "Sicredi", "Unicred", "Cresol",
          "Banrisul", "Votorantim", "Citibank"]
FORMAS = re.compile(r"( (S A|SA|S C|LTDA|EM LIQUIDACAO( EXTRAJUDICIAL)?))+$")
CNPJ = re.compile(r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|(?<![\d.,])\d{14}(?![\d.,])")


def normal(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().upper()
    return " " + " ".join(re.sub(r"[^A-Z0-9]+", " ", s).split()) + " "


def lista():
    d = pd.read_csv(LISTA, dtype=str)
    nomes = {FORMAS.sub("", normal(n).strip()) for n in [*d.nome, *MARCAS]}
    return set(d.cod_inst), [f" {n} " for n in nomes if len(n) >= 3]


def textos(caminho: Path) -> list[str]:
    """O nome do arquivo e tudo o que ele guarda como texto ou número inteiro; os parquets são abertos."""
    out = [caminho.relative_to(caminho.anchor).name]
    if caminho.suffix == ".png":
        return out
    if caminho.suffix == ".pdf":
        out += re.split(r"[\n,;\"{}\[\]:]+", texto_pdf(caminho))
    elif caminho.suffix == ".parquet":
        t = pd.read_parquet(caminho)
        out += [str(c) for c in t.columns]
        for c in t.columns:
            if not pd.api.types.is_float_dtype(t[c]):
                out += [str(v) for v in t[c].unique()]
    else:
        out += re.split(r"[\n,;\"{}\[\]:]+", caminho.read_text(encoding="utf-8"))
    return out


def texto_pdf(caminho: Path) -> str:
    """Texto de todas as páginas, metadados e endereços."""
    import fitz
    with fitz.open(caminho) as d:
        partes = [p.get_text() for p in d] + [str(v) for v in d.metadata.values()] + [li.get("uri", "") for p in d for li in p.get_links()]
    return "\n".join(partes)


def achados(pasta: Path) -> list[str]:
    codigos, nomes = lista()
    out = []
    for arq in sorted(p for p in pasta.rglob("*") if p.is_file()):
        pedacos = textos(arq)
        inteiro = "\n".join(pedacos)
        onde = arq.relative_to(pasta).as_posix()
        if "R$" in inteiro or "R\\$" in inteiro or "R\\\\$" in inteiro:
            out.append(f"{onde}: R$")
        bruto = arq.read_text(encoding="utf-8") if arq.suffix in (".csv", ".json") else inteiro
        out += [f"{onde}: CNPJ {m}" for m in CNPJ.findall(bruto)]
        out += [f"{onde}: raiz de CNPJ {v}" for v in sorted({p.strip() for p in pedacos} & codigos)]
        corrido = normal(inteiro)
        out += [f"{onde}: instituição{n}" for n in nomes if n in corrido]
    return out


def test_publicacao_anonima():
    assert PUBLICACAO.is_dir(), "rode python -m prismo.app_export"
    assert {p.suffix for p in PUBLICACAO.rglob("*") if p.is_file()} <= {".csv", ".json", ".parquet", ".pdf", ".png"}
    assert achados(PUBLICACAO) == []
    assert json.loads((PUBLICACAO / "manifesto.json").read_text(encoding="utf-8"))["instituicoes"] == ["S1", "S3", "S5"]


@pytest.mark.parametrize("conteudo,esperado", [("banco,Banco Daycoval S.A.", "instituição"), ("x,Itaú Unibanco", "instituição"), ("cnpj,60872504", "raiz de CNPJ"),
                                               ("cnpj,60.872.504/0001-23", "CNPJ"), ('v,"R$ 3"', "R$")])
def test_varredura_acha(tmp_path, conteudo, esperado):
    (tmp_path / "a.csv").write_text("a,b\n" + conteudo + "\n", encoding="utf-8")
    assert any(esperado in a for a in achados(tmp_path))


def test_varredura_abre_pdf(tmp_path):
    import fitz
    d = fitz.open()
    d.new_page().insert_text((72, 72), "Banco Daycoval, R$ 3")
    d.save(tmp_path / "a.pdf")
    assert {a.split(": ")[1].split()[0] for a in achados(tmp_path)} >= {"instituição", "R$"}


def test_varredura_abre_parquet(tmp_path):
    pd.DataFrame({"a": ["BANCO DAYCOVAL"]}).to_parquet(tmp_path / "a.parquet")
    assert achados(tmp_path)
