"""Cenários e visões lado a lado: python -m prismo.motor.comparacoes --config <yaml> --base <arquivo> --cnpj <raiz> [--cenarios 4000]

Carteira constante, leitura condicional. ICAAP base e estresse (macro único, só os fatores variam), os quatro cenários NGFS somados às trajetórias estocásticas (os mesmos sorteios
da rodada estocástica) e a visão interna com uma escala de EXEMPLO: cada operação recebe o rating da sua
PD do PRISMO e a PD do rating é a média do PRISMO x (1 + VIES).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from prismo.base import escala_rating
from prismo.calibragem import conjunto
from prismo.coleta.comum import DIR_PUBLICOS
from prismo.motor import inclinacao, perdas, preparacao, relatorio, simulacao

VIES = -0.20
OBSERVACAO = "EXEMPLO: PD do PRISMO com viés de -20%; não é escala de banco"
NIVEIS = (0.99, 0.999)


def exemplo(base: pd.DataFrame, cart: preparacao.Carteira, vies: float = VIES) -> tuple[pd.DataFrame, pd.Series]:
    """(escala_rating de exemplo, rating de exemplo por operação). O rating é o nível do PRISMO mais próximo da PD de mercado da operação, e a PD do rating é a média
    delas x (1 + viés): o viés fica igual em toda a carteira. Rating sem operação recebe a PD do nível x (1 + viés), sem quebrar a ordem."""
    e, o = escala_rating.escala_prismo(), cart.ops
    niveis = [n for n in e.nivel if n != escala_rating.DEFAULT]
    viva = (o.estagio < 3).to_numpy()
    r = np.where(viva, "EX-" + pd.Series(escala_rating.nivel_da_pd(np.clip(o.pd_inicial, 1e-6, 1))).astype(str), escala_rating.DEFAULT)
    g = pd.DataFrame({"r": r, "x": o.pd_inicial * o.saldo, "w": o.saldo})[viva].groupby("r").sum()
    ref = e.set_index("nivel").pd_12m[niveis]
    ref.index = "EX-" + ref.index
    p = np.maximum.accumulate((g.x / g.w).reindex(ref.index).fillna(ref).to_numpy()) * (1 + vies)
    esc = pd.DataFrame({"rating_interno": [*ref.index, escala_rating.DEFAULT], "pd_12m": [*p, 1.0]}).assign(observacao=OBSERVACAO)
    return esc, pd.Series(r, index=base.index)


def medidas(d: pd.DataFrame, ref: pd.DataFrame | None = None) -> pd.DataFrame:
    """Perda esperada, VaR, ES e capital no 1º ano e no horizonte final; contra `ref`, a razão e o percentil da perda esperada na distribuição de referência."""
    linhas = []
    for h in sorted({1, int(d.horizonte_anos.max())}):
        for p in ("economica", "contabil"):
            g = d[d.horizonte_anos == h]
            x, w = g[p].to_numpy(), g.peso.to_numpy()
            a, b = (perdas.medidas(x, n, w) for n in NIVEIS)
            l = {"horizonte_anos": h, "perda": p, "perda_esperada": b["perda_esperada"], "var_99": a["var"], "var_999": b["var"], "ep_var_999": perdas.erros(x, .999, w, g.estrato.to_numpy())["ep_var"],  # noqa: E741
                 "es_999": b["es"], "capital_999": b["capital"], "perda_esperada_anual": b["perda_esperada"] / h}
            if ref is not None:
                r = ref[ref.horizonte_anos == h]
                y, v = r[p].to_numpy(), r.peso.to_numpy()
                m = perdas.medidas(y, .999, v)
                l |= {"dif_perda_esperada": b["perda_esperada"] - m["perda_esperada"], "razao_var_999": b["var"] / m["var"], "razao_capital_999": b["capital"] / m["capital"],
                      "percentil_da_esperada": 100 * float(v[y <= b["perda_esperada"]].sum() / v.sum()), "percentil_do_var_999": 100 * float(v[y <= b["var"]].sum() / v.sum())}
            linhas.append(l)
    return pd.DataFrame(linhas)


def main(argv: list[str] | None = None) -> int:
    from prismo.motor.__main__ import carregar_rodada, curvas
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="prismo.motor.comparacoes")
    for k in ("--config", "--base", "--cnpj"):
        ap.add_argument(k, required=True)
    ap.add_argument("--anos", type=int, default=5)
    ap.add_argument("--cenarios", type=int, default=4000)
    ap.add_argument("--so", choices=["cenarios", "visoes"])
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    cfg, base, escala, pasta = carregar_rodada(a.config, a.base, a.cnpj)
    conj, mc, s = conjunto.carregar(cfg.data_base), cfg.motor.model_copy(update={"cenarios": a.cenarios}), cfg.semente
    pasta.mkdir(parents=True, exist_ok=True)
    prep = lambda v, e: preparacao.preparar(base, conj, cfg.cnpj_banco, cfg.segmento, cfg.data_base, a.anos, mc, v, e, *curvas())  # noqa: E731
    cart = prep("mercado", escala)
    inc = inclinacao.escolher(cart, conj, mc, True, s, "condicional", a.anos)
    sim = lambda c, cen: perdas.distribuicao(simulacao.simular(c, cen, conj, mc, True, s))  # noqa: E731
    cen = simulacao.gerar_cenarios(conj, mc, a.anos, s, inclinacao=inc)
    diz = lambda x: print(f"{cfg.nome_banco} | {x}: {time.perf_counter() - t0:.3f} s", flush=True)  # noqa: E731
    if a.so != "visoes":
        ref = sim(cart, cen)
        diz("estocástico")
        partes = [medidas(ref, ref).assign(cenario="estocastico")]
        ngfs = pd.read_parquet(DIR_PUBLICOS / "climatico" / "choques_secao.parquet")
        for nome in [*simulacao.ICAAP, *(f"ngfs_{x}" for x in sorted(ngfs.cenario.unique()))]:
            c = simulacao.gerar_cenarios(conj, mc, a.anos, s, nome, ngfs, inclinacao=inclinacao.so_parte(inc, "fatores") if nome in simulacao.ICAAP else inc)
            partes.append(medidas(sim(cart, c), ref).assign(cenario=nome))
            diz(nome)
        t = pd.concat(partes, ignore_index=True)
        t.insert(0, "cenario", t.pop("cenario"))
        t.to_csv(pasta / "cenarios.csv", index=False, encoding="utf-8-sig")
        print(t.to_string(index=False, float_format="{:,.3f}".format))
    if a.so != "cenarios":
        ex, rating = exemplo(base, cart)
        if (p := escala_rating.problemas(ex)):
            raise ValueError(f"escala de exemplo inválida: {p}")
        b = Path(a.base)
        ex.to_csv(b.with_name(b.stem + "_escala_rating_EXEMPLO.csv"), index=False, encoding="utf-8-sig")
        pd.DataFrame({"id_operacao": base.id_operacao, "rating_exemplo": rating, "observacao": OBSERVACAO}).to_csv(b.with_name(b.stem + "_rating_EXEMPLO.csv"), index=False, encoding="utf-8-sig")
        partes = []
        interna = preparacao.preparar(base.assign(rating_interno=rating), conj, cfg.cnpj_banco, cfg.segmento, cfg.data_base, a.anos, mc, "interna", ex, *curvas())
        ref = ref if a.so != "visoes" else sim(cart, cen)
        for v, c in (("mercado", cart), ("interna", interna)):
            d = ref if v == "mercado" else sim(c, cen)
            o = c.ops[c.ops.estagio < 3]
            pd_ = {"pd_media": np.average(o.pd_inicial, weights=o.saldo), **{f"pd_media_{k}": np.average(g.pd_inicial, weights=g.saldo) for k, g in o.groupby("tipo_pessoa")}}
            partes.append(medidas(d, ref).assign(visao=v, **pd_))
            diz(f"visão {v}")
        t = pd.concat(partes, ignore_index=True)
        t.insert(0, "visao", t.pop("visao"))
        t.to_csv(pasta / "visoes_exemplo.csv", index=False, encoding="utf-8-sig")
        print(t.to_string(index=False, float_format="{:,.3f}".format))
    relatorio.atualizar(pasta, conj, mc)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
