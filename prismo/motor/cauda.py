"""Decomposição da cauda: python -m prismo.motor.cauda --config <yaml> --base <arquivo> --cnpj <raiz> [--anos 1] [--cenarios 4000]

1. Euler: contribuição ao ES de 99,9%, E[perda_i | perda >= VaR], com os pesos da inclinação, por recorte da carteira. A soma das contribuições é o ES. Capital alocado =
   capital x (contribuição ao ES - perda esperada do recorte) / (ES - perda esperada): soma o capital (VaR - perda esperada).
2. Fontes de risco: capital com tudo menos o capital sem a fonte, desligada uma por vez. As fontes interagem, então a soma não fecha com o capital; a diferença sai à parte.
3. Cenários da cauda, com a trajetória resumida por ano: os que mais pesam no ES (peso x perda, entre os de perda >= VaR), os de maior perda, a média ponderada da cauda e a média de
   todos. Com a inclinação, as maiores perdas da amostra são bem mais raras que o nível de 99,9% e têm peso quase nulo; por isso as duas listas.
"""
from __future__ import annotations

import argparse
import copy
import sys
import time
from dataclasses import replace

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix

from prismo.calibragem import conjunto
from prismo.calibragem.macro import NUCLEO
from prismo.motor import inclinacao, perdas, preparacao, relatorio, simulacao
from prismo.motor.inclinacao import Inclinacao

NIVEL, CANDIDATOS, MAIORES = 0.999, 500, 20
PERDAS = ("economica", "contabil")
REPOSICOES, DEMAIS = "Reposições da carteira constante", "Demais, com as reposições"
FONTES = {"macro": "Macro e regimes", "setores": "Fatores setoriais", "grupos": "Grupos econômicos", "lgd": "LGD estocástica", "ccf": "CCF dinâmico", "migracao": "Migração (só econômica)",
          "fator_banco": "Fator do banco"}
FIM = ("atividade", "ipca", "cambio", "icbr", "imoveis")          # variações em 12 meses: a do último mês é a do ano; as demais, em nível, entram pela média do ano


# ------------------------------------------------------------------ Euler
def recortes(o: pd.DataFrame) -> tuple[pd.DataFrame, csr_matrix]:
    """(recorte, categoria, saldo, operações) por linha da matriz recortes x operações. Grupos: os CANDIDATOS maiores por saldo e limite; o resto numa linha."""
    d = pd.DataFrame({"tipo_pessoa": o.tipo_pessoa, "celula": o.celula, "secao_cnae": np.where(o.tipo_pessoa == "PJ", o.setor.astype(str).str[3:], "PF"), "modalidade": o.modalidade,
                      "estagio": "Estágio " + o.estagio.astype(str), "tipo_garantia": o.tipo_garantia})
    g = o.grupo_economico.astype(str)
    top = (o.saldo + o.limite).groupby(g).sum().nlargest(CANDIDATOS).index
    d["grupo"] = np.where(g.isin(top), g, DEMAIS)
    linhas, col, n = [], [], 0
    for c in d:
        cod, nomes = pd.factorize(d[c], sort=True)
        if c == "grupo" and DEMAIS not in nomes:      # carteira com poucos grupos: a linha do resto existe mesmo vazia, para as reposições
            nomes = nomes.append(pd.Index([DEMAIS]))
        s, k = np.bincount(cod, weights=o.saldo, minlength=len(nomes)), np.bincount(cod, minlength=len(nomes))
        linhas += [{"recorte": c, "categoria": str(x), "saldo": s[i], "operacoes": int(k[i])} for i, x in enumerate(nomes)]
        col.append(cod + n)
        n += len(nomes)
    lin = np.concatenate(col)
    return pd.DataFrame(linhas), csr_matrix((np.ones(len(lin)), (lin, np.tile(np.arange(len(o)), len(col)))), shape=(n, len(o)))


