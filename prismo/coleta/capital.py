"""Ações em circulação por companhia e data, e valor de mercado histórico.

Quantidades (uma observação por CNPJ e data):
- composição do capital do ITR e do DFP, sem as ações em tesouraria (a CVM só publica a partir de 2020);
- antes da primeira composição da companhia, o capital integralizado do FRE na data de aprovação (complemento; o FRE
  não separa tesouraria);
- há entregas em milhares, às vezes da mesma companhia que em outras entrega em unidades: uma quantidade de 2012 em
  diante é multiplicada por 1000 se outra da mesma companhia (observação ou capital declarado no FRE daquele ano), a até 3 anos
  dela, for de 800 a 1250 vezes maior
  (antes disso houve grupamentos de lote de mil, que são legítimos).
- onde a ON não negocia e vale uma fração da PN (GOL, Azul), a paridade de dominios/paridade_on_pn.csv divide o preço.

Valor de mercado numa data de divulgação = ações ON x preço da ON + ações PN x preço da PN mais negociada. Classe sem
negócio usa o preço da outra; companhia só com unit usa o preço da unit dividido pelas ações que a compõem (FCA). Para
o FRE, o preço é lido 60 dias depois da aprovação (o desdobramento aprovado ainda não está no preço), sem passar da
observação seguinte. Quantidade que muda 1,8 vez ou mais só vale a partir do pregão em que o preço mostra o
desdobramento ou grupamento (até 400 dias depois), se houver. Preço = último negócio até a data, há no máximo 45 dias.

Interpolação entre divulgações (em degrau, sem usar informação futura): a razão k = valor de mercado / índice de preço
ajustado fica constante desde uma divulgação até a seguinte, e o valor de mercado de cada fim de mês é índice x k.
O preço (com desdobramentos neutralizados) dá o caminho; emissões e recompras entram na divulgação seguinte. Antes da
primeira divulgação vale o primeiro k e depois da última, o último (marcado como extrapolado). Um ponto isolado, que
destoa mais de 2,5 vezes do anterior e do seguinte quando estes concordam entre si, é descartado (data ou quantidade
errada na origem).
"""
from __future__ import annotations

import re
from importlib.resources import files

import numpy as np
import pandas as pd

from prismo.coleta import cvm
from prismo.coleta.comum import Contexto

DEFASAGEM_FRE = pd.Timedelta(days=60)
PRECO_MAXIMO_ATRASO = pd.Timedelta(days=45)
DESVIO_MAXIMO = np.log(2.5)
ESCALA = (800.0, 1250.0)
JANELA_ESCALA = pd.Timedelta(days=3 * 365)
ANO_ESCALA = 2012
ITEM_UNIT = re.compile(r"(\d+)\s*(?:ACAO|ACOES)?\s*(?:DE\s+)?(?:ON\b|PN[A-Z]?\b|ORDIN|PREF|RECIBO|[A-Z]{4}\d\b)")


