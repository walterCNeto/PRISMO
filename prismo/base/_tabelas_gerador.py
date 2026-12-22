"""Parâmetros condicionais por modalidade usados pelo gerador de base hipotética.

Todos os números são premissas fictícias, apenas para dar coerência interna à base.
"""
from __future__ import annotations

# Códigos de modalidade = valores oficiais do SCR.data (dominios/modalidades.csv)
PF_CARTAO = "PF - Cartão de crédito"
PF_CONSIGNADO = "PF - Empréstimo com consignação em folha"
PF_PESSOAL = "PF - Empréstimo sem consignação em folha"
PF_HABITACIONAL = "PF - Habitacional"
PF_VEICULOS = "PF - Veículos"
PF_RURAL = "PF - Rural e agroindustrial"
PF_OUTROS = "PF - Outros créditos"
PJ_GIRO = "PJ - Capital de giro"
PJ_CONTA_GARANTIDA = "PJ - Cheque especial e conta garantida"
PJ_RECEBIVEIS = "PJ - Operações com recebíveis"
PJ_COMEX = "PJ - Comércio exterior"
PJ_INVESTIMENTO = "PJ - Investimento"
PJ_INFRA = "PJ - Financiamento de infraestrutura/desenvolvimento/projeto e outros créditos"
PJ_HABITACIONAL = "PJ - Habitacional"
PJ_RURAL = "PJ - Rural e agroindustrial"
PJ_OUTROS = "PJ - Outros créditos"

# Piso de provisão por rating (inspirado na Res. CMN 2.682) e PD anual de referência
PISO_PROVISAO = {"AA": 0.0, "A": 0.005, "B": 0.01, "C": 0.03, "D": 0.10, "E": 0.30, "F": 0.50, "G": 0.70, "H": 1.00}
PD_RATING = {"AA": 0.0005, "A": 0.002, "B": 0.005, "C": 0.015, "D": 0.04, "E": 0.10, "F": 0.20, "G": 0.40, "H": 0.80}
# P(atraso > 0 | rating) e P(atraso > 90 | atraso > 0, rating)
P_ATRASO = {"AA": 0.01, "A": 0.01, "B": 0.015, "C": 0.03, "D": 0.08, "E": 0.20, "F": 0.40, "G": 0.60, "H": 1.00}
P_ATRASO_90 = {"AA": 0.0, "A": 0.0, "B": 0.05, "C": 0.10, "D": 0.20, "E": 0.40, "F": 0.60, "G": 0.75, "H": 1.00}
BASE_ESTAGIO = {1: 0.012, 2: 0.10, 3: 0.50}  # percentual-base de provisão por estágio (escalado)

# Garantia: faixa do valor_garantia como múltiplo do saldo, e LGD de referência
VALOR_GARANTIA = {"IMOVEL": (1.25, 2.2), "VEICULO": (1.1, 1.6), "EQUIPAMENTO": (1.1, 1.8), "RECEBIVEIS": (1.0, 1.5),
                  "APLICACAO_FINANCEIRA": (1.0, 1.3), "CONSIGNACAO": (1.0, 1.0), "AVAL": (0.5, 1.5), "FGI": (0.6, 0.8)}
LGD_GARANTIA = {"SEM_GARANTIA": 0.65, "IMOVEL": 0.25, "VEICULO": 0.40, "EQUIPAMENTO": 0.40, "RECEBIVEIS": 0.35,
                "APLICACAO_FINANCEIRA": 0.10, "CONSIGNACAO": 0.30, "AVAL": 0.50, "FGI": 0.45}

