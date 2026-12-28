import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import comum
from comum import inteiro, num, valor
from prismo.relatorio import dados, formato, rotulos, textos

f = comum.filtros()
b, cal = f.b, f.cal
st.caption("Testes gravados pelo motor e pela calibragem. Os filtros de carteira, leitura, horizonte, perda e nível não se aplicam.")
abas = st.tabs(["CreditLens", "Backtest", "EDF", "Teste condicional", "Correlação implícita", "Precisão"])

with abas[0]:
    dono, grupos = dados.reproducao_creditlens(b, f.todos)
    if dono is None:
        st.info("A reprodução do CreditLens não foi rodada para esta data-base.")
    else:
        onde = "da própria instituição" if dono.cnpj == b.cnpj else f"de {dono.nome}"
        st.markdown("Em modo degenerado, sem macro nem regimes e com as correlações de ativo do próprio CreditLens, o núcleo do PRISMO reproduz um modelo gaussiano de dois níveis "
                    f"desenvolvido de forma independente. O teste usa duas carteiras sintéticas e a base hipotética {onde}.")
        linhas = []
        for cart, modo, g in grupos:
            for r in g.itertuples():
                linhas.append([cart, modo, rotulos.MEDIDA_CREDITLENS[r.medida]] + ([] if formato.normalizado() else [valor(r.creditlens), valor(r.prismo)]) + [num(100 * r.diferenca)])
        comum.tabela(linhas, ["Carteira", "Modo", "Medida"] + ([] if formato.normalizado() else [f"CreditLens, {comum.unidade()}", f"PRISMO, {comum.unidade()}"]) + ["Diferença, %"])

with abas[1]:
    t = b.csv("backtest_dre")
    data = pd.to_datetime(t.data_base)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=data, y=100 * t.p95 / t.saldo, mode="lines", line={"width": 0}, showlegend=False, hovertemplate="%{y:.3f}%<extra>95%</extra>"))
    fig.add_trace(go.Scatter(x=data, y=100 * t.p05 / t.saldo, mode="lines", line={"width": 0}, fill="tonexty", fillcolor="rgba(143,178,224,0.35)", name="Motor, faixa de 5% a 95%",
                             hovertemplate="%{y:.3f}%<extra>5%</extra>"))
    for col, nome, linha in (("motor_pct", "Motor, perda contábil esperada", {"color": comum.MARINHO, "width": 2.5}),
                             ("dre_seguintes_pct", "Publicado, 4 trimestres seguintes", {"color": comum.MEDIO}),
                             ("dre_anteriores_pct", "Publicado, 4 trimestres anteriores", {"color": comum.AZUL, "dash": "dash"})):
        fig.add_trace(go.Scatter(x=data, y=t[col], mode="lines+markers" if col == "dre_seguintes_pct" else "lines", name=nome, line=linha, hovertemplate="%{y:.3f}%<extra>" + nome + "</extra>"))
    fig.update_yaxes(title="% da carteira")
    fig.update_xaxes(title="Data-base", tickformat="%Y")
    comum.grafico(fig, 440)
    comum.texto(textos.backtest(b))
    r = b.csv("backtest_dre_resumo")
    comum.tabela([[x.comparacao.capitalize(), x.periodo.replace("até 2024 (2.682)", "até 2024"), inteiro(x.datas), num(x.motor_pct), num(x.dre_pct), num(x.erro_medio), num(x.erro_absoluto),
                   num(x.razao), num(x.correlacao)] for x in r.itertuples()],
                 ["Comparação", "Período", "Datas", "Motor, %", "Publicado, %", "Erro médio, p.p.", "Erro absoluto, p.p.", "Razão", "Correlação"])

