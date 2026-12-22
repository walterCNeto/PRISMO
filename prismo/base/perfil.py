"""Perfil agregado de um banco (marginais de saldo) e comparação com uma base."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field, field_validator, model_validator

from prismo.base import layout

# Níveis de risco históricos do IF.data (até 12/2024); não são a escala da base (texto livre) nem regra vigente
RATINGS = ["AA", "A", "B", "C", "D", "E", "F", "G", "H"]
# Faixas de prazo residual (dias): rótulo -> (mínimo, máximo)
FAIXAS_PRAZO = {
    "ate_90d": (1, 90),
    "91d_1a": (91, 365),
    "1a_3a": (366, 1095),
    "3a_5a": (1096, 1825),
    "acima_5a": (1826, 9000),
}
DIMENSOES = ["tipo_pessoa", "modalidade", "rating", "porte", "cnae_secao", "uf", "faixa_prazo", "tipo_garantia"]
TOL_COERENCIA = 0.01
CAMPOS_CONCENTRACAO = ["pct_top10", "pct_top50", "pct_top100", "pct_top20_pj"]


def _dominios() -> dict[str, list[str]]:
    secoes = list(dict.fromkeys(layout.tabela_dominio("dominios/cnae_secoes.csv")["secao"]))
    return {
        "tipo_pessoa": ["PF", "PJ"],
        "modalidade": layout.dominio("modalidade_bcb"),
        "rating": RATINGS,
        "porte": layout.dominio("porte"),
        "cnae_secao": secoes,
        "uf": layout.dominio("uf"),
        "faixa_prazo": list(FAIXAS_PRAZO),
        "tipo_garantia": layout.dominio("tipo_garantia"),
    }


def concentracao_segmento(segmento: str) -> dict[str, float]:
    """Default (premissa conservadora) de concentração por segmento, em % do saldo."""
    t = pd.read_csv(layout.DIR_BASE / "dominios" / "concentracao_segmento.csv").set_index("segmento")
    return {c: float(t.loc[segmento, c]) for c in CAMPOS_CONCENTRACAO}


class PerfilBanco(BaseModel):
    nome: str
    origem: str = Field(description="Procedência dos números (ex.: 'FICTICIO')")
    segmento: Literal["S1", "S2", "S3", "S4", "S5"]
    saldo_total: float = Field(gt=0, description="Saldo devedor total (BRL)")
    provisao_total: float = Field(ge=0, description="Provisão total (BRL)")
    # Todas as distribuições são participações no saldo (somam 1).
    # cnae_secao refere-se ao saldo PJ; as demais, ao saldo total.
    tipo_pessoa: dict[str, float]
    modalidade: dict[str, float]
    rating: dict[str, float]
    porte: dict[str, float]
    cnae_secao: dict[str, float]
    uf: dict[str, float]
    faixa_prazo: dict[str, float]
    tipo_garantia: dict[str, float]
    # Preenchidos pela coleta (informativos; o gerador não os usa)
    indexador_ifdata: dict[str, float] = Field(default_factory=dict)
    procedencia: dict[str, str] = Field(default_factory=dict, description="Fonte de cada abertura")
    saldo_exterior_excluido: float = Field(default=0.0, ge=0, description="Carteira no exterior fora do perfil (BRL)")
    pct_exterior_excluido: float = Field(default=0.0, ge=0, le=100, description="% da carteira total que era exterior")
    data_base_rating: str | None = Field(default=None, description="Data-base da distribuição de rating (AA–H)")
    rating_defasado: bool = False
    premissas: list[str] = Field(default_factory=list)
    # Distribuição do saldo por estágio da Res. CMN 4.966; vazio = o gerador deriva do rating e do atraso
    estagio: dict[str, float] = Field(default_factory=dict)
    estagio_origem: str | None = None
    estagio_marcas: dict[str, str] = Field(default_factory=dict, description="Ressalva por estágio aproximado")
    # Concentração por tomador, em %: top10/50/100 sobre a carteira total; top20_pj sobre o saldo PJ.
    # Vazio = default do segmento (dominios/concentracao_segmento.csv)
    pct_top10: float | None = Field(default=None, gt=0, le=100)
    pct_top50: float | None = Field(default=None, gt=0, le=100)
    pct_top100: float | None = Field(default=None, gt=0, le=100)
    pct_top20_pj: float | None = Field(default=None, gt=0, le=100)

    @field_validator("estagio")
    @classmethod
    def _estagio(cls, v):
        if not v:
            return v
        if set(v) - {"1", "2", "3"} or any(x < 0 for x in v.values()) or abs(sum(v.values()) - 1) > 0.005:
            raise ValueError("estagio deve ter chaves 1, 2, 3 não negativas somando 1")
        return {k: v.get(k, 0.0) / sum(v.values()) for k in ("1", "2", "3")}

    @field_validator(*DIMENSOES)
    @classmethod
    def _dist(cls, v, info):
        dom = _dominios()[info.field_name]
        invalidas = [k for k in v if k not in dom]
        if invalidas:
            raise ValueError(f"categorias fora do domínio em {info.field_name}: {invalidas}")
        if any(x < 0 for x in v.values()):
            raise ValueError(f"participações negativas em {info.field_name}")
        s = sum(v.values())
        if abs(s - 1) > 0.005:
            raise ValueError(f"{info.field_name} deve somar 1 (soma = {s:.3f})")
        return {k: x / s for k, x in v.items()}

    @model_validator(mode="after")
    def _coerencia(self):
        pf = self.tipo_pessoa.get("PF", 0.0)
        mod = pd.read_csv(layout.DIR_BASE / "dominios" / "modalidades.csv", dtype=str).set_index("codigo")["tipo_pessoa"]
        pf_mod = sum(v for k, v in self.modalidade.items() if mod[k] == "PF")
        if abs(pf_mod - pf) > TOL_COERENCIA:
            raise ValueError(f"modalidade PF ({pf_mod:.3f}) inconsistente com tipo_pessoa PF ({pf:.3f})")
        if abs(self.porte.get("PF", 0.0) - pf) > TOL_COERENCIA:
            raise ValueError("porte PF inconsistente com tipo_pessoa PF")
        if self.provisao_total > self.saldo_total:
            raise ValueError("provisao_total maior que saldo_total")
        return self

    @classmethod
    def carregar(cls, caminho: str | Path) -> "PerfilBanco":
        with open(caminho, encoding="utf-8") as f:
            return cls(**json.load(f))

    def salvar(self, caminho: str | Path) -> None:
        Path(caminho).write_text(json.dumps(self.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8")

    def com_estagios_do_config(self, config) -> "PerfilBanco":
        """O bloco `estagios` do config (notas explicativas) prevalece sobre a aproximação."""
        if config.estagios is None:
            return self
        texto = f"Estágios informados no config (fonte: {config.estagios.fonte}); prevalecem sobre a aproximação."
        return self.model_copy(update={
            "estagio": config.estagios.fracoes(), "estagio_origem": f"config: {config.estagios.fonte}",
            "estagio_marcas": {}, "premissas": [*self.premissas, texto],
            "procedencia": {**self.procedencia, "estagio": f"config: {config.estagios.fonte}"}})

    def alvos_saldo(self) -> dict[str, dict[str, float]]:
        """Saldo-alvo absoluto (BRL) por dimensão e categoria."""
        t = self.saldo_total
        saldo_pj = t * self.tipo_pessoa.get("PJ", 0.0)
        alvo = {d: {k: v * t for k, v in getattr(self, d).items()} for d in DIMENSOES if d != "cnae_secao"}
        alvo["cnae_secao"] = {k: v * saldo_pj for k, v in self.cnae_secao.items()}
        return alvo


def faixa_prazo(dias) -> np.ndarray:
    """Rótulo da faixa de prazo residual (dias <= 90 -> 'ate_90d'; <= 0 também cai em 'ate_90d')."""
    dias = np.asarray(dias, dtype=float)
    limites = [hi for _, hi in list(FAIXAS_PRAZO.values())[:-1]]
    idx = np.searchsorted(limites, dias, side="left")
    return np.array(list(FAIXAS_PRAZO))[idx]


def secao_cnae(cnae: pd.Series) -> pd.Series:
    tab = layout.tabela_dominio("dominios/cnae_secoes.csv")
    div = pd.to_numeric(cnae.astype(str).str[:2], errors="coerce")
    out = pd.Series(pd.NA, index=cnae.index, dtype=object)
    for _, r in tab.iterrows():
        out[(div >= int(r.divisao_ini)) & (div <= int(r.divisao_fim))] = r.secao
    return out


def saldos_observados(df: pd.DataFrame, data_base) -> dict[str, pd.Series]:
    """Saldo (BRL) observado na base por dimensão e categoria. O AA–H do perfil não é campo da base: só é conferido
    quando o gerador deixa o saldo por nível em `attrs["saldo_aah"]`."""
    s = df["saldo_devedor"].astype(float)
    dias = (pd.to_datetime(df["data_vencimento"]) - pd.Timestamp(data_base)).dt.days
    chaves = {
        "tipo_pessoa": df["tipo_pessoa"], "modalidade": df["modalidade_bcb"],
        "porte": df["porte"], "uf": df["uf"], "faixa_prazo": faixa_prazo(dias),
        "tipo_garantia": df["tipo_garantia"],
    }
    obs = {d: s.groupby(np.asarray(k)).sum() for d, k in chaves.items()}
    if "saldo_aah" in df.attrs:
        obs["rating"] = pd.Series(df.attrs["saldo_aah"])
    pj = df["tipo_pessoa"] == "PJ"
    obs["cnae_secao"] = s[pj].groupby(secao_cnae(df.loc[pj, "cnae"]).values).sum()
    return obs


def comparar(df: pd.DataFrame, perfil: PerfilBanco, data_base) -> pd.DataFrame:
    """Alvo x observado por abertura; desvio relativo ao saldo-alvo da categoria."""
    obs = saldos_observados(df, data_base)
    linhas = []
    for dim, alvos in perfil.alvos_saldo().items():
        if dim not in obs:
            continue
        for cat in sorted(set(alvos) | set(obs[dim].index)):
            a, o = alvos.get(cat, 0.0), float(obs[dim].get(cat, 0.0))
            linhas.append({"dimensao": dim, "categoria": cat, "alvo": a, "observado": o,
                           "desvio_rel": abs(o - a) / a if a > 0 else (0.0 if o == 0 else np.inf)})
    linhas.append({"dimensao": "total", "categoria": "saldo_total", "alvo": perfil.saldo_total,
                   "observado": float(df["saldo_devedor"].sum()),
                   "desvio_rel": abs(df["saldo_devedor"].sum() - perfil.saldo_total) / perfil.saldo_total})
    linhas.append({"dimensao": "total", "categoria": "provisao_total", "alvo": perfil.provisao_total,
                   "observado": float(df["provisao"].sum()),
                   "desvio_rel": abs(df["provisao"].sum() - perfil.provisao_total) / max(perfil.provisao_total, 1e-9)})
    return pd.DataFrame(linhas)