def euler(r: simulacao.Resultado, d: pd.DataFrame, t: pd.DataFrame, nivel: float = NIVEL, reamostragens: int = 200, semente: int = 42) -> pd.DataFrame:
    """Contribuições por recorte nas duas perdas, no horizonte final. `r` vem de simular com os recortes de `t`."""
    h, partes = d.horizonte_anos.max(), []
    x, w = d[d.horizonte_anos == h], np.ones(len(r.saida)) if r.pesos is None else r.pesos
    est = np.zeros(len(w), int) if r.estratos is None else r.estratos
    for k, p in enumerate(PERDAS):
        L = x[p].to_numpy()
        m, prop, rep = perdas.medidas(L, nivel, w), r.contribuicoes[:, :, k], r.contribuicoes[:, :, k + 2]
        cod, nomes = pd.factorize(t.recorte)
        sep = t.recorte.isin(["estagio", "grupo"]).to_numpy()            # reposições em linha própria
        X = prop + np.where(sep, 0.0, rep)
        a = t.assign(perda=p)
        i = np.flatnonzero((t.recorte == "tipo_pessoa").to_numpy())
        tot_rep = rep[:, i].sum(axis=1)
        X[:, np.flatnonzero((t.recorte == "grupo") & (t.categoria == DEMAIS))[0]] += tot_rep
        a = pd.concat([a, pd.DataFrame([{"recorte": "estagio", "categoria": REPOSICOES, "saldo": 0.0, "operacoes": 0, "perda": p}])], ignore_index=True)
        X = np.column_stack([X, tot_rep])
        if not np.allclose(X[:, i].sum(axis=1), L, rtol=1e-6, atol=1.0):
            raise ArithmeticError("as contribuições não somam a perda do cenário")

        def media(v):
            o = np.argsort(-L)
            j = o[: perdas._corte(np.cumsum(v[o]) / v.sum(), nivel) + 1]
            return v[j] @ X[j] / v[j].sum()
        rng = np.random.default_rng(semente)
        B = np.array([media(w * perdas.reamostrar(rng, est)) for _ in range(reamostragens)])
        el, es = w @ X / w.sum(), media(w)
        a["perda_esperada"], a["contribuicao_es"], a["ep_contribuicao_es"] = el, es, B.std(axis=0, ddof=1)
        a["pct_es"] = 100 * es / m["es"]
        a["capital_alocado"] = m["capital"] * (es - el) / (m["es"] - m["perda_esperada"])
        a["pct_capital"], a["pct_saldo"] = 100 * a.capital_alocado / m["capital"], 100 * a.saldo / t[t.recorte == "tipo_pessoa"].saldo.sum()
        g = a[(a.recorte == "grupo") & (a.categoria != DEMAIS)].sort_values("contribuicao_es", ascending=False)
        fora = g.index[MAIORES:]                                        # os que não são dos maiores voltam para o resto
        num = ["saldo", "operacoes", "perda_esperada", "contribuicao_es", "pct_es", "capital_alocado", "pct_capital", "pct_saldo"]
        j = a.index[(a.recorte == "grupo") & (a.categoria == DEMAIS)][0]
        for c in num:
            a.loc[j, c] += a.loc[fora, c].sum()
        a.loc[j, "ep_contribuicao_es"] = np.nan
        partes.append(a.drop(index=fora).assign(es=m["es"], var=m["var"], capital=m["capital"], horizonte_anos=h))
    return pd.concat(partes, ignore_index=True).sort_values(["perda", "recorte", "contribuicao_es"], ascending=[False, True, False], ignore_index=True)


