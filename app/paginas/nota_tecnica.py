import re

import pandas as pd
import streamlit as st

import comum
from prismo import nota


def md(s: str) -> str:
    """O $...$ é fórmula; o resto é texto. Só o cifrão solto precisaria de escape, e a nota não tem."""
    return re.sub(r"(?<!\()(https?://\S+)", r"<\1>", s)


@st.cache_data(show_spinner=False)
def capitulos(marca: tuple):
    return nota.capitulos()


marca = tuple(p.stat().st_mtime for p in (nota.FONTE, nota.EXEMPLO, nota.PUBLICACAO / "manifesto.json"))
st.caption(f"Data-base {nota.data_base()} · versão {nota.VERSAO} · Walter C. Neto. Valores em % da exposição. A barra lateral não se aplica a esta página.")
if nota.PDF.exists():
    st.download_button("Baixar a nota técnica (PDF)", comum.ler(comum.ler_bytes, nota.PDF), "prismo_nota_tecnica.pdf", "application/pdf", key="baixar_nota",
                       type="primary", on_click="ignore")
else:
    st.caption("O PDF ainda não foi gerado.")

conteudo = capitulos(marca)
for numero, (aba, (titulo, blocos)) in enumerate(zip(st.tabs([f"{i}. {t}" for i, (t, _) in enumerate(conteudo, 1)]), conteudo), 1):
    with aba:
        st.header(f"{numero}. {titulo}")
        for tipo, x in blocos:
            if tipo == "sub":
                st.subheader(x)
            elif tipo == "p":
                st.markdown(md(x))
            elif tipo == "eq":
                st.latex(x)
            elif tipo == "lista":
                st.markdown("\n".join(f"- {md(i)}" for i in x))
            elif tipo == "diagrama":
                st.image(str(nota.DIAGRAMA), caption="Cadeia de cálculo do PRISMO", width=760)
            else:
                st.markdown(f"**{x.titulo}**")
                st.table(pd.DataFrame(x.linhas, columns=x.colunas).set_index(x.colunas[0]))
