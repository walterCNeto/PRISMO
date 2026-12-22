"""Base de eventos de default das companhias abertas, por CNPJ e data. Só fontes oficiais.

| Fonte | O que entra | Data |
| --- | --- | --- |
| `cvm_cadastro` | situação do emissor no cadastro (foto atual) | início da situação |
| `cvm_fca` | situação do emissor declarada em cada FCA, 2010+ (histórico) | início da situação |
| `cvm_cancelamento` | cancelamento de registro por liquidação | cancelamento |
| `kmv` | base de eventos do KMV (documentos do IPE/CVM, 2010+): pedido de RJ, recuperação extrajudicial, falência | entrega |

Do KMV entram os defaults desses três tipos e os documentos deles dentro de um episódio aberto por outro sinal (sem
isso a RJ que sucede um inadimplemento sumiria). Vencimento antecipado, inadimplemento e Chapter 11 não são tipos
desta base. Pelo texto do assunto, saem documentos que não são o evento: na falência, o que não fala em decretação,
convolação ou autofalência, ou trata de pedido, suspensão, extinção, convocação, SPE ou tribunal estrangeiro; na
recuperação extrajudicial, desistência, revogação, reforma ou encerramento. Os descartados vão para
kmv_descartados.csv; os documentos sem assunto conhecido ficam.
Depois de consolidar valem as correções manuais (dominios/correcoes_manuais/eventos.csv).

Um evento reúne, no mesmo CNPJ e tipo, as datas a até 730 dias da primeira; vale a mais antiga. `conciliacao` diz se
o evento aparece na CVM e no KMV, só na CVM ou só no KMV.

EDF antes do evento (calibragem/pd_mercado, direta ou derivada, só as linhas com `usar`): `edf_ultima` é a última
antes da data; `edf_12m` é a última até 12 meses antes, com no máximo 120 dias a mais de defasagem.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from prismo.coleta import correcoes, cvm, sinais
from prismo.coleta.comum import Contexto, ErroColeta, log

FONTE = "eventos"
ARQUIVOS_KMV = ["saida/historico/defaults.csv", "saida/historico/eventos_credito.csv",
                "saida/historico/kmv_painel.parquet", "src/edf_calibragem.json", *sinais.ARQUIVOS_KMV]
OBRIGATORIOS_KMV = ARQUIVOS_KMV[:2]
INICIO_RELATORIO = 2004
EPISODIO = pd.Timedelta(days=730)
ANO_ANTES = pd.Timedelta(days=365)
FOLGA_12M = pd.Timedelta(days=120)
SITUACOES = [  # trecho do texto sem acento e em maiúsculas -> tipo
    ("RECUPERACAO EXTRAJUDICIAL", "recuperacao_extrajudicial"), ("RECUPERACAO JUDICIAL", "recuperacao_judicial"),
    ("FALID", "falencia"), ("FALENCIA", "falencia"), ("LIQUIDACAO EXTRAJUDICIAL", "liquidacao_extrajudicial"),
    ("LIQUIDACAO JUDICIAL", "liquidacao_ordinaria"),
]
MOTIVOS = {"LIQUIDACAO EXTRAJUDICIAL": "liquidacao_extrajudicial", "ELISAO POR LIQUIDACAO": "liquidacao_ordinaria"}
TIPOS_KMV = {"pedido_rj": "recuperacao_judicial", "rec_extrajudicial": "recuperacao_extrajudicial",
             "falencia": "falencia"}
FALENCIA_DECRETADA = r"DECRET|CONVOLA|AUTOFALENCIA|SENTENCA DE FALENCIA|^FALENCIA DA COMPANHIA"
NAO_E_EVENTO = {
    "falencia": r"SUSPENS|EXTIN|DESIST|CONVOCA|\bSPE\b|CODIGO DE FALENCIAS|(?:CORTE|TRIBUNAL) DE FALENCIAS|CAPITULO|"
                r"PEDIDO.*CONVOLA|PEDIDO DE FALENCIA (?:POR|DE) ",
    "rec_extrajudicial": r"DESIST|REVOGA|REFORMA|ENCERRAMENTO",
}
COLUNAS_BRUTAS = ["cnpj_raiz", "tipo", "data", "fonte", "detalhe"]


def _texto(s: pd.Series) -> pd.Series:
    return s.fillna("").str.normalize("NFKD").str.encode("ascii", "ignore").str.decode("ascii").str.upper().str.strip()


def _tipo_situacao(s: pd.Series) -> pd.Series:
    t = _texto(s)
    out = pd.Series(None, index=s.index, dtype=object)
    for trecho, tipo in SITUACOES:
        out = out.where(out.notna() | ~t.str.contains(trecho, regex=False), tipo)
    return out


def de_situacao(d: pd.DataFrame, fonte: str) -> pd.DataFrame:
    """De linhas com cnpj, situacao_emissor e data_situacao_emissor."""
    if d.empty:
        return pd.DataFrame(columns=COLUNAS_BRUTAS)
    x = pd.DataFrame({"cnpj_raiz": cvm.raiz(d.cnpj), "tipo": _tipo_situacao(d.situacao_emissor),
                      "data": pd.to_datetime(d.data_situacao_emissor, errors="coerce"), "fonte": fonte,
                      "detalhe": d.situacao_emissor})
    return x.dropna(subset=["cnpj_raiz", "tipo", "data"]).drop_duplicates(["cnpj_raiz", "tipo", "data"])


def de_cancelamento(cadastro: pd.DataFrame) -> pd.DataFrame:
    x = pd.DataFrame({"cnpj_raiz": cadastro.cnpj_raiz, "tipo": _texto(cadastro.motivo_cancelamento).map(MOTIVOS),
                      "data": pd.to_datetime(cadastro.data_cancelamento, errors="coerce"),
                      "fonte": "cvm_cancelamento", "detalhe": cadastro.motivo_cancelamento})
    return x.dropna(subset=["cnpj_raiz", "tipo", "data"])


def do_kmv(defaults: pd.DataFrame, documentos: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(eventos brutos do KMV, documentos descartados pelo texto)."""
    a = defaults[defaults.tipo.isin(TIPOS_KMV)].rename(columns={"data_evento": "data"})
    partes = [a[["cnpj", "tipo", "data", "link"]]]
    assunto = {}
    if len(documentos):
        assunto = documentos.drop_duplicates("link").set_index("link").assunto
        d = documentos[documentos.situacao.eq("continuacao") & ~documentos.terceiro.astype(str).str.lower().eq("true")
                       & ~documentos.revisao.eq("excluir")]
        for tipo in TIPOS_KMV:
            x = d[d.categorias.str.split("|").map(lambda c: tipo in c)]
            partes.append(x.assign(tipo=tipo, data=x.data_entrega)[["cnpj", "tipo", "data", "link"]])
    x = pd.concat(partes, ignore_index=True)
    x["assunto"] = x.link.map(assunto)
    texto = _texto(x.assunto)
    fora = pd.Series(False, index=x.index)
    for tipo, padrao in NAO_E_EVENTO.items():
        fora |= x.tipo.eq(tipo) & texto.str.contains(padrao)
    fora |= x.tipo.eq("falencia") & texto.ne("") & ~texto.str.contains(FALENCIA_DECRETADA)
    x = x.assign(cnpj_raiz=cvm.raiz(x.cnpj), data=pd.to_datetime(x.data, errors="coerce"), fonte="kmv",
                 detalhe=x.link)
    descartados = x[fora][["cnpj_raiz", "tipo", "data", "assunto", "link"]]
    x = x[~fora].assign(tipo=x.tipo.map(TIPOS_KMV))
    return x.dropna(subset=["cnpj_raiz", "tipo", "data"])[COLUNAS_BRUTAS], descartados.reset_index(drop=True)


