import pandas as pd
import streamlit as st

import comum
from comum import num, valor
from prismo.relatorio import formato, rotulos, textos

f = comum.filtros()
b = f.b
perda = comum.so_economica_e_contabil(f.perda)
t = b.csv("tornado")
t = t[t.perda == perda]
t = t.loc[t.dif_capital.abs().sort_values(ascending=False).index]
st.caption(f"Capital de um ano a 99,9% da carteira constante, com cada premissa nos extremos da faixa, uma por vez. Capital de referência de {valor(t.capital_padrao.iloc[0])} ({comum.unidade_md()}).")

mostrar = st.checkbox("mostrar variante descartada", key="descartada")
descartada = t.premissa == rotulos.DESCARTADA
t = pd.concat([t[~descartada], t[descartada]]) if mostrar else t[~descartada]
nomes = [rotulos.premissa(r.premissa, r.valor) for r in t.itertuples()]
if perda == "economica":
    comum.texto(textos.sensibilidades(b))
if mostrar:
    st.warning("A variante descartada, na última linha, " + rotulos.NOTA_DESCARTADA)

n = st.slider("Premissas no gráfico", 5, len(t), min(15, len(t)), key="n_tornado")
parte = t.head(n)
nomes_g = nomes[:n]
if mostrar and n < len(t):
    parte, nomes_g = pd.concat([parte, t.tail(1)]), nomes_g + nomes[-1:]
cores = [comum.PALIDO if r.premissa == rotulos.DESCARTADA else comum.MARINHO if r.dif_capital_pct > 0 else comum.MEDIO for r in parte.itertuples()]
comum.barras_h(nomes_g, parte.dif_capital_pct, f"Variação do capital da perda {rotulos.PERDA[perda].lower()}, %", cores)

u = comum.unidade()
comum.tabela([[n_, valor(r.capital), valor(r.dif_capital), valor(r.ep_dif_capital), num(r.dif_capital_pct)] for n_, r in zip(nomes, t.itertuples())],
             ["Premissa", f"Capital, {u}", f"Variação, {u}", f"Erro-padrão, {u}", "Variação, %"])
st.caption("O erro-padrão é o da diferença pareada.")
