"""Volume comum de metodologia. Texto em docs/metodologia/*.tex, com <<marcas>> preenchidas pelas tabelas da calibragem. Não cita instituição."""
from __future__ import annotations

import re
from pathlib import Path

from prismo.coleta.comum import RAIZ
from prismo.relatorio import figuras, latex, rotulos, textos
from prismo.relatorio.dados import Banco, Calibragem, ler_json
from prismo.relatorio.formato import esc, figura, inteiro, num, tabela

FONTES = RAIZ / "docs" / "metodologia"


def _data(d: str) -> str:
    a, m, x = d.split("-")
    return f"{x}/{m}/{a}"


def marcas(cal: Calibragem, todos: list[Banco]) -> dict[str, str]:
    manifesto = RAIZ / "saida" / "calibragem" / cal.data_base / "resumo.md"
    n_par = re.search(r"(\d+) parâmetros", manifesto.read_text(encoding="utf-8")).group(1)
    diag, pdc = cal["satelites_diagnosticos"], cal["pd_celula"]
    proprios = re.search(r"(\d+) de (\d+) células com modelo próprio", manifesto.read_text(encoding="utf-8"))
    del diag, pdc

    esc_ = cal["escala"]
    escala = tabela(["Nível", "PD 12 meses, \\%", "IC 95\\% inf.", "IC 95\\% sup.", "Fonte"],
                    [[x.nivel, num(100 * x.pd_12m), num(100 * x.ic_inf), num(100 * x.ic_sup), esc(x.fonte)] for x in esc_[esc_.nivel != "D"].itertuples()], "Escala P01 a P20", "lrrrl")
    reg = cal["regimes_medias_credito"]
    reg = reg[reg.indice == "credito"]
    regimes = tabela(["Regime", "Meses (soma das probabilidades)", "Atividade", "Desemprego", "Selic real", "Spread", "PD implícita", "PD observada"],
                     [[x.regime, num(x.meses), num(x.atividade), num(x.desemprego), num(x.selic_real), num(x.spread), num(x.pd_prevista), num(x.pd_observada)] for x in reg.itertuples()],
                     "Médias por regime, em \\% e pontos percentuais")
    tr = cal["regimes_transicao"]
    trans = tabela(["De", "Expansão", "Normal", "Crise", "Duração média, meses"],
                   [[r["de"], num(r["expansão"]), num(r["normal"]), num(r["crise"]), num(r["duracao_meses"])] for r in tr.to_dict("records")], "Matriz de transição mensal dos regimes")
    ci = cal["correlacao_implicita_resumo"]
    corr = tabela(["Pessoa", "Filme", "IC inf.", "IC sup.", "Implícita no motor", "Células no IC", "Agregada", "Agregada, filme"],
                  [[x.tipo_pessoa, num(x.rho_total), num(x.ic_inf), num(x.ic_sup), num(x.implicita_depois), num(x.celulas_dentro_depois), num(x.agregada_depois), num(x.agregada_filme)]
                   for x in ci.itertuples()], "Correlação implícita no primeiro ano contra o filme", "lrrrrrrr")
    lg = cal["lgd"]
    lg = lg.drop_duplicates(["tipo_garantia", "segmento"] if "segmento" in lg else ["tipo_garantia"])
    linhas, vistos = [], set()
    for x in lg.to_dict("records"):
        sem = x["tipo_garantia"] == "SEM_GARANTIA"
        nome = rotulos.GARANTIAS.get(x["tipo_garantia"], x["tipo_garantia"]) + (f", {x['segmento']}" if sem else "")
        if nome in vistos:
            continue
        vistos.add(nome)
        linhas.append([nome, x["carteira_352"], num(100 * x["piso_mes_0"]), num(100 * x["lgd_base"]), num(100 * x["lgd_crise"]), num(100 * x["lgd_icaap"])])
    lgd = tabela(["Garantia", "Carteira", "Piso no 91\\textordmasculine{} dia", "Base", "Crise", "ICAAP estresse"], linhas, "LGD por tipo de garantia, em \\%", "llrrrr")
    cc = cal["ccf"]
    ccf = tabela(["Produto", "Estágio 1", "Estágio 1, PD 5$\\times$", "Estágio 2", "Estágio 3"],
                 [[esc(x.produto), num(100 * x.estagio1), num(100 * x.estagio1_pd_x5), num(100 * x.estagio2), num(100 * x.estagio3)] for x in cc.itertuples()],
                 "CCF por produto, em \\%", r">{\raggedright\arraybackslash}p{6.4cm}rrrr")
    disc = cal["validacao_discriminacao"]
    disc = disc[disc.populacao == "com EDF e Z-score"]
    edf = tabela(["Amostra", "Frequência", "Escore", "Obs.", "Defaults", "AUC", "Acurácia"],
                 [[x.amostra.capitalize(), x.frequencia, x.escore, inteiro(x.observacoes), inteiro(x.defaults), num(x.auc), num(x.razao_acuracia)] for x in disc.itertuples()],
                 "Discriminação no horizonte de um ano, EDF contra Z-score", "lllrrrr")
    tc = cal["teste_condicional_resumo"]
    teste = tabela(["Janela", "Pessoa", "Peso", "Células", "Erro médio", "Erro abs.", "Cobertura", "Último valor"],
                   [[x.janela, x.pessoa, x.peso, inteiro(x.celulas), num(x.erro_medio_pp), num(x.erro_absoluto_pp), num(x.cobertura_95), num(x.erro_absoluto_ultimo_valor_pp)] for x in tc.itertuples()],
                   "Teste condicional dos satélites, erros em pontos percentuais da PD anual", "lllrrrrr")
    dono = next((b for b in todos if b.tem("creditlens_sintetica.csv")), None)
    if dono is None:
        cl = "A reprodução não foi rodada nesta data-base."
    else:
        t = dono.csv("creditlens_sintetica")
        t = t[t.medida.isin(["perda esperada", "VaR 0.99", "VaR 0.999"])]
        nomes = {"perda esperada": "Perda esperada", "VaR 0.99": "VaR 99\\%", "VaR 0.999": "VaR 99,9\\%"}
        cl = tabela(["Carteira", "Modo", "Medida", "Diferença, \\%"], [[x.carteira.capitalize(), x.modo_prismo, nomes[x.medida], num(100 * x.diferenca)] for x in t.itertuples()],
                    "Diferença do PRISMO para o motor independente", "lllr")
    return {"data_base": _data(cal.data_base), "n_parametros": inteiro(int(n_par)), "n_celulas": inteiro(int(proprios.group(2))), "n_proprios": inteiro(int(proprios.group(1))),
            "tab_escala": escala, "tab_regimes": regimes, "tab_transicao": trans, "tab_correlacao": corr, "tab_lgd": lgd, "tab_ccf": ccf, "tab_edf": edf, "tab_teste": teste,
            "tab_creditlens": cl, "edf_nivel": textos.edf_nivel(cal["validacao_calibragem"]), "fig_regimes": figura("figuras/regimes.pdf", "Probabilidade suavizada do regime de pior crédito, com as crises de referência")}


def montar(cal: Calibragem, todos: list[Banco]) -> str:
    m = marcas(cal, todos)
    corpo = [latex.capa("Metodologia", "Volume comum aos relatórios por instituição", _data(cal.data_base), None), r"\tableofcontents", r"\clearpage"]
    for arq in sorted(FONTES.glob("[0-9]*.tex")):
        corpo.append(re.sub(r"<<(\w+)>>", lambda g: m[g.group(1)], arq.read_text(encoding="utf-8")))
    return latex.documento("article", "PRISMO, metodologia", "Metodologia", "\n\n".join(corpo))


def gerar(cal: Calibragem, todos: list[Banco], trabalho: Path, destino: Path) -> Path:
    pasta = trabalho / "metodologia"
    (pasta / "figuras").mkdir(parents=True, exist_ok=True)
    figuras.regimes(cal, pasta / "figuras" / "regimes.pdf")
    return latex.compilar(montar(cal, todos), pasta, "metodologia", destino)
