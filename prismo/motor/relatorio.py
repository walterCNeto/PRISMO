"""Resumo da pasta de saída do motor: medidas de todas as rodadas gravadas nela e premissas. O relatório final do projeto não é este."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from prismo.base.provisao_regulatoria import PREMISSAS as NORMATIVAS
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.motor.config import MotorConfig
from prismo.motor.preparacao import Carteira
from prismo.motor.simulacao import reversao_taxa_real


def _taxa_real(conj: ConjuntoParametros, mc: MotorConfig) -> str:
    n = lambda x: f"{x:.3f}".replace(".", ",")  # noqa: E731
    if mc.taxa_real_apos_horizonte == "ultimo_mes":
        return "Taxa real depois do fim do horizonte, no desconto das recuperações: repete a do último mês simulado."
    m, phi = reversao_taxa_real(conj, mc.meia_vida_taxa_real)
    return (f"Taxa real depois do fim do horizonte, no desconto das recuperações: volta à média histórica da série ({n(100 * m)}% ao ano) com meia-vida de {n(np.log(0.5) / np.log(phi))} meses"
            + (", premissa." if mc.meia_vida_taxa_real else ", a da autocorrelação de 12 meses.") + f" Em 24 meses resta {n(100 * phi ** 24)}% do desvio.")


def premissas(conj: ConjuntoParametros, mc: MotorConfig) -> list[str]:
    n = lambda x: f"{x:.3f}".replace(".", ",")  # noqa: E731
    return [
        "Duas leituras: condicional, que parte do estado da economia na data-base (regime, macro e resíduo das células) e do Focus; incondicional, em que o regime inicial vem da "
        "distribuição estacionária da cadeia, o macro do VAR depois do aquecimento, sem Focus e sem resíduo de partida. Nas duas, a carteira, os "
        "níveis e os estágios são os da data-base. Na incondicional, a PD e a provisão de partida são as do estado sorteado, para a perda medir só o que acontece no horizonte, e a correlação "
        "residual é recalibrada para a total não mudar.",
        "PD da célula: média condicional ao macro, pelo satélite. Na data-base parte da PD observada da célula; a diferença para o satélite decai com a persistência do "
        "resíduo (φ da calibragem).",
        "Fator do banco: multiplica a PD anual da célula (limitada a " + n(mc.pd_maxima) + ") e fica constante no horizonte.",
        "Visão de mercado: a escala do banco só ordena o risco dentro da célula; a PD média da célula na carteira é a de mercado vezes o fator do banco. Visão interna: "
        "a PD é a do rating; o macro e o fator residual são os mesmos.",
        "Fatores residuais: um por seção (PJ) e por modalidade (PF), constantes dentro de cada ano de horizonte e com persistência anual AR(1) "
        "estimada na calibragem (zero em residual_amostra e residual_cobertura). Portes da mesma seção "
        "compartilham o fator. A correlação entre setores é a média das correlações entre as células, com peso da carteira do sistema, medidas nas taxas de default observadas; só com os resíduos, na sensibilidade setores_residual.",
        "Hazard mensal constante dentro do ano, igual a 1 - (1 - PD condicional)^(1/12).",
        *(["Grupos econômicos: dados o macro e o setor, as latentes de default das operações do mesmo grupo têm correlação " + n(mc.correlacao_grupo) + " (premissa). O fator do "
           "grupo é sorteado de novo a cada ano.",
           {"nenhum": "Arrasto desligado.", "cliente": "Arrasto: o default de uma operação leva a estágio 3, no mesmo mês, todas as do cliente.",
            "grupo": "Arrasto: o default de uma operação leva a estágio 3, no mesmo mês, todas as do grupo econômico."}[mc.arrasto]
           + ("" if mc.arrasto == "nenhum" else " A PD da calibragem vem da carteira inadimplida arrastada do SCR e já contém o arrasto: cada cliente entra em default com a PD média das suas "
              "operações, com peso do saldo, e a perda esperada quase não muda." if mc.arrasto_preserva_pd else " Os defaults arrastados se somam aos da PD de cada operação."),
           "Arrasto na data-base: não reclassifica operações em dia de clientes que já têm outra em estágio 3, porque o saldo em estágio 3 da base reproduz o publicado. As reposições da "
           "carteira constante são clientes novos, fora de grupos."] if mc.ligar_grupos else
          ["Grupos econômicos desligados: defaults independentes entre operações, dados os fatores."]),
        "Migração: a matriz G1–G7 do KMV não está no cache do PRISMO. A usada foi estimada com o painel de EDF do KMV que está no cache, direto em P01–P20, alisada entre "
        "níveis vizinhos" + (" e sem a reversão à média (PD esperada preservada por nível)" if mc.migracao_neutra else "") + ". Vem de companhias listadas e é aplicada a toda a carteira.",
        "Migração: condicionada ao fator residual do setor e à variação da PD macro da célula no ano. A migração move o estágio e o preço, e não a PD do ano seguinte, que segue "
        "a célula com deslocamento constante.",
        f"Estágio 2: PD de 12 meses pelo menos {n(mc.razao_pd_estagio2)} vezes a da origem, ou queda de {mc.queda_niveis_estagio2} níveis ou mais. A origem é a data-base, porque a base não traz o "
        "rating da concessão; quem já está em estágio 2 não volta.",
        "LGD: premissas centrais da calibragem com o macro do mês; o congestionamento e a venda forçada seguem o regime do mês e a taxa de default agregada do sistema na "
        "trajetória, com os fatores residuais.",
        _taxa_real(conj, mc),
        "EAD: saldo programado mais CCF vezes limite, pelo estágio no início do ano e pela piora da PD. Limite de modalidade sem produto na calibragem: CCF de "
        + n(mc.ccf_ancora_sem_produto) + ".",
        "Amortização: BULLET e ROTATIVO pagam o principal no vencimento; a taxa_aa é a taxa nominal total, sem correção do saldo por indexador ou câmbio.",
        "Desconto das perdas: Selic real e IPCA da trajetória.",
        "Preço dos sobreviventes: fluxos contratuais remanescentes, prefixada da ANBIMA e spread total por nível e prazo, nas primeiras datas do cache (dezembro de 2026, "
        "depois da data-base). Spreads de debêntures aplicados a toda a carteira.",
        "Carteira constante: cada operação repõe com o mesmo tipo de contrato o que amortizou, venceu ou entrou em default; a PD é a média da célula e modalidade no ano, os "
        "níveis de origem são os da base e a idade no fim do ano é de até um ano. O estoque em estágio 3 não é reposto.",
        "Estágio 3 na data-base: default na data-base, com LGD do primeiro mês; o piso contábil avança com os meses de atraso até a recuperação. O complemento de provisão não é "
        "negativo.",
        "Provisão dos estágios 1 e 2: pelo modelo na data-base e no horizonte, para a diferença entre o modelo e a provisão do banco não virar perda. A de vida inteira usa a PD de "
        "12 meses constante e a exposição descontada à taxa efetiva.",
        f"Baixa a prejuízo: no fim da recuperação ou {mc.meses_baixa} meses após o default, o que vier antes. O piso já é de 100% aos 21 meses, então a data da baixa muda a composição, não a "
        f"perda. Recuperação sem garantia em {mc.workout_sem_garantia} meses.",
        "Perda econômica medida contra o valor contábil líquido: o estágio 3 da data-base entra pela perda econômica menos a provisão existente (pode ser negativa). A provisão "
        "dos estágios 1 e 2 não é abatida e aparece à parte.",
        "Baixas a prejuízo pelo valor da perda, líquido da recuperação; a despesa de provisão é o que falta para a perda contábil do ano.",
        f"Modo condicional: as {n(100 * mc.fracao_sorteada)}% maiores operações e as de grupos com mais de uma operação são sorteadas; no restante, soma exata dos valores esperados condicionais e "
        + ("perda de default pelo ponto de sela (Lugannani-Rice) da soma das perdas independentes, com um quantil sorteado por cenário. A perda total usa o desvio padronizado da perda "
           "de default." if mc.granular == "sela" else "variância idiossincrática pela normal."),
        *(["Amostragem por importância: " + n(mc.parcela_neutra) + " dos cenários sem inclinação e o resto com os choques macro e setoriais deslocados na direção da cauda do 1º ano e do horizonte final, "
           f"na intensidade que leva a perda média ao VaR de 99,9% de um piloto de {mc.cenarios_piloto} cenários. As medidas usam os pesos de verossimilhança; os regimes não são inclinados. "
           "O erro-padrão é por bootstrap dos cenários com os pesos."] if mc.inclinacao else []),
        "Estágio 3 da data-base sem atraso acima de 90 dias: " + ("o piso contábil fica no do ativo problemático não inadimplido, em vez de avançar como o do inadimplido. Limitação: a escolha vem do "
        "backtest contra a despesa publicada de 2025 em diante, com poucas datas e só três com os 4 trimestres seguintes." if mc.estoque_problematico == "piso_atual" else
        "tratado como inadimplido, com o piso avançando com os meses de atraso (sensibilidade)."),
        "Perdas sem margem financeira: nem a econômica nem a contábil abatem juros ou margem. A anualizada é a acumulada dividida pelo número de anos.",
        "Cenários NGFS: só a PJ recebe choque.",
        "Cenários ICAAP: macro único; a inclinação fica só nos fatores setoriais.",
        "PD das operações em estágio 2 na data-base: " + ("a da célula, ordenada pela escala do banco. O multiplicador do estágio 2 da calibragem (3,000) não entra no motor e é só sensibilidade."
                                                          if mc.multiplicador_estagio2 is None else f"{n(mc.multiplicador_estagio2)} vezes a da célula."),
        "CCF: a parte dinâmica reage à PD macro da célula, e não ao fator setorial.",
    ]


def resumo_carteira(c: Carteira) -> dict:
    o = c.ops
    v = o[o.estagio < 3]
    return {"saldo": float(o.saldo.sum()), "saldo_estagio3": float(o.saldo[o.estagio == 3].sum()), "limite": float(o.limite.sum()), "provisao": float(o.provisao.sum()),
            "pd_media_inicial": float(np.average(v.pd_inicial, weights=v.saldo)),
            **{f"pd_media_{p}": float(np.average(g.pd_inicial, weights=g.saldo)) for p, g in v.groupby("tipo_pessoa")}}


def num(x: float) -> str:
    return f"{x:,.3f}".replace(",", "_").replace(".", ",").replace("_", ".")


def tab(d: pd.DataFrame) -> str:
    f = lambda x: "–" if x is None or (isinstance(x, float) and not np.isfinite(x)) else num(x) if isinstance(x, float) else str(x)  # noqa: E731
    return "\n".join(["| " + " | ".join(d.columns) + " |", "|" + "---|" * len(d.columns), *("| " + " | ".join(f(x) for x in r) + " |" for r in d.itertuples(index=False))])


def _extras(pasta: Path, i: dict) -> list[str]:
    """Estoque inadimplido na data-base e abertura anual da perda contábil."""
    e, f = i["estoque_inadimplido"], pasta / f"contabil_{i['rodada']}.csv"
    q = pd.DataFrame([{"Saldo": e["saldo"] / 1e6, "Provisão": e["provisao"] / 1e6, "Perda econômica estimada": e["perda_economica"] / 1e6,
                       "Diferença, na perda econômica": e["perda_liquida"] / 1e6, "Provisão dos estágios 1 e 2 (não abatida)": i["provisao_existente_estagios_1_2"] / 1e6}])
    c = pd.read_csv(f, encoding="utf-8-sig")
    c = pd.DataFrame({"Cenários": c.cenarios, "Ano": c.ano, "Despesa de provisão": c.despesa_provisao / 1e6, "Baixas": c.baixas / 1e6, "Perda contábil": c.contabil / 1e6})
    out = ["Estoque inadimplido na data-base:", "", tab(q), "", "Perda contábil por ano (fluxo do ano):", "", tab(c), ""]
    ttc = pasta / f"ttc_pit_{i['rodada']}.csv"
    if ttc.exists():
        t = pd.read_csv(ttc, encoding="utf-8-sig")
        t.columns = ["Célula", "Operações", "Deslocamento (logit)", "PD de longo prazo, %", "PD na partida, %", "PD interna TTC, %", "PD convertida PIT, %"]
        t["Célula"] = t["Célula"].str.replace("|", " · ")
        out += ["Deslocamento TTC → PIT por célula (PD informada como TTC):", "", tab(t), ""]
    return out


def _esperada_negativa(m: pd.DataFrame, i: dict) -> list[str]:
    """Explica a perda econômica esperada negativa."""
    x, e = m[(m.perda == "economica") & (m.perda_esperada < 0)].drop_duplicates("horizonte_anos"), i["estoque_inadimplido"]
    if x.empty:
        return []
    return [f"Perda econômica esperada negativa em {', '.join(f'{h} ano' + 's' * (h > 1) for h in x.horizonte_anos)}: a provisão existente do estágio 3 (R$ {num(e['provisao'] / 1e6)} mi) passa da perda econômica "
            f"estimada dele (R$ {num(e['perda_economica'] / 1e6)} mi). O excesso, de R$ {num(-e['perda_liquida'] / 1e6)} mi, entra como ganho e supera as perdas esperadas da carteira viva no período.", ""]


def _leituras(pasta: Path, infos: list[dict]) -> list[str]:
    """As duas leituras do capital lado a lado, em % do saldo."""
    linhas = []
    for i in infos:
        m = pd.read_csv(pasta / f"medidas_{i['rodada']}.csv", encoding="utf-8-sig")
        m = m[(m.nivel == m.nivel.max()) & (m.perda != "default")]
        linhas += [{"Cenário": i["cenario"], "Carteira": i["evolucao"], "Visão": i["visao"], "Variante": f"{i['motor']['modo']}, {i['motor']['sensibilidade']}", "Anos": r.horizonte_anos, "Perda": r.perda,
                    "leitura": i["leitura"], "v": 100 * r.capital / i["resumo_carteira"]["saldo"]} for r in m.itertuples()]
    d = pd.DataFrame(linhas)
    t = d.pivot_table(index=[c for c in d if c not in ("leitura", "v")], columns="leitura", values="v", sort=False).reset_index()
    return ["## Capital no maior nível de confiança, em % do saldo, pelas duas leituras", "", tab(t.rename(columns={"condicional": "Condicional", "incondicional": "Incondicional"})), ""]


MI = ("saldo", "perda", "perda_esperada", "contribuicao_es", "ep_contribuicao_es", "capital_alocado", "capital", "capital_sem", "efeito", "ep_efeito", "var_99", "var_999", "es_999", "capital_999", "dif_capital",
      "ep_dif_capital", "creditlens", "ic_inf", "ic_sup", "prismo")
ANALISES = [        # (arquivo, título, filtro, colunas -> rótulos)
    ("euler_1a.csv", "Contribuição ao ES de 99,9% (Euler), 1 ano, perda econômica", lambda d: d[(d.perda == "economica") & d.recorte.isin(["tipo_pessoa", "secao_cnae", "estagio", "tipo_garantia", "modalidade"])],
     {"recorte": "Recorte", "categoria": "Categoria", "pct_saldo": "% do saldo", "perda_esperada": "Esperada", "contribuicao_es": "Contribuição ao ES", "ep_contribuicao_es": "Erro-padrão", "pct_es": "% do ES",
      "capital_alocado": "Capital alocado", "pct_capital": "% do capital"}),
    ("euler_1a.csv", "Vinte maiores grupos na cauda, 1 ano, perda econômica", lambda d: d[(d.perda == "economica") & (d.recorte == "grupo")],
     {"categoria": "Grupo", "operacoes": "Operações", "saldo": "Saldo", "contribuicao_es": "Contribuição ao ES", "pct_es": "% do ES", "capital_alocado": "Capital alocado", "pct_capital": "% do capital"}),
    ("fontes_1a.csv", "Capital por fonte de risco, desligada uma por vez, 1 ano", lambda d: d,
     {"perda": "Perda", "fonte": "Fonte", "capital_sem": "Capital sem a fonte", "efeito": "Efeito", "ep_efeito": "Erro-padrão", "pct_capital": "% do capital"}),
    ("cauda_estocastico_constante_mercado.csv", "Cenários que mais pesam no ES da perda econômica no horizonte final, carteira constante", lambda d: d[(d.tipo == "economica") & (d.horizonte_anos == d.horizonte_anos.max()) & ~d.cenario.astype(str).str.isdigit()],
     {"cenario": "Cenário", "perda": "Perda", "peso_pct": "Peso, %", "ano": "Ano", "regime": "Regime", "meses_em_crise": "Meses em crise", "desemprego": "Desemprego", "atividade": "Atividade", "selic_real": "Selic real",
      "cambio": "Câmbio", "imoveis": "Imóveis", "spread": "Spread", "fator_PF": "Fator PF", "fator_PJ": "Fator PJ"}),
    ("cenarios.csv", "ICAAP e NGFS contra o estocástico, carteira constante", lambda d: d,
     {"cenario": "Cenário", "horizonte_anos": "Anos", "perda": "Tipo", "perda_esperada": "Esperada", "var_999": "VaR 99,9%", "capital_999": "Capital 99,9%", "razao_var_999": "VaR / estocástico",
      "razao_capital_999": "Capital / estocástico", "percentil_da_esperada": "Percentil da esperada"}),
    ("visoes_exemplo.csv", "Visão de mercado e visão interna de EXEMPLO (PDs do PRISMO com viés de -20%)", lambda d: d,
     {"visao": "Visão", "horizonte_anos": "Anos", "perda": "Tipo", "pd_media": "PD média", "perda_esperada": "Esperada", "var_999": "VaR 99,9%", "capital_999": "Capital 99,9%", "razao_capital_999": "Capital / mercado"}),
    ("tornado.csv", "Sensibilidades: variação do capital econômico de 99,9%, 1 ano", lambda d: d[d.perda == "economica"],
     {"premissa": "Premissa", "valor": "Valor", "capital": "Capital", "dif_capital": "Variação", "ep_dif_capital": "Erro-padrão", "dif_capital_pct": "Variação, %"})]


def _analises(pasta: Path) -> list[str]:
    """Tabelas dos módulos de análise que já rodaram nesta pasta."""
    out = []
    for arq, titulo, filtro, col in ANALISES:
        if (pasta / arq).exists():
            d = filtro(pd.read_csv(pasta / arq, encoding="utf-8-sig", keep_default_na=False, na_values=[""]))
            d = d[list(col)].assign(**{c: d[c] / 1e6 for c in col if c in MI and pd.api.types.is_numeric_dtype(d[c])})
            out += [f"## {titulo}", "", tab(d.rename(columns=col)), ""]
    return out


def atualizar(pasta: Path, conj: ConjuntoParametros, mc: MotorConfig) -> None:
    """Refaz o resumo depois de uma análise, se já houver rodadas na pasta."""
    if any(Path(pasta).glob("rodada_*.json")):
        gravar(pasta, conj, mc)


def gravar(pasta: Path, conj: ConjuntoParametros, mc: MotorConfig) -> Path:
    """Reescreve resumo.md e premissas.json com todas as rodadas da pasta."""
    pasta = Path(pasta)
    # rodadas gravadas antes da 4c não têm a leitura e ficam fora do resumo
    antigas = [a for a in pasta.glob("rodada_*.json") if "leitura" not in json.loads(a.read_text(encoding="utf-8"))]
    infos = [json.loads(a.read_text(encoding="utf-8")) for a in sorted(pasta.glob("rodada_*.json")) if a not in antigas]
    prem = premissas(conj, mc)
    (pasta / "premissas.json").write_text(json.dumps(prem, ensure_ascii=False, indent=1), encoding="utf-8")
    i0 = infos[0]
    out = [f"# Motor PRISMO: {i0['banco']}, data-base {i0['data_base']}", "", f"Segmento {i0['segmento']}, {i0['operacoes']} operações. Base hipotética quando gerada pelo PRISMO.", "",
           "R$ milhões; capital = VaR − perda esperada. Leitura condicional: parte do estado da economia na data-base. Incondicional: estado inicial "
           "sorteado da distribuição estacionária.", "", *_leituras(pasta, infos)]
    for i in infos:
        m = pd.read_csv(pasta / f"medidas_{i['rodada']}.csv", encoding="utf-8-sig")
        t = pd.DataFrame({"Anos": m.horizonte_anos, "Perda": m.perda, "Nível": m.nivel})
        for k, r in (("perda_esperada", "Esperada"), ("var", "VaR"), ("var_ic_inf", "VaR, IC inf."), ("var_ic_sup", "VaR, IC sup."), ("ep_var", "VaR, erro-padrão"), ("es", "ES"), ("capital", "Capital"),
                     ("perda_esperada_anual", "Esperada, por ano"), ("var_anual", "VaR, por ano")):
            if k in m:
                t[r] = m[k] / 1e6
        for k, r in (("pr", "PR"), ("capital_principal", "capital principal"), ("rwa_credito", "RWA de crédito")):
            t[f"Capital, % {r}"] = m[f"capital_pct_{k}"].astype(float)
        c = i["resumo_carteira"]
        out += [f"## {i['rodada']}", "", f"- {i['motor']['cenarios']} cenários, modo {i['motor']['modo']}, conjunto {i['conjunto']}, {num(i['segundos'])} s.",
                f"- Saldo R$ {num(c['saldo'] / 1e6)} mi, estágio 3 R$ {num(c['saldo_estagio3'] / 1e6)} mi; PD média inicial {num(c['pd_media_inicial'])}.", "", tab(t), "",
                "Perdas sem margem financeira. Por ano: acumulada dividida pelo número de anos.", "", *_esperada_negativa(m, i),
                *([f"Amostragem por importância: amostra efetiva de {num(i['amostra_efetiva'])} cenários para a média.", ""] if i.get("amostra_efetiva") else []), *_extras(pasta, i)]
    out += _analises(pasta)
    out += ["## Premissas do motor", "", *[f"- {p}" for p in prem], "", "## Premissas normativas", "", *[f"- {p}" for p in NORMATIVAS], ""]
    (pasta / "resumo.md").write_text("\n".join(out), encoding="utf-8")
    return pasta / "resumo.md"
