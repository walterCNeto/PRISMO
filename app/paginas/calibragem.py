import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import comum
from comum import inteiro, num
from prismo.relatorio import dados, rotulos

f = comum.filtros()
cal = f.cal
st.caption("A calibragem é comum a todas as instituições. A barra lateral não se aplica a esta página.")
abas = st.tabs(["Escala", "Regimes", "LGD", "CCF", "Satélites"])

with abas[0]:
    e = cal["escala"]
    e = e[e.nivel != "D"]
    fig = go.Figure(go.Scatter(x=e.nivel, y=100 * e.pd_12m, mode="lines+markers", name="PD de 12 meses, IC 95%", line={"color": comum.MARINHO},
                               error_y={"type": "data", "symmetric": False, "array": 100 * (e.ic_sup - e.pd_12m), "arrayminus": 100 * (e.pd_12m - e.ic_inf), "color": comum.MEDIO},
                               hovertemplate="%{x} %{y:.3f}%<extra></extra>"))
    fig.update_yaxes(type="log", title="PD de 12 meses, % (escala logarítmica)")
    comum.grafico(fig, 420)
    comum.tabela([[x.nivel, num(100 * x.pd_12m), num(100 * x.ic_inf), num(100 * x.ic_sup), x.fonte] for x in e.itertuples()], ["Nível", "PD 12 meses, %", "IC 95% inferior", "IC 95% superior", "Fonte"])

with abas[1]:
    t = cal["indice_estresse"]
    data = pd.to_datetime(t.mes)
    fig = go.Figure(go.Scatter(x=data, y=t.prob_crise, mode="lines", name="Probabilidade do regime de pior crédito", line={"color": comum.MARINHO}, hovertemplate="%{y:.3f}<extra></extra>"))
    for i, r in enumerate(cal["regimes_crises"].itertuples()):
        fig.add_vrect(x0=pd.to_datetime(r.inicio), x1=pd.to_datetime(r.fim) + pd.offsets.MonthEnd(1), fillcolor=comum.PALIDO, opacity=0.6, line_width=0, layer="below",
                      name="Crises de referência", showlegend=i == 0)
    fig.update_yaxes(range=[0, 1.02], title="Probabilidade suavizada")
    comum.grafico(fig, 380)
    st.caption("As faixas sombreadas são as crises de referência. O índice é orientado a crédito, e 2008-09 e 2020 não são identificados como crise.")
    r = cal["regimes_medias_credito"]
    r = r[r.indice == "credito"]
    st.markdown("**Médias por regime**")
    comum.tabela([[x.regime, num(x.meses), num(x.atividade), num(x.desemprego), num(x.selic_real), num(x.spread), num(x.pd_prevista), num(x.pd_observada)] for x in r.itertuples()],
                 ["Regime", "Meses", "Atividade, %", "Desemprego, %", "Selic real, %", "Spread, p.p.", "PD implícita, %", "PD observada, %"])
    st.markdown("**Matriz de transição mensal**")
    comum.tabela([[x["de"], num(x["expansão"]), num(x["normal"]), num(x["crise"]), num(x["duracao_meses"])] for x in cal["regimes_transicao"].to_dict("records")],
                 ["De", "Expansão", "Normal", "Crise", "Duração média, meses"])

with abas[2]:
    linhas = dados.lgd_por_garantia(cal)
    nomes = [n for n, _ in linhas]
    fig = go.Figure()
    for col, nome, cor in (("lgd_base", "Base", comum.CLARO), ("lgd_crise", "Crise", comum.AZUL), ("lgd_icaap", "ICAAP estresse", comum.MARINHO)):
        fig.add_trace(go.Bar(x=nomes, y=[100 * x[col] for _, x in linhas], name=nome, marker_color=cor, hovertemplate="%{x} %{y:.3f}%<extra>" + nome + "</extra>"))
    fig.update_yaxes(title="LGD, %")
    comum.grafico(fig, 420)
    comum.tabela([[n, x["carteira_352"], num(100 * x["piso_mes_0"]), num(100 * x["lgd_base"]), num(100 * x["lgd_crise"]), num(100 * x["lgd_icaap"])] for n, x in linhas],
                 ["Garantia", "Carteira", "Piso no 91º dia, %", "Base, %", "Crise, %", "ICAAP estresse, %"])

with abas[3]:
    c = cal["ccf"]
    fig = go.Figure()
    for col, nome, cor in (("estagio1", "Estágio 1", comum.PALIDO), ("estagio1_pd_x5", "Estágio 1, PD 5×", comum.CLARO), ("estagio2", "Estágio 2", comum.AZUL), ("estagio3", "Estágio 3", comum.MARINHO)):
        fig.add_trace(go.Bar(y=c.produto, x=100 * c[col], orientation="h", name=nome, marker_color=cor, hovertemplate="%{x:.3f}%<extra>" + nome + "</extra>"))
    fig.update_xaxes(title="CCF, %")
    fig.update_yaxes(autorange="reversed", automargin=True)
    comum.grafico(fig, 140 + 70 * len(c))
    comum.tabela([[x.produto, num(100 * x.estagio1), num(100 * x.estagio1_pd_x5), num(100 * x.estagio2), num(100 * x.estagio3)] for x in c.itertuples()],
                 ["Produto", "Estágio 1, %", "Estágio 1, PD 5×, %", "Estágio 2, %", "Estágio 3, %"])

with abas[4]:
    s = cal["satelites_diagnosticos"]
    p = s[s.origem == "próprio"]
    st.markdown(f"**{inteiro(len(p))} de {inteiro(len(s))} células** têm satélite próprio. As demais herdam o agregado.")
    comum.tabela([[rotulos.celula(x.celula), inteiro(x.n), inteiro(x.n_variaveis), num(x.r2), num(x.r2_fora), num(x.reqm_fora)] for x in p.itertuples()],
                 ["Célula", "Observações", "Variáveis", "R²", "R² fora da amostra", "REQM fora da amostra"])
