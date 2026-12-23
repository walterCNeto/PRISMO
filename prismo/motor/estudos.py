"""Efeito dos grupos econômicos e do arrasto sobre o capital: python -m prismo.motor.estudos --config <yaml> --base <arquivo> --cnpj <raiz>

Mesmos cenários macro e setoriais em todos os casos; muda só a dependência entre operações do mesmo grupo. Com `--sementes`, compara os casos principais
(correlação intragrupo de 0,500, 0,800 e 1,000 e arrasto por grupo) agrupando as distribuições de várias sementes, com o erro-padrão do efeito por reamostragem pareada."""
from __future__ import annotations

import argparse
import sys

import numpy as np
import pandas as pd

from prismo.calibragem import conjunto
from prismo.motor import inclinacao, perdas, preparacao, simulacao
from prismo.motor.__main__ import carregar_rodada, curvas

CASOS = {
    "independentes": {"ligar_grupos": False},
    "grupo 0,800, sem arrasto": {"arrasto": "nenhum"},
    "grupo 0,800, arrasto por cliente (padrão)": {},
    "grupo 0,800, arrasto por grupo": {"arrasto": "grupo"},
    "grupo 0,500, arrasto por cliente": {"correlacao_grupo": 0.5},
    "grupo 1,000, arrasto por cliente": {"correlacao_grupo": 1.0},
    "grupo 0,800, arrasto por cliente somado à PD": {"arrasto_preserva_pd": False}}
OUTRAS = {"residual_amostra, independentes (4a)": {"sensibilidade": "residual_amostra", "ligar_grupos": False}, "setores_residual": {"sensibilidade": "setores_residual"}}


def comparar(cfg, base, escala, casos: dict[str, dict], anos: int = 1, nivel: float = 0.999) -> pd.DataFrame:
    conj, linhas, cens = conjunto.carregar(cfg.data_base), [], {}
    for nome, troca in casos.items():
        mc = cfg.motor.model_copy(update=troca)
        cart = preparacao.preparar(base, conj, cfg.cnpj_banco, cfg.segmento, cfg.data_base, anos, mc, "mercado", escala, *curvas())
        if mc.sensibilidade not in cens:
            inc = inclinacao.escolher(cart, conj, mc, cfg.evolucao_carteira == "constante", cfg.semente, "condicional", anos) if mc.inclinacao else None
            cens[mc.sensibilidade] = simulacao.gerar_cenarios(conj, mc, anos, cfg.semente, inclinacao=inc)
        d = perdas.distribuicao(simulacao.simular(cart, cens[mc.sensibilidade], conj, mc, cfg.evolucao_carteira == "constante", cfg.semente), cfg.semente)
        d = d[d.horizonte_anos == anos]
        for p in ("economica", "contabil"):
            linhas.append({"caso": nome, "perda": p, **perdas.medidas(d[p].to_numpy(), nivel, d.peso.to_numpy()), "saldo": float(cart.ops.saldo.sum())})
        print(nome, flush=True)
    t = pd.DataFrame(linhas)
    ref = t[t.caso == next(iter(casos))].set_index("perda")
    return t.assign(capital_pct_saldo=100 * t.capital / t.saldo, **{f"efeito_{k}": t[k] / t.perda.map(ref[k]) - 1 for k in ("perda_esperada", "var", "capital")})


PRINCIPAIS = ["independentes", "grupo 0,500, arrasto por cliente", "grupo 0,800, arrasto por cliente (padrão)", "grupo 1,000, arrasto por cliente", "grupo 0,800, arrasto por grupo"]


