"""Pisos de provisão da Res. BCB 352/2023 (Res. CMN 4.966): enquadramento nas carteiras C1–C5 e níveis mínimos.

Os percentuais e o dispositivo de cada um estão nos CSV de prismo/base/dominios/ (extraídos do texto consolidado
publicado pelo BCB). Resumo da regra:
- toda instituição: perda incorrida mínima do Anexo I para o ativo inadimplido (atraso > 90 dias), art. 76;
- metodologia simplificada (S4 e S5, art. 50 da Res. CMN 4.966): soma-se a provisão adicional do art. 78 (Anexo II
  para o adimplente; percentuais do próprio artigo para o ativo problemático não inadimplido e para o inadimplido);
- na metodologia completa (S1 a S3) a norma não fixa piso numérico para o que não está inadimplido;
- total limitado a 100% do valor contábil bruto (art. 78, § 2º).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from prismo.base import layout

CARTEIRAS = ["C1", "C2", "C3", "C4", "C5"]
SEGMENTOS_SIMPLIFICADA = {"S4", "S5"}
DIAS_INADIMPLIDO = 90
DIAS_MES = 30
CONSIGNADO_PF = "PF - Empréstimo com consignação em folha"
VIGENCIA = pd.Timestamp("2025-01-01")

PREMISSAS = [
    "Meses de atraso do Anexo I contados do inadimplemento (91º dia) em meses de 30 dias: piso((atraso - 91) / 30).",
    "Valor contábil bruto (base dos pisos) = saldo_devedor.",
    "S4 e S5 na metodologia simplificada; a autorização para a completa (Res. CMN 4.966, art. 50, § 1º, só S4) não é "
    "pública e não é considerada.",
    "Garantia IMOVEL = alienação fiduciária (C1), exceto no crédito rural (hipoteca, C3); FGI = fundo garantidor com "
    "participação majoritária da União (C1 desde 01/06/2026, Res. BCB 571; C3 antes); AVAL = garantidor privado (C3).",
    "Comércio exterior sem garantia = adiantamento de câmbio (C4); rural sem garantia = custeio (C5).",
    "Uma garantia por operação: a regra da garantia múltipla (art. 81, § 1º) não é acionada.",
    "Sem marca de falência na base: o piso de 100% do art. 77 não é aplicado; a isenção do art. 78, § 5º (programas "
    "federais) também não.",
    "Ativo problemático = estágio 3; o arrasto por contraparte (Res. CMN 4.966, art. 37, § 5º) não é reproduzido na "
    "base hipotética.",
]


def _tabela(nome: str) -> pd.DataFrame:
    return layout.tabela_dominio(f"dominios/{nome}.csv")


def classificar_carteira(modalidade, tipo_garantia, data_base) -> np.ndarray:
    """Carteira C1–C5 (art. 81) por operação, pela regra vigente na data-base."""
    db = pd.Timestamp(data_base)
    if db < VIGENCIA:
        raise ValueError(f"as carteiras da Res. BCB 352 valem a partir de {VIGENCIA.date()}")
    r = _tabela("carteiras_352")
    ini, fim = pd.to_datetime(r.vigencia_inicio), pd.to_datetime(r.vigencia_fim).fillna(pd.Timestamp.max)
    r = r[(ini <= db) & (db <= fim)]
    pares = pd.DataFrame({"m": np.asarray(modalidade, dtype=object), "g": np.asarray(tipo_garantia, dtype=object)})
    mapa = {}
    for m, g in pares.drop_duplicates().itertuples(index=False):
        ok = r[r.modalidade.isin([m, "*"]) & (r.tipo_garantia == g)]
        if ok.empty:
            raise ValueError(f"sem regra de carteira para {m} / {g}")
        mapa[(m, g)] = ok.carteira.iloc[0]
    return np.array([mapa[k] for k in zip(pares.m, pares.g)], dtype=object)


def meses_inadimplencia(dias_atraso) -> np.ndarray:
    """Meses completos desde o inadimplemento; -1 para o que não está inadimplido."""
    d = np.asarray(dias_atraso, dtype=int)
    return np.where(d > DIAS_INADIMPLIDO, (d - DIAS_INADIMPLIDO - 1) // DIAS_MES, -1)


def piso_provisao(carteira, dias_atraso, estagio, modalidade, segmento: str) -> np.ndarray:
    """Fração mínima do valor contábil bruto por operação."""
    dias, est = np.asarray(dias_atraso, dtype=int), np.asarray(estagio, dtype=int)
    col = np.array([CARTEIRAS.index(c) for c in carteira], dtype=int)
    inc = _tabela("pisos_perda_incorrida_352")[CARTEIRAS].astype(float).to_numpy()
    meses = meses_inadimplencia(dias)
    inad = meses >= 0
    piso = np.where(inad, inc[np.clip(meses, 0, len(inc) - 1), col], 0.0)
    if segmento in SEGMENTOS_SIMPLIFICADA:
        a = _tabela("provisao_adicional_simplificada_352")
        pct = {s: g[CARTEIRAS].astype(float).to_numpy() for s, g in a.groupby("situacao", sort=False)}
        ate = a[a.situacao == "ADIMPLENTE"].dias_max.astype(int).to_numpy()
        faixa = np.clip(np.searchsorted(ate, dias), 0, len(ate) - 1)
        extra = pct["ADIMPLENTE"][faixa, col]
        limite = int(a[a.situacao == "CONSIGNADO_ADIMPLENTE"].dias_max.iloc[0])
        extra = np.where((np.asarray(modalidade, dtype=object) == CONSIGNADO_PF) & (dias <= limite),
                         pct["CONSIGNADO_ADIMPLENTE"][0, col], extra)
        extra = np.where(~inad & (est == 3), pct["PROBLEMATICO_NAO_INADIMPLIDO"][0, col], extra)
        piso = piso + np.where(inad, pct["INADIMPLIDO"][0, col], extra)
    return np.minimum(piso, 1.0)
