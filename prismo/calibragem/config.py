"""Configuração da calibragem (config/calibragem.yaml): toda premissa numérica fica aqui."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Literal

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
    dispersao_pf: float = 0.8
    sensibilidade_dispersao_pf: list[float] = [0.4, 0.8, 1.2]
    min_companhias_dispersao: int = 5


class Quebra(_Bloco):
    mes: str = "2025-01"
    correcao: Literal["local", "estimada"] = "local"
    significancia: float = 0.05
    min_antes: int = 48
    min_depois: int = 12


class Satelites(_Bloco):
    max_variaveis: int = Field(default=4, ge=1, le=4)
    max_defasagem: int = Field(default=12, ge=0, le=12)
    t_minimo: float = 1.645
    meses_treino: int = 84
    passo_validacao: int = 6
    # teste condicional: fim da estimação -> anos projetados com o macro realizado
    testes_condicionais: dict[str, tuple[str, str]] = {"2014-12": ("2015-01", "2016-12"), "2019-12": ("2020-01", "2021-12")}
    meses_por_variavel: int = 15


class Regimes(_Bloco):
    inicio: str = "2004-01"
    indice_padrao: str = "credito"           # "credito" ou o nome de uma de `variantes_indice`
    variaveis_indice: list[str] = ["atividade", "desemprego_d12", "cambio"]   # das variantes por componente principal
    lambda_hp: float = 129600                # ciclo das séries em nível, frequência mensal
    encolhimento_var_credito: float = 72
    max_p: int = Field(default=3, ge=1, le=3)
    encolhimento_var: float = 24
    raio_maximo: float = 0.985
    simulacoes: int = 5000
    horizonte: int = Field(default=60, ge=1, le=60)
    variantes_indice: dict[str, list[str]] = {}
    regime_cenario: dict[str, str] = {"base": "normal", "estresse": "crise"}


class CorrelacaoPJ(_Bloco):
    inicio: str = "2004-02"
    min_meses: int = 36            # por companhia
    min_pregoes: int = 10          # no mês
    corte_mad: float = 6.0         # retornos aparados em mediana ± corte x MAD da companhia
    min_companhias: float = 5      # média mensal da seção para ter fator próprio
    meses_encolhimento: float = 120  # peso 1/2 com min_companhias x meses_encolhimento companhias-mês
    min_meses_regime: float = 12   # meses efetivos por companhia na estimação por regime
    reamostragens: int = 60
    bloco_meses: int = 12
    antecipacao_maxima: int = 6    # o mercado antecipa o macro: variações futuras de até n meses


class CorrelacaoFilme(_Bloco):
    piso_pd: float = 0.0003        # PD anual mínima no probit
    simulacoes: int = 500          # trajetórias da checagem macro + residual = total


class FatorResidual(_Bloco):
    cobertura: float = Field(default=0.95, gt=0, lt=1)   # média das células, em cada janela do teste condicional
    piso_pd: float = 0.0003
    simulacoes: int = 5000


class ResidualMotor(_Bloco):
    """Correlação residual calibrada para a correlação implícita no motor igualar a total do filme."""
    cenarios: int = Field(default=10000, gt=0)
    cenarios_diagnostico: int = Field(default=4000, gt=0)   # fontes de amortecimento
    minimo: float = Field(default=1e-4, gt=0)               # quando o macro sozinho já passa do alvo


class Garantia(_Bloco):
    """Cada faixa é [central, mínimo, máximo]."""
    haircut: list[float]
    custo: list[float]             # fração do EAD
    workout: list[float]           # meses
    depreciacao: list[float] = [0.0, 0.0, 0.0]  # ao ano
    residual: float = 0.0          # fração da recuperação sem garantia obtida sobre a parte descoberta


class Recessao(_Bloco):
    """Efeito do regime e da PD agregada na execução da garantia; faixas [central, mínimo, máximo]."""
    venda_forcada: list[float] = [0.10, 0.05, 0.20]      # perda adicional do valor de venda no regime de crise
    haircut_pd: list[float] = [0.10, 0.0, 0.25]          # elasticidade do valor de venda à PD agregada
    workout_crise: list[float] = [0.25, 0.0, 0.50]       # alongamento do prazo no regime de crise
    workout_pd: list[float] = [0.50, 0.0, 1.0]           # elasticidade do prazo à PD agregada


class Lgd(_Bloco):
    recessao: Recessao = Recessao()
    garantias: dict[str, Garantia] = {}
    sem_garantia: dict[str, list[float]] = {}
    premio_desconto: list[float] = [0.03, 0.0, 0.06]
    mes_default: int = 24
    simulacoes: int = 4000
    meses_evento_debenture: int = 36


class ProdutoCcf(_Bloco):
    ancora: float
    dispositivo: str
    modalidades: list[str] = []


class Ccf(_Bloco):
    produtos: dict[str, ProdutoCcf] = {}
    maximo: list[float] = [0.90, 0.75, 1.0]         # [central, mínimo, máximo]
    kappa: list[float] = [0.30, 0.10, 0.60]
    peso_estagio2: list[float] = [0.50, 0.30, 0.70]


class Validacao(_Bloco):
    reamostragens: int = 1000
    meses_evento: int = 36         # companhia fora da população depois de um evento


class CalibragemConfig(_Bloco):
    data_base: date
    semente: int = 42
    taxas: Taxas = Taxas()
    escala: Escala = Escala()
    quebra: Quebra = Quebra()
    satelites: Satelites = Satelites()
    regimes: Regimes = Regimes()
    correlacao_pj: CorrelacaoPJ = CorrelacaoPJ()
    correlacao_filme: CorrelacaoFilme = CorrelacaoFilme()
    fator_residual: FatorResidual = FatorResidual()
    residual_motor: ResidualMotor = ResidualMotor()
    lgd: Lgd = Lgd()
    ccf: Ccf = Ccf()
    validacao: Validacao = Validacao()


def carregar(caminho: str | Path) -> CalibragemConfig:
    d = yaml.safe_load(Path(caminho).read_text(encoding="utf-8"))
    if "regimes" in d and "inicio" in d["regimes"]:
        d["regimes"]["inicio"] = str(d["regimes"]["inicio"])[:7]
    return CalibragemConfig(**d)
