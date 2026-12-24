import numpy as np
import plotly.graph_objects as go
import streamlit as st

import comum
from comum import num, valor
from prismo.relatorio import formato, rotulos, textos
from prismo.relatorio.figuras import _densidade

f = comum.filtros()
b, anos, perda = f.b, f.anos, f.perda
nivel = {0.99: "99%", 0.999: "99,9%"}[f.nivel]
plural = f"{anos} ano{'s' if anos > 1 else ''}"

st.subheader(f"Perda {rotulos.PERDA[perda].lower()} acumulada em {plural}, nível de {nivel}")
m = b.m(anos, perda, f.evolucao, f.leitura, f.nivel)
for coluna, (nome, k) in zip(st.columns(4), (("Perda esperada", "perda_esperada"), (f"VaR {nivel}", "var"), (f"ES {nivel}", "es"), (f"Capital {nivel}", "capital"))):
    with coluna.container(border=True):
        st.metric(f"{nome}, {comum.unidade_md()}", valor(m[k]))
        if not formato.normalizado():
            st.caption(f"{num(m[f'{k}_pct_pr'])}% do PR")

# ---------------------------------------------------------------- distribuição
st.subheader("Distribuição de perdas")
series = [("Estocástico", b.distribuicao(f.rodada), comum.MARINHO, "solid", (m.perda_esperada, m["var"]))]
if f.evolucao == "constante":
    arq = b.insumos / "distribuicao_icaap_estresse.parquet"
    if arq.exists():
        ref = b.csv("cenarios")
        r = ref[(ref.cenario == "icaap_estresse") & (ref.horizonte_anos == anos) & (ref.perda == perda)]
        marcas = (r.iloc[0].perda_esperada, r.iloc[0]["var_99" if f.nivel == 0.99 else "var_999"]) if len(r) else None
        series.append(("ICAAP estresse", comum.ler(comum.ler_parquet, arq), comum.MEDIO, "dash", marcas))
    else:
        st.info("A distribuição do ICAAP estresse não está gravada. Ela sai junto com o relatório.")

e = comum.escala()
amostras = []
for nome, d, cor, traco, marcas in series:
    d = d[d.horizonte_anos == anos]
    amostras.append((nome, e * d[perda].to_numpy(), d.peso.to_numpy(), cor, traco, marcas))


def limites(x, w):
    o = np.argsort(x)
    ac = np.cumsum(w[o]) / w.sum()
    return x[o][np.searchsorted(ac, 0.0005)], x[o][min(np.searchsorted(ac, 0.9999), len(x) - 1)]


lo = min(limites(x, w)[0] for _, x, w, *_ in amostras)
hi = max([limites(x, w)[1] for _, x, w, *_ in amostras] + [e * marcas[1] for *_, marcas in amostras if marcas])
folga = 0.06 * (hi - lo)
grade = np.linspace(lo - folga, hi + folga, 600)
curvas = [(_densidade(x, w, grade), nome, cor, traco, marcas) for nome, x, w, cor, traco, marcas in amostras]
topo = max(c[0].max() for c in curvas)

fig = go.Figure()
pe, var = e * m.perda_esperada, e * m["var"]
cauda = grade >= var
fig.add_trace(go.Scatter(x=grade[cauda], y=curvas[0][0][cauda], fill="tozeroy", mode="none", fillcolor=comum.CLARO, name="Cauda além do VaR", hoverinfo="skip"))
for dens, nome, cor, traco, marcas in curvas:
    fig.add_trace(go.Scatter(x=grade, y=dens, mode="lines", name=nome, line={"color": cor, "dash": traco, "width": 2}, hovertemplate="%{x:.3f}<extra>" + nome + "</extra>"))
    if marcas:
        altura = topo * (1.0 if nome == "Estocástico" else 0.82)
        for rotulo, v, ponto in (("PE", e * marcas[0], "dot"), (f"VaR {nivel}", e * marcas[1], "solid")):
            fig.add_trace(go.Scatter(x=[v, v], y=[0, altura], mode="lines", line={"color": cor, "dash": ponto, "width": 1.2}, showlegend=False,
                                     hovertemplate=f"{rotulo} {nome} {num(v)}<extra></extra>"))
            fig.add_annotation(x=v, y=altura, yshift=10 + (14 if nome == "Estocástico" else 0), text=f"{rotulo} {num(v)}", showarrow=False, font={"color": cor})
fig.add_annotation(x=var, y=topo * 1.2, ax=pe, ay=topo * 1.2, xref="x", yref="y", axref="x", ayref="y", text="", showarrow=True, arrowhead=2, arrowside="end+start",
                   arrowcolor=comum.MARINHO)
fig.add_annotation(x=(pe + var) / 2, y=topo * 1.2, yshift=12, text=f"PI (capital {'econômico' if perda == 'economica' else ''}) {num(e * m.capital)}".replace(" )", ")"),
                   showarrow=False, font={"color": comum.MARINHO})
fig.update_xaxes(title=f"Perda {rotulos.PERDA[perda].lower()} em {plural} ({comum.unidade()})")
fig.update_yaxes(showticklabels=False, showgrid=False, range=[0, topo * 1.38], title=None)
comum.grafico(fig, 460)
if f.evolucao != "constante":
    st.caption("O ICAAP estresse só é gravado para a carteira constante e não aparece no runoff.")
else:
    st.caption("PE é a perda esperada e PI a perda inesperada, a distância entre o VaR e a PE. O ICAAP estresse usa a carteira constante na leitura condicional.")

# ---------------------------------------------------------------- réguas
st.subheader("Réguas de capital por tipo de pessoa")
a = b.csv("asrf").set_index("tipo_pessoa")
grupos = [g for g in ("PF", "PJ", "Total") if g in a.index]
fig = go.Figure()
for (col, nome), cor in zip((("motor_pct", "PRISMO condicional"), ("motor_pct_incondicional", "PRISMO incondicional"), ("vasicek_filme_pct", "Vasicek-filme"), ("asrf_pct", "ASRF (Basileia)")),
                            comum.CORES):
    fig.add_trace(go.Bar(x=[rotulos.PESSOA[g] for g in grupos], y=a.loc[grupos, col], name=nome, marker_color=cor, text=[num(v) for v in a.loc[grupos, col]], textposition="outside",
                         hovertemplate="%{y:.3f}%<extra>" + nome + "</extra>"))
fig.update_yaxes(title="% da exposição")
comum.grafico(fig, 380)
comum.tabela([[rotulos.PESSOA[g], *[num(a.loc[g, c]) for c in ("motor_pct", "motor_pct_incondicional", "vasicek_filme_pct", "asrf_pct")]] for g in grupos],
             ["Carteira", "PRISMO condicional", "PRISMO incondicional", "Vasicek-filme", "ASRF"])
st.caption("Capital de um ano a 99,9%, em % da exposição. A comparação usa a rodada própria da régua regulatória.")

st.subheader("Três achados principais")
comum.texto(textos.achados(b))
st.caption("Os achados são os do sumário do relatório, com carteira constante, um ano, perda econômica e nível de 99,9%. Não mudam com os filtros.")
