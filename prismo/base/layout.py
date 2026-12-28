"""Acesso ao layout (fonte única: layout.yaml) e aos domínios."""
from __future__ import annotations

from functools import cache
from pathlib import Path

import pandas as pd
import yaml

DIR_BASE = Path(__file__).parent
CAMINHO_LAYOUT = DIR_BASE / "layout.yaml"
DIR_DOMINIOS = DIR_BASE / "dominios"


@cache
def _layout_bruto() -> dict:
    with open(CAMINHO_LAYOUT, encoding="utf-8") as f:
        return yaml.safe_load(f)


def campos() -> list[dict]:
    return _layout_bruto()["campos"]


def campos_internos() -> list[dict]:
    return _layout_bruto()["campos_internos"]


def todos_campos() -> list[dict]:
    return campos() + campos_internos()


def nomes_internos() -> list[str]:
    return [c["nome"] for c in campos_internos()]


def parametros_internos() -> list[str]:
    """Campos cuja presença exige o arquivo de definições."""
    return [c["nome"] for c in campos_internos() if c.get("parametro")]


def sinonimos() -> dict[str, str]:
    return _layout_bruto().get("sinonimos", {})


def sinonimos_curva() -> dict[str, str]:
    return _layout_bruto().get("sinonimos_curva", {})


# valores do CreditLens para o tipo de garantia
GARANTIA_SINONIMOS = {"financeira": "APLICACAO_FINANCEIRA", "fidejussoria": "AVAL", "fidejussória": "AVAL"}


def aplicar_sinonimos(df: pd.DataFrame) -> pd.DataFrame:
    """Renomeia colunas sinônimas (CreditLens) para as do PRISMO; o mapa aplicado fica em df.attrs["sinonimos"]. Idempotente."""
    existentes = {str(c).strip().lower() for c in df.columns}
    mapa: dict = {}
    for c in df.columns:
        chave = str(c).strip().lower()
        alvo = sinonimos().get(chave)
        if alvo and alvo not in existentes and alvo not in mapa.values():
            mapa[c] = alvo
    if not mapa:
        return df
    out = df.rename(columns=mapa)
    usados = {str(k).strip().lower(): v for k, v in mapa.items()}
    vazio = lambda s: s.isna() | (s.astype(str).str.strip() == "")  # noqa: E731
    if "prazo_anos" in usados:
        v = out["maturidade_meses"]
        n = pd.to_numeric(v.astype("string").str.replace(",", ".", regex=False), errors="coerce") * 12
        out["maturidade_meses"] = v.astype(object).where(n.isna(), n.astype("Float64").round(4).astype("string").astype(object))
    if "garantia_tipo" in usados:
        v = out["tipo_garantia"]
        trocado = v.astype("string").str.strip().str.lower().map(GARANTIA_SINONIMOS)
        out["tipo_garantia"] = v.astype(object).where(trocado.isna(), trocado).where(~vazio(v), "SEM_GARANTIA")
        if "valor_garantia" in out:
            sem = out["tipo_garantia"] == "SEM_GARANTIA"
            out["valor_garantia"] = out["valor_garantia"].astype(object).where(~(sem & vazio(out["valor_garantia"])), "0")
    # CreditLens: uma linha por contraparte (id_contrato opcional)
    if usados.get("id_contraparte") == "id_cliente":
        if "id_operacao" not in out:
            out["id_operacao"] = out["id_cliente"]
        elif usados.get("id_contrato") == "id_operacao":
            out["id_operacao"] = out["id_operacao"].astype(object).where(~vazio(out["id_operacao"]), out["id_cliente"])
    out.attrs["sinonimos"] = usados
    return out


def arquivos_opcionais() -> dict[str, dict]:
    return _layout_bruto().get("arquivos_opcionais", {})


def nomes() -> list[str]:
    return [c["nome"] for c in campos()]


def campo(nome: str) -> dict:
    for c in todos_campos():
        if c["nome"] == nome:
            return c
    raise KeyError(nome)


@cache
def tabela_dominio(arquivo: str) -> pd.DataFrame:
    return pd.read_csv(DIR_BASE / arquivo, dtype=str, encoding="utf-8")


def dominio(nome: str) -> list | None:
    """Valores permitidos do campo (None se não houver domínio)."""
    c = campo(nome)
    if "dominio" in c:
        return list(c["dominio"])
    if "dominio_arquivo" in c:
        return list(tabela_dominio(c["dominio_arquivo"])[c["coluna_dominio"]])
    return None


def descricao_dominio(c: dict) -> str:
    """Texto do domínio/regra de um campo, para dicionário e docs."""
    partes = []
    if "dominio" in c:
        partes.append("{" + ", ".join(str(x) for x in c["dominio"]) + "}")
    if "dominio_arquivo" in c:
        partes.append(f"códigos em {c['dominio_arquivo']}")
    if "padrao" in c:
        partes.append(f"padrão {c['padrao']}")
    if "min" in c or "max" in c:
        partes.append(f"faixa [{c.get('min', '-∞')}, {c.get('max', '+∞')}]")
    if c.get("regra"):
        partes.append(c["regra"])
    return "; ".join(partes)


def texto_obrigatorio(c: dict) -> str:
    if c.get("obrigatorio"):
        return "Sim"
    if c.get("condicional"):
        return f"Condicional ({c['condicional']})"
    return "Não"
