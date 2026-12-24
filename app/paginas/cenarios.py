import plotly.graph_objects as go
import streamlit as st

import comum
from comum import num, valor
from prismo.relatorio import formato, rotulos, textos

f = comum.filtros()
b = f.b
perda = comum.so_economica_e_contabil(f.perda)
c = b.csv("cenarios")
horizontes = sorted(c.horizonte_anos.unique())
anos = f.anos
if anos not in horizontes:
    anos = horizontes[0]
    st.info(f"Os cenários determinísticos são gravados para {' e '.join(str(h) for h in horizontes)} anos. A página mostra o horizonte de {anos} ano.")
st.caption("Os cenários usam a carteira constante e a leitura condicional. Os cenários NGFS atingem apenas a pessoa jurídica.")

nivel = {0.99: "99%", 0.999: "99,9%"}[f.nivel]
col_var = "var_99" if f.nivel == 0.99 else "var_999"
t = c[(c.horizonte_anos == anos) & (c.perda == perda)]
nomes = [rotulos.CENARIOS[x] for x in t.cenario]

fig = go.Figure()
for col, nome, cor in (("perda_esperada", "Perda esperada", comum.CLARO), (col_var, f"VaR {nivel}", comum.AZUL), ("capital_999", "Capital 99,9%", comum.MARINHO)):
    v = [comum.escala() * x for x in t[col]]
    fig.add_trace(go.Bar(x=nomes, y=v, name=nome, marker_color=cor, customdata=[num(x) for x in v], hovertemplate="%{x}<br>%{customdata}<extra>" + nome + "</extra>"))
fig.update_yaxes(title=f"Perda {rotulos.PERDA[perda].lower()} em {anos} ano{'s' if anos > 1 else ''} ({comum.unidade()})")
comum.grafico(fig, 440)

u = comum.unidade()
comum.tabela([[rotulos.CENARIOS[r.cenario], valor(r.perda_esperada), valor(getattr(r, col_var)), valor(r.capital_999), num(r.razao_var_999), num(r.razao_capital_999),
               num(r.percentil_da_esperada)] for r in t.itertuples()],
             ["Cenário", f"Perda esperada, {u}", f"VaR {nivel}, {u}", f"Capital 99,9%, {u}", "VaR 99,9% sobre o estocástico", "Capital sobre o estocástico", "Percentil"])
st.caption("O percentil é o da perda esperada do cenário na distribuição estocástica. O capital e as razões são gravados só a 99,9%.")
comum.texto(textos.cenarios(b))
