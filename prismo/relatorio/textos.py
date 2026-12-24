"""Modelos de frase do relatório por instituição. Toda afirmação comparativa é decidida pelos números que a acompanham."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from prismo.relatorio import formato, rotulos
from prismo.relatorio.dados import Banco, csv
from prismo.relatorio.formato import esc, inteiro, lista, num, pct, reais

ORDINAL = {1: "primeiro", 2: "segundo", 3: "terceiro", 4: "quarto", 5: "quinto"}


def vezes(a: float, b: float) -> str:
    return num(a / b)


def com_crise(n: float) -> str:
    return f"com {meses(n)} em crise" if n else "sem meses em crise"


def um_regime(r: str) -> str:
    return "regime normal" if r == "normal" else f"regime de {r}"


def meses(x: float) -> str:
    n = inteiro(x) if float(x).is_integer() else num(x)
    return f"{n} {'mês' if x == 1 else 'meses'}"


def maior_menor(a: float, b: float, maior: str = "acima", menor: str = "abaixo") -> str:
    return maior if a >= b else menor


# ------------------------------------------------------------------ sumário executivo
def abertura(b: Banco) -> str:
    e, c = b.m(1, "economica"), b.m(1, "contabil")
    soma = ("A carteira hipotética, tomada como índice 100, tem " if formato.normalizado() else f"A carteira hipotética soma {reais(b.saldo)} em ") + f"{inteiro(b.principal['operacoes'])} operações. "
    pr = "" if formato.normalizado() else f", ou {pct(e.capital_pct_pr)} do patrimônio de referência"
    return (soma + "No horizonte de um ano, partindo do estado da economia na data-base, "
            f"a perda econômica esperada é de {reais(e.perda_esperada)} e o capital econômico a 99,9\\% chega a {reais(e.capital)}{pr}. "
            f"A perda contábil esperada é de {reais(c.perda_esperada)}, com capital de {reais(c.capital)}.")


def duas_leituras(b: Banco) -> str:
    frases = []
    h = b.principal["horizonte_anos"]
    a, i = b.m(1, "economica").capital, b.m(1, "economica", leitura="incondicional").capital
    frases.append("A leitura condicional parte do estado corrente da economia e a incondicional sorteia esse estado da distribuição estacionária. Em um ano, a incondicional exige "
                  f"capital econômico de {reais(i)}, {maior_menor(i, a)} dos {reais(a)} da condicional.")
    a5, i5 = b.m(h, "economica").capital, b.m(h, "economica", leitura="incondicional").capital
    frases.append(f"Em {h} anos a razão entre a incondicional e a condicional passa de {vezes(i, a)} para {vezes(i5, a5)}, e o ponto de partida "
                  + ("perde peso com o alongamento do horizonte." if abs(i5 / a5 - 1) < abs(i / a - 1) else "continua a pesar no horizonte longo."))
    return " ".join(frases)


def _contra(motor: float, filme: float, asrf: float) -> str:
    if (motor >= filme) == (motor >= asrf):
        return f"{maior_menor(motor, asrf)} das duas referências"
    return f"{maior_menor(motor, filme)} do Vasicek-filme e {maior_menor(motor, asrf)} do ASRF"


def comparacao_reguas(b: Banco) -> str:
    t = b.csv("asrf").set_index("tipo_pessoa")
    a = t.loc["Total"]
    frases = [f"Na régua de um ano em percentual da exposição, o PRISMO condicional registra {pct(a.motor_pct)} na carteira inteira, o Vasicek com a correlação estimada nas séries de inadimplência "
              f"(Vasicek-filme) {pct(a.vasicek_filme_pct)} e a fórmula ASRF de Basileia {pct(a.asrf_pct)}.",
              f"No total o motor fica {_contra(a.motor_pct, a.vasicek_filme_pct, a.asrf_pct)}."]
    for k, onde in (("PF", "Nas pessoas físicas"), ("PJ", "Nas pessoas jurídicas")):
        r = t.loc[k]
        frases.append(f"{onde}, o motor registra {pct(r.motor_pct)} e fica {_contra(r.motor_pct, r.vasicek_filme_pct, r.asrf_pct)}, que marcam {pct(r.vasicek_filme_pct)} e {pct(r.asrf_pct)}.")
    frases.append("Nas linhas por tipo de pessoa o motor roda cada carteira sozinha. A diversificação entre pessoas físicas e jurídicas só aparece na carteira inteira, e as duas referências, "
                  "que são aditivas, não a capturam.")
    return " ".join(frases)


def _fontes(b: Banco) -> pd.Series:
    f = b.csv("fontes_1a")
    return f[f.perda == "economica"].set_index("fonte").pct_capital


def _tornado(b: Banco) -> pd.DataFrame:
    t = b.csv("tornado")
    t = t[(t.perda == "economica") & (t.premissa != rotulos.DESCARTADA)]
    return t.loc[t.dif_capital.abs().sort_values(ascending=False).index]


def achados(b: Banco) -> str:
    f = _fontes(b)
    nomes = {"Fatores setoriais": "os fatores setoriais", "LGD estocástica": "a LGD estocástica", "Macro e regimes": "o macro e os regimes", "Migração (só econômica)": "a migração",
             "Grupos econômicos": "os grupos econômicos"}
    o = f[list(nomes)].sort_values(ascending=False)
    e = b.csv("euler_1a")
    e = e[e.perda == "economica"]
    pessoa = e[e.recorte == "tipo_pessoa"].sort_values("pct_es", ascending=False).iloc[0]
    mod = e[e.recorte == "modalidade"].sort_values("pct_es", ascending=False).iloc[0]
    itens = [
        f"\\textbf{{Origem do capital.}} {nomes[o.index[0]].capitalize()} respondem por {pct(o.iloc[0])} do capital econômico de um ano e {nomes[o.index[1]]} por {pct(o.iloc[1])}. "
        f"Desligar o macro e os regimes altera o capital em {pct(f['Macro e regimes'])}.",
        f"\\textbf{{Concentração da cauda.}} {'Pessoas físicas' if pessoa.categoria == 'PF' else 'Pessoas jurídicas'} concentram {pct(pessoa.pct_es)} do ES de 99,9\\% com {pct(pessoa.pct_saldo)} do saldo. "
        f"A modalidade de maior contribuição é {esc(rotulos.categoria('modalidade', mod.categoria))}, com {pct(mod.pct_es)} do ES e {pct(mod.pct_saldo)} do saldo.",
        f"\\textbf{{Risco de modelo.}} {_risco_de_modelo(_tornado(b))}"]
    return "\n".join([r"\begin{itemize}", *[r"\item " + i for i in itens], r"\end{itemize}"])


def _minuscula(s: str) -> str:
    return s if s[:3] in ("LGD", "CCF", "PD ") else s[0].lower() + s[1:]


def _nome(x: pd.Series) -> str:
    return _minuscula(rotulos.premissa(x.premissa, x.valor))


def _de_correlacao(t: pd.DataFrame) -> pd.Series:
    return t.premissa.str.startswith("Correlação") & ~t.premissa.str.contains("intragrupo")


def _risco_de_modelo(t: pd.DataFrame) -> str:
    """O que domina o risco de modelo e as duas maiores variações do capital, pelo ranking de `_tornado`."""
    corr = _de_correlacao(t)
    a, b = t.iloc[0], t.iloc[1]
    if not corr.iloc[0]:
        abre = f"A premissa que domina o risco de modelo é {_nome(a)}. "
    elif corr.iloc[1]:
        abre = "As premissas de correlação dominam o risco de modelo. "
    else:
        abre = f"As premissas de correlação estão entre as que mais pesam no risco de modelo, com {int(corr.iloc[:4].sum())} das quatro primeiras posições. "
    return abre + f"As duas maiores variações do capital vêm de {_nome(a)} ({pct(a.dif_capital_pct)}) e de {_nome(b)} ({pct(b.dif_capital_pct)})."


# ------------------------------------------------------------------ resultados
def margem_e_negativa(b: Banco) -> str:
    out = ["As perdas não descontam margem financeira. Nem a econômica nem a contábil abatem juros, spread ou receita de tarifas, e a comparação com o capital deve ser lida como perda bruta de crédito. "
           "A coluna anualizada divide a perda acumulada pelo número de anos."]
    neg = []
    for (ev, lei), t in b.medidas.items():
        x = t[(t.perda == "economica") & (t.perda_esperada < 0)]
        if len(x):
            neg.append(f"carteira {'constante' if ev == 'constante' else 'em runoff'} na leitura {lei} ({lista([str(h) for h in sorted(x.horizonte_anos.unique())])} "
                       f"ano{'s' if x.horizonte_anos.max() > 1 else ''})")
    if neg:
        e = b.info["runoff", "incondicional"]["estoque_inadimplido"]
        out.append(f"A perda econômica esperada é negativa na {lista(neg)}. A provisão existente sobre as operações em estágio 3, de {reais(e['provisao'])}, supera a perda econômica estimada delas. "
                   "A perda é medida contra o valor contábil líquido, de modo que o excesso de provisão entra como ganho e, sem reposição da carteira ou em estado inicial mais benigno, "
                   "ultrapassa a perda esperada das operações vivas.")
    else:
        out.append("A perda econômica esperada é positiva em todas as rodadas e horizontes.")
    return "\n\n".join(out)


def estoque(b: Banco) -> str:
    e = b.principal["estoque_inadimplido"]
    return (f"Na data-base há {reais(e['saldo'])} em estágio 3, com provisão de {reais(e['provisao'])}. A perda econômica estimada desse estoque é de {reais(e['perda_economica'])}, "
            f"{maior_menor(e['provisao'], e['perda_economica'], 'inferior', 'superior')} à provisão. A provisão dos estágios 1 e 2, de {reais(b.principal['provisao_existente_estagios_1_2'])}, "
            "não é abatida das perdas.")


# ------------------------------------------------------------------ cauda
def _cauda(b: Banco, anos: int, nome: str) -> pd.Series:
    c = b.cauda
    c = c[(c.tipo == "economica") & (c.horizonte_anos == anos) & (c.cenario == nome)]
    return c[["selic_real", "desemprego", "atividade", "spread", "meses_em_crise", "fator_PF", "fator_PJ"]].mean()


def cauda_um_e_cinco(b: Banco) -> str:
    h = b.principal["horizonte_anos"]
    f = _fontes(b)
    a1, t1, a5, t5 = _cauda(b, 1, "média da cauda"), _cauda(b, 1, "média de todos"), _cauda(b, h, "média da cauda"), _cauda(b, h, "média de todos")
    quase = abs(a1.selic_real - t1.selic_real) < 1 and abs(a1.desemprego - t1.desemprego) < 1
    p1 = (f"Em um ano, a cauda nasce sobretudo dos fatores setoriais e da LGD, que juntos respondem por {pct(f['Fatores setoriais'] + f['LGD estocástica'])} do capital quando desligados um a um. "
          f"Na média dos cenários da cauda o fator de pessoas físicas fica em {num(a1.fator_PF)} desvios-padrão e o de pessoas jurídicas em {num(a1.fator_PJ)}, contra valores próximos de zero no conjunto. "
          f"A trajetória macro dessa cauda é {'quase normal' if quase else 'mais adversa que a média'}, com Selic real de {pct(a1.selic_real)} (conjunto, {pct(t1.selic_real)}), "
          f"desemprego de {pct(a1.desemprego)} (conjunto, {pct(t1.desemprego)}) e atividade em {pct(a1.atividade)} (conjunto, {pct(t1.atividade)}).")
    p5 = (f"Em {h} anos a trajetória macro passa a pesar. A Selic real média da cauda é de {pct(a5.selic_real)}, diante de {pct(t5.selic_real)} no conjunto, e os meses em regime de crise por ano "
          f"são {num(a5.meses_em_crise)} contra {num(t5.meses_em_crise)}. Juros reais altos por vários anos reduzem o valor presente das recuperações e elevam a PD das células mais sensíveis. "
          f"Os fatores setoriais da cauda, {num(a5.fator_PF)} para pessoas físicas e {num(a5.fator_PJ)} para jurídicas por ano, ficam mais próximos de zero que em um ano, "
          "pela diversificação entre os anos.")
    p5 += " A afirmação vale para a média da cauda, e um cenário individual pode ser dominado pelos fatores setoriais."
    c = b.cauda[(b.cauda.tipo == "economica") & (b.cauda.horizonte_anos == h)]
    for k in (1, 2, 3):
        s = c[c.cenario == f"E{k}"]
        if s.selic_real.mean() < t5.selic_real and min(s.fator_PF.mean(), s.fator_PJ.mean()) < a5.fator_PF:
            p5 += (f" É o caso do cenário {k} de maior peso, com Selic real média de {pct(s.selic_real.mean())}, abaixo da do conjunto, e fatores setoriais de {num(s.fator_PF.mean())} "
                   f"nas pessoas físicas e {num(s.fator_PJ.mean())} nas jurídicas.")
            break
    return p1 + "\n\n" + p5


def reposicoes(b: Banco) -> str:
    e = b.csv("euler_1a")
    r = e[(e.perda == "economica") & (e.categoria == "Reposições da carteira constante")].iloc[0]
    return (f"Na perda econômica, as operações de reposição da carteira constante respondem por {pct(r.pct_es)} do ES de 99,9\\% e por {pct(r.pct_capital)} do capital alocado. "
            "Na carteira constante, portanto, a cauda vem em boa parte das operações concedidas durante a piora.")


def _serie(valores, casas_pct: bool = True) -> tuple[str, str, int, int]:
    v = np.asarray(valores, float)
    return pct(v[0]) if casas_pct else num(v[0]), pct(v[-1]) if casas_pct else num(v[-1]), int(v.argmin()), int(v.argmax())


def narrativa(b: Banco, anos: int, k: int) -> str:
    """Parágrafo do k-ésimo cenário de maior peso no ES. O relatório narra três; o app, qualquer um dos gravados."""
    c = b.cauda
    c = c[(c.tipo == "economica") & (c.horizonte_anos == anos)]
    s = c[c.cenario == f"E{k}"].sort_values("ano")
    r = s.iloc[0]
    pe = b.m(anos, "economica").perda_esperada
    cabeca = f"\\textbf{{Cenário {k} de {anos} ano{'s' if anos > 1 else ''}.}} "
    perda = [f"Com perda de {reais(r.perda)}, {vezes(r.perda, pe)} vezes a esperada, este é o cenário de maior peso no ES.",
             f"O segundo cenário em peso produz {reais(r.perda)} de perda, ou {vezes(r.perda, pe)} vezes a perda esperada.",
             f"No terceiro, a carteira perde {reais(r.perda)}, um múltiplo de {vezes(r.perda, pe)} sobre o valor esperado."][k - 1] if k <= 3 else (
                 f"O cenário na posição {k} de peso produz {reais(r.perda)} de perda, ou {vezes(r.perda, pe)} vezes a perda esperada.")
    modelo = (k - 1) % 3
    perda += f" A probabilidade de uma perda igual ou maior é de {pct(r.prob_excedencia_pct)}."
    if anos == 1:
        corpo = [(f"O regime predominante é {'o normal' if r.regime == 'normal' else 'o de ' + r.regime}, {com_crise(r.meses_em_crise)}. O desemprego médio fica em {pct(r.desemprego)}, a atividade varia {pct(r.atividade)}, "
                  f"a Selic real é de {pct(r.selic_real)}, o câmbio varia {pct(r.cambio)}, os imóveis reais {pct(r.imoveis)} e o spread fica em {num(r.spread)} pontos percentuais. "
                  f"Os fatores setoriais estão em {num(r.fator_PF)} desvios-padrão nas pessoas físicas e {num(r.fator_PJ)} nas jurídicas."),
                 (f"A economia passa o ano em {um_regime(r.regime)} ({com_crise(r.meses_em_crise)}), com atividade de {pct(r.atividade)} e desemprego de {pct(r.desemprego)}. "
                  f"Juros reais de {pct(r.selic_real)} convivem com câmbio em {pct(r.cambio)}, imóveis em {pct(r.imoveis)} e spread de {num(r.spread)} pontos percentuais. "
                  f"O choque setorial soma {num(r.fator_PF)} desvios-padrão nas famílias e {num(r.fator_PJ)} nas empresas."),
                 (f"Os fatores setoriais, de {num(r.fator_PF)} (pessoa física) e {num(r.fator_PJ)} (pessoa jurídica) desvios-padrão, acompanham um ano de {um_regime(r.regime)}, "
                  f"{com_crise(r.meses_em_crise)}. Selic real de {pct(r.selic_real)}, desemprego de {pct(r.desemprego)}, atividade de {pct(r.atividade)}, "
                  f"câmbio de {pct(r.cambio)}, imóveis de {pct(r.imoveis)} e spread de {num(r.spread)} pontos percentuais completam o quadro.")][modelo]
        return cabeca + perda + " " + corpo
    regs = lista([f"{x.regime} no {ORDINAL[x.ano]} ano" for x in s.itertuples()])
    d0, d1, _, dx = _serie(s.desemprego)
    a0, a1, an, _ = _serie(s.atividade)
    j0, j1, _, jx = _serie(s.selic_real)
    c0, c1, _, cx = _serie(s.cambio)
    i0, i1, inn, _ = _serie(s.imoveis)
    sp0, sp1, spn, spx = _serie(s.spread, False)
    fpf, fpj = s.fator_PF.to_numpy(), s.fator_PJ.to_numpy()
    ano = lambda i: f"no {ORDINAL[i + 1]} ano"  # noqa: E731
    total = s.meses_em_crise.sum()
    frases = [
        [(f"O regime predominante é {regs}, com {meses(total)} em crise ao todo." if total else f"O regime predominante é {regs}, sem nenhum mês de crise."),
         (f"O desemprego sai de {d0} e chega ao máximo, {d1}, no último ano." if d1 == pct(s.desemprego.max()) else f"O desemprego sai de {d0}, chega a {d1} no último ano e tem máximo de {pct(s.desemprego.max())} {ano(dx)}."),
         (f"A atividade começa em {a0} e termina no pior resultado, {a1}." if a1 == pct(s.atividade.min()) else f"A atividade começa em {a0}, termina em {a1} e tem seu pior resultado, {pct(s.atividade.min())}, {ano(an)}."),
         (f"A Selic real vai de {j0} ao pico de {j1} no último ano." if j1 == pct(s.selic_real.max()) else f"A Selic real vai de {j0} a {j1}, com pico de {pct(s.selic_real.max())} {ano(jx)}."),
         f"O câmbio varia {c0} no primeiro ano e {c1} no último, e os imóveis reais passam de {i0} a {i1}.",
         f"O spread parte de {sp0} e encerra em {sp1} pontos percentuais.",
         f"Os fatores setoriais têm média de {num(fpf.mean())} nas pessoas físicas e {num(fpj.mean())} nas jurídicas."],
        [(f"São {meses(total)} de crise, na sequência de regimes {regs}." if total else f"Nenhum mês é de crise, na sequência de regimes {regs}."),
         (f"Os juros reais partem de {j0} e atingem o máximo, {j1}, no último ano." if j1 == pct(s.selic_real.max()) else f"Os juros reais são de {j0} no início, atingem {pct(s.selic_real.max())} {ano(jx)} e fecham em {j1}."),
         f"No mercado de trabalho, o desemprego percorre o intervalo de {pct(s.desemprego.min())} a {pct(s.desemprego.max())} e a atividade tem mínimo de {pct(s.atividade.min())} {ano(an)}.",
         f"O câmbio tem sua maior variação, {pct(s.cambio.max())}, {ano(cx)}, e o menor resultado dos imóveis reais é de {pct(s.imoveis.min())} {ano(inn)}.",
         f"O spread oscila entre {num(s.spread.min())} e {num(s.spread.max())} pontos percentuais.",
         f"Ao longo do período, o choque setorial médio é de {num(fpf.mean())} desvios-padrão nas famílias e {num(fpj.mean())} nas empresas."],
        [f"A trajetória alterna os regimes {regs}.",
         ((f"A atividade encerra no mínimo, {a1}" if a1 == pct(s.atividade.min()) else f"A atividade tem mínimo de {pct(s.atividade.min())} {ano(an)} e encerra em {a1}") + f", enquanto o desemprego passa de {d0} a {d1}."),
         f"A Selic real média é de {pct(s.selic_real.mean())}, com máximo de {pct(s.selic_real.max())} {ano(jx)}.",
         f"O câmbio acumula variações anuais entre {pct(s.cambio.min())} e {pct(s.cambio.max())}, os imóveis reais entre {pct(s.imoveis.min())} e {pct(s.imoveis.max())} "
         f"e o spread fica entre {num(s.spread.min())} e {num(s.spread.max())} pontos percentuais.",
         ((f"Há {meses(total)} em crise" if total else "Não há meses em crise") + f", e os fatores setoriais têm média de {num(fpf.mean())} (pessoa física) e {num(fpj.mean())} (pessoa jurídica).")]][modelo]
    return cabeca + perda + " " + " ".join(frases)


def narrativa_crise(b: Banco, anos: int) -> str:
    """Cenário de maior peso no ES entre os da cauda com pelo menos 12 meses em crise."""
    info = json.loads((b.insumos / "cauda_crise.json").read_text(encoding="utf-8"))[str(anos)]
    titulo = f"\\textbf{{Cenário de crise de {anos} ano{'s' if anos > 1 else ''}.}} "
    if not info["com_crise"]:
        return titulo + "Nenhum cenário da cauda tem 12 meses ou mais em crise neste horizonte."
    s = csv(b.insumos / "cauda_crise.csv")
    s = s[s.horizonte_anos == anos].sort_values("ano")
    r, pe = s.iloc[0], b.m(anos, "economica").perda_esperada
    abre = (f"Entre os {inteiro(info['na_cauda'])} cenários da cauda, {inteiro(info['com_crise'])} têm pelo menos 12 meses em crise. O de maior peso entre eles ocupa a posição {inteiro(info['posicao'])} na ordem de peso no ES, "
            f"com perda de {reais(r.perda)}, {vezes(r.perda, pe)} vezes a esperada. ")
    if info["posicao"] <= 3:
        return titulo + abre + f"Trata-se do cenário {info['posicao']} de maior peso, descrito acima, com {meses(s.meses_em_crise.sum())} em crise."
    if anos == 1:
        return titulo + abre + (f"O ano inteiro transcorre em crise. O desemprego médio é de {pct(r.desemprego)}, a atividade varia {pct(r.atividade)}, a Selic real é de {pct(r.selic_real)}, "
                                f"o câmbio varia {pct(r.cambio)}, os imóveis reais {pct(r.imoveis)} e o spread fica em {num(r.spread)} pontos percentuais. Os fatores setoriais estão em "
                                f"{num(r.fator_PF)} desvios-padrão nas pessoas físicas e {num(r.fator_PJ)} nas jurídicas.")
    regs = lista([f"{x.regime} no {ORDINAL[x.ano]} ano" for x in s.itertuples()])
    return titulo + abre + (f"São {meses(s.meses_em_crise.sum())} em crise, na sequência de regimes {regs}. O desemprego vai de {pct(s.desemprego.iloc[0])} a {pct(s.desemprego.iloc[-1])}, "
                            f"a atividade tem mínimo de {pct(s.atividade.min())}, a Selic real média é de {pct(s.selic_real.mean())}, o câmbio varia entre {pct(s.cambio.min())} e {pct(s.cambio.max())}, "
                            f"os imóveis reais entre {pct(s.imoveis.min())} e {pct(s.imoveis.max())} e o spread entre {num(s.spread.min())} e {num(s.spread.max())} pontos percentuais. "
                            f"Os fatores setoriais têm média de {num(s.fator_PF.mean())} nas pessoas físicas e {num(s.fator_PJ.mean())} nas jurídicas.")


# ------------------------------------------------------------------ cenários, visão, sensibilidades
def cenarios(b: Banco) -> str:
    c = b.csv("cenarios")
    g = lambda nome, h, p: c[(c.cenario == nome) & (c.horizonte_anos == h) & (c.perda == p)].iloc[0]  # noqa: E731
    h = b.principal["horizonte_anos"]
    e1, k1, e5 = g("icaap_estresse", 1, "economica"), g("icaap_estresse", 1, "contabil"), g("icaap_estresse", h, "economica")
    ngfs = c[c.cenario.str.startswith("ngfs") & (c.horizonte_anos == 1) & (c.perda == "economica")].sort_values("capital_999", ascending=False)
    return (f"A perda econômica esperada do ICAAP estresse em um ano ocupa o percentil {num(e1.percentil_da_esperada)} da distribuição do PRISMO, e a contábil, o percentil {num(k1.percentil_da_esperada)}. "
            f"Em {h} anos o percentil da econômica é {num(e5.percentil_da_esperada)}. Um cenário determinístico de estresse, aplicado como trajetória macro única, corresponde assim a um ponto "
            f"{'ainda central' if e1.percentil_da_esperada < 90 else 'da cauda'} da distribuição estocástica, muito distante do quantil de 99,9\\%. O VaR do cenário estressado reflete somente a variação dos fatores "
            f"setoriais e do risco de cada nome. Entre os cenários NGFS, o de maior capital em um ano é o {esc(rotulos.CENARIOS[ngfs.iloc[0].cenario])}, "
            f"com {num(ngfs.iloc[0].razao_capital_999)} vezes o estocástico, e o de menor é o {esc(rotulos.CENARIOS[ngfs.iloc[-1].cenario])}, com {num(ngfs.iloc[-1].razao_capital_999)} vezes. "
            "Os choques NGFS atingem apenas a pessoa jurídica.")


def visoes(b: Banco) -> str:
    v = b.csv("visoes_exemplo")
    g = lambda nome, p: v[(v.visao == nome) & (v.horizonte_anos == 1) & (v.perda == p)].iloc[0]  # noqa: E731
    i, m, ic, mc = g("interna", "economica"), g("mercado", "economica"), g("interna", "contabil"), g("mercado", "contabil")
    return ("A escala interna desta seção é \\textbf{de exemplo} e não corresponde a nenhuma escala da instituição. Cada operação recebeu o nível mais próximo da sua PD do PRISMO, e a PD de cada nível "
            "é a média do PRISMO reduzida em 20\\%. O exercício mostra quanto um viés otimista de um modelo interno deslocaria as medidas, com macro e fatores residuais idênticos nas duas visões.\n\n"
            f"Em um ano, a PD média passa de {pct(100 * m.pd_media)} para {pct(100 * i.pd_media)}. A perda econômica esperada vai de {reais(m.perda_esperada)} a {reais(i.perda_esperada)}, "
            f"o capital econômico cai para {num(i.razao_capital_999)} do de mercado e o contábil para {num(ic.razao_capital_999)}. O capital reage menos que a perda esperada, "
            f"cuja razão é de {num(i.perda_esperada / m.perda_esperada)}." if i.perda_esperada > 0 and m.perda_esperada > 0 else
            f"Em um ano, a PD média passa de {pct(100 * m.pd_media)} para {pct(100 * i.pd_media)} e o capital econômico vai para {num(i.razao_capital_999)} do de mercado.")


def sensibilidades(b: Banco) -> str:
    t = _tornado(b)
    corr = _de_correlacao(t)
    outro = t[~corr].iloc[0]
    c = t[corr]
    return (f"{_risco_de_modelo(t)} Entre as premissas de correlação, o intervalo vai de {pct(c.dif_capital_pct.min())} a {pct(c.dif_capital_pct.max())}. Fora delas, a maior variação é de "
            f"{pct(outro.dif_capital_pct)}, em {_nome(outro)}. A correlação residual não é observável em dados públicos com a precisão que o quantil de 99,9\\% "
            "exige, e por isso o capital deve ser lido junto com essa faixa. Cada premissa varia sozinha, e as correlações residuais não são recalibradas a cada variação.")


# ------------------------------------------------------------------ validação
def backtest(b: Banco) -> str:
    r = b.csv("backtest_dre_resumo")
    g = lambda comp, per: r[(r.comparacao == comp) & r.periodo.str.startswith(per)].iloc[0]  # noqa: E731
    tudo, ate, dep = g("seguintes", "toda"), g("seguintes", "até"), g("seguintes", "2025")
    txt = (f"O backtest refaz o motor em cada data-base desde 2014, com a carteira da época, e compara a perda contábil esperada de um ano com a despesa de provisão publicada nos quatro trimestres seguintes. "
           f"Em {inteiro(tudo.datas)} datas, a média do motor é {pct(tudo.motor_pct)} da carteira e a publicada, {pct(tudo.dre_pct)}, numa razão de {num(tudo.razao)} e correlação de {num(tudo.correlacao)}. "
           f"Até 2024 a razão é de {num(ate.razao)} e, de 2025 em diante, de {num(dep.razao)}, com apenas {inteiro(dep.datas)} datas. "
           "Os parâmetros são os estimados na data-base final, de modo que o teste é fora da amostra no estado da economia e na carteira e não nos parâmetros. ")
    if abs(dep.erro_medio) >= abs(dep.erro_medio_anterior) - 1e-9 or abs(tudo.erro_medio) > abs(tudo.erro_medio_anterior):
        txt += (f"A escolha de manter o estoque problemático no piso vigente não melhora o ajuste desta instituição em toda a série, com erro médio de {num(tudo.erro_medio)} ponto percentual contra "
                f"{num(tudo.erro_medio_anterior)} da alternativa de levar o piso adiante com os meses de atraso, e de {num(dep.erro_medio)} contra {num(dep.erro_medio_anterior)} desde 2025.")
    else:
        txt += (f"Manter o estoque problemático no piso vigente reduz o erro médio desde 2025 de {num(dep.erro_medio_anterior)} para {num(dep.erro_medio)} ponto percentual. "
                f"Em toda a série o erro médio é de {num(tudo.erro_medio)}, contra {num(tudo.erro_medio_anterior)} na alternativa.")
    return txt


def edf_nivel(vc: pd.DataFrame) -> str:
    """Leitura de nível da EDF. `vc`: tabela validacao_calibragem."""
    r = vc[(vc.amostra == "completa") & (vc.periodo == "todos")].iloc[0]
    return ("Na amostra estrita a taxa observada é subestimada por construção. A companhia-ano com um evento usado na estimação do mapa sai da amostra, de modo que o evento não entra no numerador, "
            "e a companhia permanece no denominador pelos demais anos. A leitura de nível vale na amostra completa, em que a PD prevista é de "
            f"{pct(100 * r.pd_prevista)} e a taxa observada de {pct(100 * r.taxa_observada)}, com p binomial de {num(r.p_binomial)}.")


def precisao(b: Banco) -> str:
    p = b.csv("precisao_cauda_1a")
    p = p[(p.leitura == "condicional") & (p.perda == "economica")].set_index("caso")
    com, sem = p.loc["sela, com inclinação"], p.loc["sela, sem inclinação"]
    return (f"Com {inteiro(com.cenarios)} cenários, o erro-padrão do VaR econômico de 99,9\\% em um ano é de {reais(com.ep_var)} com a inclinação da amostragem por importância e de {reais(sem.ep_var)} sem ela, "
            f"uma razão de {num(com.ep_var / sem.ep_var)}. O desvio do VaR entre sementes cai de {reais(sem.desvio_var_entre_sementes)} para {reais(com.desvio_var_entre_sementes)}.")
