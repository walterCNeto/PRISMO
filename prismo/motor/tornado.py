"""Bateria de sensibilidades: python -m prismo.motor.tornado --config <yaml> --base <arquivo> --cnpj <raiz> [--cenarios 4000]

Uma premissa por vez, nos extremos da faixa registrada, no recorte padrão: 1 ano, carteira constante, leitura condicional. Os sorteios e a inclinação são os do caso padrão, o que
deixa a comparação pareada; o erro-padrão da variação é por bootstrap com os mesmos multiplicadores. As correlações residuais não são recalibradas a cada variação.
"""
from __future__ import annotations

import argparse
import copy
import sys
import time

import numpy as np
import pandas as pd

from prismo.calibragem import conjunto
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.estat import logit, pd_mensal
from prismo.motor import inclinacao, perdas, preparacao, relatorio, simulacao

NIVEL = 0.999
MIN, MAX = 1, 2                    # posições de [central, mínimo, máximo]


def _copia(conj: ConjuntoParametros, tabelas: dict | None = None) -> ConjuntoParametros:
    c = copy.copy(conj)
    c.tabelas, c.config = dict(conj.tabelas) | (tabelas or {}), copy.deepcopy(conj.config)
    return c


def _faixa(d: dict, chave: str, lado: int) -> None:
    v = d[chave]
    d[chave] = [v[lado], min(v[lado], v[MIN]), max(v[lado], v[MAX])]


def garantias(chave: str, lado: int):
    """Extremo de `chave` em todas as garantias que têm a faixa."""
    def f(conj):
        c = _copia(conj)
        for g in c.config["lgd"]["garantias"].values():
            if isinstance(g.get(chave), (list, tuple)) and len(g[chave]) == 3:
                _faixa(g, chave, lado)
        return c
    return f


def lgd_ccf(bloco: str, chaves: list[str], lado: int):
    def f(conj):
        c = _copia(conj)
        d = c.config
        for p in bloco.split("."):
            d = d[p]
        for k in chaves:
            _faixa(d, k, lado)
        return c
    return f


def salto_estimado(conj):
    """Quebra de 2025 pela estimativa em vez da correção local do padrão."""
    return _copia(conj, {k: conj.tabelas[k + "_salto_estimado"] for k in ("pd_celula", "satelites_coeficientes")})


def permanencia(meses: int):
    """PD de PF por residência com outro tempo de permanência em atraso; o satélite se desloca junto. A PJ é ancorada na EDF e não muda."""
    def f(conj):
        p, s = conj.tabelas["pd_celula"].copy(), conj.tabelas["satelites_coeficientes"].copy()
        i = (p.tipo_pessoa == "PF") & p[f"pd_residencia_{meses}m"].notna()
        nova = p.pd_12m.where(~i, p[f"pd_residencia_{meses}m"]).astype(float)
        d = pd.Series(logit(pd_mensal(nova.to_numpy(float))) - logit(pd_mensal(p.pd_12m.to_numpy(float))), index=p.celula)
        p["pd_12m"] = nova
        k = s.variavel == "constante"
        s.loc[k, "coeficiente"] = s.coeficiente[k] + s.celula[k].map(d).fillna(0.0)
        return _copia(conj, {"pd_celula": p, "satelites_coeficientes": s})
    return f


def casos(conj: ConjuntoParametros) -> list[tuple[str, str, dict, object]]:
    """(premissa, valor, troca no MotorConfig, função que altera o conjunto)."""
    out = [(n, "", {"sensibilidade": s}, None) for n, s in (("Correlação entre setores só pelos resíduos", "setores_residual"), ("Correlação residual da 4a (residual_amostra)", "residual_amostra"),
           ("Correlação residual pela cobertura", "residual_cobertura"), ("Elasticidade macro encolhida", "elasticidade_encolhida"), ("Correlação de PF pelo varejo de Basileia", "varejo_basileia"))]
    out += [("Índice de estresse", v, {"indice_regimes": v}, None) for v in conj.tabelas["variantes_resumo"].variante if v != "credito"]
    out += [("Quebra de 2025 estimada", "", {}, salto_estimado),
            ("Fator do banco pela média desde 2014", "", {}, lambda c: _copia(c, {"fator_banco": c.tabelas["fator_banco"].assign(fator=c.tabelas["fator_banco"].fator_media)}))]
    out += [("Tempo de permanência", f"{m} meses", {}, permanencia(m)) for m in (6, 18)]
    out += [("Multiplicador do estágio 2", f"{m:.3f}".replace(".", ","), {"multiplicador_estagio2": m}, None) for m in (2.0, 5.0)]
    for lado, nome in ((MIN, "mínimo"), (MAX, "máximo")):
        out += [("LGD: venda forçada na crise", nome, {}, lgd_ccf("lgd.recessao", ["venda_forcada"], lado)), ("LGD: prazo de recuperação das garantias", nome, {}, garantias("workout", lado)),
                ("LGD: elasticidades à PD agregada", nome, {}, lgd_ccf("lgd.recessao", ["haircut_pd", "workout_pd"], lado)), ("LGD: alongamento do prazo na crise", nome, {}, lgd_ccf("lgd.recessao", ["workout_crise"], lado)),
                ("LGD: haircuts", nome, {}, garantias("haircut", lado)), ("LGD: custos", nome, {}, garantias("custo", lado)), ("LGD: depreciação", nome, {}, garantias("depreciacao", lado)),
                ("LGD sem garantia", nome, {}, lgd_ccf("lgd.sem_garantia", list(conj.config["lgd"]["sem_garantia"]), lado)), ("LGD: prêmio do desconto", nome, {}, lgd_ccf("lgd", ["premio_desconto"], lado)),
                ("CCF no default", nome, {}, lgd_ccf("ccf", ["maximo"], lado)), ("CCF: sensibilidade à PD", nome, {}, lgd_ccf("ccf", ["kappa"], lado)), ("CCF: peso do estágio 2", nome, {}, lgd_ccf("ccf", ["peso_estagio2"], lado))]
    out += [("Correlação intragrupo", f"{g:.3f}".replace(".", ","), {"correlacao_grupo": g}, None) for g in (0.5, 1.0)]
    out += [("Sem âncora no Focus", "", {"ancora_focus": False}, None), ("Estágio 3 todo como inadimplido (até a 4c)", "", {"estoque_problematico": "inadimplido"}, None),
            ("Taxa real do último mês depois do horizonte (até a 4c)", "", {"taxa_real_apos_horizonte": "ultimo_mes"}, None)]
    return out


