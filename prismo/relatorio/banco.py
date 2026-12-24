"""Relatório LaTeX de uma instituição, a partir das saídas gravadas."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from prismo.relatorio import figuras, formato, latex, premissas, rotulos, textos
from prismo.relatorio.dados import RODADAS, Banco, Calibragem
from prismo.relatorio.formato import esc, figura, inteiro, mi, nota_unidade, num, pct, tabela

TITULO_RODADA = {("constante", "condicional"): "Carteira constante, leitura condicional", ("constante", "incondicional"): "Carteira constante, leitura incondicional",
                 ("runoff", "condicional"): "Carteira em runoff, leitura condicional", ("runoff", "incondicional"): "Carteira em runoff, leitura incondicional"}


def _data(d: str) -> str:
    a, m, x = d.split("-")
    return f"{x}/{m}/{a}"


def _virgula(s: str) -> str:
    """Decimais com ponto nos textos de procedência do perfil (só os seguidos de % ou de 'x')."""
    return re.sub(r"(?<![\d.])(\d+)\.(\d{3})(?=%| x )", r"\1,\2", s)


# ------------------------------------------------------------------ 1. sumário
def _quadro_sumario(b: Banco) -> str:
    h = b.principal["horizonte_anos"]
    colunas = [(1, "condicional"), (1, "incondicional"), (h, "condicional"), (h, "incondicional")]
    linhas = []
    for perda in ("economica", "contabil"):
        linhas.append([r"\multicolumn{%d}{l}{\itshape Perda " % (5 if formato.normalizado() else 9) + rotulos.PERDA[perda].lower() + "}"])
        for nome, k in (("Perda esperada", "perda_esperada"), ("VaR 99,9\\%", "var"), ("ES 99,9\\%", "es"), ("Capital 99,9\\%", "capital")):
            linha = [nome]
            for anos, leitura in colunas:
                m = b.m(anos, perda, leitura=leitura)
                linha += [mi(m[k])] if formato.normalizado() else [mi(m[k]), num(m[f"{k}_pct_pr"])]
            linhas.append(linha)
    n = 1 if formato.normalizado() else 2
    cab = [""] + [rf"\multicolumn{{{n}}}{{c}}{{{a} ano{'s' if a > 1 else ''}, {'cond.' if l == 'condicional' else 'incond.'}}}" for a, l in colunas]
    sub = ["Medida"] + (["\\% exp."] if n == 1 else ["R\\$ mi", "\\% PR"]) * 4
    nota = "Perdas acumuladas no horizonte, sem margem financeira. "
    nota += nota_unidade() if formato.normalizado() else f"PR é o patrimônio de referência publicado na data-base, de R\\$ {mi(b.pr)} milhões."
    t = tabela(cab, [sub] + linhas, "Medidas de risco a 99,9\\%, carteira constante, visão de mercado", "l" + "r" * (4 * n), tamanho="scriptsize", sep="3pt", separadores={1, 2, 7}, nota=nota)
    return t


def _quadro_reguas(b: Banco) -> str:
    a = b.csv("asrf")
    linhas = [[rotulos.PESSOA[r.tipo_pessoa], num(r.motor_pct), num(r.motor_pct_incondicional), num(r.vasicek_filme_pct), num(r.asrf_pct)] for r in a.itertuples()]
    return tabela(["Carteira", "PRISMO cond.", "PRISMO incond.", "Vasicek-filme", "ASRF"], linhas, "Capital de um ano a 99,9\\%, em \\% da exposição", tamanho="scriptsize",
                  nota="A comparação usa a rodada própria da régua regulatória, de um ano, que difere da rodada principal pela amostragem.")


def sumario(b: Banco) -> str:
    return "\n\n".join([r"\section{Sumário executivo}", r"{\small", textos.abertura(b), textos.duas_leituras(b), _quadro_sumario(b), textos.comparacao_reguas(b), _quadro_reguas(b),
                        r"\textbf{Três achados principais.}", textos.achados(b), "}"])


# ------------------------------------------------------------------ 2. carteira
def _composicao(o: pd.DataFrame, chave: pd.Series, titulo: str, rotulo, legenda: str, ordenar_por_chave: bool = False) -> str:
    g = o.groupby(chave).agg(saldo=("saldo", "sum"), n=("saldo", "size"), prov=("provisao", "sum")).sort_values("saldo", ascending=False)
    if ordenar_por_chave:
        g = g.sort_index()
    total = o.saldo.sum()
    linhas = [[esc(rotulo(k)), mi(r.saldo), num(100 * r.saldo / total), inteiro(r.n), num(100 * r.prov / r.saldo)] for k, r in g.iterrows()]
    linhas.append(["Total", mi(total), num(100.0), inteiro(len(o)), num(100 * o.provisao.sum() / total)])
    return tabela([titulo, "Saldo", "\\% do saldo", "Operações", "Provisão, \\%"], linhas, legenda, separadores={len(linhas) - 1}, nota=nota_unidade(), longa=len(linhas) > 30)


def carteira(b: Banco, cal: Calibragem) -> str:
    o, p = b.carteira, b.perfil
    total = o.saldo.sum()
    secao = o.setor.where(o.tipo_pessoa == "PJ", "PF").astype(str).str.replace("PJ|", "", regex=False)
    grupos = o.groupby("grupo_economico").saldo.sum().sort_values(ascending=False)
    pj = o[o.tipo_pessoa == "PJ"].groupby("grupo_economico").saldo.sum().sort_values(ascending=False)
    conc = [["10 maiores grupos", num(100 * grupos.head(10).sum() / total)], ["50 maiores grupos", num(100 * grupos.head(50).sum() / total)],
            ["100 maiores grupos", num(100 * grupos.head(100).sum() / total)], ["20 maiores grupos PJ, na carteira PJ", num(100 * pj.head(20).sum() / pj.sum())]]
    mod = o.groupby("modalidade").saldo.sum() / total
    pub = p["modalidade"]
    comp = [[esc(rotulos.categoria("modalidade", k)), num(100 * pub[k]), num(100 * mod.get(k, 0.0))] for k in sorted(pub, key=pub.get, reverse=True)]
    nomes_ab = {"tipo_pessoa": "Tipo de pessoa", "modalidade_PF": "Modalidade PF", "modalidade_PJ": "Modalidade PJ", "rating": "Nível de risco AA--H", "porte": "Porte",
                "cnae_secao": "Seção CNAE", "regiao_uf": "Região e UF", "uf": "Região e UF", "faixa_prazo": "Faixa de prazo", "indexador": "Indexador", "provisao": "Provisão",
                "provisao_total": "Provisão", "tipo_garantia": "Garantia", "estagio": "Estágio"}
    proc = [[nomes_ab.get(k, k), esc(_virgula(v).replace("AA–H", "AA--H"))] for k, v in p["procedencia"].items()]
    cc = [[nomes_ab.get(r.abertura, esc(r.abertura)), _data(str(r.data_base)), mi(r.soma_original), mi(r.total_referencia), num(r.diferenca_pct)] for r in b.conciliacao.itertuples()]
    fb = cal["fator_banco"]
    fb = fb[fb.cnpj.astype(str).str.zfill(8) == b.cnpj].sort_values("saldo", ascending=False)
    fat = [[esc(rotulos.categoria("modalidade", r.modalidade)), num(r.fator), num(r.ic_inf), num(r.ic_sup), num(r.fator_media)] for r in fb.itertuples()]
    info = b.principal["resumo_carteira"]
    texto = (f"A carteira é uma base hipotética de {inteiro(len(o))} operações gerada a partir do perfil público da instituição na data-base. Saldo total, composição por tipo de pessoa, modalidade, "
             f"porte, seção CNAE e região, prazo, indexador e taxa de provisão vêm do IF.data e do SCR.data. O perímetro é a carteira doméstica, e o exterior excluído corresponde a "
             f"{pct(p['pct_exterior_excluido'])} do total publicado. Garantia, estágio 2, concentração e a distribuição de operações dentro de cada célula são imputados. "
             f"A PD média inicial das operações fora de default é de {pct(100 * info['pd_media_inicial'])}, com {pct(100 * info.get('pd_media_PF', np.nan))} nas pessoas físicas e "
             f"{pct(100 * info.get('pd_media_PJ', np.nan))} nas jurídicas. O estágio 3 soma {pct(100 * info['saldo_estagio3'] / info['saldo'])} do saldo.")
    imput = [r"\item O estágio 3 é aproximado pelos ativos problemáticos do IF.data sobre a carteira doméstica.",
             r"\item O estágio 2 é um piso por atraso, medido no SCR.data do segmento, e não inclui aumento significativo do risco de crédito.",
             r"\item A garantia é derivada da modalidade por premissas do gerador, porque o IF.data não a informa.",
             r"\item A concentração por tomador segue o padrão do segmento.",
             r"\item Porte não informado e seções CNAE agregadas são repartidos com o SCR.data do mesmo segmento.",
             r"\item A taxa de provisão publicada é aplicada ao saldo doméstico, sem separar o exterior."]
    return "\n\n".join([
        r"\section{Perfil da carteira hipotética}", texto,
        _composicao(o, o.tipo_pessoa, "Tipo de pessoa", rotulos.PESSOA.get, "Composição por tipo de pessoa"),
        _composicao(o, o.modalidade, "Modalidade", lambda k: rotulos.categoria("modalidade", k), "Composição por modalidade"),
        _composicao(o, secao, "Seção CNAE", lambda k: rotulos.categoria("secao_cnae", k), "Composição por seção CNAE"),
        _composicao(o, o.estagio, "Estágio", lambda k: f"Estágio {k}", "Composição por estágio", ordenar_por_chave=True),
        _composicao(o, o.tipo_garantia, "Garantia", lambda k: rotulos.GARANTIAS.get(k, k), "Composição por garantia"),
        tabela(["Grupos econômicos", "\\% do saldo"], conc, "Concentração"),
        r"\subsection{Aberturas imputadas}", "\\begin{itemize}\n" + "\n".join(imput) + "\n\\end{itemize}",
        tabela(["Abertura", "Procedência"], proc, "Procedência de cada abertura do perfil", r"l>{\raggedright\arraybackslash}p{11.5cm}"),
        r"\subsection{Conciliação com o IF.data}",
        "A primeira tabela compara a participação das modalidades no perfil publicado com a da base gerada. A segunda compara a soma de cada abertura publicada com o total de referência, "
        "e as diferenças são redistribuídas proporcionalmente antes da geração.",
        tabela(["Modalidade", "IF.data, \\%", "Base hipotética, \\%"], comp, "Participação das modalidades"),
        tabela(["Abertura", "Data-base", "Soma publicada", "Referência", "Diferença, \\%"], cc, "Conciliação das aberturas", nota=nota_unidade()),
        r"\subsection{Fator específico da instituição}",
        "O fator multiplica a PD de mercado de cada célula pela razão histórica entre o atraso da instituição e o do sistema na modalidade, com decaimento exponencial e encolhimento para um.",
        tabela(["Modalidade", "Fator", "IC 95\\% inf.", "IC 95\\% sup.", "Média desde 2014"], fat, "Fator da instituição por modalidade")])


# ------------------------------------------------------------------ 3. resultados
def _tabelas_rodada(b: Banco, chave: tuple[str, str]) -> str:
    m = b.medidas[chave]
    h = b.principal["horizonte_anos"]
    x = m[m.horizonte_anos.isin([1, h]) & m.perda.isin(["economica", "contabil"])].sort_values(["horizonte_anos", "perda", "nivel"], ascending=[True, False, True])
    out = []
    for suf, nome in (("", "perda acumulada"), ("_anual", "perda anualizada")):
        linhas = [[inteiro(r.horizonte_anos), rotulos.PERDA[r.perda], num(100 * r.nivel) + "\\%", mi(getattr(r, "perda_esperada" + suf)), mi(getattr(r, "var" + suf)), mi(getattr(r, "es" + suf)),
                   mi(getattr(r, "capital" + suf))] for r in x.itertuples()]
        out.append(tabela(["Anos", "Perda", "Nível", "Esperada", "VaR", "ES", "Capital"], linhas, f"{TITULO_RODADA[chave]}, {nome}", "rllrrrr", nota=nota_unidade(),
                          separadores={4}))
    return "\n".join(out)


def resultados(b: Banco) -> str:
    est = []
    for k in RODADAS:
        e = b.info[k]["estoque_inadimplido"]
        est.append([TITULO_RODADA[k], mi(e["saldo"]), mi(e["provisao"]), mi(e["perda_economica"]), mi(e["perda_liquida"]), mi(b.info[k]["provisao_existente_estagios_1_2"])])
    return "\n\n".join([
        r"\section{Resultados}",
        "Quatro rodadas cruzam a evolução da carteira com a leitura do estado inicial. Na carteira constante cada operação é reposta pelo que amortiza, vence ou entra em default, "
        "e no runoff a carteira da data-base apenas se extingue. Todas usam 10.000 cenários.",
        textos.margem_e_negativa(b),
        *[_tabelas_rodada(b, k) for k in RODADAS],
        r"\subsection{Estoque inadimplido na data-base}", textos.estoque(b),
        tabela(["Rodada", "Saldo", "Provisão", "Perda estimada", "Diferença", "Provisão 1 e 2"], est, "Estoque em estágio 3 na data-base",
               r">{\raggedright\arraybackslash}p{5.2cm}rrrrr", nota=nota_unidade() + " A diferença é a perda econômica estimada menos a provisão existente.")])


# ------------------------------------------------------------------ 4. cauda
def _euler(b: Banco, perda: str) -> str:
    e = b.csv("euler_1a")
    e = e[e.perda == perda]
    linhas, sep = [], set()
    for rec, titulo in (("tipo_pessoa", "Tipo de pessoa"), ("secao_cnae", "Seção CNAE"), ("modalidade", "Modalidade"), ("estagio", "Estágio"), ("tipo_garantia", "Garantia")):
        g = e[e.recorte == rec].sort_values("contribuicao_es", ascending=False)
        if rec == "secao_cnae":
            g = g[(g.categoria != "PF") & (g.pct_es.abs() >= 0.5)]
        sep.add(len(linhas))
        linhas.append([r"\multicolumn{7}{l}{\itshape " + titulo + "}"])
        linhas += [[esc(rotulos.categoria(rec, r.categoria)), num(r.pct_saldo), mi(r.perda_esperada), mi(r.contribuicao_es), num(r.pct_es), mi(r.capital_alocado), num(r.pct_capital)] for r in g.itertuples()]
    nota = nota_unidade() + " Nas seções CNAE aparecem as de contribuição de ao menos meio por cento do ES, em módulo. As reposições da carteira constante têm linha própria no recorte por estágio. "
    nota += "Na perda econômica, as contribuições negativas vêm do excesso de provisão do estágio 3, abatido da perda."
    return tabela(["Categoria", "\\% saldo", "Esperada", "Contrib. ES", "\\% ES", "Capital aloc.", "\\% capital"], linhas,
                  f"Contribuições de Euler ao ES de 99,9\\%, um ano, perda {rotulos.PERDA[perda].lower()}", r">{\raggedright\arraybackslash}p{5.4cm}rrrrrr", nota=nota, longa=True, separadores=sep, sep="3.5pt")


def cauda(b: Banco, pasta_fig: str) -> str:
    e = b.csv("euler_1a")
    g = e[(e.perda == "economica") & (e.recorte == "grupo")].copy()
    g = pd.concat([g[g.categoria.str.startswith("Demais")], g[~g.categoria.str.startswith("Demais")].sort_values("contribuicao_es", ascending=False)])
    gl, i = [], 0
    for r in g.itertuples():
        if r.categoria.startswith("Demais"):
            continue
        i += 1
        gl.append([f"Devedor {i:02d}", inteiro(r.operacoes), mi(r.saldo), mi(r.contribuicao_es), num(r.pct_es), mi(r.capital_alocado), num(r.pct_capital)])
    resto = g[g.categoria.str.startswith("Demais")].iloc[0]
    gl.append(["Demais, com as reposições", inteiro(resto.operacoes), mi(resto.saldo), mi(resto.contribuicao_es), num(resto.pct_es), mi(resto.capital_alocado), num(resto.pct_capital)])
    f = b.csv("fontes_1a")
    fontes = []
    sep = set()
    for perda in ("economica", "contabil"):
        sep.add(len(fontes))
        fontes.append([r"\multicolumn{5}{l}{\itshape Perda " + rotulos.PERDA[perda].lower() + "}"])
        for r in f[f.perda == perda].itertuples():
            nome = r.fonte.replace("Fator do banco", "Fator da instituição")
            fontes.append([nome, mi(r.capital_sem), mi(r.efeito), mi(r.ep_efeito), num(r.pct_capital)])
    return "\n\n".join([
        r"\section{Composição da cauda}",
        "As contribuições de Euler medem a perda média de cada parcela da carteira nos cenários além do VaR de 99,9\\%, e a sua soma é o ES. O capital alocado reparte o capital na proporção da "
        "contribuição ao ES que excede a perda esperada. Esta seção e a decomposição por fonte usam 4.000 cenários de um ano, de modo que o capital total difere do da rodada principal pela amostragem.",
        textos.cauda_um_e_cinco(b),
        textos.reposicoes(b),
        figura(f"{pasta_fig}/euler.pdf", "Decomposição do ES de 99,9\\% por tipo de pessoa e por seção CNAE, um ano, perda econômica", largura=r"0.95\textwidth"),
        _euler(b, "economica"), _euler(b, "contabil"),
        tabela(["Devedor", "Operações", "Saldo", "Contrib. ES", "\\% ES", "Capital aloc.", "\\% capital"], gl, "Vinte maiores contribuintes da cauda, um ano, perda econômica",
               separadores={len(gl) - 1}, nota=nota_unidade() + " Os devedores são hipotéticos e aparecem numerados pela ordem de contribuição."),
        r"\subsection{Decomposição por fonte de risco}",
        "Cada fonte é desligada uma por vez e o efeito é a diferença entre o capital completo e o capital sem ela. As fontes interagem, e a parcela que não se reparte, junto com o risco de cada "
        "nome, sai em linha própria. O fator da instituição é um ajuste de nível sobre a PD de todas as células e aparece à parte na figura.",
        figura(f"{pasta_fig}/cascata.pdf", f"Capital econômico de um ano por fonte de risco ({formato.rotulo_tex()})"),
        tabela(["Fonte", "Capital sem a fonte", "Efeito", "Erro-padrão", "\\% do capital"], fontes, "Capital de 99,9\\% por fonte de risco, um ano", r">{\raggedright\arraybackslash}p{6cm}rrrr",
               separadores=sep, nota=nota_unidade())])


# ------------------------------------------------------------------ 5. cenários narrados
def narrados(b: Banco, pasta_fig: str) -> str:
    h = b.principal["horizonte_anos"]
    out = [r"\section{Cenários da cauda}",
           "Os cenários abaixo são os de maior peso no ES da perda econômica, isto é, o produto da probabilidade pela perda entre os que superam o VaR de 99,9\\%. Variações em doze meses são as do fim "
           "de cada ano, e desemprego, Selic real e spread são médias do ano. Os fatores setoriais estão em desvios-padrão, com valor negativo indicando piora."]
    for anos in (1, h):
        out += [rf"\subsection{{Horizonte de {anos} ano{'s' if anos > 1 else ''}}}",
                figura(f"{pasta_fig}/leque_{anos}.pdf", f"Leque das trajetórias macro em {12 * anos} meses, mediana e faixas de 50\\% e 90\\%, com os dez cenários de maior peso no ES",
                       largura=r"0.94\textwidth")]
        out += [textos.narrativa(b, anos, k) for k in (1, 2, 3)] + [textos.narrativa_crise(b, anos)]
    return "\n\n".join(out)


# ------------------------------------------------------------------ 6 e 7. cenários determinísticos e visão interna
def deterministicos(b: Banco, pasta_fig: str) -> str:
    c = b.csv("cenarios")
    linhas, sep = [], set()
    for h in sorted(c.horizonte_anos.unique()):
        for perda in ("economica", "contabil"):
            sep.add(len(linhas))
            for r in c[(c.horizonte_anos == h) & (c.perda == perda)].itertuples():
                linhas.append([rotulos.CENARIOS[r.cenario], inteiro(h), rotulos.PERDA[perda], mi(r.perda_esperada), mi(r.var_999), mi(r.capital_999), num(r.razao_var_999),
                               num(r.razao_capital_999), num(r.percentil_da_esperada)])
    h = b.principal["horizonte_anos"]
    figs = [figura(f"{pasta_fig}/dist_{p}_{a}.pdf", f"Distribuição da perda {rotulos.PERDA[p].lower()} em {a} ano{'s' if a > 1 else ''}, rodada estocástica e ICAAP estresse",
                   largura=r"0.78\textwidth") for a in (1, h) for p in ("economica", "contabil")]
    return "\n\n".join([
        r"\section{Cenários determinísticos}",
        "O ICAAP base e o estresse impõem uma única trajetória macro, com o regime fixado em normal e em crise, e deixam variar os fatores setoriais e o risco de cada nome. Os quatro cenários "
        "climáticos do NGFS somam um choque por seção CNAE às trajetórias estocásticas. Esta seção usa 4.000 cenários, e por isso a linha estocástica difere ligeiramente da rodada principal. "
        "Nas figuras, a densidade estocástica é a da rodada principal e a área sombreada marca as perdas além do seu VaR.",
        textos.cenarios(b), *figs,
        tabela(["Cenário", "Anos", "Perda", "Esperada", "VaR 99,9\\%", "Capital", "VaR/est.", "Capital/est.", "Percentil"], linhas, "Cenários determinísticos contra o estocástico, carteira constante",
               "lrlrrrrrr", nota=nota_unidade() + " O percentil é o da perda esperada do cenário na distribuição estocástica.", tamanho="scriptsize", separadores=sep, sep="3pt")])


def visao(b: Banco) -> str:
    v = b.csv("visoes_exemplo")
    linhas = [[r.visao.capitalize(), inteiro(r.horizonte_anos), rotulos.PERDA[r.perda], num(100 * r.pd_media) + "\\%", mi(r.perda_esperada), mi(r.var_999), mi(r.capital_999), num(r.razao_capital_999)]
              for r in v.sort_values(["horizonte_anos", "perda", "visao"], ascending=[True, False, False]).itertuples()]
    return "\n\n".join([r"\section{Visão interna e visão de mercado}", textos.visoes(b),
                        tabela(["Visão", "Anos", "Perda", "PD média", "Esperada", "VaR 99,9\\%", "Capital", "Capital/mercado"], linhas,
                               "Visão de mercado e visão interna de exemplo", "lrlrrrrr", nota=nota_unidade() + " A escala interna é de exemplo.", separadores={2, 4, 6})])


# ------------------------------------------------------------------ 8. sensibilidades
def sensibilidades(b: Banco, pasta_fig: str) -> str:
    t = b.csv("tornado")
    t = t[t.perda == "economica"]
    t = t.loc[t.dif_capital.abs().sort_values(ascending=False).index]
    t = pd.concat([t[t.premissa != rotulos.DESCARTADA], t[t.premissa == rotulos.DESCARTADA]])
    linhas = [[esc(rotulos.premissa(r.premissa, r.valor)), mi(r.capital), mi(r.dif_capital), mi(r.ep_dif_capital), num(r.dif_capital_pct)] for r in t.itertuples()]
    return "\n\n".join([
        r"\section{Sensibilidades e risco de modelo}",
        f"Cada premissa vai aos extremos da faixa registrada, uma por vez, no capital econômico de um ano da carteira constante. A bateria usa 4.000 cenários e o capital de referência é de "
        f"{formato.reais(t.capital_padrao.iloc[0])}.",
        textos.sensibilidades(b),
        figura(f"{pasta_fig}/tornado.pdf", "Quinze maiores sensibilidades do capital econômico de um ano"),
        tabela(["Premissa", "Capital", "Variação", "Erro-padrão", "Variação, \\%"], linhas, "Sensibilidades do capital econômico de 99,9\\%, um ano",
               r">{\raggedright\arraybackslash}p{7.4cm}rrrr", nota=nota_unidade() + " O erro-padrão é o da diferença pareada. A variante descartada, na última linha, inflava a correlação residual pela cobertura do teste condicional. "
               "Ela nasceu de uma leitura errada do sinal desse teste, em que os satélites superestimaram a PD em 2015-16, e não entra na análise.", longa=True,
               separadores={len(linhas) - 1})])


# ------------------------------------------------------------------ 9. validação
def _creditlens(b: Banco, todos: list[Banco]) -> str:
    dono = next((x for x in [b, *todos] if x.tem("creditlens_base.csv")), None)
    if dono is None:
        return "A reprodução do CreditLens não foi rodada para esta data-base."
    linhas, sep = [], set()
    onde = "da própria instituição" if dono.cnpj == b.cnpj else f"da {dono.nome}"
    for arq in ("creditlens_sintetica", "creditlens_base"):
        t = dono.csv(arq)
        for (cart, modo), g in t[t.medida.isin(["perda esperada", "VaR 0.99", "VaR 0.999"])].groupby(["carteira", "modo_prismo"], sort=False):
            sep.add(len(linhas))
            nome = cart.capitalize() if cart.startswith("sint") else "Base hipotética"
            for r in g.itertuples():
                med = {"perda esperada": "Perda esperada", "VaR 0.99": "VaR 99\\%", "VaR 0.999": "VaR 99,9\\%"}[r.medida]
                linhas.append([nome, modo, med] + ([] if formato.normalizado() else [mi(r.creditlens), mi(r.prismo)]) + [num(100 * r.diferenca)])
    texto = ("Em modo degenerado, com um período, sem macro nem regimes, LGD e exposição fixas e as correlações de ativo do próprio CreditLens, o núcleo do PRISMO reproduz um modelo gaussiano de dois "
             f"níveis desenvolvido de forma independente. O teste usa duas carteiras sintéticas e a base hipotética {onde}.")
    n = formato.normalizado()
    return texto + "\n\n" + tabela(["Carteira", "Modo", "Medida"] + ([] if n else ["CreditLens", "PRISMO"]) + ["Diferença, \\%"], linhas, "Reprodução do CreditLens",
                                   r">{\raggedright\arraybackslash}p{4.2cm}ll" + ("r" if n else "rrr"), nota="" if n else nota_unidade(), longa=True, separadores=sep)


def validacao(b: Banco, cal: Calibragem, todos: list[Banco], pasta_fig: str) -> str:
    r = b.csv("backtest_dre_resumo")
    bt = [[x.comparacao.capitalize(), x.periodo.replace("até 2024 (2.682)", "até 2024"), inteiro(x.datas), num(x.motor_pct), num(x.dre_pct), num(x.erro_medio), num(x.erro_absoluto), num(x.razao),
           num(x.correlacao)] for x in r.itertuples()]
    disc = cal["validacao_discriminacao"]
    disc = disc[(disc.escore == "EDF") & (disc.populacao == "todas com EDF")]
    edf = [[x.amostra.capitalize(), x.frequencia, inteiro(x.observacoes), inteiro(x.defaults), num(x.auc), num(x.razao_acuracia), num(x.ic_inf), num(x.ic_sup)] for x in disc.itertuples()]
    vc = cal["validacao_calibragem"]
    nivel = [[x.amostra.capitalize(), x.periodo, inteiro(x.n), inteiro(x.defaults), num(100 * x.pd_prevista), num(100 * x.taxa_observada), num(x.p_binomial)] for x in vc.itertuples()]
    tc = cal["teste_condicional_resumo"]
    cond = [[x.janela, x.pessoa, x.peso, inteiro(x.celulas), num(x.erro_medio_pp), num(x.erro_absoluto_pp), num(x.cobertura_95), num(x.erro_absoluto_ultimo_valor_pp)] for x in tc.itertuples()]
    ci = cal["correlacao_implicita_resumo"]
    corr = [[x.tipo_pessoa, num(x.rho_total), num(x.ic_inf), num(x.ic_sup), num(x.implicita_depois), num(x.celulas_dentro_depois), num(x.agregada_depois), num(x.agregada_filme)]
            for x in ci.itertuples()]
    p = b.csv("precisao_cauda_1a")
    prec = [[x.leitura, rotulos.PERDA[x.perda], x.caso.replace("sela", "ponto de sela").replace("anterior: normal", "aproximação normal"), mi(x.ep_var), mi(x.desvio_var_entre_sementes), num(x.razao_ep)]
            for x in p.itertuples()]
    testes = b.json("validacao_1a")["testes"]
    modos = b.csv("validacao_modos_1a")
    nucleo = (f"Os testes do núcleo sobre a base desta instituição cobrem a perda esperada exata contra a analítica, o caso de Vasicek com um fator, a cobertura da PD das células, a "
              f"reprodutibilidade pela semente, os limites da perda e da provisão e o modo condicional contra o exato. Passaram {inteiro(sum(t['ok'] for t in testes))} dos {inteiro(len(testes))}, "
              f"e a comparação entre os modos ficou dentro da tolerância em {inteiro(modos.ok.sum())} das {inteiro(len(modos))} medidas.")
    return "\n\n".join([
        r"\section{Validação}", r"\subsection{Testes do núcleo}", nucleo,
        r"\subsection{Reprodução do CreditLens}", _creditlens(b, todos),
        r"\subsection{Backtest contra a despesa de provisão}", textos.backtest(b),
        figura(f"{pasta_fig}/backtest.pdf", "Perda contábil de um ano do motor e despesa de provisão publicada, em \\% da carteira"),
        tabela(["Comparação", "Período", "Datas", "Motor", "Publicado", "Erro médio", "Erro abs.", "Razão", "Correl."], bt, "Backtest contra a despesa de provisão, em \\% da carteira",
               "llrrrrrrr", tamanho="scriptsize", sep="3pt", separadores={3}, nota="Comparação com os quatro trimestres seguintes ou anteriores. Erros em pontos percentuais."),
        r"\subsection{EDF fora da amostra}",
        "A amostra estrita contém só os eventos fora da estimação do mapa entre distância ao default e EDF. Tem poucos defaults, e o poder do teste é baixo. A amostra completa não é "
        "fora da amostra.",
        textos.edf_nivel(vc),
        tabela(["Amostra", "Frequência", "Obs.", "Defaults", "AUC", "Acurácia", "IC inf.", "IC sup."], edf, "Discriminação da EDF no horizonte de um ano", "llrrrrrr"),
        tabela(["Amostra", "Período", "Companhias-ano", "Defaults", "PD prevista, \\%", "Observada, \\%", "p binomial"], nivel, "Nível da EDF pela escala", "llrrrrr", separadores={4}),
        r"\subsection{Teste condicional dos satélites}",
        "Os satélites são reestimados até o fim de 2014 e de 2019 e projetam, com o macro realizado, os dois anos seguintes. Em 2015-2016 superestimam a PD, e por isso a elasticidade macro "
        "encolhida figura entre as sensibilidades. A coluna Último valor é o erro absoluto de repetir a última PD observada no treino, o passeio aleatório.",
        tabela(["Janela", "Pessoa", "Peso", "Células", "Erro médio", "Erro abs.", "Cobertura", "Último valor"], cond, "Teste condicional, erros em pontos percentuais da PD anual", "lllrrrrr",
               separadores={4, 8}),
        r"\subsection{Correlação implícita e filme}",
        "A correlação de ativos implícita na taxa de default simulada no primeiro ano é comparada com a estimada nas séries históricas de inadimplência, chamada aqui de filme.",
        tabela(["Pessoa", "Filme", "IC inf.", "IC sup.", "Implícita", "Células no IC", "Agregada", "Agregada, filme"], corr, "Correlação implícita no motor contra o filme", "lrrrrrrr"),
        r"\subsection{Precisão da cauda}", textos.precisao(b),
        tabela(["Leitura", "Perda", "Método", "EP do VaR", "Desvio entre sementes", "Razão do EP"], prec, "Erro-padrão do VaR de 99,9\\% em um ano, com e sem inclinação", "lllrrr",
               nota=nota_unidade(), tamanho="scriptsize", separadores={3, 6, 9})])


# ------------------------------------------------------------------ apêndice
def apendice(b: Banco) -> str:
    out = [r"\appendix", r"\begin{landscape}", r"\section{Tabelas completas por rodada}",
           nota_unidade() + " O intervalo de 95\\% e o erro-padrão do VaR vêm de reamostragem dos cenários com os pesos da amostragem por importância."]
    for k in RODADAS:
        m = b.medidas[k]
        m = m.sort_values(["perda", "nivel", "horizonte_anos"], ascending=[False, True, True])
        linhas, sep = [], set()
        for i, r in enumerate(m.itertuples()):
            if i and r.horizonte_anos == 1:
                sep.add(i)
            linhas.append([rotulos.PERDA[r.perda], num(100 * r.nivel), inteiro(r.horizonte_anos), mi(r.perda_esperada), mi(r.var), mi(r.var_ic_inf), mi(r.var_ic_sup), mi(r.ep_var), mi(r.es),
                           mi(r.capital), mi(r.perda_esperada_anual), mi(r.var_anual)] + ([] if formato.normalizado() else [num(r.capital_pct_pr)]))
        out.append(tabela(["Perda", "Nível", "Anos", "Esperada", "VaR", "IC inf.", "IC sup.", "EP", "ES", "Capital", "Esp./ano", "VaR/ano"] + ([] if formato.normalizado() else ["Cap. \\% PR"]), linhas, TITULO_RODADA[k],
                          "lrr" + "r" * (9 if formato.normalizado() else 10), tamanho="scriptsize", sep="3pt", longa=True, separadores=sep))
        c = b.csv(f"contabil_{RODADAS[k]}")
        out.append(tabela(["Cenários", "Ano", "Despesa de provisão", "Baixas", "Perda contábil"], [[str(r.cenarios).replace("%", "\\%").capitalize(), inteiro(r.ano), mi(r.despesa_provisao), mi(r.baixas), mi(r.contabil)]
                          for r in c.itertuples()], f"{TITULO_RODADA[k]}, perda contábil por ano (fluxo)", "lrrrr", tamanho="scriptsize", separadores={b.principal['horizonte_anos']}))
    out.append(r"\end{landscape}")
    return "\n\n".join(out)


def montar(b: Banco, cal: Calibragem, todos: list[Banco]) -> str:
    fig = "figuras"
    corpo = [latex.capa("Risco de crédito da carteira", b.nome if b.anonimo else f"{b.nome} (CNPJ raiz {b.cnpj})", _data(b.data_base), latex.AVISO, "Valores normalizados" if formato.normalizado() else None),
             r"\tableofcontents", r"\clearpage",
             sumario(b), r"\clearpage",
             carteira(b, cal), r"\clearpage",
             resultados(b), r"\clearpage",
             cauda(b, fig), r"\clearpage",
             narrados(b, fig), r"\clearpage",
             deterministicos(b, fig), r"\clearpage",
             visao(b),
             sensibilidades(b, fig), r"\clearpage",
             validacao(b, cal, todos, fig), r"\clearpage",
             premissas.secao(b, cal, fig, todos), r"\clearpage",
             apendice(b)]
    return latex.documento("article", f"PRISMO, {b.nome}", b.nome, "\n\n".join(corpo))


def gerar(b: Banco, cal: Calibragem, todos: list[Banco], trabalho: Path, destino: Path, normalizar: bool = False) -> Path:
    nome = b.arquivo + ("_normalizado" if normalizar else "")
    pasta = trabalho / nome
    with formato.unidade(b.saldo if normalizar else None):
        figuras.do_banco(b, cal, pasta / "figuras")
        return latex.compilar(montar(b, cal, todos), pasta, nome, destino)
