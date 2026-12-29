"""Configuração de uma rodada PRISMO."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from prismo.motor.config import MotorConfig


class Concentracao(BaseModel):
    """Override da concentração do perfil, em % (números das notas explicativas do banco)."""
    model_config = ConfigDict(extra="forbid")
    pct_top10: float | None = Field(default=None, gt=0, le=100)
    pct_top50: float | None = Field(default=None, gt=0, le=100)
    pct_top100: float | None = Field(default=None, gt=0, le=100)
    pct_top20_pj: float | None = Field(default=None, gt=0, le=100)


class Estagios(BaseModel):
    """Distribuição do saldo por estágio da Res. CMN 4.966, em %, das notas explicativas do banco."""
    model_config = ConfigDict(extra="forbid")
    pct_estagio1: float = Field(ge=0, le=100)
    pct_estagio2: float = Field(ge=0, le=100)
    pct_estagio3: float = Field(ge=0, le=100)
    fonte: str = Field(min_length=1, description="Documento e data de onde vieram os números")

    @model_validator(mode="after")
    def _soma(self):
        s = self.pct_estagio1 + self.pct_estagio2 + self.pct_estagio3
        if abs(s - 100) > 0.5:
            raise ValueError(f"estagios deve somar 100% (soma = {s:.3f})")
        return self

    def fracoes(self) -> dict[str, float]:
        v = {"1": self.pct_estagio1, "2": self.pct_estagio2, "3": self.pct_estagio3}
        return {k: x / sum(v.values()) for k, x in v.items()}


class RodadaConfig(BaseModel):
    cnpj_banco: str = Field(description="Raiz do CNPJ (8 dígitos)")
    nome_banco: str
    segmento: Literal["S1", "S2", "S3", "S4", "S5"]
    data_base: date
    horizonte_anos: int = Field(ge=1, le=5)
    evolucao_carteira: Literal["constante", "runoff"]
    niveis_confianca: list[float] = Field(default_factory=lambda: [0.99, 0.999])
    semente: int
    n_operacoes_hipoteticas: int = Field(default=20000, gt=0)
    concentracao: Concentracao = Field(default_factory=Concentracao)
    estagios: Estagios | None = None
    motor: MotorConfig = Field(default_factory=MotorConfig)
    modo: Literal["mercado", "interno"] = "mercado"     # fonte dos parâmetros de risco (motor.modo é o modo de cálculo: condicional ou exato)
    arquivo_definicoes: Path | None = None              # YAML do banco; obrigatório no modo interno
    arquivo_curva_lgd: Path | None = None               # curva_lgd (CSV ou XLSX), opcional

    @field_validator("cnpj_banco", mode="before")
    @classmethod
    def _cnpj(cls, v):
        # YAML lê 00000000 sem aspas como inteiro: recompõe zeros à esquerda.
        if isinstance(v, str) and v.strip().upper() == "XXXXXXXX":
            raise ValueError("cnpj_banco não preenchido: troque XXXXXXXX pela raiz do CNPJ do banco "
                             "(os 8 primeiros dígitos, entre aspas)")
        if isinstance(v, int) and not isinstance(v, bool):
            v = str(v).zfill(8)
        if not isinstance(v, str) or not re.fullmatch(r"[0-9A-Z]{8}", v):
            raise ValueError("cnpj_banco deve ter exatamente 8 caracteres (raiz do CNPJ, numérico ou alfanumérico)")
        return v

    @field_validator("niveis_confianca")
    @classmethod
    def _niveis(cls, v):
        if not v or any(not (0 < x < 1) for x in v):
            raise ValueError("niveis_confianca deve conter valores em (0, 1)")
        return v


def carregar_config(caminho: str | Path) -> RodadaConfig:
    with open(caminho, encoding="utf-8") as f:
        return RodadaConfig(**yaml.safe_load(f))