# ------------------------------------------------------------------ fontes
def fontes(cfg, base, escala, conj, anos: int = 1, nivel: float = NIVEL, reamostragens: int = 400, dist: pd.DataFrame | None = None, inc: Inclinacao | None = None,
           curvas: tuple | None = None, internos=None) -> pd.DataFrame:
    """Capital sem cada fonte e a diferença para o completo, com erro-padrão por bootstrap (pareado quando os cenários são os mesmos)."""
    mc, constante, s = cfg.motor, cfg.evolucao_carteira == "constante", cfg.semente
    prep = lambda c, m: preparacao.preparar(base, c, cfg.cnpj_banco, cfg.segmento, cfg.data_base, anos, m, "mercado", escala, *(curvas or _curvas()), internos=internos)  # noqa: E731
    cart = prep(conj, mc)
    inc = inc or inclinacao.escolher(cart, conj, mc, constante, s, "condicional", anos)
    cen = simulacao.gerar_cenarios(conj, mc, anos, s, inclinacao=inc)
    rodar = lambda ct, cn, cj, m: perdas.distribuicao(simulacao.simular(ct, cn, cj, m, constante, s))  # noqa: E731
    D = {"completo": rodar(cart, cen, conj, mc) if dist is None else dist}
    so_f = simulacao.gerar_cenarios(conj, mc, anos, s, inclinacao=inclinacao.so_parte(inc, "fatores"))
    D["macro"] = rodar(cart, simulacao.macro_medio(so_f, cen), conj, mc)
    D["setores"] = rodar(cart, simulacao.gerar_cenarios(conj, mc, anos, s, inclinacao=inclinacao.so_parte(inc, "macro")), conj, mc.model_copy(update={"fatores_setoriais": False}))
    m = mc.model_copy(update={"ligar_grupos": False})
    D["grupos"] = rodar(prep(conj, m), cen, conj, m)
    D["lgd"] = rodar(cart, cen, conj, mc.model_copy(update={"lgd_estocastica": False}))
    c2 = copy.copy(conj)
    c2.config = copy.deepcopy(conj.config)
    c2.config["ccf"]["kappa"] = [0.0, 0.0, 0.0]
    D["ccf"] = rodar(cart, cen, c2, mc)
    D["migracao"] = rodar(replace(cart, preco=np.zeros_like(cart.preco)), cen, conj, mc)
    if internos is None:                                    # no modo interno o fator da instituição já está desligado
        c3 = copy.copy(conj)
        c3.tabelas = dict(conj.tabelas) | {"fator_banco": conj.tabelas["fator_banco"].assign(fator=1.0)}
        D["fator_banco"] = rodar(prep(c3, mc), cen, c3, mc)
    linhas = []
    for p in PERDAS:
        x = {k: (d[d.horizonte_anos == anos][p].to_numpy(), d[d.horizonte_anos == anos].peso.to_numpy(), d[d.horizonte_anos == anos].estrato.to_numpy()) for k, d in D.items()}
        B = {}
        for k, (L, w, e) in x.items():
            rng, o = np.random.default_rng([s, {"macro": 1, "setores": 2}.get(k, 0)]), np.argsort(-L)      # os que têm cenários próprios reamostram à parte
            b = np.empty(reamostragens)
            for i in range(reamostragens):
                v = w * perdas.reamostrar(rng, e)
                b[i] = L[o[perdas._corte(np.cumsum(v[o]) / v.sum(), nivel)]] - v @ L / v.sum()
            B[k] = b
        ref = perdas.medidas(x["completo"][0], nivel, x["completo"][1])
        soma = 0.0
        for k, nome in FONTES.items():
            if k not in D or (k == "migracao" and p == "contabil"):
                continue
            q = perdas.medidas(x[k][0], nivel, x[k][1])
            e = ref["capital"] - q["capital"]
            soma += e
            linhas.append({"perda": p, "fonte": nome, "perda_esperada_sem": q["perda_esperada"], "var_sem": q["var"], "capital_sem": q["capital"], "efeito": e,
                           "ep_efeito": (B["completo"] - B[k]).std(ddof=1), "pct_capital": 100 * e / ref["capital"]})
        r = ref["capital"] - soma
        linhas.append({"perda": p, "fonte": "Risco de cada nome e interação entre as fontes", "efeito": r, "pct_capital": 100 * r / ref["capital"]})
        linhas.append({"perda": p, "fonte": "Capital completo", "perda_esperada_sem": ref["perda_esperada"], "var_sem": ref["var"], "capital_sem": ref["capital"], "efeito": ref["capital"],
                       "ep_efeito": B["completo"].std(ddof=1), "pct_capital": 100.0})
    return pd.DataFrame(linhas)


