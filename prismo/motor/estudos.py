"""Efeito dos grupos econômicos e do arrasto sobre o capital: python -m prismo.motor.estudos --config <yaml> --base <arquivo> --cnpj <raiz>

Mesmos cenários macro e setoriais em todos os casos; muda só a dependência entre operações do mesmo grupo. Com `--sementes`, compara os três casos principais
agrupando as distribuições de várias sementes, com o erro-padrão do efeito por reamostragem pareada dos cenários: com 10.000 cenários o 99,9% depende de 10 pontos."""
from __future__ import annotations

import argparse
import sys

import numpy as np
import pandas as pd

from prismo.calibragem import conjunto
from prismo.motor import perdas, preparacao, simulacao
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
            cens[mc.sensibilidade] = simulacao.gerar_cenarios(conj, mc, anos, cfg.semente)
        d = perdas.distribuicao(simulacao.simular(cart, cens[mc.sensibilidade], conj, mc, cfg.evolucao_carteira == "constante", cfg.semente), cfg.semente)
        d = d[d.horizonte_anos == anos]
        for p in ("economica", "contabil"):
            linhas.append({"caso": nome, "perda": p, **perdas.medidas(d[p].to_numpy(), nivel), "saldo": float(cart.ops.saldo.sum())})
        print(nome, flush=True)
    t = pd.DataFrame(linhas)
    ref = t[t.caso == next(iter(casos))].set_index("perda")
    return t.assign(capital_pct_saldo=100 * t.capital / t.saldo, **{f"efeito_{k}": t[k] / t.perda.map(ref[k]) - 1 for k in ("perda_esperada", "var", "capital")})


def agrupado(cfg, base, escala, sementes: list[int], nivel: float = 0.999, reamostragens: int = 1000) -> pd.DataFrame:
    conj, nomes = conjunto.carregar(cfg.data_base), ["independentes", "grupo 0,800, arrasto por cliente (padrão)", "grupo 0,800, arrasto por grupo"]
    x = {n: {"economica": [], "contabil": []} for n in nomes}
    for s in sementes:
        cen = simulacao.gerar_cenarios(conj, cfg.motor, 1, s)
        for nome in nomes:
            mc = cfg.motor.model_copy(update=CASOS[nome])
            cart = preparacao.preparar(base, conj, cfg.cnpj_banco, cfg.segmento, cfg.data_base, 1, mc, "mercado", escala, *curvas())
            d = perdas.distribuicao(simulacao.simular(cart, cen, conj, mc, cfg.evolucao_carteira == "constante", s), s)
            for p in x[nome]:
                x[nome][p].append(d[p].to_numpy())
    rng, linhas, saldo = np.random.default_rng(cfg.semente), [], float(base.saldo_devedor.astype(float).sum())
    f = lambda v: (np.quantile(v, nivel), np.quantile(v, nivel) - v.mean())  # noqa: E731
    X = {(n, p): np.concatenate(v) for n, q in x.items() for p, v in q.items()}
    for p in ("economica", "contabil"):
        i = rng.integers(0, len(X[nomes[0], p]), (reamostragens, len(X[nomes[0], p])))
        ref, ref_b = f(X[nomes[0], p]), np.array([f(X[nomes[0], p][j]) for j in i])
        for n in nomes:
            v, b = f(X[n, p]), np.array([f(X[n, p][j]) for j in i])
            linhas.append({"caso": n, "perda": p, "cenarios": i.shape[1], "perda_esperada": X[n, p].mean(), "var": v[0], "capital": v[1], "capital_pct_saldo": 100 * v[1] / saldo,
                           "efeito_var": v[0] / ref[0] - 1, "ep_efeito_var": (b[:, 0] / ref_b[:, 0]).std(), "efeito_capital": v[1] / ref[1] - 1, "ep_efeito_capital": (b[:, 1] / ref_b[:, 1]).std()})
    return pd.DataFrame(linhas)


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="prismo.motor.estudos")
    for k in ("--config", "--base", "--cnpj"):
        ap.add_argument(k, required=True)
    ap.add_argument("--sementes", type=int, nargs="+", help="compara os três casos principais com as distribuições destas sementes agrupadas")
    a = ap.parse_args(argv)
    cfg, base, escala, pasta = carregar_rodada(a.config, a.base, a.cnpj)
    if a.sementes:
        t = agrupado(cfg, base, escala, a.sementes)
        t.to_csv(pasta / "efeito_grupos_agrupado.csv", index=False, encoding="utf-8-sig")
        print(t.to_string(index=False, float_format="{:,.3f}".format))
        return 0
    t = comparar(cfg, base, escala, CASOS | OUTRAS)
    pasta.mkdir(parents=True, exist_ok=True)
    t.to_csv(pasta / "efeito_grupos.csv", index=False, encoding="utf-8-sig")
    print(t[["caso", "perda", "perda_esperada", "var", "capital", "capital_pct_saldo", "efeito_perda_esperada", "efeito_var", "efeito_capital"]].to_string(index=False, float_format="{:,.3f}".format))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
