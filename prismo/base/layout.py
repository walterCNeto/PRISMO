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


def arquivos_opcionais() -> dict[str, dict]:
    return _layout_bruto().get("arquivos_opcionais", {})


def nomes() -> list[str]:
    return [c["nome"] for c in campos()]


def campo(nome: str) -> dict:
    for c in campos():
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
