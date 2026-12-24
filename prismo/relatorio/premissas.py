"""Seção de premissas assumidas e limitações. Valores e faixas lidos da calibragem e da configuração do motor."""
from __future__ import annotations

import yaml

from prismo.coleta.comum import RAIZ
from prismo.motor.config import MotorConfig
from prismo.relatorio import rotulos
from prismo.relatorio.dados import Banco, Calibragem
from prismo.relatorio.formato import esc, figura, inteiro, lista, num, pct, tabela


def calibragem_yaml() -> dict:
    return yaml.safe_load((RAIZ / "config" / "calibragem.yaml").read_text(encoding="utf-8"))


def motor_config(config: str | None = None) -> MotorConfig:
    y = yaml.safe_load((RAIZ / (config or "config/exemplo.yaml")).read_text(encoding="utf-8"))
    return MotorConfig(**y.get("motor", {}))


def linhas_premissas(mc: MotorConfig, c: dict) -> list[tuple[str, list[tuple[str, str, str, str]]]]:
    """(grupo, [(premissa, valor, faixa, fonte)])."""
    t, e, lgd, ccf = c["taxas"], c["escala"], c["lgd"], c["ccf"]

    def tri(v, casas=3):
        return num(v[0], casas), f"{num(v[1], casas)} a {num(v[2], casas)}"

    def li(nome, v, fonte="premissa", casas=3):
        a, b = tri(v, casas)
        return nome, a, b, fonte
    s = t["sensibilidade_meses"]
    pd = [("Permanência no estoque inadimplido, PF (meses)", inteiro(t["permanencia_meses"]["PF"]), f"{inteiro(s[0])} a {inteiro(s[-1])}", "premissa"),
          ("Permanência no estoque inadimplido, PJ (meses)", inteiro(t["permanencia_meses"]["PJ"]), f"{inteiro(s[0])} a {inteiro(s[-1])}", "premissa"),
          ("Piso de PD da escala", num(100 * e["piso_pd"]) + "\\%", "--", "premissa, próxima de Basileia III"),
          ("Multiplicador de PD do estágio 2 (só sensibilidade)", num(e["multiplicador_estagio2"]), f"{num(e['sensibilidade_estagio2'][0])} a {num(e['sensibilidade_estagio2'][-1])}", "premissa"),
          ("Dispersão do log da PD entre clientes, PF", num(e["dispersao_pf"]), f"{num(e['sensibilidade_dispersao_pf'][0])} a {num(e['sensibilidade_dispersao_pf'][-1])}", "premissa"),
          ("Quebra de 2025 nas taxas de estoque", "salto local", "salto estimado", "Res. CMN 4.966, data da mudança")]
    corr = [("Correlação intragrupo, dados macro e setor", num(mc.correlacao_grupo), "0,500 a 1,000", "premissa"),
            ("Correlação residual das células", "calibrada no motor", "resíduo medido na amostra", "séries de atraso do SCR.data"),
            ("Correlação entre setores", "taxas observadas", "só resíduos", "SCR.data"),
            ("Correlação de PF", "estimada", "varejo de Basileia", "Basileia III"),
            ("Persistência anual do fator residual", "AR(1) estimado", "zero", "estimativa não significativa a 5\\%")]
    g = lgd["garantias"]
    lg = []
    for k, v in g.items():
        nome = rotulos.GARANTIAS.get(k, k)
        lg += [li(f"{nome}, desconto de venda", v["haircut"]), li(f"{nome}, custos, fração da exposição", v["custo"]), li(f"{nome}, prazo de recuperação (meses)", v["workout"], casas=0)]
        if "depreciacao" in v:
            lg.append(li(f"{nome}, depreciação anual", v["depreciacao"]))
    lg += [li(f"LGD sem garantia, {'PF' if k == 'PF' else 'PJ ' + k}", v, "IRB-F para a Grande" if k == "Grande" else "premissa") for k, v in lgd["sem_garantia"].items()]
    r = lgd["recessao"]
    lg += [li("Perda adicional de venda no regime de crise", r["venda_forcada"]), li("Elasticidade do valor de venda à PD agregada", r["haircut_pd"]),
           li("Alongamento do prazo no regime de crise", r["workout_crise"]), li("Elasticidade do prazo à PD agregada", r["workout_pd"]),
           li("Prêmio sobre a Selic real no desconto", lgd["premio_desconto"])]
    cc = [li("CCF no default", ccf["maximo"]), li("Sensibilidade do CCF à piora da PD", ccf["kappa"]), li("Peso do estágio 2 no CCF", ccf["peso_estagio2"]),
          ("CCF de partida por produto", "10\\% a 100\\%", "--", "Res. BCB 229, art. 21"),
          ("CCF de limite sem produto identificado", num(mc.ccf_ancora_sem_produto), "--", "Res. BCB 229, art. 21, § 4º")]
    reg = [("Número de regimes", "3", "2 a 4", "critério de aceite econômico"),
           ("Índice de estresse", "crédito", "seis variantes por componente principal", "satélites de PD"),
           ("Parâmetro do filtro HP", inteiro(c["regimes"]["lambda_hp"]), "--", "convenção para dados mensais"),
           ("Encolhimento do VAR de crédito (meses)", inteiro(c["regimes"]["encolhimento_var_credito"]), "--", "premissa")]
    mot = [("Cenários por rodada", inteiro(mc.cenarios), "--", "precisão medida na validação"),
           ("Operações maiores sorteadas no modo condicional", num(100 * mc.fracao_sorteada) + "\\%", "--", "tolerância contra o modo exato"),
           ("Cenários sem inclinação na amostragem", num(100 * mc.parcela_neutra) + "\\%", "--", "premissa"),
           ("Aumento significativo de risco: PD atual sobre a de origem", num(mc.razao_pd_estagio2), "--", "premissa"),
           ("Aumento significativo de risco: queda de níveis", inteiro(mc.queda_niveis_estagio2), "--", "premissa"),
           ("Baixa a prejuízo após o default (meses)", inteiro(mc.meses_baixa), "--", "premissa compatível com o Anexo I"),
           ("Recuperação sem garantia (meses)", inteiro(mc.workout_sem_garantia), "--", "premissa"),
           ("PD anual máxima", num(100 * mc.pd_maxima) + "\\%", "--", "premissa"),
           ("Estoque problemático sem atraso acima de 90 dias", "piso vigente", "inadimplido", "backtest contra a despesa publicada"),
           ("Taxa real após o horizonte", "média histórica", "último mês", "premissa"),
           ("Âncora da trajetória macro", "medianas do Focus", "sem âncora", "Focus, BCB"),
           ("Viés da visão interna de exemplo", "$-$20,000\\%", "--", "exemplo, sem relação com a instituição")]
    return [("Probabilidade de default", pd), ("Correlações", corr), ("Perda dado o default", lg), ("Exposição no default", cc), ("Regimes macroeconômicos", reg), ("Motor", mot)]