def agrupado(cfg, base, escala, sementes: list[int], nomes: list[str] = PRINCIPAIS, nivel: float = 0.999, reamostragens: int = 400) -> pd.DataFrame:
    """Efeito contra o primeiro caso. Em cada semente, todos os casos usam os mesmos cenários, com a inclinação escolhida no caso padrão; o bootstrap reamostra o cenário inteiro."""
    conj, constante = conjunto.carregar(cfg.data_base), cfg.evolucao_carteira == "constante"
    x, pesos, estratos, inc = {(n, p): [] for n in nomes for p in ("economica", "contabil")}, [], [], None
    carts = {n: preparacao.preparar(base, conj, cfg.cnpj_banco, cfg.segmento, cfg.data_base, 1, cfg.motor.model_copy(update=CASOS[n]), "mercado", escala, *curvas()) for n in nomes}
    if cfg.motor.inclinacao:
        inc = inclinacao.escolher(carts[nomes[0]], conj, cfg.motor, constante, cfg.semente, "condicional", 1)
    for i, s in enumerate(sementes):
        cen = simulacao.gerar_cenarios(conj, cfg.motor, 1, s, inclinacao=inc)
        estratos.append(10 * i + (np.zeros(cen.n, int) if cen.estratos is None else cen.estratos))
        pesos.append(np.ones(cen.n) if cen.pesos is None else cen.pesos)
        for n in nomes:
            d = perdas.distribuicao(simulacao.simular(carts[n], cen, conj, cfg.motor.model_copy(update=CASOS[n]), constante, s))
            for p in ("economica", "contabil"):
                x[n, p].append(d[p].to_numpy())
    w, X, saldo = np.concatenate(pesos), {k: np.concatenate(v) for k, v in x.items()}, float(base.saldo_devedor.astype(float).sum())
    rng, ordem = np.random.default_rng(cfg.semente), {k: np.argsort(-v) for k, v in X.items()}

    def f(k, v):
        o = ordem[k]
        c = np.cumsum(v[o])
        q = X[k][o[min(np.searchsorted(c, (1 - nivel) * c[-1] * (1 + 1e-9), side="right"), len(o) - 1)]]
        return q, q - v @ X[k] / c[-1]
    k = np.concatenate(estratos)
    B = [w * perdas.reamostrar(rng, k) for _ in range(reamostragens)]
    linhas = []
    for p in ("economica", "contabil"):
        ref, ref_b = f((nomes[0], p), w), np.array([f((nomes[0], p), b) for b in B])
        for n in nomes:
            v, b = f((n, p), w), np.array([f((n, p), b) for b in B])
            e = {"efeito_var": v[0] / ref[0] - 1, "ep_efeito_var": (b[:, 0] / ref_b[:, 0]).std(), "efeito_capital": v[1] / ref[1] - 1, "ep_efeito_capital": (b[:, 1] / ref_b[:, 1]).std()}
            linhas.append({"caso": n, "perda": p, "cenarios": len(w), "perda_esperada": float(np.average(X[n, p], weights=w)), "var": v[0], "ep_var": b[:, 0].std(), "capital": v[1],
                           "capital_pct_saldo": 100 * v[1] / saldo, **e, "t_capital": e["efeito_capital"] / e["ep_efeito_capital"] if n != nomes[0] else np.nan})
    return pd.DataFrame(linhas)


