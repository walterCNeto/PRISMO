"""Escalas de rating: a do PRISMO (dominios/escala_prismo.csv, calibrada em prismo/calibragem/escala.py) e o arquivo
opcional `escala_rating` do banco (rating_interno -> pd_12m)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from prismo.base import layout

DEFAULT = "D"
COLUNAS = ["rating_interno", "pd_12m"]


def escala_prismo() -> pd.DataFrame:
    """Níveis (melhor -> pior, o último é o default) e PD de 12 meses."""
    t = layout.tabela_dominio("dominios/escala_prismo.csv")
    return t.assign(pd_12m=t.pd_12m.astype(float))


def aah_para_prismo() -> pd.DataFrame:
    """Leitura do AA–H histórico (IF.data até 12/2024) na escala do PRISMO; índice = nível AA–H."""
    t = layout.tabela_dominio("dominios/aah_para_prismo.csv")
    return t.assign(pd_implicita=t.pd_implicita.astype(float)).set_index("aah")


def nivel_da_pd(pd_12m, escala: pd.DataFrame | None = None) -> np.ndarray:
    """Nível de adimplente mais próximo em log(PD)."""
    e = escala_prismo() if escala is None else escala
    e = e[e.nivel != DEFAULT]
    x = np.log(e.pd_12m.to_numpy())
    cortes = (x[1:] + x[:-1]) / 2
    return e.nivel.to_numpy()[np.searchsorted(cortes, np.log(np.asarray(pd_12m, dtype=float)))]


def tabela_escala_prismo() -> pd.DataFrame:
    """A escala do PRISMO no formato do arquivo `escala_rating`."""
    return escala_prismo().rename(columns={"nivel": "rating_interno"})[COLUNAS]


def carregar(caminho: str | Path) -> pd.DataFrame:
    caminho = Path(caminho)
    if caminho.suffix.lower() == ".csv":
        return pd.read_csv(caminho, dtype=str, keep_default_na=False, na_values=[""], encoding="utf-8-sig")
    xl = pd.ExcelFile(caminho)
    return xl.parse("Escala_rating" if "Escala_rating" in xl.sheet_names else xl.sheet_names[0], dtype=str)


def problemas(escala: pd.DataFrame) -> list[tuple[str, str, int]]:
    """(campo, regra violada, nº de linhas). Lista vazia = escala válida."""
    faltam = [c for c in COLUNAS if c not in escala.columns]
    if faltam:
        return [(c, "coluna obrigatória ausente na escala_rating", len(escala)) for c in faltam]
    if escala.empty:
        return [("rating_interno", "escala_rating vazia", 0)]
    out = []
    nomes = escala.rating_interno.astype("string").str.strip()
    vazio = nomes.isna() | (nomes == "")
    if vazio.any():
        out.append(("rating_interno", "rating vazio na escala_rating", int(vazio.sum())))
    dup = ~vazio & nomes.duplicated(keep=False)
    if dup.any():
        out.append(("rating_interno", "rating duplicado na escala_rating", int(dup.sum())))
    p = pd.to_numeric(escala.pd_12m, errors="coerce")
    fora = ~((p > 0) & (p <= 1))
    if fora.any():
        out.append(("pd_12m", "pd_12m fora de (0, 1] na escala_rating", int(fora.sum())))
    d = np.diff(p.to_numpy(dtype=float))
    if not fora.any() and (d > 0).any() and (d < 0).any():
        out.append(("pd_12m", "pd_12m não monotônica na ordem informada da escala_rating",
                    int(min((d > 0).sum(), (d < 0).sum()))))
    return out
