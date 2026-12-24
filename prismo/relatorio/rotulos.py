"""Nomes de leitura para códigos das saídas. O relatório não mostra identificadores de código."""
from __future__ import annotations

import pandas as pd

SECOES = {"A": "Agropecuária", "B": "Indústrias extrativas", "C": "Indústrias de transformação", "D": "Eletricidade e gás", "E": "Água e saneamento", "F": "Construção",
          "G": "Comércio", "H": "Transporte e armazenagem", "I": "Alojamento e alimentação", "J": "Informação e comunicação", "K": "Atividades financeiras",
          "L": "Atividades imobiliárias", "M": "Serviços profissionais e técnicos", "N": "Serviços administrativos", "O": "Administração pública", "P": "Educação",
          "Q": "Saúde", "R": "Artes, cultura e recreação", "S": "Outros serviços", "T": "Serviços domésticos", "U": "Organismos internacionais"}
GARANTIAS = {"SEM_GARANTIA": "Sem garantia", "IMOVEL": "Imóvel", "VEICULO": "Veículo", "EQUIPAMENTO": "Equipamento", "RECEBIVEIS": "Recebíveis",
             "APLICACAO_FINANCEIRA": "Aplicação financeira", "CONSIGNACAO": "Consignação", "AVAL": "Aval", "FGI": "Fundo garantidor"}
PESSOA = {"PF": "Pessoa física", "PJ": "Pessoa jurídica", "Total": "Total"}
PERDA = {"economica": "Econômica", "contabil": "Contábil", "default": "Default"}
REGIME = {"expansão": "expansão", "normal": "normal", "crise": "crise"}
MACRO = {"desemprego": "Desemprego (%)", "atividade": "Atividade, 12 meses (%)", "selic_real": "Selic real (% a.a.)", "cambio": "Câmbio, 12 meses (%)",
         "imoveis": "Imóveis reais, 12 meses (%)", "spread": "Spread (p.p.)", "ipca": "IPCA (%)", "icbr": "IC-Br, 12 meses (%)"}
CENARIOS = {"estocastico": "Estocástico", "icaap_base": "ICAAP base", "icaap_estresse": "ICAAP estresse", "ngfs_DAPS_SAM": "NGFS DAPS SAM", "ngfs_DIRE": "NGFS DIRE",
            "ngfs_HWTP": "NGFS HWTP", "ngfs_SWUC": "NGFS SWUC"}

_PREMISSAS = {
    "Correlação residual da 4a (residual_amostra)": "Correlação residual medida dentro da amostra",
    "Correlação residual pela cobertura": "Variante descartada",
    "Correlação entre setores só pelos resíduos": "Correlação entre setores só pelos resíduos",
    "Correlação de PF pelo varejo de Basileia": "Correlação de PF pelo varejo de Basileia",
    "Fator do banco pela média desde 2014": "Fator da instituição pela média desde 2014",
    "Elasticidade macro encolhida": "Elasticidade macro encolhida",
    "Quebra de 2025 estimada": "Quebra de 2025 pelo salto estimado",
    "Sem âncora no Focus": "Sem ancoragem no Focus",
    "Taxa real do último mês depois do horizonte (até a 4c)": "Taxa real do último mês após o horizonte",
    "Estágio 3 todo como inadimplido (até a 4c)": "Estágio 3 integralmente inadimplido",
    "Correlação intragrupo": "Correlação intragrupo",
    "Tempo de permanência": "Permanência no estoque inadimplido",
    "Índice de estresse": "Índice de estresse",
    "Multiplicador do estágio 2": "Multiplicador de PD no estágio 2",
}
DESCARTADA = "Correlação residual pela cobertura"
NOTA_DESCARTADA = ("inflava a correlação residual pela cobertura do teste condicional. Ela nasceu de uma leitura errada do sinal desse teste, em que os satélites superestimaram a PD em 2015-16, "
                   "e não entra na análise.")
MEDIDA_CREDITLENS = {"perda esperada": "Perda esperada", "VaR 0.99": "VaR 99%", "VaR 0.999": "VaR 99,9%"}
_VALORES = {"nivel": "componente principal em nível", "d12": "variações em 12 meses", "d12_spread": "variações e spread", "3var": "três variáveis",
            "todas_d12": "todas, em variação", "todas_nivel": "todas, em nível"}


def premissa(nome: str, valor) -> str:
    n = _PREMISSAS.get(nome, nome.replace("LGD: ", "LGD, ").replace("CCF: ", "CCF, ").replace("haircuts", "descontos de venda"))
    if nome == "Fator do banco pela média desde 2014" or pd.isna(valor) or str(valor) == "":
        return n
    return f"{n} ({_VALORES.get(str(valor), valor)})"


def categoria(recorte: str, valor: str) -> str:
    if recorte == "secao_cnae":
        return "Pessoas físicas" if valor == "PF" else f"{valor}, {SECOES.get(valor, valor)}"
    if recorte == "tipo_garantia":
        return GARANTIAS.get(valor, valor)
    if recorte == "tipo_pessoa":
        return PESSOA.get(valor, valor)
    if recorte == "modalidade":
        return valor.replace("PJ - Financiamento de infraestrutura/desenvolvimento/projeto e outros créditos", "PJ - Infraestrutura e projetos")
    return valor


def celula(c: str) -> str:
    return c.replace("|", ", ")
