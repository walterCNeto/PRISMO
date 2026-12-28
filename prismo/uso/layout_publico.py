"""Modelo de 20 linhas e dicionário de campos para download."""
from __future__ import annotations

import io

import pandas as pd

from prismo.base import layout
from prismo.uso.execucao import BASES

LINHAS = 20


def exemplos() -> pd.DataFrame:
    """20 linhas da base de exemplo S3: 10 PF e 10 PJ, com modalidades variadas."""
    b = pd.read_csv(BASES / "base_exemplo_s3.csv", dtype=str, keep_default_na=False)
    partes = [g.assign(ordem=g.groupby("modalidade_bcb").cumcount()).sort_values(["ordem", "modalidade_bcb"], kind="stable").head(LINHAS // 2) for _, g in b.groupby("tipo_pessoa")]
    return pd.concat(partes)[layout.nomes()].reset_index(drop=True)


def modelo_csv() -> bytes:
    return exemplos().to_csv(index=False, lineterminator="\n").encode("utf-8-sig")


def dicionario() -> pd.DataFrame:
    ex = exemplos()
    linhas = []
    for c in layout.campos():
        valores = layout.dominio(c["nome"])
        dom = "; ".join([", ".join(map(str, valores))] if valores else []) or layout.descricao_dominio(c) or "texto livre"
        if valores and c.get("regra"):
            dom += f" ({c['regra']})"
        cheios = ex[c["nome"]][ex[c["nome"]] != ""]
        linhas.append({"nome": c["nome"], "descricao": c["descricao"], "tipo": {"str": "texto", "int": "inteiro", "float": "número (ponto decimal)", "date": "data AAAA-MM-DD"}[c["tipo"]],
                       "obrigatorio": layout.texto_obrigatorio(c), "dominio": dom, "exemplo": cheios.iloc[0] if len(cheios) else ""})
    return pd.DataFrame(linhas)


def dicionario_xlsx() -> bytes:
    saida = io.BytesIO()
    with pd.ExcelWriter(saida, engine="openpyxl") as w:
        dicionario().rename(columns={"descricao": "descrição", "obrigatorio": "obrigatório", "dominio": "domínio / valores aceitos"}).to_excel(w, sheet_name="Campos", index=False)
        for col, largura in zip("ABCDEF", (26, 60, 24, 24, 90, 24)):
            w.sheets["Campos"].column_dimensions[col].width = largura
    return saida.getvalue()