# Por modalidade: garantia, prazo residual, amortização, indexador, taxa a.a. (min, max), rotativo, moeda
MODALIDADES = {
    PF_CARTAO: dict(garantia={"SEM_GARANTIA": 1.0}, prazo={"ate_90d": .55, "91d_1a": .45}, amort={"ROTATIVO": 1.0},
                 indexador={"PRE": 1.0}, taxa=(2.5, 4.5), rotativo=True),
    PF_OUTROS: dict(garantia={"SEM_GARANTIA": 1.0}, prazo={"ate_90d": 1.0}, amort={"ROTATIVO": 1.0},
                 indexador={"PRE": 1.0}, taxa=(1.2, 3.0), rotativo=True),
    PF_PESSOAL: dict(garantia={"SEM_GARANTIA": 1.0}, prazo={"91d_1a": .4, "1a_3a": .5, "3a_5a": .1}, amort={"PRICE": 1.0},
                 indexador={"PRE": 1.0}, taxa=(0.6, 1.3), rotativo=False),
    PF_CONSIGNADO: dict(garantia={"CONSIGNACAO": 1.0}, prazo={"91d_1a": .05, "1a_3a": .30, "3a_5a": .45, "acima_5a": .20},
                 amort={"PRICE": 1.0}, indexador={"PRE": 1.0}, taxa=(0.2, 0.4), rotativo=False),
    PF_HABITACIONAL: dict(garantia={"IMOVEL": 1.0}, prazo={"1a_3a": .03, "3a_5a": .07, "acima_5a": .90},
                 amort={"SAC": .6, "PRICE": .4}, indexador={"TR": .7, "IPCA": .1, "PRE": .2}, taxa=(0.09, 0.14), rotativo=False),
    PF_VEICULOS: dict(garantia={"VEICULO": 1.0}, prazo={"91d_1a": .1, "1a_3a": .4, "3a_5a": .45, "acima_5a": .05},
                 amort={"PRICE": 1.0}, indexador={"PRE": 1.0}, taxa=(0.2, 0.45), rotativo=False),
    PJ_GIRO: dict(garantia={"SEM_GARANTIA": .45, "RECEBIVEIS": .15, "AVAL": .25, "APLICACAO_FINANCEIRA": .05, "FGI": .10},
                 prazo={"ate_90d": .2, "91d_1a": .4, "1a_3a": .3, "3a_5a": .1}, amort={"PRICE": .5, "BULLET": .5},
                 indexador={"CDI": .6, "PRE": .4}, taxa=(0.16, 0.35), rotativo=False),
    PJ_CONTA_GARANTIDA: dict(garantia={"SEM_GARANTIA": .8, "AVAL": .2}, prazo={"ate_90d": 1.0}, amort={"ROTATIVO": 1.0},
                 indexador={"CDI": .5, "PRE": .5}, taxa=(0.3, 0.6), rotativo=True),
    PJ_RECEBIVEIS: dict(garantia={"RECEBIVEIS": 1.0}, prazo={"ate_90d": .9, "91d_1a": .1}, amort={"BULLET": 1.0},
                 indexador={"PRE": 1.0}, taxa=(0.2, 0.4), rotativo=False),
    PJ_INVESTIMENTO: dict(garantia={"EQUIPAMENTO": .4, "IMOVEL": .15, "AVAL": .2, "SEM_GARANTIA": .1, "FGI": .15},
                 prazo={"91d_1a": .05, "1a_3a": .25, "3a_5a": .35, "acima_5a": .35}, amort={"SAC": .5, "PRICE": .5},
                 indexador={"IPCA": .3, "CDI": .3, "PRE": .2, "OUTRO": .2}, taxa=(0.12, 0.22), rotativo=False),
    PJ_HABITACIONAL: dict(garantia={"IMOVEL": 1.0}, prazo={"3a_5a": .2, "acima_5a": .8}, amort={"SAC": 1.0},
                 indexador={"TR": .6, "IPCA": .2, "PRE": .2}, taxa=(0.1, 0.16), rotativo=False),
    PJ_INFRA: dict(garantia={"VEICULO": .5, "EQUIPAMENTO": .5}, prazo={"1a_3a": .4, "3a_5a": .5, "acima_5a": .1},
                 amort={"PRICE": 1.0}, indexador={"PRE": 1.0}, taxa=(0.16, 0.28), rotativo=False),
    PJ_COMEX: dict(garantia={"SEM_GARANTIA": .6, "RECEBIVEIS": .2, "AVAL": .2}, prazo={"ate_90d": .55, "91d_1a": .45},
                 amort={"BULLET": 1.0}, indexador={"USD": 1.0}, taxa=(0.06, 0.12), rotativo=False, moeda="USD"),
    PJ_OUTROS: dict(garantia={"SEM_GARANTIA": 1.0}, prazo={"ate_90d": .6, "91d_1a": .4}, amort={"ROTATIVO": 1.0},
                 indexador={"PRE": 1.0}, taxa=(2.0, 4.0), rotativo=True),
    PF_RURAL: dict(garantia={"SEM_GARANTIA": .3, "EQUIPAMENTO": .3, "IMOVEL": .3, "AVAL": .1},
                   prazo={"ate_90d": .1, "91d_1a": .35, "1a_3a": .25, "3a_5a": .15, "acima_5a": .15},
                   amort={"BULLET": .6, "SAC": .4}, indexador={"PRE": .8, "OUTRO": .2}, taxa=(0.07, 0.16), rotativo=False),
    PJ_RURAL: dict(garantia={"SEM_GARANTIA": .3, "EQUIPAMENTO": .3, "IMOVEL": .3, "AVAL": .1},
                   prazo={"ate_90d": .15, "91d_1a": .45, "1a_3a": .2, "3a_5a": .1, "acima_5a": .1},
                   amort={"BULLET": .6, "SAC": .4}, indexador={"PRE": .7, "CDI": .3}, taxa=(0.08, 0.17), rotativo=False),
}