def precisao(cfg, base, escala, sementes: list[int], anos: int = 1, leitura: str = "condicional", nivel: float = 0.999) -> pd.DataFrame:
    """Aceite da 4c: erro-padrão do VaR com e sem a inclinação, com o mesmo número de cenários (média das sementes), e o VaR contra o intervalo do modo anterior
    (normal, sem inclinação) com as sementes agrupadas."""
    conj, constante, linhas = conjunto.carregar(cfg.data_base), cfg.evolucao_carteira == "constante", []
    cart = preparacao.preparar(base, conj, cfg.cnpj_banco, cfg.segmento, cfg.data_base, anos, cfg.motor, "mercado", escala, *curvas())
    inc = inclinacao.escolher(cart, conj, cfg.motor, constante, cfg.semente, leitura, anos)
    casos = {"anterior: normal, sem inclinação": ("normal", None), "sela, sem inclinação": ("sela", None), "sela, com inclinação": ("sela", inc)}
    D = {n: [] for n in casos}
    for s in sementes:
        for n, (g, i) in casos.items():
            mc = cfg.motor.model_copy(update={"granular": g})
            D[n].append(perdas.distribuicao(simulacao.simular(cart, simulacao.gerar_cenarios(conj, mc, anos, s, leitura=leitura, inclinacao=i), conj, mc, constante, s)))
    for h in sorted({1, anos}):
        for p in ("economica", "contabil"):
            for n, ds in D.items():
                x = [(d[d.horizonte_anos == h][p].to_numpy(), d[d.horizonte_anos == h].peso.to_numpy(), d[d.horizonte_anos == h].estrato.to_numpy() + 10 * i) for i, d in enumerate(ds)]
                X, w, k = (np.concatenate(v) for v in zip(*x))
                uma = [perdas.erros(a, nivel, b, c) for a, b, c in x]
                linhas.append({"leitura": leitura, "horizonte_anos": h, "perda": p, "caso": n, "cenarios": len(x[0][0]), "ep_var": np.mean([u["ep_var"] for u in uma]), "ep_perda_esperada": np.mean([u["ep_perda_esperada"] for u in uma]),
                               "desvio_var_entre_sementes": np.std([perdas.medidas(a, nivel, b)["var"] for a, b, _ in x], ddof=1), **{f"agrupado_{k}": v for k, v in (perdas.medidas(X, nivel, w) | perdas.erros(X, nivel, w, k)).items()}})
    t = pd.DataFrame(linhas)
    ref = t[t.caso == next(iter(casos))].set_index(["horizonte_anos", "perda"])
    r = lambda c: np.array([ref.loc[(a, b), c] for a, b in zip(t.horizonte_anos, t.perda)])  # noqa: E731
    return t.assign(razao_ep=t.ep_var / r("ep_var"), dentro_do_ic=t.agrupado_var.between(r("agrupado_var_ic_inf"), r("agrupado_var_ic_sup")))


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="prismo.motor.estudos")
    for k in ("--config", "--base", "--cnpj"):
        ap.add_argument(k, required=True)
    ap.add_argument("--sementes", type=int, nargs="+", help="compara os casos principais com as distribuições destas sementes agrupadas")
    ap.add_argument("--precisao", action="store_true", help="erro-padrão do VaR com e sem a inclinação, com as sementes dadas")
    ap.add_argument("--anos", type=int, default=1)
    ap.add_argument("--cenarios", type=int)
    a = ap.parse_args(argv)
    cfg, base, escala, pasta = carregar_rodada(a.config, a.base, a.cnpj)
    if a.cenarios:
        cfg = cfg.model_copy(update={"motor": cfg.motor.model_copy(update={"cenarios": a.cenarios})})
    pasta.mkdir(parents=True, exist_ok=True)
    if a.precisao:
        t = pd.concat([precisao(cfg, base, escala, a.sementes or [42, 43, 44], a.anos, q) for q in cfg.motor.leituras], ignore_index=True)
        t.to_csv(pasta / f"precisao_cauda_{a.anos}a.csv", index=False, encoding="utf-8-sig")
        print(t.to_string(index=False, float_format="{:,.3f}".format))
        return 0
    if a.sementes:
        t = agrupado(cfg, base, escala, a.sementes)
        t.to_csv(pasta / "efeito_grupos_agrupado.csv", index=False, encoding="utf-8-sig")
        print(t.to_string(index=False, float_format="{:,.3f}".format))
        return 0
    t = comparar(cfg, base, escala, CASOS | OUTRAS)
    t.to_csv(pasta / "efeito_grupos.csv", index=False, encoding="utf-8-sig")
    print(t[["caso", "perda", "perda_esperada", "var", "capital", "capital_pct_saldo", "efeito_perda_esperada", "efeito_var", "efeito_capital"]].to_string(index=False, float_format="{:,.3f}".format))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
