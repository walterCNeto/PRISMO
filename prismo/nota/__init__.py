"""Nota técnica pública. Fonte única em docs/nota_tecnica.md, lida pela página do app e pelo PDF (prismo.nota.pdf).

Os números vêm de app/dados_publicacao/ (e de docs/exemplo_s3.json, gravado por `python -m prismo.nota`), sempre em % da exposição.
Marcação da fonte: `#` capítulo, `##` seção, parágrafos separados por linha em branco, `- ` item, `$$ ... $$` equação, `<<nome>>` sozinho
na linha é tabela ou figura e `<<v:nome>>` é um valor no texto.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

import pandas as pd

from prismo.base import layout
from prismo.coleta.comum import RAIZ
from prismo.relatorio import premissas, rotulos
from prismo.relatorio.dados import csv, lgd_por_garantia
from prismo.relatorio.formato import br

VERSAO = "1.0"
FONTE = RAIZ / "docs" / "nota_tecnica.md"
PUBLICACAO = RAIZ / "app" / "dados_publicacao"
DOCS = PUBLICACAO / "docs"
PDF, DIAGRAMA, EXEMPLO = DOCS / "nota_tecnica.pdf", DOCS / "cadeia.png", DOCS / "exemplo_s3.json"
BANCOS = ("S1", "S3", "S5")


@dataclass
class Tabela:
    titulo: str
    colunas: list[str]
    linhas: list[list[str]]
    larguras: tuple[float, ...] | None = None     # frações da largura do texto, nas colunas de texto longo


def num(x, casas: int = 3) -> str:
    if x is None or pd.isna(x):
        return "–"
    s = br(abs(float(x)), casas)
    return "−" + s if float(x) < 0 and any(c in "123456789" for c in s) else s


def inteiro(x) -> str:
    return num(x, 0)


def data_br(d: str) -> str:
    a, m, x = d.split("-")
    return f"{x}/{m}/{a}"


def data_base() -> str:
    return data_br(json.loads((PUBLICACAO / "manifesto.json").read_text(encoding="utf-8"))["data_base"])


def _cal(nome: str) -> pd.DataFrame:
    return csv(PUBLICACAO / "calibragem" / f"{nome}.csv")


def _motor(banco: str, nome: str) -> pd.DataFrame:
    return csv(PUBLICACAO / "motor" / banco / f"{nome}.csv")


class _Cal:
    def __getitem__(self, nome: str) -> pd.DataFrame:
        return _cal(nome)


def _limpo(s: str) -> str:
    """Texto LaTeX de prismo.relatorio.premissas em texto simples."""
    for velho, novo in (("$-$", "−"), (r"\%", "%"), (r"\textordmasculine{}", "º"), ("--", "–"), (": ", ", ")):
        s = s.replace(velho, novo)
    return s


def exemplo() -> dict:
    return json.loads(EXEMPLO.read_text(encoding="utf-8"))


def valores() -> dict[str, str]:
    e, s = exemplo(), _cal("satelites_diagnosticos")
    m = e["medidas"]
    eco, con = m["economica"], m["contabil"]
    return {"data_base": data_base(), "n_celulas": inteiro(len(s)), "n_proprios": inteiro((s.origem == "próprio").sum()), "cenarios_app": inteiro(e["cenarios"]),
            "ex_operacoes": inteiro(e["operacoes"]), "ex_capital": num(eco["capital"]), "ex_capital_contabil": num(con["capital"]), "ex_pj": num(e["pct_pj"]),
            "ex_estagio3": num(e["pct_estagio3"]), "ex_top10": num(e["top10"]), "ex_provisao": num(e["provisao"]), "ex_pe": num(eco["perda_esperada"]),
            "ex_pe_bruta": num(eco["perda_esperada_bruta"]), "ex_var": num(eco["var"]), "ex_var_inf": num(eco["var_ic_inf"]), "ex_var_sup": num(eco["var_ic_sup"])}


# ------------------------------------------------------------------ tabelas
def tab_fontes() -> Tabela:
    linhas = [["IF.data (BCB)", "Perfil de cada instituição, com carteira por tipo de pessoa, modalidade, porte, seção CNAE, região, prazo, indexador, nível de risco, provisão e capital, e o atraso por modalidade."],
              ["SCR.data (BCB)", "Taxas de inadimplência por célula ao longo do tempo, estágio 2 por atraso e repartições que o IF.data não traz."],
              ["SGS (BCB)", "Séries macroeconômicas, spreads por modalidade e índice de valor de imóveis."],
              ["Focus (BCB)", "Medianas de IPCA, Selic, câmbio e PIB que ancoram a trajetória média."],
              ["CVM", "Cadastro de companhias, inclusive canceladas, composição do capital e eventos de default."],
              ["B3 e modelo KMV", "Preços de ações, distância ao default e frequência esperada de default das companhias listadas."],
              ["ANBIMA", "Estrutura a termo prefixada e spreads de debêntures."],
              ["Normas", "Res. CMN 4.966, Res. BCB 352 e Res. BCB 229."]]
    return Tabela("Fontes de dados", ["Fonte", "Uso"], linhas, (0.2, 0.72))


def tab_escala() -> Tabela:
    e = _cal("escala")
    return Tabela("Escala P01 a P20, PD de 12 meses em %", ["Nível", "PD", "IC 95% inferior", "IC 95% superior", "Fonte"],
                  [[x.nivel, num(100 * x.pd_12m), num(100 * x.ic_inf), num(100 * x.ic_sup), x.fonte] for x in e[e.nivel != "D"].itertuples()])


def tab_regimes() -> Tabela:
    r = _cal("regimes_medias_credito")
    return Tabela("Médias por regime, em % e pontos percentuais", ["Regime", "Meses", "Atividade", "Desemprego", "Selic real", "Spread", "PD implícita", "PD observada"],
                  [[x.regime, num(x.meses), num(x.atividade), num(x.desemprego), num(x.selic_real), num(x.spread), num(x.pd_prevista), num(x.pd_observada)]
                   for x in r[r.indice == "credito"].itertuples()])


def tab_transicao() -> Tabela:
    return Tabela("Matriz de transição mensal dos regimes", ["De", "Expansão", "Normal", "Crise", "Duração média, meses"],
                  [[r["de"], num(r["expansão"]), num(r["normal"]), num(r["crise"]), num(r["duracao_meses"])] for r in _cal("regimes_transicao").to_dict("records")])


def tab_correlacao() -> Tabela:
    return Tabela("Correlação de ativos no primeiro ano", ["Pessoa", "Estimada nas séries", "IC inferior", "IC superior", "Implícita no motor", "Agregada no motor", "Agregada nas séries"],
                  [[x.tipo_pessoa, num(x.rho_total), num(x.ic_inf), num(x.ic_sup), num(x.implicita_depois), num(x.agregada_depois), num(x.agregada_filme)]
                   for x in _cal("correlacao_implicita_resumo").itertuples()])


def tab_lgd() -> Tabela:
    return Tabela("LGD por tipo de garantia, em %", ["Garantia", "Carteira", "Piso no 91º dia", "Base", "Crise", "ICAAP estresse"],
                  [[n, x["carteira_352"], num(100 * x["piso_mes_0"]), num(100 * x["lgd_base"]), num(100 * x["lgd_crise"]), num(100 * x["lgd_icaap"])]
                   for n, x in lgd_por_garantia(_Cal())])


def tab_ccf() -> Tabela:
    return Tabela("CCF por produto, em %", ["Produto", "Estágio 1", "Estágio 1, PD 5 vezes", "Estágio 2", "Estágio 3"],
                  [[x.produto, num(100 * x.estagio1), num(100 * x.estagio1_pd_x5), num(100 * x.estagio2), num(100 * x.estagio3)] for x in _cal("ccf").itertuples()],
                  (0.36, 0.11, 0.15, 0.11, 0.11))


def tab_creditlens() -> Tabela:
    t = _motor("S3", "creditlens_sintetica")
    nomes = {"perda esperada": "Perda esperada", "VaR 0.99": "VaR 99%", "VaR 0.999": "VaR 99,9%"}
    t = t[t.medida.isin(list(nomes))]
    return Tabela("Diferença do PRISMO para o CreditLens, em %", ["Carteira", "Modo", "Medida", "Diferença"],
                  [[x.carteira, x.modo_prismo, nomes[x.medida], num(100 * x.diferenca)] for x in t.itertuples()])


def tab_asrf() -> Tabela:
    linhas = [[f"Banco {b}", rotulos.PESSOA.get(x.tipo_pessoa, x.tipo_pessoa), num(x.motor_pct), num(x.motor_pct_incondicional), num(x.vasicek_filme_pct), num(x.asrf_pct)]
              for b in BANCOS for x in _motor(b, "asrf").itertuples() if x.tipo_pessoa in ("PF", "PJ", "Total")]
    return Tabela("Réguas de capital, um ano a 99,9%, em % da exposição", ["Instituição", "Carteira", "PRISMO condicional", "PRISMO incondicional", "Vasicek-filme", "ASRF"], linhas)


def tab_backtest() -> Tabela:
    linhas = []
    for b in BANCOS:
        t = _motor(b, "backtest_dre_resumo")
        for x in t[t.comparacao == "seguintes"].itertuples():
            linhas.append([f"Banco {b}", x.periodo.replace("até 2024 (2.682)", "até 2024"), inteiro(x.datas), num(x.motor_pct), num(x.dre_pct), num(x.razao), num(x.correlacao)])
    return Tabela("Perda contábil esperada contra a despesa publicada nos quatro trimestres seguintes", ["Instituição", "Período", "Datas", "Motor, %", "Publicado, %", "Razão", "Correlação"], linhas)


def tab_edf() -> Tabela:
    d = _cal("validacao_discriminacao")
    d = d[(d.escore == "EDF") & (d.populacao == "todas com EDF")]
    return Tabela("Discriminação da EDF no horizonte de um ano", ["Amostra", "Frequência", "Observações", "Defaults", "AUC", "Razão de acurácia"],
                  [[x.amostra, x.frequencia, inteiro(x.observacoes), inteiro(x.defaults), num(x.auc), num(x.razao_acuracia)] for x in d.itertuples()])


def tab_teste() -> Tabela:
    t = _cal("teste_condicional_resumo")
    return Tabela("Teste condicional dos satélites, erros em pontos percentuais da PD anual", ["Janela", "Pessoa", "Peso", "Células", "Erro médio", "Erro absoluto", "Erro do último valor"],
                  [[x.janela, x.pessoa, x.peso, inteiro(x.celulas), num(x.erro_medio_pp), num(x.erro_absoluto_pp), num(x.erro_absoluto_ultimo_valor_pp)] for x in t.itertuples()])


def tab_precisao() -> Tabela:
    p = _motor("S3", "precisao_cauda_1a")
    p = p[(p.leitura == "condicional") & (p.perda == "economica")]
    casos = {"anterior: normal, sem inclinação": "Aproximação normal, sem inclinação", "sela, sem inclinação": "Ponto de sela, sem inclinação",
             "sela, com inclinação": "Ponto de sela, com inclinação"}
    return Tabela("Precisão do VaR de 99,9%, em % da exposição", ["Método", "Cenários", "Erro-padrão do VaR", "Desvio entre sementes"],
                  [[casos.get(x.caso, x.caso), inteiro(x.cenarios), num(x.ep_var), num(x.desvio_var_entre_sementes)] for x in p.itertuples()])


def tab_premissas() -> Tabela:
    linhas = []
    for grupo, ls in premissas.linhas_premissas(premissas.motor_config(), premissas.calibragem_yaml()):
        linhas.append([f"**{grupo}**", "", "", ""])
        linhas += [[_limpo(c) for c in x] for x in ls]
    return Tabela("Premissas assumidas", ["Premissa", "Valor", "Faixa", "Fonte"], linhas, (0.44, 0.15, 0.15, 0.2))


def tab_layout() -> Tabela:
    linhas = [[c["nome"], "Sim" if c.get("obrigatorio") else ("Se PJ" if c.get("condicional") == "PJ" else "Não"), c["descricao"]] for c in layout.campos()]
    return Tabela("Campos da base", ["Campo", "Obrigatório", "Descrição"], linhas, (0.28, 0.12, 0.52))


def tab_ex_medidas() -> Tabela:
    m = exemplo()["medidas"]
    linhas = []
    for perda, nome in (("economica", "Econômica"), ("contabil", "Contábil")):
        for k, rotulo in (("perda_esperada", "Perda esperada"), ("var", "VaR 99,9%"), ("var_ic_inf", "VaR, IC 95% inferior"), ("var_ic_sup", "VaR, IC 95% superior"), ("es", "ES 99,9%")):
            linhas.append([nome, rotulo, num(m[perda][f"{k}_bruta"]), num(m[perda][k]), num(m[perda][f"{k}_total"])])
        linhas.append([nome, "Capital 99,9%", num(m[perda]["capital"]), num(m[perda]["capital"]), num(m[perda]["capital"])])
    d = m["default"]
    for k, rotulo in (("perda_esperada", "Perda esperada"), ("var", "VaR 99,9%"), ("capital", "Capital 99,9%")):
        linhas.append(["Default", rotulo, num(d[k]), "–", "–"])
    return Tabela("Base de exemplo S3, medidas de um ano em % da exposição", ["Perda", "Medida", "Bruta", "Líquida do estágio 3", "Líquida de toda a provisão"], linhas)


def tab_ex_fontes() -> Tabela:
    f = exemplo()["fontes"]
    eco = {x["fonte"]: x for x in f if x["perda"] == "economica"}
    con = {x["fonte"]: x for x in f if x["perda"] == "contabil"}
    linhas = [[n.replace("Fator do banco", "Fator da instituição"), num(x["efeito"]), num(x["pct_capital"]), num(con[n]["efeito"]) if n in con else "–",
               num(con[n]["pct_capital"]) if n in con else "–"] for n, x in eco.items()]
    return Tabela("Base de exemplo S3, capital por fonte de risco", ["Fonte", "Econômico, % da exposição", "Econômico, % do capital", "Contábil, % da exposição", "Contábil, % do capital"],
                  linhas, (0.36, 0.14, 0.14, 0.14, 0.14))


def _recorte(rec: str, titulo: str, coluna: str, n: int = 8) -> Tabela:
    linhas = [[x["nome"], num(x["pct_saldo"]), num(x["pct_es"]), num(x["capital_alocado"]), num(x["pct_capital"])] for x in exemplo()["recortes"][rec][:n]]
    return Tabela(titulo, [coluna, "% do saldo", "% da cauda", "Capital, % da exposição", "% do capital"], linhas, (0.40, 0.12, 0.12, 0.14, 0.12))


def tab_ex_modalidade() -> Tabela:
    return _recorte("modalidade", "Base de exemplo S3, oito modalidades com maior contribuição à cauda econômica", "Modalidade")


def tab_ex_setor() -> Tabela:
    return _recorte("secao_cnae", "Base de exemplo S3, oito setores com maior contribuição à cauda econômica", "Setor (seção CNAE)")


def tab_cenarios() -> Tabela:
    c = _motor("S3", "cenarios")
    c = c[c.perda == "economica"].sort_values("horizonte_anos", kind="stable")
    return Tabela("Banco S3, perda econômica por cenário, em % da exposição", ["Cenário", "Anos", "Perda esperada", "VaR 99,9%", "Capital 99,9%", "Percentil"],
                  [[rotulos.CENARIOS.get(x.cenario, x.cenario), inteiro(x.horizonte_anos), num(x.perda_esperada), num(x.var_999), num(x.capital_999), num(x.percentil_da_esperada)]
                   for x in c.itertuples()], (0.36, 0.07, 0.13, 0.11, 0.13, 0.11))


def tab_tornado() -> Tabela:
    t = _motor("S3", "tornado")
    t = t[(t.perda == "economica") & (t.premissa != rotulos.DESCARTADA)]
    t = t.loc[t.dif_capital.abs().sort_values(ascending=False).index].head(10)
    return Tabela("Banco S3, capital econômico de um ano a 99,9% por premissa", ["Premissa", "Capital, % da exposição", "Variação, %"],
                  [[_limpo(rotulos.premissa(x.premissa, x.valor)), num(x.capital), num(x.dif_capital_pct)] for x in t.itertuples()], (0.58, 0.18, 0.14))


# ------------------------------------------------------------------ leitura da fonte
def capitulos() -> list[tuple[str, list[tuple[str, object]]]]:
    """[(capítulo, [(tipo, conteúdo)])], tipos: sub, p, eq, lista, tabela, diagrama. Valores já substituídos."""
    v = valores()
    texto = re.sub(r"<<v:(\w+)>>", lambda g: v[g.group(1)], FONTE.read_text(encoding="utf-8"))
    out: list[tuple[str, list]] = []
    for bloco in (b.strip() for b in re.split(r"\n\s*\n", texto)):
        if not bloco:
            continue
        if bloco.startswith("# "):
            out.append((bloco[2:], []))
            continue
        b = out[-1][1]
        if bloco.startswith("## "):
            b.append(("sub", bloco[3:]))
        elif bloco == "<<fig_cadeia>>":
            b.append(("diagrama", None))
        elif bloco.startswith("<<"):
            b.append(("tabela", globals()[bloco.strip("<>")]()))
        elif bloco.startswith("$$"):
            b.append(("eq", bloco.strip("$").strip()))
        elif bloco.startswith("- "):
            b.append(("lista", [x[2:] for x in bloco.split("\n")]))
        else:
            b.append(("p", " ".join(bloco.split("\n"))))
    return out