def _composicao(ctx: Contexto) -> pd.DataFrame:
    partes = []
    for tipo in ("itr", "dfp"):
        d = cvm.ler_anos(ctx, f"capital_{tipo}")
        if len(d):
            partes.append(d.assign(fonte=tipo))
    if not partes:
        return pd.DataFrame(columns=["cnpj_raiz", "data", "on", "pn", "fonte"])
    d = pd.concat(partes, ignore_index=True)
    for c in ("on_integralizado", "pn_integralizado", "on_tesouraria", "pn_tesouraria", "versao"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.assign(cnpj_raiz=cvm.raiz(d.cnpj), data=pd.to_datetime(d.data, errors="coerce"),
                 on=d.on_integralizado - d.on_tesouraria.fillna(0), pn=d.pn_integralizado.fillna(0)
                 - d.pn_tesouraria.fillna(0))
    d = d.sort_values(["cnpj_raiz", "data", "versao", "fonte"]).drop_duplicates(["cnpj_raiz", "data"], keep="last")
    return d[["cnpj_raiz", "data", "on", "pn", "fonte"]]


def _fre(ctx: Contexto, por_ano: bool = False) -> pd.DataFrame:
    """Capital integralizado. Por padrão, datado pela aprovação; com `por_ano`, pelo ano do formulário que o
    declarou (só para conferir a escala)."""
    d = cvm.ler_anos(ctx, "fre_capital")
    if d.empty:
        return pd.DataFrame(columns=["cnpj_raiz", "data", "on", "pn", "fonte"])
    d = d[d.tipo_capital.str.contains("Integralizado", na=False)]
    d = d.assign(cnpj_raiz=cvm.raiz(d.cnpj), data=pd.to_datetime(d.data, errors="coerce"), fonte="fre",
                 versao=pd.to_numeric(d.versao, errors="coerce"),
                 on=pd.to_numeric(d.on, errors="coerce"), pn=pd.to_numeric(d.pn, errors="coerce").fillna(0))
    if por_ano:
        d["data"] = pd.to_datetime(d.ano.astype(str) + "-12-31")
    d = d.sort_values(["cnpj_raiz", "data", "ano", "versao"]).drop_duplicates(["cnpj_raiz", "data"], keep="last")
    return d[["cnpj_raiz", "data", "on", "pn", "fonte"]]


def _limpar(d: pd.DataFrame) -> pd.DataFrame:
    d = d.dropna(subset=["cnpj_raiz", "data", "on"])
    return d[(d.on + d.pn > 0) & (d.on >= 0) & (d.pn >= 0) & d.data.between("1990-01-01", pd.Timestamp.today())]


def corrigir_escala(d: pd.DataFrame, extra: pd.DataFrame | None = None) -> pd.DataFrame:
    """Multiplica por 1000 as quantidades em milhares (ver o módulo). `extra`: referências que não viram observação
    (cnpj_raiz, data, on, pn)."""
    d = d.reset_index(drop=True).copy()
    d[["on", "pn"]] = d[["on", "pn"]].astype(float)
    total = d.on + d.pn
    mil = pd.Series(False, index=d.index)
    refs = d if extra is None else pd.concat([d, extra], ignore_index=True)
    refs = refs[refs.data.dt.year >= ANO_ESCALA]
    por_cnpj = {k: (g.data.to_numpy(), (g.on + g.pn).to_numpy(float)) for k, g in refs.groupby("cnpj_raiz")}
    for cnpj, g in d[d.data.dt.year >= ANO_ESCALA].groupby("cnpj_raiz"):
        datas, totais = por_cnpj[cnpj]
        razao = totais[None, :] / total[g.index].to_numpy()[:, None]
        perto = np.abs(datas[None, :] - g.data.to_numpy()[:, None]) <= JANELA_ESCALA.to_timedelta64()
        mil[g.index] = ((razao >= ESCALA[0]) & (razao <= ESCALA[1]) & perto).any(axis=1)
    d.loc[mil, ["on", "pn"]] *= 1000
    return d.assign(escala_corrigida=mil)


def observacoes(ctx: Contexto) -> pd.DataFrame:
    """cnpj_raiz, data, on, pn, total, fonte (itr, dfp ou fre), escala_corrigida."""
    d = corrigir_escala(pd.concat([_limpar(_composicao(ctx)), _limpar(_fre(ctx))], ignore_index=True),
                        _fre(ctx, por_ano=True).dropna(subset=["on"]))
    primeira = d[d.fonte != "fre"].groupby("cnpj_raiz").data.min()
    limite = d.cnpj_raiz.map(primeira)
    d = d[d.fonte.ne("fre") | limite.isna() | (d.data < limite)].copy()
    d["total"] = d.on + d.pn
    return d.sort_values(["cnpj_raiz", "data"]).reset_index(drop=True)


def acoes_por_unit(fca: pd.DataFrame) -> dict[str, int]:
    """ticker de unit -> nº de ações que a compõem, do campo de composição do FCA (ano mais recente legível)."""
    if fca.empty:
        return {}
    out = {}
    for t, texto in fca.sort_values("ano")[["codneg", "composicao_unit"]].dropna().itertuples(index=False):
        s = str(texto).upper().replace("Ç", "C").replace("Ã", "A").replace("Õ", "O")
        n = sum(int(x) for x in ITEM_UNIT.findall(s))
        if str(t).strip().upper().endswith("11") and 2 <= n <= 20:
            out[str(t).strip().upper()] = n
    return out


def _classe(ticker: str) -> str:
    return "unit" if ticker[4:] == "11" else "on" if ticker[4:] == "3" else "pn"


def paridades() -> dict[str, tuple[pd.Timestamp, float]]:
    """cnpj_raiz -> (desde quando, quantas ON valem uma PN)."""
    with files("prismo.coleta").joinpath("dominios/paridade_on_pn.csv").open(encoding="utf-8") as f:
        d = pd.read_csv(f, dtype=str)
    return {x.cnpj_raiz: (pd.Timestamp(x.desde), float(x.on_por_pn)) for x in d.itertuples()}


def pontos(precos: pd.DataFrame, obs: pd.DataFrame, por_unit: dict[str, int],
           paridade: tuple[pd.Timestamp, float] | None = None) -> pd.DataFrame:
    """Valor de mercado nas datas de divulgação de uma companhia. `precos`: diários (date, ticker, preco_fech,
    voltot) só dela; `obs`: as observações de quantidade dela."""
    classes: dict[str, list] = {}
    for t, g in precos.groupby("ticker"):
        c = _classe(t)
        if c == "unit" and t not in por_unit:
            continue
        g = g.sort_values("date")
        fator = por_unit.get(t, 1) if c == "unit" else 1
        classes.setdefault(c, []).append((g.voltot.sum(), g.date.to_numpy(), g.preco_fech.to_numpy() / fator))
    for c in classes:
        classes[c].sort(key=lambda x: -x[0])
    if not classes:
        return pd.DataFrame(columns=["data", "vm", "fonte"])
    primeiro, ultimo = precos.date.min(), precos.date.max()

    def preco(classe: str, quando) -> float:
        for c in (classe, "pn" if classe == "on" else "on", "unit"):
            for _, datas, valores in classes.get(c, []):
                i = np.searchsorted(datas, np.datetime64(quando), side="right") - 1
                if i >= 0 and quando - pd.Timestamp(datas[i]) <= PRECO_MAXIMO_ATRASO:
                    return float(valores[i])
        return np.nan

    obs = obs.sort_values("data").reset_index(drop=True)
    principal = max((c for c in classes if c != "unit"), key=lambda c: classes[c][0][0], default="unit")
    _, datas_p, valores_p = classes[principal][0]
    saltos = valores_p[1:] / valores_p[:-1]
    linhas, anterior = [], None
    for i, x in enumerate(obs.itertuples()):
        proxima = obs.data[i + 1] if i + 1 < len(obs) else pd.Timestamp.max
        quando = x.data
        if x.fonte == "fre":
            quando = x.data + DEFASAGEM_FRE
            if quando >= proxima:
                quando = proxima - pd.Timedelta(days=1)
        total = x.on + x.pn
        if anterior and not (1 / 1.8 < total / anterior < 1.8):  # desdobramento ou grupamento: esperar o preço
            janela = (datas_p[1:] >= np.datetime64(x.data - pd.Timedelta(days=30))) \
                & (datas_p[1:] <= np.datetime64(x.data + pd.Timedelta(days=400)))
            achou = np.flatnonzero(janela & (np.abs(np.log(saltos * total / anterior)) <= np.log(1.67)))
            if len(achou):
                quando = pd.Timestamp(datas_p[achou[0] + 1])
        anterior = total
        if quando < primeiro:  # quantidade anterior ao primeiro negócio: vale no primeiro pregão, se ainda vigente
            if proxima <= primeiro:
                continue
            quando = primeiro
        if quando > ultimo + PRECO_MAXIMO_ATRASO:
            break
        p_on = preco("on", quando)
        if paridade and x.pn > 0 and quando >= paridade[0] and "on" not in classes:
            p_on = preco("pn", quando) / paridade[1]
        vm = sum(q * v for q, v in ((x.on, p_on), (x.pn, preco("pn", quando) if x.pn > 0 else 0.0)) if q > 0)
        if np.isfinite(vm) and vm > 0:
            linhas.append({"data": quando, "vm": vm, "fonte": x.fonte})
    return pd.DataFrame(linhas, columns=["data", "vm", "fonte"])


def interpolar(datas: pd.Series, diario: pd.DataFrame, pts: pd.DataFrame) -> pd.DataFrame:
    """Valor de mercado nas `datas`. `diario`: date e indice (preço ajustado) da companhia. Devolve vm e
    extrapolado (antes da primeira ou depois da última divulgação)."""
    vazio = pd.DataFrame({"vm": np.nan, "extrapolado": False}, index=datas.index)
    if pts.empty:
        return vazio
    base = diario[["date", "indice"]].sort_values("date").astype({"date": "datetime64[ns]"})
    p = pts.astype({"data": "datetime64[ns]"}).sort_values("data")
    p = pd.merge_asof(p, base, left_on="data", right_on="date", direction="backward",
                      tolerance=PRECO_MAXIMO_ATRASO).dropna(subset=["indice"])
    if p.empty:
        return vazio
    lk = np.log(p.vm / p.indice)
    antes, depois = lk.shift(), lk.shift(-1)
    isolado = ((lk - antes).abs() > DESVIO_MAXIMO) & ((lk - depois).abs() > DESVIO_MAXIMO) \
        & ((antes - depois).abs() <= DESVIO_MAXIMO)
    p, lk = p[~isolado], lk[~isolado]
    todas, datas = datas.index, datas.dropna()  # o primeiro mês não tem fim de mês anterior
    x = p.data.to_numpy().astype("datetime64[ns]").astype("int64")
    alvo = datas.to_numpy().astype("datetime64[ns]").astype("int64")
    k = np.exp(lk.to_numpy()[np.clip(np.searchsorted(x, alvo, side="right") - 1, 0, None)])
    indice = pd.merge_asof(pd.DataFrame({"date": datas.astype("datetime64[ns]").to_numpy()}), base, on="date").indice
    return pd.DataFrame({"vm": k * indice.to_numpy(), "extrapolado": (alvo < x[0]) | (alvo > x[-1])},
                        index=datas.index).reindex(todas).fillna({"extrapolado": False})
