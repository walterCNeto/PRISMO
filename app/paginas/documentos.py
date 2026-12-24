import streamlit as st

import comum

f = comum.filtros()
st.caption("PDFs gravados em saida/relatorio/. A barra lateral não se aplica a esta página.")


def baixar(onde, rotulo: str, arquivo: str) -> None:
    caminho = comum.RELATORIOS / f"{arquivo}.pdf"
    if caminho.exists():
        onde.download_button(rotulo, comum.ler(comum.ler_bytes, caminho), file_name=caminho.name, mime="application/pdf", key=arquivo, width="stretch")
    else:
        onde.caption(f"{rotulo} ainda não foi gerado.")


for b in f.todos:
    st.subheader(b.nome)
    a, n = st.columns(2)
    baixar(a, f"Relatório da {b.nome}", b.arquivo)
    baixar(n, f"Relatório normalizado da {b.nome}", f"{b.arquivo}_normalizado")
st.subheader("Metodologia")
baixar(st, "Volume de metodologia", "metodologia")
