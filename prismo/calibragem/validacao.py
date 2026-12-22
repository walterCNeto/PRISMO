"""Validação da EDF e da ancoragem PJ a 1 ano contra os eventos de default.

População: companhias-ano, uma observação em dezembro de cada ano com EDF (direta ou derivada); a janela são os 12 meses
seguintes, ou seja, o ano civil, e só entram janelas encerradas até a data-base. Sai a companhia com evento nos 36 meses
anteriores (já em default). Dois conjuntos de eventos:
- "estrita": eventos que não rotularam o painel da estimação do mapa DD→EDF (159 na base). As companhias-ano com evento da
  estimação na janela saem, porque não são nem default novo nem adimplente. Por construção a taxa observada fica subestimada;
- "completa": todos os eventos; inclui os que estimaram o mapa, então não é teste fora da amostra.
Robustez: todas as datas trimestrais (janelas sobrepostas, reamostragem por companhia).

Discriminação: área sob a ROC (Mann-Whitney, empates valem 1/2), razão de acurácia = 2·AUC - 1, intervalo por
reamostragem de companhias. Calibragem por nível da escala PRISMO: binomial exato bilateral, intervalo de Clopper-Pearson e
Hosmer-Lemeshow com valor-p por simulação sob as PDs previstas (contagens esperadas pequenas invalidam o qui-quadrado).
Os testes supõem defaults independentes dado a PD: com correlação de ativos, rejeitam demais.
Ancoragem: PD ancorada da célula Grande da seção em dezembro contra a taxa das listadas da seção no ano seguinte.
Discriminador comparativo: Z-score de Altman para emergentes (último balanço recebido até a data, até 18 meses), com sinal
trocado, na amostra em que há EDF e Z.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import beta, binomtest, rankdata

from prismo.calibragem.config import Validacao
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.coleta import kmv
from prismo.coleta.comum import Contexto

PERIODOS = {"2015-16": (2015, 2016), "2020": (2020, 2020)}
BINS_HL = 10


# ------------------------------------------------------------------ medidas
def auc(escore: np.ndarray, y: np.ndarray) -> float:
    """Pr(escore do default > escore do adimplente) + metade dos empates."""
    y = np.asarray(y, bool)
    n1, n0 = y.sum(), (~y).sum()
    if not n1 or not n0:
        return np.nan
    return float((rankdata(escore)[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def curva_roc(escore: np.ndarray, y: np.ndarray) -> pd.DataFrame:
    o = np.argsort(-np.asarray(escore), kind="stable")
    e, d = np.asarray(escore)[o], np.asarray(y, bool)[o]
    fim = np.r_[np.flatnonzero(np.diff(e)), len(e) - 1]
    return pd.DataFrame({"falso_positivo": np.r_[0, np.cumsum(~d)[fim] / max((~d).sum(), 1)],
                         "verdadeiro_positivo": np.r_[0, np.cumsum(d)[fim] / max(d.sum(), 1)]})


def reamostrar_auc(escores: np.ndarray, y: np.ndarray, grupo: np.ndarray, n: int, semente: int) -> np.ndarray:
    """n x colunas de `escores`, sorteando companhias inteiras; reamostra sem default é refeita."""
    rng, cod = np.random.default_rng(semente), pd.factorize(grupo)[0]
    linhas = np.split(np.argsort(cod, kind="stable"), np.cumsum(np.bincount(cod))[:-1])
    out = []
    while len(out) < n:
        i = np.concatenate([linhas[k] for k in rng.integers(0, len(linhas), len(linhas))])
        if y[i].any() and not y[i].all():
            out.append([auc(escores[i, j], y[i]) for j in range(escores.shape[1])])
    return np.array(out)


def clopper_pearson(k: int, n: int) -> tuple[float, float]:
    return (0.0 if k == 0 else float(beta.ppf(0.025, k, n - k + 1))), (1.0 if k == n else float(beta.ppf(0.975, k + 1, n - k)))


def hosmer_lemeshow(p: np.ndarray, y: np.ndarray, grupo: np.ndarray, semente: int, n: int = 10000) -> dict:
    """Σ (O - E)²/(E(1 - E/n)) por grupo, com valor-p simulado sob independência e as PDs dadas."""
    g = pd.factorize(grupo)[0]
    m, E, O = np.bincount(g), np.bincount(g, p), np.bincount(g, y)
    v = np.maximum(E * (1 - E / m), 1e-12)
    H = float(((O - E) ** 2 / v).sum())
    rng = np.random.default_rng(semente)
    S = np.column_stack([np.concatenate([(rng.random((min(1000, n - a), int((g == k).sum()))) < p[g == k]).sum(axis=1)
                                         for a in range(0, n, 1000)]) for k in range(len(m))])
    return {"estatistica": H, "grupos": len(m), "p_valor": float((1 + (((S - E) ** 2 / v).sum(axis=1) >= H).sum()) / (n + 1))}


def contra_binomial(k: int, n: int, p: float) -> dict:
    lo, hi = clopper_pearson(k, n)
    return {"n": n, "defaults": k, "pd_prevista": p, "esperados": n * p, "taxa_observada": k / n, "ic_inf": lo, "ic_sup": hi,
            "p_binomial": float(binomtest(k, n, min(max(p, 0.0), 1.0)).pvalue)}


# ------------------------------------------------------------------ amostra
def montar(edf: pd.DataFrame, eventos: pd.DataFrame, data_base, meses_evento: int = 36, so_dezembro: bool = True) -> pd.DataFrame:
    """Companhias-data com `default` (qualquer evento em 12 meses) e `default_estrito`; `contaminada` = só evento da estimação."""
    d = edf[edf.edf.notna()].copy()
    d["data"], d["cnpj_raiz"] = pd.to_datetime(d.data), d.cnpj_raiz.astype(object)
    d = d.sort_values(["data", "cnpj_raiz"]).drop_duplicates(["data", "cnpj_raiz"], keep="last")
    d = d[d.data + pd.DateOffset(years=1) <= pd.Timestamp(data_base)]
    if so_dezembro:
        d = d[d.data.dt.month == 12]
    d = d.reset_index(drop=True)
    e = eventos.assign(evento=pd.to_datetime(eventos.data), estrito=~eventos.rotulou_painel.astype(bool), cnpj_raiz=eventos.cnpj_raiz.astype(object))
    x = d[["data", "cnpj_raiz"]].reset_index().merge(e[["cnpj_raiz", "evento", "estrito"]], on="cnpj_raiz")
    na_janela = (x.evento > x.data) & (x.evento <= x.data + pd.DateOffset(years=1))
    antes = (x.evento <= x.data) & (x.evento > x.data - pd.DateOffset(months=meses_evento))
    d["default"] = d.index.isin(x[na_janela]["index"])
    d["default_estrito"] = d.index.isin(x[na_janela & x.estrito]["index"])
    d["contaminada"] = d.default & ~d.default_estrito
    d["ano"] = d.data.dt.year + 1
    return d[~d.index.isin(x[antes]["index"])].reset_index(drop=True)


def com_zscore(d: pd.DataFrame, escores: pd.DataFrame, meses: int = 18) -> pd.DataFrame:
    z = escores[escores.altman_zem.notna()].copy()
    z["cnpj_raiz"] = kmv.cnpj_raiz(z.cnpj).astype(object)
    z["recebido"] = pd.to_datetime(z.dt_receb.fillna(z.data_balanco + pd.Timedelta(days=90))).astype("datetime64[ns]")
    z = z.sort_values(["recebido", "data_balanco"])[["cnpj_raiz", "recebido", "altman_zem"]]
    q = d.assign(data=d.data.astype("datetime64[ns]")).sort_values("data")
    return pd.merge_asof(q, z, left_on="data", right_on="recebido", by="cnpj_raiz", tolerance=pd.Timedelta(days=int(30.44 * meses)))


def nivel_da_edf(edf, escala: pd.DataFrame) -> np.ndarray:
    e = escala[escala.nivel != "D"]
    return e.nivel.to_numpy()[np.searchsorted(e.corte_sup.to_numpy(float)[:-1], np.asarray(edf, float), side="left")]


# ------------------------------------------------------------------ calibragem
def _discriminacao(d: pd.DataFrame, alvo: str, rotulo: dict, n: int, semente: int) -> list[dict]:
    y, linhas = d[alvo].to_numpy(bool), []
    z = d.altman_zem.notna().to_numpy()
    for nome, mask, cols in (("todas com EDF", np.ones(len(d), bool), ["edf"]), ("com EDF e Z-score", z, ["edf", "z"])):
        q = d[mask].assign(z=lambda x: -x.altman_zem)
        if q[alvo].sum() < 2:
            continue
        B = reamostrar_auc(q[cols].to_numpy(float), q[alvo].to_numpy(bool), q.cnpj_raiz.to_numpy(), n, semente)
        for j, c in enumerate(cols):
            a, b = auc(q[c], y[mask]), B[:, j]
            linhas.append({**rotulo, "populacao": nome, "escore": {"edf": "EDF", "z": "Z-score"}[c], "observacoes": len(q),
                           "companhias": q.cnpj_raiz.nunique(), "defaults": int(q[alvo].sum()), "auc": a, "razao_acuracia": 2 * a - 1,
                           "erro_padrao": 2 * b.std(ddof=1), "ic_inf": min(2 * np.quantile(b, .025) - 1, 2 * a - 1),
                           "ic_sup": max(2 * np.quantile(b, .975) - 1, 2 * a - 1)})
        if len(cols) == 2:
            dif = 2 * (B[:, 0] - B[:, 1])
            linhas[-2] |= {"dif_edf_menos_z": linhas[-2]["razao_acuracia"] - linhas[-1]["razao_acuracia"],
                           "dif_ic_inf": np.quantile(dif, .025), "dif_ic_sup": np.quantile(dif, .975)}
    return linhas


def calibrar(ctx: Contexto, cfg: Validacao, edf: pd.DataFrame, est: pd.DataFrame, conj: ConjuntoParametros) -> pd.DataFrame:
    pub = Path(ctx.dir)
    ev = pd.read_parquet(pub / "eventos" / "default.parquet")
    escores = pd.read_parquet(pub / "snapshot_kmv" / "escores_painel.parquet")
    escala = conj.tabelas["escala"]
    db, sem = conj.data_base, conj.semente
    ano = com_zscore(montar(edf, ev, db, cfg.meses_evento), escores)
    tri = com_zscore(montar(edf, ev, db, cfg.meses_evento, so_dezembro=False), escores)
    disc, niv, geral, roc = [], [], [], []
    for amostra, alvo in (("estrita", "default_estrito"), ("completa", "default")):
        for freq, base in (("anual", ano), ("trimestral", tri)):
            d = base[~base.contaminada] if amostra == "estrita" else base
            rot = {"amostra": amostra, "frequencia": freq}
            disc += _discriminacao(d, alvo, rot, cfg.reamostragens, sem)
            if freq == "trimestral":
                continue
            roc.append(curva_roc(d.edf.to_numpy(), d[alvo].to_numpy()).assign(amostra=amostra, escore="EDF"))
            q = d[d.altman_zem.notna()]
            roc.append(curva_roc(-q.altman_zem.to_numpy(), q[alvo].to_numpy()).assign(amostra=amostra, escore="Z-score"))
            nv = nivel_da_edf(d.edf, escala)
            pdn = pd.Series(nv).map(escala.set_index("nivel").pd_12m).to_numpy(float)
            for n_, g in d.assign(nivel=nv, p=pdn).groupby("nivel"):
                niv.append({"amostra": amostra, "nivel": n_, **contra_binomial(int(g[alvo].sum()), len(g), float(g.p.mean()))})
            partes = {"todos": np.ones(len(d), bool), **{k: d.ano.between(*v).to_numpy() for k, v in PERIODOS.items()}}
            partes["demais anos"] = ~(partes["2015-16"] | partes["2020"])
            for k, m in partes.items():
                y, p = d[alvo].to_numpy(bool)[m], pdn[m]
                hl_n = hosmer_lemeshow(p, y, nv[m], sem)
                faixa = pd.qcut(pd.Series(d.edf.to_numpy()[m]).rank(method="first"), BINS_HL, labels=False).to_numpy()
                hl_d = hosmer_lemeshow(p, y, faixa, sem)
                geral.append({"amostra": amostra, "periodo": k, **contra_binomial(int(y.sum()), len(y), float(p.mean())),
                              "edf_media": float(d.edf[m].mean()), "hl_niveis": hl_n["estatistica"], "p_hl_niveis": hl_n["p_valor"],
                              "hl_decis": hl_d["estatistica"], "p_hl_decis": hl_d["p_valor"], "auc": auc(d.edf[m], y)})
    # ancoragem: PD da célula Grande da seção contra as listadas
    mapa = conj.tabelas["agrupamentos"].query("porte == 'Grande'").drop_duplicates("cnae_secao").set_index("cnae_secao").celula
    pdc = est.assign(mes=est.mes.astype(str)).set_index(["celula", "mes"]).pd_anual
    anc, anc_g = [], []
    a = ano[ano.secao_cnae.notna()].assign(celula=lambda x: x.secao_cnae.map(mapa), mes=lambda x: x.data.dt.strftime("%Y-%m"))
    a["pd_ancorada"] = pdc.reindex(pd.MultiIndex.from_frame(a[["celula", "mes"]])).to_numpy()
    a = a[a.pd_ancorada.notna()]
    for amostra, alvo in (("estrita", "default_estrito"), ("completa", "default")):
        d = a[~a.contaminada] if amostra == "estrita" else a
        for s, g in d.groupby("secao_cnae"):
            anc.append({"amostra": amostra, "secao": s, "celula": g.celula.iloc[0], "edf_media": g.edf.mean(),
                        **contra_binomial(int(g[alvo].sum()), len(g), float(g.pd_ancorada.mean()))})
        for k, m in {"todos": np.ones(len(d), bool), **{k: d.ano.between(*v).to_numpy() for k, v in PERIODOS.items()}}.items():
            y, p = d[alvo].to_numpy(bool)[m], d.pd_ancorada.to_numpy()[m]
            hl = hosmer_lemeshow(p, y, d.secao_cnae.to_numpy()[m], sem)
            anc_g.append({"amostra": amostra, "periodo": k, **contra_binomial(int(y.sum()), len(y), float(p.mean())),
                          "hl_secoes": hl["estatistica"], "p_hl_secoes": hl["p_valor"], "auc": auc(p, y)})
    t, g, ag = pd.DataFrame(disc), pd.DataFrame(geral), pd.DataFrame(anc_g)
    M = "validacao"
    for r in t.itertuples():
        conj.parametro(M, f"razao_acuracia_{r.escore}", f"{r.amostra}|{r.frequencia}|{r.populacao}", r.razao_acuracia, r.observacoes,
                       "2·AUC - 1; intervalo por reamostragem de companhias", erro_padrao=r.erro_padrao, ic=(r.ic_inf, r.ic_sup))
    for nome, q in (("taxa_observada_edf", g), ("taxa_observada_ancoragem", ag)):
        for r in q.itertuples():
            conj.parametro(M, nome, f"{r.amostra}|{r.periodo}", r.taxa_observada, r.n, "defaults/companhias-ano, Clopper-Pearson",
                           ic=(r.ic_inf, r.ic_sup))
    n_e = int((~ev.rotulou_painel.astype(bool)).sum())
    k_e = int(ano.default_estrito.sum())
    conj.tabelas |= {"validacao_discriminacao": t, "validacao_niveis": pd.DataFrame(niv), "validacao_calibragem": g,
                     "validacao_roc": pd.concat(roc, ignore_index=True), "validacao_ancoragem_secoes": pd.DataFrame(anc),
                     "validacao_ancoragem": ag}
    conj.insumo("eventos", pub / "eventos" / "default.parquet", db.isoformat())
    conj.premissa(f"Validação da EDF: dos {n_e} eventos fora da estimação do mapa, só {k_e} caem nos 12 meses seguintes a uma EDF de dezembro "
                  "(os demais são anteriores a 2012, de companhias sem ação negociada ou de janela não encerrada); o teste fora da amostra tem pouco poder.")
    conj.premissa("Validação da EDF: na amostra estrita as companhias-ano com evento da estimação saem, o que subestima a taxa observada; a "
                  "amostra completa corrige o nível, mas não é fora da amostra.")
    conj.premissa(f"Validação: a companhia sai por {cfg.meses_evento} meses depois de um evento; testes supõem defaults independentes dada a PD.")
    return t