# ------------------------------------------------------------------ cenários da cauda
def trajetorias(cen: simulacao.Cenarios, d: pd.DataFrame, nomes: list[str], h: int, perda: str = "economica", n: int = 10, nivel: float = NIVEL) -> pd.DataFrame:
    """Uma linha por cenário e ano (até h): os n que mais pesam no ES (E1, E2, ...), os n de maior perda (1, 2, ...), a média ponderada da cauda (perda >= VaR) e a de todos. `nomes`: nomes dos regimes na ordem do modelo.
    Peso: probabilidade do cenário na amostra, em %. Variações em 12 meses no fim do ano; desemprego, Selic real e spread na média do ano; fatores em desvios-padrão (negativo = ruim)."""
    x = d[d.horizonte_anos == h]
    L, w = x[perda].to_numpy(), x.peso.to_numpy() / x.peso.sum()
    o, m = np.argsort(-L), perdas.medidas(L, nivel, x.peso.to_numpy())
    pf = np.array([s.startswith("PF") for s in cen.setores])
    ac, linhas = np.cumsum(w[o]), []
    na_cauda, ordem = o[L[o] >= m["var"]], np.empty(len(o), int)
    ordem[o] = np.arange(len(o))
    pesados = na_cauda[np.argsort(-(w * L)[na_cauda], kind="stable")][:n]
    grupos = [(f"E{j + 1}", np.array([i])) for j, i in enumerate(pesados)] + [(str(j + 1), o[[j]]) for j in range(n)] + [("média da cauda", o[L[o] >= m["var"]]), ("média de todos", o)]
    for nome, i in grupos:
        v = w[i] / w[i].sum()
        for a in range(h):
            q = slice(12 * a, 12 * a + 12)
            f = np.stack([(cen.regime[i][:, q] == k).mean(axis=1) for k in range(len(nomes))], axis=1)
            c = v @ f
            linhas.append({"horizonte_anos": h, "cenario": nome, "perda": float(v @ L[i]), "peso_pct": 100 * float(w[i].sum()),
                           "prob_excedencia_pct": 100 * float(ac[ordem[i[0]]]) if len(i) == 1 else np.nan, "ano": a + 1, "regime": nomes[int(np.argmax(c))],
                           "meses_em_crise": 12 * float(c[cen.crise]),
                           **{k: float(v @ (cen.Y[i, 12 * a + 11, j] if k in FIM else cen.Y[i][:, q, j].mean(axis=1))) for j, k in enumerate(NUCLEO)},
                           "fator_PF": float(v @ cen.normais[i][:, pf, a].mean(axis=1)), "fator_PJ": float(v @ cen.normais[i][:, ~pf, a].mean(axis=1))})
    return pd.DataFrame(linhas)


def _curvas():
    from prismo.motor.__main__ import curvas
    return curvas()


def main(argv: list[str] | None = None) -> int:
    from prismo.motor.__main__ import carregar_rodada
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="prismo.motor.cauda")
    for k in ("--config", "--base", "--cnpj"):
        ap.add_argument(k, required=True)
    ap.add_argument("--anos", type=int, default=1)
    ap.add_argument("--cenarios", type=int, default=4000)
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    cfg, base, escala, pasta = carregar_rodada(a.config, a.base, a.cnpj)
    cfg = cfg.model_copy(update={"motor": cfg.motor.model_copy(update={"cenarios": a.cenarios})})
    conj, mc, constante = conjunto.carregar(cfg.data_base), cfg.motor, cfg.evolucao_carteira == "constante"
    pasta.mkdir(parents=True, exist_ok=True)
    cart = preparacao.preparar(base, conj, cfg.cnpj_banco, cfg.segmento, cfg.data_base, a.anos, mc, "mercado", escala, *_curvas())
    inc = inclinacao.escolher(cart, conj, mc, constante, cfg.semente, "condicional", a.anos)
    t, R = recortes(cart.ops)
    r = simulacao.simular(cart, simulacao.gerar_cenarios(conj, mc, a.anos, cfg.semente, inclinacao=inc), conj, mc, constante, cfg.semente, R)
    d = perdas.distribuicao(r)
    e = euler(r, d, t)
    e.to_csv(pasta / f"euler_{a.anos}a.csv", index=False, encoding="utf-8-sig")
    print(cfg.nome_banco, f"Euler: {time.perf_counter() - t0:.3f} s", flush=True)
    f = fontes(cfg, base, escala, conj, a.anos, dist=d, inc=inc)
    f.to_csv(pasta / f"fontes_{a.anos}a.csv", index=False, encoding="utf-8-sig")
    relatorio.atualizar(pasta, conj, mc)
    fmt = "{:,.3f}".format
    x = e[(e.perda == "economica") & e.recorte.isin(["tipo_pessoa", "secao_cnae", "estagio", "tipo_garantia"])]
    print(x[["recorte", "categoria", "pct_saldo", "perda_esperada", "contribuicao_es", "ep_contribuicao_es", "pct_es", "capital_alocado", "pct_capital"]].to_string(index=False, float_format=fmt))
    print(f.to_string(index=False, float_format=fmt))
    print(f"{time.perf_counter() - t0:.3f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