with abas[2]:
    st.markdown("A amostra estrita contém só os eventos fora da estimação do mapa entre distância ao default e EDF. Tem poucos defaults, e o poder do teste é baixo. "
                "A amostra completa não é fora da amostra.")
    vc = cal["validacao_calibragem"]
    comum.texto(textos.edf_nivel(vc))
    d = cal["validacao_discriminacao"]
    d = d[(d.escore == "EDF") & (d.populacao == "todas com EDF")]
    st.markdown("**Discriminação no horizonte de um ano**")
    comum.tabela([[x.amostra.capitalize(), x.frequencia, inteiro(x.observacoes), inteiro(x.defaults), num(x.auc), num(x.razao_acuracia), num(x.ic_inf), num(x.ic_sup)] for x in d.itertuples()],
                 ["Amostra", "Frequência", "Observações", "Defaults", "AUC", "Acurácia", "IC inferior", "IC superior"])
    st.markdown("**Nível pela escala**")
    comum.tabela([[x.amostra.capitalize(), x.periodo, inteiro(x.n), inteiro(x.defaults), num(100 * x.pd_prevista), num(100 * x.taxa_observada), num(x.p_binomial)] for x in vc.itertuples()],
                 ["Amostra", "Período", "Companhias-ano", "Defaults", "PD prevista, %", "Observada, %", "p binomial"])

with abas[3]:
    st.markdown("Os satélites são reestimados até o fim de 2014 e de 2019 e projetam, com o macro realizado, os dois anos seguintes. A coluna Último valor é o erro absoluto de repetir "
                "a última PD observada no treino.")
    tc = cal["teste_condicional_resumo"]
    comum.tabela([[x.janela, x.pessoa, x.peso, inteiro(x.celulas), num(x.erro_medio_pp), num(x.erro_absoluto_pp), num(x.cobertura_95), num(x.erro_absoluto_ultimo_valor_pp)] for x in tc.itertuples()],
                 ["Janela", "Pessoa", "Peso", "Células", "Erro médio, p.p.", "Erro absoluto, p.p.", "Cobertura", "Último valor, p.p."])

with abas[4]:
    ci = cal["correlacao_implicita_resumo"]
    fig = go.Figure([go.Bar(x=ci.tipo_pessoa, y=ci.rho_total, name="Filme, IC", marker_color=comum.CLARO,
                            error_y={"type": "data", "symmetric": False, "array": ci.ic_sup - ci.rho_total, "arrayminus": ci.rho_total - ci.ic_inf, "color": comum.AZUL},
                            hovertemplate="%{y:.3f}<extra>Filme</extra>"),
                     go.Bar(x=ci.tipo_pessoa, y=ci.implicita_depois, name="Implícita no motor", marker_color=comum.MARINHO, hovertemplate="%{y:.3f}<extra>Implícita</extra>")])
    fig.update_yaxes(title="Correlação de ativos")
    comum.grafico(fig, 380)
    comum.tabela([[x.tipo_pessoa, num(x.rho_total), num(x.ic_inf), num(x.ic_sup), num(x.implicita_depois), num(x.celulas_dentro_depois), num(x.agregada_depois), num(x.agregada_filme)]
                  for x in ci.itertuples()], ["Pessoa", "Filme", "IC inferior", "IC superior", "Implícita", "Células no IC", "Agregada", "Agregada, filme"])
    st.caption("A correlação implícita na taxa de default simulada no primeiro ano é comparada com a estimada nas séries históricas de inadimplência, chamada aqui de filme.")

with abas[5]:
    comum.texto(textos.precisao(b))
    p = b.csv("precisao_cauda_1a")
    u = comum.unidade()
    comum.tabela([[x.leitura, rotulos.PERDA[x.perda], x.caso.replace("sela", "ponto de sela").replace("anterior: normal", "aproximação normal"), valor(x.ep_var),
                   valor(x.desvio_var_entre_sementes), num(x.razao_ep)] for x in p.itertuples()],
                 ["Leitura", "Perda", "Método", f"Erro-padrão do VaR, {u}", f"Desvio entre sementes, {u}", "Razão do erro-padrão"])
    st.caption("VaR de 99,9% em um ano, com e sem inclinação da amostragem.")