def limitacoes(b: Banco, todos: list[Banco], cal: Calibragem) -> list[str]:
    bt = b.csv("backtest_dre_resumo")
    dep = bt[(bt.comparacao == "seguintes") & bt.periodo.str.startswith("2025")].iloc[0]
    sem = []
    for x in todos:
        r = x.csv("backtest_dre_resumo")
        t = r[(r.comparacao == "seguintes") & r.periodo.str.startswith("toda")].iloc[0]
        if abs(t.erro_medio) > abs(t.erro_medio_anterior):
            sem.append(x)
    out = ["O estágio 2 é uma aproximação por atraso e não inclui o aumento significativo do risco de crédito.",
           "O multiplicador de PD do estágio 2 da calibragem não é usado no motor. A PD da operação em estágio 2 é a da sua célula, ordenada pela escala.",
           "O CCF dinâmico reage à PD macro da célula e não ao fator setorial.",
           "O ponto de sela é uma aproximação menos precisa quando há poucos defaults esperados, abaixo de cerca de três. Com menos de um, o quantil baixo é a perda nula.",
           f"O backtest tem poucas datas após 2025, apenas {inteiro(dep.datas)} com os quatro trimestres seguintes completos.",
           "O número de regimes e o índice de estresse foram escolhidos para que o regime de crise cumprisse o critério de aceite, e cumpri-lo não é um teste independente.",
           "As curvas de juros e de spread usadas no preço das operações sobreviventes são de dezembro de 2026, posteriores à data-base.",
           "Não há dado público de recuperação por operação, nem de saque de limites. A LGD e o CCF são premissas.",
           "A carteira é hipotética. Garantias, concentração e a distribuição das operações dentro de cada célula são imputadas.",
           "A matriz de migração vem de companhias listadas e é aplicada a toda a carteira.",
           "As correlações residuais têm erro-padrão alto e não são recalibradas nas sensibilidades."]
    o = b.carteira
    total = o.saldo.sum()
    pj = o[o.tipo_pessoa == "PJ"]
    g = pj.groupby(pj.setor.astype(str).str.replace("PJ|", "", regex=False))[["saldo", "provisao"]].sum()
    g = g[g.saldo < 0.01 * total]
    pior = (g.provisao / g.saldo).idxmax()
    fb = cal["fator_banco"]
    fb = fb[fb.cnpj.astype(str).str.zfill(8) == b.cnpj]
    f = fb.loc[fb.fator.idxmin()]
    out += [f"A taxa de provisão por seção CNAE da base hipotética pode ficar muito acima da do sistema em seções pequenas, porque o gerador sorteia o estágio 3 sem respeitar a inadimplência da seção. "
            f"Nesta base, a seção {pior} tem provisão de {pct(100 * g.provisao[pior] / g.saldo[pior])} do saldo, com {pct(100 * g.saldo[pior] / total)} da carteira. "
            "O efeito recai na composição da cauda por seção e não no total.",
            f"O fator da instituição chega a {num(f.fator)} em modalidades pequenas, com intervalo largo. O menor desta instituição é o de {esc(rotulos.categoria('modalidade', f.modalidade))}, "
            f"com intervalo de {num(f.ic_inf)} a {num(f.ic_sup)}.",
            f"O estágio 2 aproximado soma {pct(100 * o.saldo[o.estagio == 2].sum() / total)} do saldo nesta base, ordem de grandeza muito abaixo da reportada por instituições grandes. "
            "O bloco \\texttt{estagios} da configuração permite usar os valores das notas explicativas."]
    if sem:
        nomes = lista([("na " if x.anonimo else "em ") + x.nome for x in sem])
        out.insert(5, f"A manutenção do estoque problemático no piso vigente não melhora o ajuste do backtest em toda a série {esc(nomes)}.")
    return out


