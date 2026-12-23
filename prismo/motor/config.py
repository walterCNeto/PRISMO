"""Premissas do motor (bloco opcional `motor` do YAML de rodada)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class MotorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cenarios: int = Field(default=10000, gt=0)
    modo: Literal["condicional", "exato"] = "condicional"
    sensibilidade: Literal["padrao", "setores_residual", "residual_amostra", "residual_cobertura", "elasticidade_encolhida", "varejo_basileia"] = "padrao"
    leituras: list[Literal["condicional", "incondicional"]] = Field(default=["condicional", "incondicional"], min_length=1)   # estado inicial da economia
    granular: Literal["sela", "normal"] = "sela"      # perda de default da parte não sorteada, dados os fatores: ponto de sela (Lugannani-Rice) ou normal
    # amostragem por importância: inclina os choques macro e setoriais para a cauda; os pesos de verossimilhança corrigem as medidas
    inclinacao: bool = True
    parcela_neutra: float = Field(default=0.25, gt=0, lt=1)   # cenários sem inclinação na mistura: limita os pesos e preserva a perda esperada
    cenarios_piloto: int = Field(default=1000, ge=200)
    estoque_problematico: Literal["inadimplido", "piso_atual"] = "piso_atual"   # estágio 3 da data-base sem atraso acima de 90 dias; inadimplido = até a 4c
    # taxa real no desconto das recuperações depois do último mês simulado: volta à média histórica, com a meia-vida em meses (None = a da autocorrelação de 12 meses da série)
    taxa_real_apos_horizonte: Literal["media_historica", "ultimo_mes"] = "media_historica"
    meia_vida_taxa_real: float | None = Field(default=None, gt=0)
    fracao_sorteada: float = Field(default=0.05, ge=0, le=1) # maiores operações sorteadas também no modo condicional
    # grupos econômicos: latente X = √ρ·Z + √(1-ρ)·(√γ·G + √(1-γ)·e), G do grupo e γ a correlação intragrupo dado o setor e o macro
    ligar_grupos: bool = True
    correlacao_grupo: float = Field(default=0.80, ge=0, le=1)
    arrasto: Literal["nenhum", "cliente", "grupo"] = "cliente"  # quem vai junto a estágio 3 (Res. CMN 4.966)
    arrasto_preserva_pd: bool = True                 # a PD vem da carteira arrastada do SCR: o arrasto junta os defaults sem somar outros
    ancora_focus: bool = True                        # trajetória macro média pelas medianas do Focus
    indice_regimes: str = "credito"                  # variante do índice de estresse (regimes.variantes_indice da calibragem); credito é a do conjunto
    multiplicador_estagio2: float | None = Field(default=None, gt=0)   # PD das operações em estágio 2 na data-base / PD da célula; None = a da célula, ordenada pela escala
    # fontes de risco, para a decomposição do capital: sem fatores setoriais a correlação residual é zero; sem LGD estocástica, a da trajetória média
    fatores_setoriais: bool = True
    lgd_estocastica: bool = True
    bloco: int = Field(default=250, gt=0)            # cenários por bloco (memória)
    pd_maxima: float = Field(default=0.95, gt=0, lt=1)
    razao_pd_estagio2: float = Field(default=2.0, gt=1)      # aumento significativo de risco: PD atual / PD da origem
    queda_niveis_estagio2: int = Field(default=3, ge=1)      # ou queda de níveis
    ccf_ancora_sem_produto: float = Field(default=0.40, ge=0, le=1)
    meses_baixa: int = Field(default=24, ge=21)              # baixa a prejuízo; aos 21 meses o piso já é 100% em toda carteira
    workout_sem_garantia: int = Field(default=24, ge=1)      # prazo contábil da recuperação sem garantia
    migracao_neutra: bool = True                             # sem a reversão à média da EDF das listadas
    desvio_nucleo_migracao: float = Field(default=1.5, gt=0) # níveis, no alisamento da matriz de migração
