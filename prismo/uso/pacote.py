"""Grava o que a página "Use o PRISMO" precisa para rodar sem dados/ nem saida/: python -m prismo.uso.pacote

- app/dados_publicacao/uso/: tabelas da calibragem que o motor lê, premissas de LGD e CCF e os fatores de desconto. A matriz de
  migração sai como contagem agregada de pares de níveis, sem companhias. O fator da instituição já está em calibragem/fator_banco.csv.
- app/dados_publicacao/bases_exemplo/: uma base hipotética por segmento, sem CNPJ, CPF ou ticker, e uma versão com campos internos sintéticos
  (*_internos.csv e curva_lgd_exemplo.csv), com cnpj_tomador vazio: nenhum CNPJ é publicado.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from prismo.base import escala_rating, layout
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


# LGD em default no mês 0 da curva sintética, por trecho do nome da modalidade; as demais usam 0,55
LGD_INICIAL = {"Habitacional": 0.20, "imobiliário": 0.25, "com consignação": 0.35, "Veículos": 0.40, "Cartão": 0.75}
MESES_CURVA = {0: 0.0, 6: 0.08, 12: 0.16, 24: 0.28, 36: 0.35}          # acréscimo sobre o mês 0
LGD_GARANTIA = {"SEM_GARANTIA": 0.65, "IMOVEL": 0.20, "VEICULO": 0.40, "AVAL": 0.50, "FGI": 0.40}


def curva_exemplo() -> pd.DataFrame:
    linhas = []
    for m in layout.dominio("modalidade_bcb"):
        inicial = next((v for k, v in LGD_INICIAL.items() if k in m), 0.55)
        linhas += [(m, mes, round(min(inicial + d, 1.0), 4)) for mes, d in MESES_CURVA.items()]
    return pd.DataFrame(linhas, columns=["modalidade", "mes_em_default", "lgd"])


def com_internos(base: pd.DataFrame, data_base: str, semente: int = SEMENTE) -> pd.DataFrame:
    """A base de exemplo (lida como texto) mais campos internos sintéticos e coerentes. As colunas originais não mudam."""
    rng = np.random.default_rng(semente)
    n, b = len(base), base
    num = lambda c: pd.to_numeric(b[c], errors="coerce")  # noqa: E731
    estagio, atraso = num("estagio_4966").to_numpy(), num("dias_atraso").to_numpy()
    d = estagio == 3

    escala = escala_rating.escala_prismo().set_index("nivel").pd_12m
    pd12 = num("pd_interna").fillna(b.rating_interno.map(escala)).fillna(0.05).to_numpy()
    pd12 = np.round(np.clip(pd12 * rng.lognormal(0.0, 0.2, n), 1e-4, 0.7), 6)
    meses = ((pd.to_datetime(b.data_vencimento) - pd.Timestamp(data_base)).dt.days / 30.4).to_numpy()
    maturidade = np.where(meses > 0, np.maximum(np.round(meses), 1), 12)
    vida = np.round(np.maximum(pd12, np.minimum(1 - (1 - pd12) ** (np.maximum(maturidade, 12) / 12), 0.95)), 6)

    lgd = num("lgd_interna").fillna(b.tipo_garantia.map(LGD_GARANTIA)).fillna(0.35).to_numpy()
    lgd = np.round(np.clip(lgd + rng.normal(0.0, 0.03, n), 0.05, 0.95), 4)
    tipo = np.where(rng.random(n) < 0.9, "longo_prazo", "downturn")
    em_default = np.round(np.maximum(atraso - 90, 0) / 30.4, 1)
    curva = curva_exemplo()
    atual = np.zeros(n)
    for m, g in curva.groupby("modalidade"):
        i = (b.modalidade_bcb == m).to_numpy()
        atual[i] = np.interp(em_default[i], g.mes_em_default, g.lgd)
    atual = np.round(np.clip(atual + rng.normal(0.0, 0.03, n), 0.0, 1.0), 4)
    ccf = np.round(rng.uniform(0.4, 0.8, n), 2)

    novo = {"cnpj_tomador": "",
            "pd_12m": np.where(d, 1.0, pd12), "pd_lifetime": np.where(d, 1.0, vida), "maturidade_meses": maturidade.astype(int),
            "lgd": np.where(d, np.nan, lgd), "tipo_lgd": np.where(d, "", tipo), "meses_em_default": np.where(d, em_default, np.nan),
            "lgd_default_atual": np.where(d, atual, np.nan), "ccf": np.where((num("limite_disponivel") > 0) & ~d, ccf, np.nan)}          # linha em default não é mais sacada
    return b.assign(**novo)[list(b.columns) + layout.nomes_internos()]


def bases_com_internos(data_base: str) -> None:
    for s in segmentos.SEGMENTOS:
        b = pd.read_csv(BASES / f"base_exemplo_{s.lower()}.csv", dtype=str, keep_default_na=False)
        com_internos(b, data_base).to_csv(BASES / f"base_exemplo_{s.lower()}_internos.csv", index=False, encoding="utf-8", lineterminator="\n")
    curva_exemplo().to_csv(BASES / "curva_lgd_exemplo.csv", index=False, encoding="utf-8", lineterminator="\n")


def bases(data_base: str) -> None:
    BASES.mkdir(parents=True, exist_ok=True)
    for s in segmentos.SEGMENTOS:
        b = base_exemplo(s, data_base)
        b.to_csv(BASES / f"base_exemplo_{s.lower()}.csv", index=False, encoding="utf-8", lineterminator="\n", date_format="%Y-%m-%d")
        print(s, len(b), "operações;", "; ".join(b.attrs["avisos"]) or "sem avisos")
    bases_com_internos(data_base)


def main() -> None:
    data_base = json.loads((PACOTE / "manifesto.json").read_text(encoding="utf-8"))["data_base"]
    parametros(data_base)
    bases(data_base)
    print(f"{sum(p.stat().st_size for d in (PACOTE / 'uso', BASES) for p in d.iterdir()) / 1024 ** 2:.3f} MB")


if __name__ == "__main__":
    main()
