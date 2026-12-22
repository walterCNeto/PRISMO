"""Fator específico dos bancos (coletado em prismo/coleta/fator_banco.py) no conjunto de parâmetros."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.coleta import fator_banco
from prismo.coleta.comum import Contexto


def registrar(ctx: Contexto, conj: ConjuntoParametros) -> pd.DataFrame | None:
    """Registra os bancos com fator calculado na data-base; `fator` é o padrão e `fator_media`, a sensibilidade."""
    partes = []
    for arq in sorted((Path(ctx.dir) / fator_banco.FONTE).glob(f"*_{conj.data_base:%Y%m}.parquet")):
        f = pd.read_parquet(arq)
        if "fator_media" not in f:
            raise ValueError(f"{arq.name} é de antes do decaimento: rode `python -m prismo.coleta reaproveitamento --offline`")
        cnpj = arq.stem.split("_")[0]
        partes.append(f.assign(cnpj=cnpj))
        conj.insumo(f"fator_banco/{cnpj}", arq, conj.data_base.isoformat())
        for r in f.itertuples():
            conj.parametro("fator_banco", "fator_padrao", f"{cnpj}|{r.modalidade}", r.fator, r.n,
                           f"decaimento exponencial, meia-vida de {fator_banco.MEIA_VIDA:g} trimestres, encolhido para 1",
                           ic=(r.ic_inf, r.ic_sup))
            conj.parametro("fator_banco", "fator_media_desde_2014", f"{cnpj}|{r.modalidade}", r.fator_media, r.n,
                           "sensibilidade: média simples encolhida para 1", ic=(r.ic_inf_media, r.ic_sup_media))
    if not partes:
        return None
    conj.tabelas["fator_banco"] = pd.concat(partes, ignore_index=True)
    conj.premissa(f"Fator específico do banco: média com decaimento exponencial (meia-vida de {fator_banco.MEIA_VIDA:g} trimestres) encolhida "
                  "para 1; a média desde 2014 é a sensibilidade.")
    conj.premissa("O fator do banco é medido no atraso acima de 15 dias e se aplica proporcionalmente à PD (atraso acima de 90 dias).")
    return conj.tabelas["fator_banco"]
