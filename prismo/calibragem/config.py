"""Configuração da calibragem (config/calibragem.yaml): toda premissa numérica fica aqui."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


class _Bloco(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Taxas(_Bloco):
    min_carteira: float = 5e9
    min_operacoes: float = 500
    permanencia_meses: dict[str, float] = {"PF": 9.0, "PJ": 12.0}
    sensibilidade_meses: list[float] = [6, 9, 12, 15, 18]
    min_companhias: int = 5
    min_trimestres: int = 8
    limites_fator: tuple[float, float] = (0.25, 4.0)


class Escala(_Bloco):
    niveis: int = 20
    piso_pd: float = 0.0003
    percentil_teto: float = 0.99
    observacoes_encolhimento: float = 100
    multiplicador_estagio2: float = 3.0
    sensibilidade_estagio2: list[float] = [2.0, 3.0, 5.0]


class Satelites(_Bloco):
    max_variaveis: int = Field(default=4, ge=1, le=4)
    max_defasagem: int = Field(default=12, ge=0, le=12)
    t_minimo: float = 1.645
    meses_treino: int = 84
    passo_validacao: int = 6


class Regimes(_Bloco):
    inicio: str = "2004-01"
    variaveis_indice: list[str] = ["atividade", "desemprego_d12", "cambio"]
    max_p: int = Field(default=3, ge=1, le=3)
    encolhimento_var: float = 24
    raio_maximo: float = 0.985
    simulacoes: int = 5000
    horizonte: int = Field(default=60, ge=1, le=60)


class CalibragemConfig(_Bloco):
    data_base: date
    semente: int = 42
    taxas: Taxas = Taxas()
    escala: Escala = Escala()
    satelites: Satelites = Satelites()
    regimes: Regimes = Regimes()


def carregar(caminho: str | Path) -> CalibragemConfig:
    d = yaml.safe_load(Path(caminho).read_text(encoding="utf-8"))
    if "regimes" in d and "inicio" in d["regimes"]:
        d["regimes"]["inicio"] = str(d["regimes"]["inicio"])[:7]
    return CalibragemConfig(**d)