def consolidar(brutos: pd.DataFrame) -> pd.DataFrame:
    """Um evento por CNPJ x tipo x episódio, com a data de cada fonte."""
    linhas = []
    fontes = ["cvm_cadastro", "cvm_fca", "cvm_cancelamento", "kmv"]
    for (cnpj, tipo), g in brutos.sort_values("data", kind="stable").groupby(["cnpj_raiz", "tipo"]):
        inicio, episodio = None, []
        grupos = []
        for x in g.itertuples():
            if inicio is None or x.data - inicio > EPISODIO:
                inicio, episodio = x.data, []
                grupos.append(episodio)
            episodio.append(x)
        for ep in grupos:
            por_fonte = {}
            for x in ep:
                por_fonte.setdefault(x.fonte, x)
            na_cvm, no_kmv = any(f.startswith("cvm") for f in por_fonte), "kmv" in por_fonte
            linhas.append({"cnpj_raiz": cnpj, "tipo": tipo, "data": ep[0].data,
                           "fontes": "+".join(f for f in fontes if f in por_fonte),
                           "conciliacao": "ambas" if na_cvm and no_kmv else "so_cvm" if na_cvm else "so_kmv",
                           **{f"data_{f}": por_fonte[f].data if f in por_fonte else pd.NaT for f in fontes},
                           "detalhe": ep[0].detalhe,
                           "link_kmv": por_fonte["kmv"].detalhe if no_kmv else None})
    d = pd.DataFrame(linhas)
    return d.sort_values(["data", "cnpj_raiz"]).reset_index(drop=True) if len(d) else d


