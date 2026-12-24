import plotly.graph_objects as go
import streamlit as st

import comum
from comum import inteiro, num, valor
from prismo.relatorio import dados, formato, rotulos

f = comum.filtros()
b, o = f.b, f.b.carteira
total = o.saldo.sum()

st.caption(f"Base hipotética de {inteiro(len(o))} operações, carteira doméstica na data-base. Saldo total de {valor(total)} ({comum.unidade_md()}). "
           "Carteira, leitura, horizonte, perda e nível não se aplicam a esta página.")

st.subheader("Composição")
recortes = [("Tipo de pessoa", o.tipo_pessoa, rotulos.PESSOA.get, False), ("Modalidade", o.modalidade, lambda k: rotulos.categoria("modalidade", k), False),
            ("Seção CNAE", dados.secoes(o), lambda k: rotulos.categoria("secao_cnae", k), False), ("Estágio", o.estagio, lambda k: f"Estágio {k}", True),
            ("Garantia", o.tipo_garantia, lambda k: rotulos.GARANTIAS.get(k, k), False)]
for aba, (titulo, chave, rotulo, por_chave) in zip(st.tabs([r[0] for r in recortes]), recortes):
    with aba:
        g = dados.composicao(o, chave, por_chave)
        nomes = [rotulo(k) for k in g.index]
        comum.barras_h(nomes, 100 * g.saldo / total, "% do saldo")
        linhas = [[n, valor(r.saldo), num(100 * r.saldo / total), inteiro(r.n), num(100 * r.prov / r.saldo)] for n, r in zip(nomes, g.itertuples())]
        linhas.append(["Total", valor(total), num(100.0), inteiro(len(o)), num(100 * o.provisao.sum() / total)])
        comum.tabela(linhas, [titulo, f"Saldo, {comum.unidade()}", "% do saldo", "Operações", "Provisão, %"])

st.subheader("Concentração")
conc = dados.concentracao(o)
comum.barras_h([n for n, _ in conc], [v for _, v in conc], "% do saldo")
comum.tabela([[n, num(v)] for n, v in conc], ["Grupos econômicos", "% do saldo"])

st.subheader("Fator específico da instituição")
fb = dados.fator_banco(f.cal, b.cnpj)
nomes = [rotulos.categoria("modalidade", m) for m in fb.modalidade]
fig = go.Figure(go.Scatter(x=fb.fator, y=nomes, mode="markers", marker={"size": 10, "color": comum.MARINHO}, name="Fator, IC 95%",
                           error_x={"type": "data", "symmetric": False, "array": fb.ic_sup - fb.fator, "arrayminus": fb.fator - fb.ic_inf, "color": comum.MEDIO},
                           hovertemplate="%{y}<br>%{x:.3f}<extra></extra>"))
fig.add_vline(x=1.0, line_dash="dot", line_color=comum.AZUL)
fig.update_xaxes(title="Fator sobre a PD de mercado")
fig.update_yaxes(autorange="reversed", automargin=True)
comum.grafico(fig, 90 + 28 * len(fb))
comum.tabela([[n, num(r.fator), num(r.ic_inf), num(r.ic_sup), num(r.fator_media)] for n, r in zip(nomes, fb.itertuples())],
             ["Modalidade", "Fator", "IC 95% inferior", "IC 95% superior", "Média desde 2014"])
st.caption("O fator multiplica a PD de mercado de cada célula pela razão histórica entre o atraso da instituição e o do sistema na modalidade.")

st.subheader("Conciliação com o IF.data")
pub = b.perfil["modalidade"]
mod = o.groupby("modalidade").saldo.sum() / total
chaves = sorted(pub, key=pub.get, reverse=True)
nomes = [rotulos.categoria("modalidade", k) for k in chaves]
fig = go.Figure([go.Bar(y=nomes, x=[100 * pub[k] for k in chaves], orientation="h", name="IF.data", marker_color=comum.CLARO, hovertemplate="%{x:.3f}%<extra>IF.data</extra>"),
                 go.Bar(y=nomes, x=[100 * mod.get(k, 0.0) for k in chaves], orientation="h", name="Base hipotética", marker_color=comum.MARINHO,
                        hovertemplate="%{x:.3f}%<extra>Base hipotética</extra>")])
fig.update_xaxes(title="% do saldo")
fig.update_yaxes(autorange="reversed", automargin=True)
comum.grafico(fig, 110 + 38 * len(chaves))
comum.tabela([[n, num(100 * pub[k]), num(100 * mod.get(k, 0.0))] for n, k in zip(nomes, chaves)], ["Modalidade", "IF.data, %", "Base hipotética, %"])
aberturas = {"tipo_pessoa": "Tipo de pessoa", "modalidade_PF": "Modalidade PF", "modalidade_PJ": "Modalidade PJ", "rating": "Nível de risco AA–H", "porte": "Porte",
             "cnae_secao": "Seção CNAE", "regiao_uf": "Região e UF", "uf": "Região e UF", "faixa_prazo": "Faixa de prazo", "indexador": "Indexador", "provisao": "Provisão",
             "provisao_total": "Provisão", "tipo_garantia": "Garantia", "estagio": "Estágio"}
comum.tabela([[aberturas.get(r.abertura, r.abertura), comum.data_br(r.data_base), valor(r.soma_original), valor(r.total_referencia), num(r.diferenca_pct)] for r in b.conciliacao.itertuples()],
             ["Abertura", "Data-base", f"Soma publicada, {comum.unidade()}", f"Referência, {comum.unidade()}", "Diferença, %"])