def rodar(cfg, base, escala, conj, reamostragens: int = 300, anos: int = 1, filtro: list[str] | None = None) -> pd.DataFrame:
    from prismo.motor.__main__ import curvas
    mc0, s, cv, t0 = cfg.motor, cfg.semente, curvas(), time.perf_counter()
    prep = lambda c, m: preparacao.preparar(base, c, cfg.cnpj_banco, cfg.segmento, cfg.data_base, anos, m, "mercado", escala, *cv)  # noqa: E731
    cart0 = prep(conj, mc0)
    inc = inclinacao.escolher(cart0, conj, mc0, True, s, "condicional", anos) if mc0.inclinacao else None
    cen0 = simulacao.gerar_cenarios(conj, mc0, anos, s, inclinacao=inc)
    w0, est = (np.ones(cen0.n), np.zeros(cen0.n, int)) if inc is None else (cen0.pesos, cen0.estratos)
    rng = np.random.default_rng(s)
    V = [perdas.reamostrar(rng, est) for _ in range(reamostragens)]
    mesmos = {"correlacao_grupo", "estoque_problematico", "taxa_real_apos_horizonte", "multiplicador_estagio2"}        # não mudam os cenários

    def medir(d, w):
        out = {}
        for p in ("economica", "contabil"):
            L = d[d.horizonte_anos == anos][p].to_numpy()
            o = np.argsort(-L)
            b = np.empty(len(V))
            for i, v in enumerate(V):
                u = w * v
                b[i] = L[o[perdas._corte(np.cumsum(u[o]) / u.sum(), NIVEL)]] - u @ L / u.sum()
            out[p] = perdas.medidas(L, NIVEL, w), b
        return out
    ref, linhas = medir(perdas.distribuicao(simulacao.simular(cart0, cen0, conj, mc0, True, s)), w0), []
    for nome, valor, troca, f in casos(conj):
        if filtro and nome not in filtro:
            continue
        mc, c = mc0.model_copy(update=troca), conj if f is None else f(conj)
        cen = cen0 if f is None and set(troca) <= mesmos else simulacao.gerar_cenarios(c, mc, anos, s, inclinacao=inc)
        r = medir(perdas.distribuicao(simulacao.simular(cart0 if f is None and set(troca) <= mesmos - {"multiplicador_estagio2"} else prep(c, mc), cen, c, mc, True, s)), w0 if cen.pesos is None else cen.pesos)
        for p, (m, b) in r.items():
            m0, b0 = ref[p]
            linhas.append({"perda": p, "premissa": nome, "valor": valor, "perda_esperada": m["perda_esperada"], "var": m["var"], "capital": m["capital"], "capital_padrao": m0["capital"],
                           "dif_perda_esperada": m["perda_esperada"] - m0["perda_esperada"], "dif_capital": m["capital"] - m0["capital"], "ep_dif_capital": (b - b0).std(ddof=1),
                           "dif_capital_pct": 100 * (m["capital"] / m0["capital"] - 1), "ep_dif_capital_pct": 100 * (b / b0).std(ddof=1)})
        print(f"{nome} {valor}: {linhas[-2]['dif_capital_pct']:.3f}% | {time.perf_counter() - t0:.3f} s", flush=True)
    t = pd.DataFrame(linhas)
    return t.iloc[np.lexsort((-t.dif_capital.abs(), t.perda != "economica"))].reset_index(drop=True)


def main(argv: list[str] | None = None) -> int:
    from prismo.motor.__main__ import carregar_rodada
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="prismo.motor.tornado")
    for k in ("--config", "--base", "--cnpj"):
        ap.add_argument(k, required=True)
    ap.add_argument("--cenarios", type=int, default=4000)
    a = ap.parse_args(argv)
    cfg, base, escala, pasta = carregar_rodada(a.config, a.base, a.cnpj)
    cfg = cfg.model_copy(update={"motor": cfg.motor.model_copy(update={"cenarios": a.cenarios})})
    pasta.mkdir(parents=True, exist_ok=True)
    conj = conjunto.carregar(cfg.data_base)
    t = rodar(cfg, base, escala, conj)
    t.to_csv(pasta / "tornado.csv", index=False, encoding="utf-8-sig")
    relatorio.atualizar(pasta, conj, cfg.motor)
    print(cfg.nome_banco)
    print(t[t.perda == "economica"][["premissa", "valor", "capital", "dif_capital", "ep_dif_capital", "dif_capital_pct", "ep_dif_capital_pct"]].to_string(index=False, float_format="{:,.3f}".format))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