def ligar_edf(eventos: pd.DataFrame, edf: pd.DataFrame) -> pd.DataFrame:
    """Acrescenta edf_ultima e edf_12m (com datas e tipo da última)."""
    e = edf[edf.usar & edf.edf.notna()].sort_values("data")
    por_cnpj = {k: g for k, g in e.groupby("cnpj_raiz")}
    linhas = []
    for x in eventos.itertuples():
        r = {"edf_ultima": np.nan, "data_edf_ultima": pd.NaT, "tipo_edf": None, "edf_12m": np.nan,
             "data_edf_12m": pd.NaT}
        g = por_cnpj.get(x.cnpj_raiz)
        if g is not None:
            antes = g[g.data < x.data]
            if len(antes):
                u = antes.iloc[-1]
                r.update(edf_ultima=u.edf, data_edf_ultima=u.data, tipo_edf=u.tipo_edf)
            um_ano = g[(g.data <= x.data - ANO_ANTES) & (g.data >= x.data - ANO_ANTES - FOLGA_12M)]
            if len(um_ano):
                r.update(edf_12m=um_ano.edf.iloc[-1], data_edf_12m=um_ano.data.iloc[-1])
        linhas.append(r)
    return pd.concat([eventos.reset_index(drop=True), pd.DataFrame(linhas)], axis=1)


def marcar_estimacao(d: pd.DataFrame, snap: Path | None) -> pd.DataFrame:
    """C2. Quais eventos entraram na estimação do mapa DD->EDF do KMV (amostra fora dela: `fora_da_estimacao`).

    `no_mapa`: o evento está na base do KMV com data até a data de estimação do mapa. `rotulou_painel`: alguma
    observação dos 12 meses anteriores, do mesmo CNPJ, está marcada como default no painel que estimou o mapa
    (mais estrito: o painel termina antes da data de estimação e nem toda companhia tem observação).
    """
    d = d.copy()
    meta = Path(snap or ".") / "edf_calibragem.json"
    if snap is None or not meta.is_file():
        return d
    estimado = pd.to_datetime(json.loads(meta.read_text(encoding="utf-8")).get("data_estimacao"), errors="coerce")
    if pd.isna(estimado):
        return d
    d["no_mapa"] = d.data_kmv.notna() & (d.data_kmv <= estimado)
    d["fora_da_estimacao"] = ~d.no_mapa
    painel = Path(snap) / "kmv_painel.parquet"
    if painel.is_file():
        p = pd.read_parquet(painel, columns=["cnpj", "data", "default_12m"])
        p = p[p.default_12m.astype("boolean").fillna(False).astype(bool)]
        datas = p.assign(c=cvm.raiz(p.cnpj), data=pd.to_datetime(p.data)).groupby("c").data.apply(list).to_dict()
        d["rotulou_painel"] = [any(pd.Timedelta(0) < x.data - q <= ANO_ANTES for q in datas.get(x.cnpj_raiz, []))
                               for x in d.itertuples()]
    d.attrs["data_estimacao_mapa"] = f"{estimado:%Y-%m-%d}"
    return d


