"""Modelos satélite: logit(PD mensal da célula) explicado por variáveis macro defasadas.

Seleção progressiva pelo BIC entre todas as (variável, defasagem de 0 a 12), uma defasagem por variável e no máximo 4,
só com sinais econômicos impostos. Depois, saem as variáveis com |t| Newey-West abaixo do mínimo. A validação refaz a
seleção em cada origem de uma janela expansível e prevê os meses seguintes com o macro realizado (erro condicional).
Modelo aceito: ao menos uma variável, todas com sinal e t suficientes, e erro fora da amostra menor que o da média histórica.
Célula sem modelo aceito herda as inclinações do agregado do mesmo tipo de pessoa, com intercepto próprio.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from statsmodels.tsa.stattools import adfuller

from prismo.calibragem import paralelo
from prismo.calibragem.config import Satelites
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.estat import ep_media, expit, logit, mqo_nw, pd_anual
from prismo.calibragem.macro import SPREAD_MODALIDADE

DEFASAGENS_NW = 12
SINAIS = {"atividade": -1, "desemprego": 1, "selic_real": 1, "ipca": 1, "cambio": 1, "icbr": 1, "imoveis": -1, "spread": 1}
# exportadores de commodities: câmbio e IC-Br em alta melhoram a receita
COMMODITIES = {"cambio": -1, "icbr": -1}
MIN_MESES = 96


def sinais_da_celula(celula: str) -> dict[str, int]:
    partes = celula.split("|")
    if celula == "PF|Rural e agroindustrial" or (partes[0] == "PJ" and partes[1] and set(partes[1]) <= set("AB")):
        return {**SINAIS, **COMMODITIES}
    return dict(SINAIS)


def coluna_spread(celula: str) -> str:
    pessoa, nome = celula.split("|")[:2]
    mod = f"{pessoa} - {nome}"
    return f"spread_{mod}" if mod in SPREAD_MODALIDADE else f"spread_{pessoa}"


def desenho(macro: pd.DataFrame, celula: str, max_def: int) -> tuple[pd.DataFrame, dict[str, int]]:
    """Colunas 'variavel@defasagem' para todas as candidatas da célula."""
    sinais = sinais_da_celula(celula)
    fonte = {v: (coluna_spread(celula) if v == "spread" else v) for v in sinais}
    return pd.DataFrame({f"{v}@{l}": macro[c].shift(l) for v, c in fonte.items() for l in range(max_def + 1)}), sinais


def selecionar(y: np.ndarray, X: np.ndarray, var: np.ndarray, sinal: np.ndarray, max_var: int) -> list[int]:
    """Índices das colunas escolhidas. `var`: variável de cada coluna; `sinal`: +1/-1 exigido."""
    n = len(y)
    dp = X.std(axis=0)
    dp[dp == 0] = np.inf
    Z, yc = (X - X.mean(axis=0)) / dp, y - y.mean()
    G, c, syy = Z.T @ Z, Z.T @ yc, float(yc @ yc)
    sel: list[int] = []
    melhor = n * np.log(syy / n)
    while len(sel) < max_var:
        cand = np.flatnonzero(~np.isin(var, var[sel]))
        if not len(cand):
            break
        # complemento de Schur: efeito de acrescentar cada candidata ao conjunto atual
        if sel:
            A = np.linalg.inv(G[np.ix_(sel, sel)])
            P = A @ G[np.ix_(sel, cand)]
            d = G[cand, cand] - np.einsum("ij,ij->j", G[np.ix_(sel, cand)], P)
            b0 = A @ c[sel]
            u = c[cand] - G[np.ix_(cand, sel)] @ b0
        else:
            P, b0 = np.zeros((0, len(cand))), np.zeros(0)
            d, u = G[cand, cand].astype(float), c[cand]
        ok = d > 1e-6 * n
        beta = np.where(ok, u / np.where(ok, d, 1.0), 0.0)
        outros = b0[:, None] - P * beta
        ok &= beta * sinal[cand] > 0
        if sel:
            ok &= (outros * sinal[sel][:, None] > 0).all(axis=0)
        sqr = syy - float(c[sel] @ b0) - beta * u if sel else syy - beta * u
        bic = np.where(ok, n * np.log(np.maximum(sqr, 1e-12) / n) + (len(sel) + 1) * np.log(n), np.inf)
        j = int(np.argmin(bic))
        if not np.isfinite(bic[j]) or bic[j] >= melhor:
            break
        melhor = float(bic[j])
        sel.append(int(cand[j]))
    return sel


def ajustar(y: pd.Series, X: pd.DataFrame, sinais: dict[str, int], cfg: Satelites, podar: bool = True) -> dict | None:
    """Seleciona e estima; None quando nenhuma variável sobrevive."""
    var = np.array([c.split("@")[0] for c in X.columns])
    sg = np.array([sinais[v] for v in var])
    Xa, ya = X.to_numpy(float), y.to_numpy(float)
    sel = selecionar(ya, Xa, var, sg, cfg.max_variaveis)
    while sel:
        M = np.column_stack([np.ones(len(ya)), Xa[:, sel]])
        r = mqo_nw(ya, M, DEFASAGENS_NW)
        t = r["coef"][1:] / r["ep"][1:] * sg[sel]
        if not podar or t.min() >= cfg.t_minimo:
            return {**r, "colunas": [X.columns[j] for j in sel], "t": r["coef"][1:] / r["ep"][1:]}
        sel.pop(int(np.argmin(t)))
    return None


def prever(modelo: dict | None, y_treino: pd.Series, X: pd.DataFrame) -> np.ndarray:
    if modelo is None:
        return np.full(len(X), y_treino.mean())
    return modelo["coef"][0] + X[modelo["colunas"]].to_numpy(float) @ modelo["coef"][1:]


def validar_fora(y: pd.Series, X: pd.DataFrame, sinais: dict[str, int], cfg: Satelites) -> dict:
    """Janela expansível: REQM do modelo, da média histórica e do último valor observado."""
    e, e_media, e_ult = [], [], []
    for o in range(cfg.meses_treino, len(y), cfg.passo_validacao):
        tr, te = slice(0, o), slice(o, min(o + cfg.passo_validacao, len(y)))
        m = ajustar(y.iloc[tr], X.iloc[tr], sinais, cfg, podar=False)
        real = y.iloc[te].to_numpy()
        e.append(real - prever(m, y.iloc[tr], X.iloc[te]))
        e_media.append(real - y.iloc[tr].mean())
        e_ult.append(real - y.iloc[o - 1])
    if not e:
        return {"reqm_fora": np.nan, "reqm_media": np.nan, "reqm_ultimo": np.nan, "r2_fora": np.nan, "n_fora": 0}
    q = lambda xs: float(np.sqrt(np.mean(np.concatenate(xs) ** 2)))  # noqa: E731
    return {"reqm_fora": q(e), "reqm_media": q(e_media), "reqm_ultimo": q(e_ult), "r2_fora": 1 - (q(e) / q(e_media)) ** 2,
            "n_fora": sum(map(len, e))}


def calibrar_celula(celula: str, y: pd.Series, macro: pd.DataFrame, cfg: Satelites) -> dict:
    """`y`: logit(PD mensal) indexado por mês. Devolve modelo, diagnósticos e aceitação."""
    X, sinais = desenho(macro, celula, cfg.max_defasagem)
    d = X.join(y.rename("y"), how="inner").dropna()
    diag = {"celula": celula, "n": len(d), "aceito": False, "motivo": ""}
    if len(d) < MIN_MESES:
        return {"diag": diag | {"motivo": f"menos de {MIN_MESES} meses com macro completo"}, "modelo": None}
    y, X = d.pop("y"), d
    m = ajustar(y, X, sinais, cfg)
    diag |= validar_fora(y, X, sinais, cfg) | {"inicio": str(y.index[0]), "fim": str(y.index[-1])}
    if m is None:
        return {"diag": diag | {"motivo": "nenhuma variável com sinal e t suficientes"}, "modelo": None}
    e = m["residuo"]
    diag |= {"r2": m["r2"], "r2_aj": m["r2_aj"], "reqm_dentro": float(np.sqrt(np.mean(e ** 2))),
             "durbin_watson": float((np.diff(e) ** 2).sum() / (e @ e)), "p_adf_residuo": float(adfuller(e, regression="n")[1]),
             "n_variaveis": len(m["colunas"])}
    aceito = bool(diag["r2_fora"] > 0)
    return {"diag": diag | {"aceito": aceito, "motivo": "" if aceito else "erro fora da amostra pior que a média histórica"},
            "modelo": m, "media_y": float(y.mean()), "y": y, "X": X}


def intervalo(modelo: dict | None, y_treino: pd.Series, X: pd.DataFrame, z: float = 1.96) -> tuple[np.ndarray, np.ndarray]:
    """(previsão, meia largura do intervalo) em logit: variância do resíduo mais a dos coeficientes (Newey-West)."""
    p = prever(modelo, y_treino, X)
    if modelo is None:
        return p, np.full(len(X), z * np.hypot(y_treino.std(ddof=1), ep_media(y_treino, DEFASAGENS_NW)))
    M = np.column_stack([np.ones(len(X)), X[modelo["colunas"]].to_numpy(float)])
    s2 = float(modelo["residuo"] @ modelo["residuo"]) / (modelo["n"] - len(modelo["coef"]))
    return p, z * np.sqrt(s2 + np.einsum("ij,jk,ik->i", M, modelo["cov"], M))


def teste_condicional(cfg: Satelites, est: pd.DataFrame, macro: pd.DataFrame, min_treino: int = 24) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Estima até o corte (seleção refeita só com o treino) e projeta com o macro realizado. Erros em p.p. da PD anual.
    Devolve (por célula e janela, mês a mês)."""
    linhas, det = [], []
    for c, d in est.groupby("celula"):
        taxa = d.set_index("mes").pd_mensal.sort_index().clip(1e-7, 1 - 1e-7)
        X, sinais = desenho(macro, c, cfg.max_defasagem)
        q = X.join(pd.Series(logit(taxa), index=taxa.index, name="y"), how="inner").dropna()
        y, X = q.pop("y"), q
        carteira = d.set_index("mes").carteira_ativa
        for corte, (a, b) in cfg.testes_condicionais.items():
            tr = y.index <= pd.Period(corte, "M")
            te = (y.index >= pd.Period(a, "M")) & (y.index <= pd.Period(b, "M"))
            if tr.sum() < min_treino or not te.any():
                continue
            maximo = int(np.clip(tr.sum() // cfg.meses_por_variavel, 1, cfg.max_variaveis))
            m = ajustar(y[tr], X[tr], sinais, cfg.model_copy(update={"max_variaveis": maximo}))
            z, meia = intervalo(m, y[tr], X[te])
            real, prev, lo, hi = (pd_anual(expit(v)) for v in (y[te].to_numpy(), z, z - meia, z + meia))
            ult = float(pd_anual(expit(y[tr].iloc[-1])))
            t = pd.DataFrame({"celula": c, "janela": f"{a[:4]}-{b[:4]}", "mes": y.index[te].astype(str), "realizada": real,
                              "prevista": prev, "ic_inf": lo, "ic_sup": hi})
            det.append(t)
            dentro = (real >= lo) & (real <= hi)
            linhas.append({"celula": c, "janela": f"{a[:4]}-{b[:4]}", "estimado_ate": corte, "meses_treino": int(tr.sum()),
                           "variaveis": ", ".join(m["colunas"]) if m else "", "pd_realizada": real.mean(), "pd_prevista": prev.mean(),
                           "erro_medio_pp": 100 * (prev - real).mean(), "erro_absoluto_pp": 100 * np.abs(prev - real).mean(),
                           "cobertura_95": dentro.mean(), "erro_absoluto_ultimo_valor_pp": 100 * np.abs(ult - real).mean(),
                           "carteira": carteira.reindex(y.index[te]).mean(), "meses": int(te.sum())})
    return pd.DataFrame(linhas), pd.concat(det, ignore_index=True)


def resumo_condicional(t: pd.DataFrame) -> pd.DataFrame:
    """Média simples e ponderada pela carteira, por janela e tipo de pessoa (sem os agregados)."""
    d = t[~t.celula.str.endswith("|TOTAL")].assign(pessoa=lambda x: x.celula.str[:2])
    cols = ["pd_realizada", "pd_prevista", "erro_medio_pp", "erro_absoluto_pp", "cobertura_95", "erro_absoluto_ultimo_valor_pp"]
    linhas = []
    for (j, p), g in [*d.groupby(["janela", "pessoa"]), *(((j, "todas"), g) for j, g in d.groupby("janela"))]:
        for peso, w in (("simples", np.ones(len(g))), ("carteira", g.carteira.to_numpy())):
            linhas.append({"janela": j, "pessoa": p, "peso": peso, "celulas": len(g),
                           **{c: float(np.average(g[c], weights=w)) for c in cols}})
    return pd.DataFrame(linhas)


def calibrar(cfg: Satelites, est: pd.DataFrame, macro: pd.DataFrame, conj: ConjuntoParametros,
             modulo: str = "satelites") -> pd.DataFrame:
    ys = {}
    for c, d in est.groupby("celula"):
        taxa = d.set_index("mes").pd_mensal.sort_index().clip(1e-7, 1 - 1e-7)
        ys[c] = pd.Series(logit(taxa), index=taxa.index)
    processos = None if len(ys) > 10 else 1
    res = {c: r | {"serie": ys[c]} for c, r in zip(ys, paralelo.mapear(
        calibrar_celula, [(c, y, macro, cfg) for c, y in ys.items()], processos))}
    coefs, diags = [], []
    for c, r in res.items():
        pessoa = c.split("|")[0]
        total = res[f"{pessoa}|TOTAL"]
        m, origem = r["modelo"], "próprio"
        if c.endswith("|TOTAL"):
            if m is None:
                raise ValueError(f"o agregado {c} não tem modelo com sinais corretos")
            origem = "próprio" if r["diag"]["aceito"] else "agregado mantido apesar da validação"
        elif not r["diag"]["aceito"]:
            m, origem = total["modelo"], f"herdado de {pessoa}|TOTAL"
        cols, coef, ep = m["colunas"], m["coef"].copy(), m["ep"].copy()
        n = m["n"]
        if origem.startswith("herdado"):
            X, _ = desenho(macro, f"{pessoa}|TOTAL", cfg.max_defasagem)
            z = r["serie"] - (X[cols] @ coef[1:])
            z = z.dropna()
            coef[0], ep[0], n = z.mean(), ep_media(z, DEFASAGENS_NW), len(z)
        spread = coluna_spread(f"{pessoa}|TOTAL" if origem.startswith("herdado") else c)
        for nome, b, s in zip(["constante", *cols], coef, ep):
            v, _, l = nome.partition("@")
            coefs.append({"celula": c, "variavel": v, "defasagem": int(l) if l else 0, "coeficiente": b, "erro_padrao": s,
                          "t": b / s, "serie_macro": spread if v == "spread" else v, "origem": origem, "n": n})
            conj.parametro(modulo, f"beta_{nome}", c, b, n, f"MQO em logit da PD mensal, Newey-West({DEFASAGENS_NW}); "
                           f"{origem}", erro_padrao=s)
        diags.append(r["diag"] | {"origem": origem})
    co, di = pd.DataFrame(coefs), pd.DataFrame(diags)
    conj.tabelas |= {"satelites_coeficientes": co, "satelites_diagnosticos": di}
    conj.premissa("Satélites: sinais impostos (+ desemprego, Selic real, IPCA, câmbio, IC-Br e spread; - atividade e imóveis); "
                  "em A, B e PF rural, câmbio e IC-Br entram com sinal negativo (receita de exportador).")
    conj.premissa("Satélites: aceitação da célula pelo erro condicional em janela expansível contra a média histórica; a validação é o "
                  "teste condicional de 2015-16 e 2020-21, e o último valor observado é só informação.")
    conj.premissa("Macro com a última revisão das séries (sem vintages em tempo real) e sem defasagem de publicação.")
    return co


def prever_pd(coefs: pd.DataFrame, macro: pd.DataFrame, celula: str) -> pd.Series:
    """PD mensal prevista da célula para as linhas de `macro` (usa as defasagens dentro do próprio quadro)."""
    c = coefs[coefs.celula == celula]
    z = pd.Series(float(c[c.variavel == "constante"].coeficiente.iloc[0]), index=macro.index)
    for r in c[c.variavel != "constante"].itertuples():
        z = z + r.coeficiente * macro[r.serie_macro].shift(r.defasagem)
    return 1 / (1 + np.exp(-z))


ELASTICIDADE = "elasticidade_encolhida"


def razao_variacao(mensal: pd.DataFrame, pd_mensal: pd.DataFrame, janela: str = "2015-2016", meses: int = 3) -> pd.DataFrame:
    """Por tipo de pessoa, variação realizada e prevista da PD agregada na janela: média dos últimos `meses` menos a dos primeiros."""
    d = mensal[(mensal.janela == janela) & ~mensal.celula.str.endswith("|TOTAL")]
    w = pd_mensal[["celula", "mes", "carteira_ativa"]].astype({"mes": str})
    d = d.merge(w, on=["celula", "mes"]).assign(tipo_pessoa=lambda x: x.celula.str[:2])
    for v in ("realizada", "prevista"):
        d[v] = d[v] * d.carteira_ativa
    g = d.groupby(["tipo_pessoa", "mes"])[["realizada", "prevista", "carteira_ativa"]].sum()
    g = g[["realizada", "prevista"]].div(g.carteira_ativa, axis=0)
    v = g.groupby(level=0).apply(lambda x: x.sort_index().iloc[-meses:].mean() - x.sort_index().iloc[:meses].mean())
    return v.add_prefix("variacao_").assign(razao=v.realizada / v.prevista).reset_index()


def encolher_elasticidade(coefs: pd.DataFrame, macro: pd.DataFrame, fator: dict[str, float]) -> pd.DataFrame:
    """Coeficientes macro vezes o fator do tipo de pessoa; a constante preserva o logit médio nos últimos n meses da estimação."""
    c = coefs.copy()
    k = c.celula.str[:2].map(fator)
    var = c.variavel != "constante"
    nivel = pd.Series([0.0 if r.variavel == "constante" else r.coeficiente * float(macro[r.serie_macro].ffill().shift(r.defasagem).iloc[-int(r.n):].mean())
                       for r in c.itertuples()], index=c.index).groupby(c.celula).transform("sum")
    c.loc[var, ["coeficiente", "erro_padrao"]] = c.loc[var, ["coeficiente", "erro_padrao"]].mul(k[var], axis=0)
    c.loc[~var, "coeficiente"] += ((1 - k) * nivel)[~var]
    return c


def sensibilidade_elasticidade(macro: pd.DataFrame, conj: ConjuntoParametros, limites: tuple[float, float] = (0.25, 1.0)) -> None:
    r = razao_variacao(conj.tabelas["teste_condicional_mensal"], conj.tabelas["pd_celula_mensal"])
    r["fator"] = r.razao.clip(*limites)
    for x in r.itertuples():
        conj.parametro(ELASTICIDADE, "fator", x.tipo_pessoa, x.fator, 24, "variação realizada / prevista da PD em 2015-16, limitada; intervalo = limites",
                       ic=limites)
    conj.tabelas |= {ELASTICIDADE: r, f"satelites_coeficientes_{ELASTICIDADE}": encolher_elasticidade(
        conj.tabelas["satelites_coeficientes"], macro, r.set_index("tipo_pessoa").fator.to_dict())}
    conj.premissa("Sensibilidade elasticidade_encolhida: coeficientes macro dos satélites vezes a razão entre a variação realizada e a prevista da PD agregada "
                  "em 2015-16 (média dos 3 últimos meses menos a dos 3 primeiros), limitada a [0,250; 1,000]: "
                  + ", ".join(f"{x.tipo_pessoa} {x.fator:.3f} (sem limite, {x.razao:.3f})" for x in r.itertuples())
                  + "; a constante é recentrada para manter o logit médio da amostra.")
