"""Modelos de 20 linhas (com e sem campos internos), modelos dos arquivos anexos e dicionário de campos para download."""
from __future__ import annotations

import io

import pandas as pd

from prismo.base import internos, layout
from prismo.uso.execucao import BASES

LINHAS = 20


def exemplos(com_internos: bool = False) -> pd.DataFrame:
    """20 linhas da base de exemplo S3: 10 PF e 10 PJ, com modalidades variadas; com_internos acrescenta os campos da v2."""
    b = pd.read_csv(BASES / f"base_exemplo_s3{'_internos' if com_internos else ''}.csv", dtype=str, keep_default_na=False)
    if com_internos:
        # garante ao menos uma operação de cada estágio por tipo de pessoa
        b = b.assign(_o=b.groupby(["tipo_pessoa", "estagio_4966"]).cumcount()).sort_values("_o", kind="stable").drop(columns="_o")
    partes = [g.assign(ordem=g.groupby("modalidade_bcb").cumcount()).sort_values(["ordem", "modalidade_bcb"], kind="stable").head(LINHAS // 2) for _, g in b.groupby("tipo_pessoa")]
    return pd.concat(partes)[layout.nomes() + (layout.nomes_internos() if com_internos else [])].reset_index(drop=True)


def modelo_csv(com_internos: bool = False) -> bytes:
    return exemplos(com_internos).to_csv(index=False, lineterminator="\n").encode("utf-8-sig")


def modelo_definicoes() -> bytes:
    return internos.MODELO_DEFINICOES.encode("utf-8")


def modelo_curva() -> bytes:
    return (BASES / "curva_lgd_exemplo.csv").read_bytes()


def dicionario() -> pd.DataFrame:
    ex = exemplos(com_internos=True)
    aceitos = {}
    for antigo, novo in layout.sinonimos().items():
        aceitos.setdefault(novo, []).append(antigo)
    linhas = []
    for c in layout.todos_campos():
        valores = layout.dominio(c["nome"])
        dom = "; ".join([", ".join(map(str, valores))] if valores else []) or layout.descricao_dominio(c) or "texto livre"
        if valores and c.get("regra"):
            dom += f" ({c['regra']})"
        cheios = ex[c["nome"]][ex[c["nome"]] != ""]
        linhas.append({"nome": c["nome"], "descricao": c["descricao"], "tipo": {"str": "texto", "int": "inteiro", "float": "número (ponto decimal)", "date": "data AAAA-MM-DD"}[c["tipo"]],
                       "obrigatorio": layout.texto_obrigatorio(c), "dominio": dom, "exemplo": cheios.iloc[0] if len(cheios) else "",
                       "grupo": "interno (v2)" if c["nome"] in layout.nomes_internos() else "layout", "nomes_aceitos": ", ".join(aceitos.get(c["nome"], []))})
    return pd.DataFrame(linhas)


def dicionario_xlsx() -> bytes:
    saida = io.BytesIO()
    with pd.ExcelWriter(saida, engine="openpyxl") as w:
        dicionario().rename(columns={"descricao": "descrição", "obrigatorio": "obrigatório", "dominio": "domínio / valores aceitos", "nomes_aceitos": "nomes também aceitos"}).to_excel(w, sheet_name="Campos", index=False)
        for col, largura in zip("ABCDEFGH", (26, 60, 24, 24, 90, 24, 16, 30)):
            w.sheets["Campos"].column_dimensions[col].width = largura
    return saida.getvalue()
