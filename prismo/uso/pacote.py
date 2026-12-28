"""Grava o que a página "Use o PRISMO" precisa para rodar sem dados/ nem saida/: python -m prismo.uso.pacote

- app/dados_publicacao/uso/: tabelas da calibragem que o motor lê, premissas de LGD e CCF e os fatores de desconto. A matriz de
  migração sai como contagem agregada de pares de níveis, sem companhias. O fator da instituição já está em calibragem/fator_banco.csv.
- app/dados_publicacao/bases_exemplo/: uma base hipotética por segmento, sem CNPJ, CPF ou ticker.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from prismo.calibragem import conjunto
from prismo.config import RodadaConfig
from prismo.motor import migracao
from prismo.uso import segmentos
from prismo.uso.execucao import BASES, PACOTE, SEMENTE

OPERACOES = 2000
INDICE = "credito"
TABELAS = {"pd_celula": ["celula", "tipo_pessoa", "carteira", "pd_12m"], "agrupamentos": ["cnae_secao", "porte", "celula", "carteira_ativa"], "escala": None,
           "correlacao_celulas_total": None, "correlacao_motor": None, "persistencia_anual": None, "fator_comum": None, "satelites_coeficientes": None,
           "macro_mensal": None, "correlacao_filme": ["celula", "phi_residual"], "lgd_ponte_transportes": None, "lgd_macro": None, "cenarios_icaap": None,
           "pontes_spread": None, "focus_ancoras": None}
VARIANTES = ["resumo", "transicao", "var", "covariancias", "indice"]


def parametros(data_base: str) -> None:
    from prismo.motor.__main__ import curvas
    conj = conjunto.carregar(pd.Timestamp(data_base).date())
    pasta = PACOTE / "uso"
    pasta.mkdir(parents=True, exist_ok=True)
    tabelas = {n: conj.tabelas[n] if c is None else conj.tabelas[n][c] for n, c in TABELAS.items()}
    tabelas |= {f"variantes_{n}": conj.tabelas[f"variantes_{n}"][lambda d: d.variante == INDICE] for n in VARIANTES}
    p = migracao.pares(conj.tabelas["edf"], conj.tabelas["escala"])
    tabelas["edf"] = p.groupby(["k_de", "k_para"]).size().rename("n").reset_index()
    tabelas["desconto"] = pd.DataFrame(migracao.fatores_desconto(*curvas(), 480), columns=[f"n{i}" for i in range(migracao.NIVEIS)])
    for nome, t in tabelas.items():
        t.to_parquet(pasta / f"{nome}.parquet", index=False, compression="zstd")
    premissas = {"data_base": data_base, "semente": conj.semente, "versao": conj.manifesto["versao"], "config": {k: conj.config[k] for k in ("lgd", "ccf")}}
    (pasta / "conjunto.json").write_text(json.dumps(premissas, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")


def base_exemplo(segmento: str, data_base: str, operacoes: int = OPERACOES) -> pd.DataFrame:
    from prismo.base.gerador import gerar_base
    cfg = RodadaConfig(cnpj_banco="0" * 8, nome_banco=segmento, segmento=segmento, data_base=data_base, horizonte_anos=1, evolucao_carteira="constante",
                       semente=SEMENTE, n_operacoes_hipoteticas=operacoes)
    b = gerar_base(segmentos.perfil(segmento), cfg, piso_saldo=True)
    b[["cnpj_raiz", "ticker"]] = None
    return b


def bases(data_base: str) -> None:
    BASES.mkdir(parents=True, exist_ok=True)
    for s in segmentos.SEGMENTOS:
        b = base_exemplo(s, data_base)
        b.to_csv(BASES / f"base_exemplo_{s.lower()}.csv", index=False, encoding="utf-8", lineterminator="\n", date_format="%Y-%m-%d")
        print(s, len(b), "operações;", "; ".join(b.attrs["avisos"]) or "sem avisos")


def main() -> None:
    data_base = json.loads((PACOTE / "manifesto.json").read_text(encoding="utf-8"))["data_base"]
    parametros(data_base)
    bases(data_base)
    print(f"{sum(p.stat().st_size for d in (PACOTE / 'uso', BASES) for p in d.iterdir()) / 1024 ** 2:.3f} MB")


if __name__ == "__main__":
    main()