def secao(b: Banco, cal: Calibragem, pasta_fig: str, todos: list[Banco] | None = None) -> str:
    linhas, sep = [], set()
    for grupo, ls in linhas_premissas(motor_config(), calibragem_yaml()):
        sep.add(len(linhas))
        linhas.append([r"\multicolumn{4}{l}{\itshape " + grupo + "}"])
        linhas += [list(x) for x in ls]
    return "\n\n".join([
        r"\section{Premissas assumidas e limitações}",
        "Cada linha é uma premissa incorporada ao cálculo, com o valor central, a faixa usada nas sensibilidades quando há uma, e a fonte.",
        tabela(["Premissa", "Valor", "Faixa", "Fonte"], linhas, "Premissas assumidas",
               r">{\raggedright\arraybackslash}p{6.6cm}>{\raggedleft\arraybackslash}p{2.4cm}>{\raggedleft\arraybackslash}p{2.6cm}>{\raggedright\arraybackslash}p{3.6cm}",
               longa=True, separadores=sep, tamanho="scriptsize"),
        "Os regimes macroeconômicos que alimentam as duas leituras aparecem na figura abaixo, com as crises de referência sombreadas. O índice é orientado a crédito, de modo que 2008-09 e 2020 não "
        "são identificados como crise, porque o estímulo segurou a inadimplência.",
        figura(f"{pasta_fig}/regimes.pdf", "Probabilidade suavizada do regime de pior crédito"),
        r"\subsection{Limitações}", "\\begin{itemize}\n" + "\n".join(r"\item " + x for x in limitacoes(b, todos or [b], cal)) + "\n\\end{itemize}"])
