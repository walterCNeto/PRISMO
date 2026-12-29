"""Demonstração com base simulada ou enviada. A base e os resultados vivem só em st.session_state: nada vai para disco, log ou cache."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import comum
from comum import inteiro, num
from prismo.base import internos
from prismo.motor import interno
from prismo.relatorio import rotulos
from prismo.relatorio.figuras import _densidade
from prismo.uso import execucao, layout_publico, segmentos

AVISO_SIGILO = ("Use apenas bases hipotéticas. Não envie dados reais de clientes (sigilo bancário e LGPD). Para uso com carteira real, o PRISMO é instalado no "
                "ambiente do próprio banco.")
AVISO_INTERNOS = "Campos internos validados e conciliados. Entram no cálculo só no modo interno, escolhido em \"Rodar\"; o modo mercado não os usa."
PARAMETROS = {"mercado": "Mercado (v1)", "interno": "Interno (parâmetros do banco)"}
MODOS = ["Exemplo guiado", "Validar minha base", "Rodar"]
EXEMPLO, MINHA = "Base de exemplo do segmento", "Minha base validada"
RECORTES = {"modalidade": "Modalidade", "secao_cnae": "Setor (seção CNAE)", "tipo_pessoa": "Tipo de pessoa", "tipo_garantia": "Garantia", "estagio": "Estágio", "grupo": "Maiores grupos"}
s = st.session_state

# resultados guardados na sessão sobrevivem à atualização do app: incremente a cada mudança de campos de Resultados ou das suas tabelas
FORMATO_RESULTADO = 4
CAMPOS = ("segmento", "operacoes", "medidas", "distribuicao", "provisao", "euler", "fontes", "top10", "segundos", "modo", "premissas", "ttc_pit")
COLUNAS_MEDIDAS = {"perda", "capital"} | {f"{k}{v}" for k in ("perda_esperada", "var", "es", "var_ic_inf", "var_ic_sup") for v in ("", "_bruta", "_total")}
ATUALIZADO = "O app foi atualizado; rode de novo."
TEXTO_IC = ("IC 95%: faixa em que o VaR tende a ficar quando se repete o sorteio dos cenários. Mede só o ruído da simulação, não a incerteza da base ou do modelo.")


def guardado(chave: tuple):
    """O resultado da sessão, se for do formato atual; o de outra versão é descartado com aviso."""
    item = s.get("uso_res", {}).get(chave)
    if item is None:
        return None
    if isinstance(item, tuple) and len(item) == 2 and item[0] == FORMATO_RESULTADO:
        r = item[1]
        if all(hasattr(r, c) for c in CAMPOS) and COLUNAS_MEDIDAS <= set(r.medidas.columns):
            return r
    del s["uso_res"][chave]
    st.warning(ATUALIZADO)
    return None


@st.cache_data(show_spinner=False)          # só arquivos do pacote, nunca a base enviada
def arquivos(segmento: str) -> tuple[bytes, ...]:
    return (execucao.base_exemplo(segmento), layout_publico.modelo_csv(), layout_publico.dicionario_xlsx(),
            execucao.base_exemplo(segmento, com_internos=True), layout_publico.modelo_csv(com_internos=True),
            layout_publico.modelo_definicoes(), layout_publico.modelo_curva())


@st.cache_data(show_spinner=False)
def base_de_exemplo(segmento: str) -> pd.DataFrame:
    return execucao.tipar(execucao.ler_arquivo(execucao.base_exemplo(segmento), "base.csv"))


@st.cache_resource(show_spinner="Preparando o motor (só na primeira vez no servidor)")
def aquecer() -> None:
    """Compila as funções numba com 10 operações e 50 cenários, para o primeiro cálculo não pagar a compilação."""
    b = layout_publico.exemplos()
    amostra = pd.concat([b[b.tipo_pessoa == "PF"].head(5), b[b.tipo_pessoa == "PJ"].head(5)], ignore_index=True)
    with comum.TRAVA_MOTOR:
        execucao.executar(execucao.tipar(amostra), "S3", cenarios=50)


def csv_br(t: pd.DataFrame) -> bytes:
    return t.to_csv(index=False, sep=";", decimal=",", float_format="%.3f").encode("utf-8-sig")


def validar_envio(base, definicoes, curva) -> None:
    """`base`, `definicoes`, `curva`: (conteúdo, nome) ou None. O resultado fica só na sessão."""
    s.uso_base = s.uso_relatorio = s.uso_erro = s.uso_interno = s.uso_modo_interno = None
    s.uso_res = {k: v for k, v in s.get("uso_res", {}).items() if k[0] != MINHA}
    try:
        df = execucao.ler_arquivo(*base)
        d = internos.ler_definicoes(definicoes[0]) if definicoes else None
        c = execucao.ler_curva(*curva) if curva else None
        rel = execucao.validar_base(df, execucao.carregar_parametros()[0], d, c)
        s.uso_relatorio = (rel.ok, rel.resumo(), rel.to_dataframe(), rel.por_operacao())
        s.uso_base = execucao.tipar(df) if rel.ok else None
        if rel.ok and d is not None and (internos.tem_campo_interno(df) or c is not None):
            s.uso_modo_interno = (execucao.tipar(df, com_internos=True), interno.Internos(d, c))      # só na sessão
        if internos.tem_campo_interno(df) or c is not None:
            conciliacao = internos.conciliar(df) if rel.ok and internos.tem_parametro_interno(df) else None
            s.uso_interno = (conciliacao, df.attrs.get("sinonimos", {}))
        else:
            s.uso_interno = (None, df.attrs.get("sinonimos", {})) if df.attrs.get("sinonimos") else None
        s.uso_tem_interno = internos.tem_campo_interno(df) or c is not None
    except ValueError as e:
        s.uso_erro = str(e)
    except Exception as e:
        s.uso_erro = f"Não foi possível validar o arquivo ({type(e).__name__})."


def mostrar_internos() -> None:
    conciliacao, sinonimos = s.uso_interno
    if sinonimos:
        st.caption("Colunas reconhecidas por nome equivalente: " + ", ".join(f"{a} → {b}" for a, b in sinonimos.items()) + ".")
    if s.get("uso_tem_interno") and s.uso_base is not None:
        st.info(AVISO_INTERNOS)
    if conciliacao is None:
        return
    st.subheader("Conciliação da provisão")
    st.caption("Provisão informada contra PD × LGD × EAD pelos parâmetros internos: pd_12m no estágio 1, pd_lifetime no 2 e, no 3, PD = 1 com lgd_default_atual. "
               "EAD = saldo_devedor + ccf × limite_disponivel (sem ccf, só o saldo). Percentuais sobre o saldo das operações conciliadas; operação sem todos os "
               "parâmetros fica fora e reduz a cobertura. Diferença = informada − parâmetros, em pontos percentuais.")
    t = conciliacao.copy()
    for c in t.columns[4:]:
        t[c] = t[c].map(num, na_action="ignore")
    t.columns = ["Modalidade", "Estágio", "Operações", "Conciliadas", "Cobertura, % do saldo", "Provisão informada, %", "Pelos parâmetros, %", "Diferença, p.p."]
    st.dataframe(t, hide_index=True, width="stretch")
    st.download_button("Conciliação da provisão (CSV)", csv_br(conciliacao), "conciliacao_provisao_prismo.csv", "text/csv", on_click="ignore")


def com_guia(guiado: bool, texto: str):
    """Coluna do resultado; no exemplo guiado, a explicação fica ao lado."""
    if not guiado:
        return st.container()
    resultado, guia = st.columns([3, 1.3])
    guia.info(texto)
    return resultado


def rodar(base: pd.DataFrame, segmento: str, chave: tuple, entradas: interno.Internos | None = None) -> None:
    barra = st.progress(0.0, text="Aguardando a vez")
    try:
        with comum.TRAVA_MOTOR:
            r = execucao.executar(base, segmento, avancar=lambda f, t: barra.progress(f, text=t), internos=entradas)
            s.setdefault("uso_res", {})[chave] = (FORMATO_RESULTADO, r)
    except Exception as e:                      # sem traceback: a mensagem do erro pode trazer dados da base e não vai para o log
        st.error(f"Não foi possível rodar esta base ({type(e).__name__}). Confira o relatório de validação e os campos da base.")
    barra.empty()


def distribuicao(r, perda: str, m) -> None:
    x, w = r.distribuicao[perda].to_numpy(), r.distribuicao.peso.to_numpy()
    o = np.argsort(x)
    ac = np.cumsum(w[o]) / w.sum()
    lo, hi = x[o][np.searchsorted(ac, 0.0005)], max(x[o][min(np.searchsorted(ac, 0.9999), len(x) - 1)], m["var"])
    folga = 0.06 * (hi - lo) or 1.0
    grade = np.linspace(lo - folga, hi + folga, 500)
    if np.ptp(x) == 0:
        st.info("Todos os cenários dão a mesma perda: não há distribuição para desenhar.")
        return
    y = _densidade(x, w, grade)
    pe, var, topo = m.perda_esperada, m["var"], y.max()
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=grade[grade >= var], y=y[grade >= var], fill="tozeroy", mode="none", fillcolor=comum.CLARO, name="Cauda além do VaR", hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=grade, y=y, mode="lines", name="Distribuição", line={"color": comum.MARINHO, "width": 2}, hovertemplate="%{x:.3f}<extra></extra>"))
    for rotulo, v, traco in (("PE", pe, "dot"), ("VaR 99,9%", var, "solid")):
        fig.add_trace(go.Scatter(x=[v, v], y=[0, topo], mode="lines", line={"color": comum.MARINHO, "dash": traco, "width": 1.2}, showlegend=False,
                                 hovertemplate=f"{rotulo} {num(v)}<extra></extra>"))
        fig.add_annotation(x=v, y=topo, yshift=10, text=f"{rotulo} {num(v)}", showarrow=False, font={"color": comum.MARINHO})
    fig.add_annotation(x=var, y=topo * 1.2, ax=pe, ay=topo * 1.2, xref="x", yref="y", axref="x", ayref="y", text="", showarrow=True, arrowhead=2, arrowside="end+start",
                       arrowcolor=comum.MARINHO)
    fig.add_annotation(x=(pe + var) / 2, y=topo * 1.2, yshift=12, text=f"Capital {num(m.capital)}", showarrow=False, font={"color": comum.MARINHO})
    liquida = " líquida da provisão do estágio 3" if perda == "economica" else ""
    fig.update_xaxes(title=f"Perda {rotulos.PERDA[perda].lower()}{liquida} em 1 ano (% da exposição)")
    fig.update_yaxes(showticklabels=False, showgrid=False, range=[0, topo * 1.38])
    comum.grafico(fig, 420)


BRUTA, TOTAL = ("Bruta", "_bruta"), ("Líquida de toda a provisão", "_total")
LEITURAS = {"economica": (BRUTA, ("Líquida do estágio 3 (perda econômica)", ""), TOTAL),
            "contabil": (BRUTA, ("Perda contábil (como nas demais páginas)", ""), TOTAL),
            "default": (BRUTA,)}


def nome_medida(coluna: str) -> str:
    """Nome no CSV: a leitura sem sufixo é a líquida do estágio 3 (na contábil, a das demais páginas)."""
    if coluna in ("perda", "capital"):
        return coluna
    for sufixo, nome in (("_bruta", "_bruta"), ("_total", "_liquida_de_toda_provisao")):
        if coluna.endswith(sufixo):
            return coluna.removesuffix(sufixo) + nome
    return coluna + "_liquida_estagio3"


def resultados(r, guiado: bool, origem: str) -> None:
    st.divider()
    st.caption(f"Segmento {r.segmento} · {inteiro(r.operacoes)} operações · {origem.lower()} · 10 maiores grupos: {num(r.top10)}% do saldo · {inteiro(execucao.CENARIOS)} cenários, "
               f"1 ano, carteira constante, leitura condicional · calculado em {inteiro(r.segundos)} s")
    if r.modo == "interno":
        st.info("Modo interno: os parâmetros informados pelo banco definem o nível de cada operação; a dinâmica macro, setorial e de regime é a do PRISMO.")
        with st.expander("Premissas do modo interno"):
            st.markdown("\n".join(f"- {p}" for p in r.premissas))
    if r.ttc_pit is not None:
        st.subheader("Deslocamento TTC → PIT por célula")
        st.caption("A PD informada é TTC: a cada célula se soma, no logit, a distância entre a PD de hoje e a de longo prazo dos modelos satélite. As duas últimas "
                   "colunas são a média da PD interna de 12 meses (peso: saldo), antes e depois.")
        t = r.ttc_pit.copy()
        t["celula"] = [c.replace("|", " · ") for c in t.celula]
        for c in t.columns[2:]:
            t[c] = t[c].map(num, na_action="ignore")
        t.columns = ["Célula", "Operações", "Deslocamento (logit)", "PD de longo prazo, %", "PD na partida, %", "PD interna TTC, %", "PD convertida PIT, %"]
        st.dataframe(t, hide_index=True, width="stretch")
        st.download_button("Deslocamento TTC → PIT (CSV)", csv_br(r.ttc_pit), "deslocamento_ttc_pit_prismo.csv", "text/csv", on_click="ignore")
    perda = st.radio("Perda", ["economica", "contabil", "default"], format_func=lambda p: rotulos.PERDA[p], horizontal=True, key="perda_uso")
    m = r.medidas.set_index("perda").loc[perda]

    with com_guia(guiado, "**Perda esperada (PE):** a perda média em um ano; é custo do negócio e deve estar no preço e na provisão. A **bruta** é a perda sem abater "
                          "provisão; a **perda econômica** das demais páginas desconta só a provisão do estágio 3; a terceira coluna desconta toda a provisão "
                          "constituída. **VaR 99,9%:** a perda que só é superada em 1 de cada 1.000 cenários. **Capital:** VaR menos PE, o colchão para o ano ruim, "
                          "igual nas três leituras. No dia a dia: compare o capital com o que o conselho aceita comprometer (apetite por risco) e acompanhe a PE "
                          "contra a despesa de provisão orçada."):
        for coluna, (titulo, sufixo) in zip(st.columns(len(LEITURAS[perda])), LEITURAS[perda]):
            with coluna.container(border=True):
                st.markdown(f"**{titulo}**")
                st.metric("Perda esperada, % da exposição", num(m[f"perda_esperada{sufixo}"]))
                st.metric("VaR 99,9%, % da exposição", num(m[f"var{sufixo}"]))
                st.caption(f"IC 95%: {num(m[f'var_ic_inf{sufixo}'])} a {num(m[f'var_ic_sup{sufixo}'])}")
        with st.container(border=True):
            st.metric("Capital 99,9%, % da exposição", num(m.capital))
        st.caption(TEXTO_IC)
        if perda == "default":
            st.caption("A perda por default é sempre bruta: nenhuma provisão é abatida.")
        else:
            st.caption(f"A provisão constituída da base soma {num(r.provisao)}% da exposição. Valor líquido negativo indica provisão acima da perda estimada."
                       + (" A perda contábil desconta a provisão do estágio 3 e a dos estágios 1 e 2 calculada pelo modelo na data-base." if perda == "contabil" else ""))
        fo = r.fontes[r.fontes.perda == perda]
        if len(fo):
            st.caption(f"Erro-padrão de simulação do capital: {num(fo[fo.fonte == 'Capital completo'].ep_efeito.iloc[0])} p.p. A rodada completa usa 10.000 cenários.")

    st.subheader("Distribuição de perdas")
    with com_guia(guiado, "Cada ponto do eixo é uma perda possível no próximo ano; a altura mostra o quanto ela é provável. A distância entre PE e VaR é o capital. "
                          "Uma cauda longa à direita indica que um ano ruim custa muito mais que o ano médio: é o que os testes de estresse e o plano de capital "
                          "precisam cobrir."):
        distribuicao(r, perda, m)

    if perda == "default":
        st.info("A decomposição é calculada para as perdas econômica e contábil. Escolha uma delas para vê-la.")
    else:
        st.subheader("Capital por fonte de risco")
        with com_guia(guiado, "Quanto o capital cai quando cada fonte é desligada: **macro e regimes** (a economia), **fatores setoriais**, **grupos econômicos**, "
                              "**LGD** (queda do valor das garantias), **CCF** (saque de limite na crise), **migração** e **fator da instituição**. A linha de nomes e "
                              "interação é o que nenhuma fonte explica sozinha, em geral concentração. No dia a dia: ataque a maior barra (limite, garantia ou "
                              "diversificação)."):
            fo = r.fontes[(r.fontes.perda == perda) & (r.fontes.fonte != "Capital completo")]
            nomes = [x.replace("Fator do banco", "Fator da instituição") for x in fo.fonte]
            comum.barras_h(nomes, fo.efeito, "Capital atribuído (% da exposição)")
            comum.tabela([[n, num(x.efeito), num(x.pct_capital)] for n, x in zip(nomes, fo.itertuples())], ["Fonte", "Efeito, % da exposição", "% do capital"])

        st.subheader("Quem puxa a cauda")
        with com_guia(guiado, "Contribuição de cada recorte às perdas dos piores cenários. **% saldo** é o tamanho; **% capital** é o risco. Onde o capital passa "
                              "muito do saldo, há concentração de risco: candidatos a limite menor, preço maior ou mais garantia. Onde fica abaixo, há espaço para "
                              "crescer. Veja modalidade e setor para o apetite por risco e os maiores grupos para os limites por cliente."):
            rec = st.selectbox("Recorte", list(RECORTES), format_func=RECORTES.get, key="recorte_uso")
            g = r.euler[(r.euler.perda == perda) & (r.euler.recorte == rec)].sort_values("pct_es", ascending=False)
            nomes = [rotulos.categoria(rec, c) for c in g.categoria]
            comum.barras_h(nomes[:20], g.pct_es.iloc[:20], "% das perdas na cauda de 99,9%")
            comum.tabela([[n, num(x.pct_saldo), num(x.pct_es), num(x.capital_alocado), num(x.pct_capital)] for n, x in zip(nomes, g.itertuples())],
                         ["Categoria", "% saldo", "% da cauda", "Capital, % da exposição", "% capital"])

    st.subheader("Baixar resultados")
    c = st.columns(4)
    medidas = r.medidas.rename(columns=nome_medida)
    cenarios = r.distribuicao.rename(columns={"economica": "economica_liquida_estagio3", "default": "default_bruta"})
    for coluna, rotulo, tabela, nome in ((c[0], "Medidas", medidas, "medidas"), (c[1], "Por fonte", r.fontes, "fontes"), (c[2], "Por recorte", r.euler, "recortes"),
                                         (c[3], "Cenários", cenarios, "cenarios")):
        coluna.download_button(f"{rotulo} (CSV)", csv_br(tabela), f"prismo_{r.segmento.lower()}{'_interno' if r.modo == 'interno' else ''}_{nome}.csv", "text/csv", key=f"baixar_{nome}", on_click="ignore")


# ------------------------------------------------------------------ página
st.markdown("Demonstração do PRISMO sobre base hipotética. A calibragem de mercado é a mesma para todos os segmentos.")
seg = st.selectbox("Segmento", segmentos.SEGMENTOS, index=2, key="segmento_uso")
if segmentos.generico(seg):
    st.warning(f"{seg}: {segmentos.AVISO_GENERICO} (composição típica da carteira e fator da instituição). Régua regulatória e concentração-alvo são as do segmento.")
st.caption(f"Régua da Res. BCB 352: {segmentos.regua(seg)}. Data-base dos parâmetros: {comum.data_br(execucao.data_base())}.")
exemplo, modelo, dicionario, exemplo_i, modelo_i, definicoes_modelo, curva_modelo = arquivos(seg)
c = st.columns(3)
c[0].download_button(f"Base de exemplo {seg} (CSV)", exemplo, f"base_exemplo_{seg.lower()}.csv", "text/csv", on_click="ignore")
c[1].download_button("Modelo de layout, 20 linhas (CSV)", modelo, "modelo_prismo.csv", "text/csv", on_click="ignore")
c[2].download_button("Dicionário de campos (XLSX)", dicionario, "dicionario_prismo.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", on_click="ignore")
with st.expander("Parâmetros internos (opcional): modelos e base de exemplo"):
    st.markdown("A base pode trazer PD, LGD, CCF, maturidade e CNPJ do tomador, nos nomes do PRISMO ou do CreditLens. Com qualquer parâmetro interno, o arquivo de "
                "definições é obrigatório. Depois de validar, \"Rodar\" oferece o modo interno. Os valores das bases de exemplo são sintéticos, e nelas o cnpj_tomador vai vazio. " + AVISO_INTERNOS)
    c = st.columns(4)
    c[0].download_button(f"Base de exemplo {seg} com campos internos (CSV)", exemplo_i, f"base_exemplo_{seg.lower()}_internos.csv", "text/csv", on_click="ignore")
    c[1].download_button("Modelo com campos internos, 20 linhas (CSV)", modelo_i, "modelo_prismo_internos.csv", "text/csv", on_click="ignore")
    c[2].download_button("Arquivo de definições (YAML)", definicoes_modelo, "definicoes_prismo.yaml", "application/yaml", on_click="ignore")
    c[3].download_button("Curva de LGD em default (CSV)", curva_modelo, "curva_lgd_prismo.csv", "text/csv", on_click="ignore")
modo = st.radio("Modo", MODOS, horizontal=True, key="modo_uso")

if modo == "Exemplo guiado":
    st.markdown("A base de exemplo tem 2.000 operações de um banco fictício do segmento. Por ser pequena, é mais concentrada que um banco real, e o capital sai mais alto.")
    chave = (EXEMPLO, seg)
    if st.button("Rodar o exemplo", type="primary", key="rodar_exemplo"):
        rodar(base_de_exemplo(seg), seg, chave)
    if r := guardado(chave):
        resultados(r, True, EXEMPLO)

elif modo == "Validar minha base":
    st.warning(AVISO_SIGILO)
    st.markdown(f"CSV ou XLSX no layout do modelo, até {inteiro(execucao.MAX_LINHAS)} linhas e 10 MB. A data-base das datas é {comum.data_br(execucao.data_base())}.")
    arq = st.file_uploader("Base hipotética", type=["csv", "xlsx"], key="arquivo_uso")
    colunas = st.columns(2)
    arq_def = colunas[0].file_uploader("Arquivo de definições (com parâmetros internos)", type=["yaml", "yml"], key="definicoes_uso")
    arq_curva = colunas[1].file_uploader("Curva de LGD em default (opcional)", type=["csv", "xlsx"], key="curva_uso")
    envio = tuple(a.file_id if a is not None else None for a in (arq, arq_def, arq_curva))
    if envio != s.get("uso_arquivo"):
        s.uso_arquivo = envio
        if arq is not None:
            validar_envio(*((a.getvalue(), a.name) if a is not None else None for a in (arq, arq_def, arq_curva)))
    if st.button("Validar a base de exemplo com campos internos", key="validar_exemplo_internos"):
        validar_envio((exemplo_i, "base.csv"), (definicoes_modelo, "definicoes.yaml"), (curva_modelo, "curva.csv"))
    if s.get("uso_erro"):
        st.error(s.uso_erro)
    elif s.get("uso_relatorio"):
        ok, resumo, achados, por_operacao = s.uso_relatorio
        (st.success if ok else st.error)(resumo)
        if len(achados):
            st.dataframe(achados, hide_index=True, width="stretch")
            c = st.columns(2)
            c[0].download_button("Relatório de validação por campo (CSV)", csv_br(achados), "validacao_prismo.csv", "text/csv", on_click="ignore")
            c[1].download_button("Relatório por operação (CSV)", csv_br(por_operacao), "validacao_prismo_por_operacao.csv", "text/csv", on_click="ignore")
        if ok:
            st.info('Base aprovada. Escolha o modo "Rodar" para calcular.')
        if s.get("uso_interno"):
            mostrar_internos()

else:
    origens = [EXEMPLO] + ([MINHA] if s.get("uso_base") is not None else [])
    origem = st.radio("Base", origens, index=len(origens) - 1, key="origem_uso")
    if len(origens) == 1:
        st.caption('Para rodar a sua base, envie e aprove um arquivo em "Validar minha base".')
    chave = (origem, seg)
    modo_parametros = "mercado"
    if origem == MINHA and s.get("uso_tem_interno"):          # o seletor só existe quando a base tem campos internos
        tem = s.get("uso_modo_interno") is not None
        modo_parametros = st.radio("Parâmetros de risco", list(PARAMETROS), format_func=PARAMETROS.get, horizontal=True, key="modo_parametros", disabled=not tem)
        if not tem:
            modo_parametros = "mercado"
            st.caption("O modo interno exige o arquivo de definições: envie-o em \"Validar minha base\".")
        if modo_parametros == "interno":
            st.warning(AVISO_SIGILO)
            chave = (*chave, "interno")
        else:
            st.info(AVISO_INTERNOS)
    st.caption("Execução reduzida do motor: leva de 20 segundos a 3 minutos.")
    colunas = st.columns([1, 1, 4])
    if colunas[0].button("Rodar", type="primary", key="rodar"):
        if modo_parametros == "interno":
            rodar(s.uso_modo_interno[0], seg, chave, s.uso_modo_interno[1])
        else:
            rodar(s.uso_base if origem == MINHA else base_de_exemplo(seg), seg, chave)
    if s.get("uso_base") is not None and colunas[1].button("Descartar base", key="descartar"):
        for k in ("uso_base", "uso_relatorio", "uso_erro", "uso_interno", "uso_tem_interno", "uso_modo_interno"):
            s[k] = None
        s.uso_res = {k: v for k, v in s.get("uso_res", {}).items() if k[0] != MINHA}
        st.rerun()
    if r := guardado(chave):
        resultados(r, False, origem)

# no fim do script, para a página já estar desenhada enquanto compila
try:
    aquecer()
except Exception:            # sem aquecimento, o primeiro cálculo compila
    pass