def resumo(d: pd.DataFrame, descartados: int = 0) -> dict:
    x = d[d.data.dt.year >= INICIO_RELATORIO]
    ambas = x[x.conciliacao == "ambas"]
    dif = (ambas.data_kmv - ambas[["data_cvm_cadastro", "data_cvm_fca", "data_cvm_cancelamento"]].min(axis=1)).dt.days
    return {"descartados_kmv": descartados, "dif_dias_mediana": float(dif.median()),
            "dif_acima_90": int((dif.abs() > 90).sum()), "eventos": len(x), "antes_de_2004": len(d) - len(x), "companhias": x.cnpj_raiz.nunique(),
            "por_tipo_ano": pd.crosstab(x.data.dt.year.rename("ano"), x.tipo, margins=True, margins_name="total"),
            "conciliacao": pd.crosstab(x.tipo, x.conciliacao, margins=True, margins_name="total"),
            "com_edf": int(x.edf_ultima.notna().sum()), "com_edf_12m": int(x.edf_12m.notna().sum()),
            "mediana_edf_12m": float(x.edf_12m.median()),
            "fora_da_estimacao": x[x.fora_da_estimacao].tipo.value_counts().to_dict() if "fora_da_estimacao" in x else {},
            "fora_sem_rotulo": x[~x.rotulou_painel].tipo.value_counts().to_dict() if "rotulou_painel" in x else {},
            "mediana_edf_12m_por_tipo": x.dropna(subset=["edf_12m"]).groupby("tipo").edf_12m.agg(["size", "median"])}


def _ler_kmv(snap: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    arq = Path(snap) / "defaults.csv"
    if not arq.is_file():
        raise ErroColeta(f"base de eventos do KMV ausente no snapshot {snap}")
    docs = Path(snap) / "eventos_credito.csv"
    return (pd.read_csv(arq, dtype=str),
            pd.read_csv(docs, dtype=str).fillna("") if docs.is_file() else pd.DataFrame())


def coletar(ctx: Contexto, snap: Path | None) -> tuple[pd.DataFrame, list[str]]:
    """(eventos, avisos), gravados em <cache>/eventos/default.parquet e .csv."""
    avisos = []
    cad = ctx.ler(cvm.FONTE, "cadastro")
    partes = [de_situacao(cad, "cvm_cadastro"), de_situacao(cvm.ler_anos(ctx, "fca_geral"), "cvm_fca"),
              de_cancelamento(cad)]
    descartados = pd.DataFrame(columns=["cnpj_raiz", "tipo", "data", "assunto", "link"])
    try:
        defaults, docs = _ler_kmv(snap)
        kmv_eventos, descartados = do_kmv(defaults, docs)
        partes.append(kmv_eventos)
    except ErroColeta as exc:
        avisos.append(str(exc))
    brutos = pd.concat([p for p in partes if len(p)], ignore_index=True)
    brutos = brutos[brutos.data.between("1950-01-01", pd.Timestamp.today())]
    d = correcoes.aplicar_eventos(consolidar(brutos))
    nomes = cvm.companhias(cad)[["cnpj_raiz", "denom_social"]]
    d = d.merge(nomes, on="cnpj_raiz", how="left")
    try:
        from prismo.calibragem import pd_mercado  # só leitura: mesma definição de EDF da calibragem

        edf = pd_mercado.tabela_edf(ctx, pd_mercado.obter_mapeamento(ctx))
    except (ErroColeta, FileNotFoundError) as exc:
        avisos.append(f"EDF indisponível: {exc}")
        edf = pd.DataFrame(columns=["data", "cnpj_raiz", "edf", "tipo_edf", "usar"]).astype({"usar": bool})
    d = ligar_edf(d, edf)
    if snap is not None:
        d = sinais.enriquecer(d, snap)
    d = marcar_estimacao(d, snap)
    estimado = d.attrs.pop("data_estimacao_mapa", None)
    data = f"{d.data.max():%Y-%m-%d}"
    ctx.salvar(d, FONTE, "default", cvm.BASE, data, data_estimacao_mapa=estimado,
               correcoes_manuais=correcoes.ativas()["eventos"])
    destino = ctx.caminho(FONTE, "default").with_suffix(".csv")
    d.to_csv(destino, index=False, encoding="utf-8-sig", float_format="%.6f")
    ctx.salvar(descartados, FONTE, "kmv_descartados", Path(snap or ".").as_posix(), data)
    descartados.to_csv(destino.with_name("kmv_descartados.csv"), index=False, encoding="utf-8-sig")
    log.info("eventos: %d, em %s", len(d), destino)
    return d, avisos
