import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import comum
from comum import inteiro, num, valor
from prismo.relatorio import dados, formato, rotulos, textos
from prismo.relatorio.dados import csv
from prismo.relatorio.figuras import FONTES_CASCATA

f = comum.filtros()
b = f.b
perda = comum.so_economica_e_contabil(f.perda)
st.caption("As decomposições usam a carteira constante, a leitura condicional, um ano e o nível de 99,9%. Só a escolha da perda se aplica.")
euler_aba, fontes_aba, maiores_aba, cenarios_aba = st.tabs(["Contribuições de Euler", "Capital por fonte", "Maiores contribuintes", "Cenários da cauda"])

with euler_aba:
    recortes = {"tipo_pessoa": "Tipo de pessoa", "secao_cnae": "Seção CNAE", "modalidade": "Modalidade", "estagio": "Estágio", "tipo_garantia": "Garantia"}
    rec = st.selectbox("Recorte", list(recortes), format_func=recortes.get, key="recorte")
    e = b.csv("euler_1a")
    g = e[(e.perda == perda) & (e.recorte == rec)].sort_values("contribuicao_es", ascending=False)
    nomes = [rotulos.categoria(rec, c) for c in g.categoria]
    comum.barras_h(nomes, g.pct_es, f"% do ES de 99,9%, perda {rotulos.PERDA[perda].lower()}")
    u = comum.unidade()
    comum.tabela([[n, num(r.pct_saldo), valor(r.perda_esperada), valor(r.contribuicao_es), num(r.pct_es), valor(r.capital_alocado), num(r.pct_capital)] for n, r in zip(nomes, g.itertuples())],
                 ["Categoria", "% saldo", f"Perda esperada, {u}", f"Contribuição ao ES, {u}", "% ES", f"Capital alocado, {u}", "% capital"])

with fontes_aba:
    t = b.csv("fontes_1a")
    t = t[t.perda == perda]
    ef = t.set_index("fonte").efeito * comum.escala()
    total, fator = ef["Capital completo"], ef["Fator do banco"]
    nomes, base, altura = [], [], []
    ac = 0.0
    presentes = {fonte: curto for fonte, curto in FONTES_CASCATA.items() if fonte in ef.index}  # a migração só existe na perda econômica
    for fonte, curto in presentes.items():
        nomes.append(curto.replace("\n", " "))
        base.append(ac)
        altura.append(ef[fonte])
        ac += ef[fonte]
    nomes += ["Sem o fator da instituição", "Fator da instituição", "Capital completo"]
    base += [0, total - fator, 0]
    altura += [total - fator, fator, total]
    cores = [comum.CLARO] * len(presentes) + [comum.MEDIO, comum.PALIDO, comum.MARINHO]
    fig = go.Figure(go.Bar(x=nomes, y=altura, base=base, marker={"color": cores, "line": {"color": comum.MARINHO, "width": 1}, "pattern": {"shape": [""] * (len(presentes) + 1) + ["/", ""]}},
                           text=[num(v) for v in altura], textposition="outside", cliponaxis=False, customdata=[num(v) for v in altura], hovertemplate="%{x}<br>%{customdata}<extra></extra>"))
    fig.update_yaxes(title=f"Capital de um ano ({comum.unidade()})")
    comum.grafico(fig, 460)
    u = comum.unidade()
    comum.tabela([[r.fonte.replace("Fator do banco", "Fator da instituição"), valor(r.capital_sem), valor(r.efeito), valor(r.ep_efeito), num(r.pct_capital)] for r in t.itertuples()],
                 ["Fonte", f"Capital sem a fonte, {u}", f"Efeito, {u}", f"Erro-padrão, {u}", "% do capital"])
    st.caption("Cada fonte é desligada uma por vez. O fator da instituição é um ajuste de nível sobre a PD e aparece à parte.")

with maiores_aba:
    g, resto = dados.maiores_contribuintes(b, perda)
    nomes = [f"Devedor {i:02d}" for i in range(1, len(g) + 1)]
    comum.barras_h(nomes, g.pct_es, f"% do ES de 99,9%, perda {rotulos.PERDA[perda].lower()}")
    u = comum.unidade()
    linhas = [[n, inteiro(r.operacoes), valor(r.saldo), valor(r.contribuicao_es), num(r.pct_es), valor(r.capital_alocado), num(r.pct_capital)]
              for n, r in zip(nomes + ["Demais, com as reposições"], [*g.itertuples(), resto])]
    comum.tabela(linhas, ["Devedor", "Operações", f"Saldo, {u}", f"Contribuição ao ES, {u}", "% ES", f"Capital alocado, {u}", "% capital"])
    st.caption("Os devedores são hipotéticos e aparecem numerados pela ordem de contribuição.")

