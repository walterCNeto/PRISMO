"""App de visualização das saídas do PRISMO: streamlit run app/prismo_app.py

As páginas de resultados só leem o que o motor, a calibragem e o relatório já gravaram em saida/. A única que roda o motor é
"Use o PRISMO", em memória, sobre base hipotética. "Nota técnica" lê docs/nota_tecnica.md e app/dados_publicacao/ nos dois modos.
Com PRISMO_PUBLICACAO=1, lê app/dados_publicacao/ (ver prismo.app_export).
"""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

APP = Path(__file__).resolve().parent
for pasta in (str(APP), str(APP.parent)):
    if pasta not in sys.path:
        sys.path.insert(0, pasta)

import comum  # noqa: E402
from prismo.relatorio import formato  # noqa: E402

PAGINAS = [("visao_geral", "Visão geral"), ("carteira", "Carteira"), ("cauda", "Cauda"), ("cenarios", "Cenários"), ("sensibilidades", "Sensibilidades"),
           ("validacao", "Validação"), ("calibragem", "Calibragem"), ("nota_tecnica", "Nota técnica"),
           ("documentos", "Documentos"), ("usar", "Use o PRISMO")]

st.set_page_config(page_title="PRISMO", page_icon=str(APP / "assets" / "logo_prismo.svg"), layout="wide")

publicado = comum.publicacao()
if publicado:
    PAGINAS = [p for p in PAGINAS if p[0] != "documentos"]  # os PDFs não são publicados
todos = comum.instituicoes()
paginas = [st.Page(f"paginas/{arq}.py", title=titulo, default=i == 0) for i, (arq, titulo) in enumerate(PAGINAS)]
atual = st.navigation(paginas, position="hidden")
livre = atual.title in ("Use o PRISMO", "Nota técnica")     # não dependem de saida/ nem dos filtros de instituição
FILTROS = ("instituicao", "evolucao", "leitura", "anos", "perda", "nivel", "normalizar")

with st.sidebar:
    st.columns([1, 3, 1])[1].image(str(APP / "assets" / "logo_prismo.svg"), width="stretch")
    st.markdown("<div style='text-align:center'><div style='font-size:1.9rem;font-weight:700;color:#0B2A5B;letter-spacing:.08em'>PRISMO</div>"
                "<div style='font-size:.8rem;color:#2F5FAE'>Public-data Risk Integrated Scenario MOdel</div></div>", unsafe_allow_html=True)
    st.divider()
    for p in paginas:
        st.page_link(p)
    if livre:
        for chave in FILTROS:                 # mantém a escolha enquanto os filtros não aparecem
            if chave in st.session_state:
                st.session_state[chave] = st.session_state[chave]
    elif todos:
        st.divider()
        st.selectbox("Instituição", [b.nome for b in todos], key="instituicao")
        st.radio("Carteira", ["constante", "runoff"], key="evolucao", horizontal=True)
        st.radio("Leitura", ["condicional", "incondicional"], key="leitura", horizontal=True)
        st.select_slider("Horizonte, em anos", [1, 2, 3, 4, 5], key="anos")
        st.radio("Perda", ["economica", "contabil", "default"], key="perda", format_func=lambda p: comum.PERDA[p].lower(), horizontal=True)
        st.radio("Nível", [0.99, 0.999], index=1, key="nivel", format_func=lambda x: {0.99: "99%", 0.999: "99,9%"}[x], horizontal=True)
        if publicado:
            st.session_state.normalizar = True  # a exportação não tem valores em reais
        else:
            st.toggle("Normalizar", value=True, key="normalizar", help="Ligada, todos os valores aparecem em % da exposição (carteira doméstica = 100).")

if livre:                                      # fora da trava: o cálculo demora e não usa a unidade global
    if publicado:
        st.warning(comum.AVISO_PUBLICACAO)
    st.title(atual.title)
    atual.run()
    st.divider()
    st.caption(comum.RODAPE)
    st.stop()
if not todos:
    st.error("Não há rodada do motor gravada em saida/motor/.")
    st.caption(comum.RODAPE)
    st.stop()

b = comum.filtros().b
# a unidade de formato.py é global; a trava impede que duas sessões misturem as unidades
with comum.TRAVA, formato.unidade(b.saldo if st.session_state.normalizar else None):
    if publicado:
        st.warning(comum.AVISO_PUBLICACAO)
    st.title(atual.title)
    st.caption(f"{b.nome} · data-base {comum.data_br(b.data_base)} · carteira hipotética construída a partir do perfil público da instituição")
    atual.run()
    st.divider()
    st.caption(comum.RODAPE)