with cenarios_aba:
    st.caption("Cenários de maior peso no ES da perda econômica, na carteira constante e leitura condicional.")
    h = st.radio("Horizonte dos cenários", [1, b.principal["horizonte_anos"]], format_func=lambda a: f"{a} ano{'s' if a > 1 else ''}", horizontal=True, key="h_cauda")
    c = b.cauda
    c = c[(c.tipo == "economica") & (c.horizonte_anos == h)]
    nomes = sorted((n for n in c.cenario.unique() if n.startswith("E")), key=lambda n: int(n[1:]))
    u = comum.unidade()
    linhas = []
    for n in nomes:
        s = c[c.cenario == n].sort_values("ano")
        r = s.iloc[0]
        linhas.append([f"Cenário {n[1:]}", valor(r.perda), num(r.peso_pct), num(r.prob_excedencia_pct), num(s.meses_em_crise.sum())])
    st.markdown("Clique em um cenário da tabela para ver a narrativa, a trajetória e o destaque no leque.")
    ev = comum.tabela(linhas, ["Cenário", f"Perda, {u}", "Peso, %", "Probabilidade de excedência, %", "Meses em crise"], key="tabela_cauda", on_select="rerun",
                      selection_mode="single-row")
    sel = ev.selection.rows if ev is not None and hasattr(ev, "selection") else []
    k = sel[0] + 1 if sel else 1

    if (b.insumos / "leque.csv").exists():
        q = comum.ler(comum.ler_csv, b.insumos / "leque.csv")
        m = comum.ler(comum.ler_csv, b.insumos / "cauda_mensal.csv")
        m = m[m.horizonte_anos == h]
        variaveis = ["desemprego", "atividade", "selic_real", "cambio", "imoveis", "spread"]
        fig = make_subplots(rows=3, cols=2, subplot_titles=[rotulos.MACRO[v] for v in variaveis], vertical_spacing=0.08)
        for i, v in enumerate(variaveis):
            lin, col = i // 2 + 1, i % 2 + 1
            g = q[q.variavel == v].iloc[:12 * h]
            t = list(range(1, len(g) + 1))
            for baixo, alto, cor, nome in (("p05", "p95", "#DCE7F6", "Faixa de 90%"), ("p25", "p75", comum.PALIDO, "Faixa de 50%")):
                fig.add_trace(go.Scatter(x=t + t[::-1], y=list(g[alto]) + list(g[baixo])[::-1], fill="toself", mode="none", fillcolor=cor, name=nome, legendgroup=nome,
                                         showlegend=i == 0, hoverinfo="skip"), row=lin, col=col)
            fig.add_trace(go.Scatter(x=t, y=g.p50, mode="lines", line={"color": comum.AZUL, "width": 2.5}, name="Mediana", legendgroup="m", showlegend=i == 0,
                                     hovertemplate="mês %{x}, %{y:.3f}<extra>Mediana</extra>"), row=lin, col=col)
            for r in [x for x in range(1, len(nomes) + 1) if x != k] + [k]:
                s = m[(m.variavel == v) & (m.cenario == f"E{r}")].iloc[:12 * h]
                destaque = r == k
                nome = f"Cenário {r}" if destaque else "Demais cenários da cauda"
                fig.add_trace(go.Scatter(x=t, y=s.valor, mode="lines", line={"color": comum.MARINHO if destaque else comum.MEDIO, "width": 2.8 if destaque else 0.8}, name=nome,
                                         legendgroup=nome, showlegend=i == 0 and (destaque or r == (1 if k != 1 else 2)),
                                         hovertemplate="mês %{x}, %{y:.3f}<extra>Cenário " + str(r) + "</extra>"), row=lin, col=col)
        fig.update_xaxes(title="Meses após a data-base", row=3)
        comum.grafico(fig, 860, topo=80)
    else:
        st.info("As trajetórias mensais não estão gravadas. Elas saem junto com o relatório.")

    st.subheader(f"Cenário {k}")
    comum.texto(textos.narrativa(b, h, k))
    s = c[c.cenario == f"E{k}"].sort_values("ano")
    comum.tabela([[inteiro(r.ano), r.regime, num(r.meses_em_crise), num(r.atividade), num(r.desemprego), num(r.selic_real), num(r.ipca), num(r.cambio), num(r.icbr), num(r.imoveis),
                   num(r.spread), num(r.fator_PF), num(r.fator_PJ)] for r in s.itertuples()],
                 ["Ano", "Regime", "Meses em crise", rotulos.MACRO["atividade"], rotulos.MACRO["desemprego"], rotulos.MACRO["selic_real"], rotulos.MACRO["ipca"], rotulos.MACRO["cambio"],
                  rotulos.MACRO["icbr"], rotulos.MACRO["imoveis"], rotulos.MACRO["spread"], "Fator PF, desvios", "Fator PJ, desvios"])
    if (b.insumos / "cauda_crise.json").exists():
        with st.expander("Cenário de crise"):
            comum.texto(textos.narrativa_crise(b, h))
