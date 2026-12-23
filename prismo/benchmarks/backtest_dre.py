"""Backtest contra a DRE: perda contábil esperada de 1 ano do motor x despesa de provisão publicada (IF.data, relatório 4).

A despesa de provisão do banco é a variação da provisão mais as baixas, o mesmo conceito da perda contábil do motor (despesa de provisão + baixas).
Em cada data-base t (carteira constante, leitura condicional): perfil do IF.data em t, base hipotética, PD das células e macro observados até t, regimes em t, Focus vigente em t e
fator do banco só com trimestres até t. Comparações: 4 trimestres até t (retrospectiva) e os 4 seguintes (a previsão propriamente dita).
Em %, cada lado sobre a sua carteira: o motor, sobre a doméstica; a DRE, que é consolidada, sobre a carteira total com o exterior.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from prismo.base.escala_rating import tabela_escala_prismo
from prismo.base.gerador import gerar_base
from prismo.calibragem import conjunto, macro, regimes
from prismo.coleta import dre, fator_banco, focus, ifdata, perfil_ifdata
from prismo.coleta.comum import Contexto, ErroColeta
from prismo.config import RodadaConfig
from prismo.motor import perdas, preparacao, simulacao

REGRA = date(2025, 3, 31)          # primeiro trimestre com as carteiras e os pisos da Res. BCB 352
PREMISSAS = [
    "Data-base com a carteira do IF.data mais de 15% acima dos dois trimestres vizinhos (12/2024, com saldo sem identificação) fica fora do motor; na média da carteira da DRE, usa a média "
    "dos vizinhos.",
    "Célula sem taxa no SCR.data na data (PJ sem porte informado, antes de 11/2018): a primeira taxa observada, corrigida pela razão da PD total da PJ entre as duas datas.",
    "Os parâmetros (satélites, VAR, correlações, LGD, migração) são os da data-base final em toda a série: o teste é fora da amostra no estado da economia e da carteira, não nos parâmetros. "
    "As probabilidades de regime são as suavizadas, que usam a amostra inteira.",
    "Antes de 2025 vale a Res. CMN 2.682: o motor aplica os pisos e os estágios da Res. CMN 4.966 mesmo assim, com o enquadramento de março de 2025. Sem o relatório 16, o estágio 3 "
    "vem do nível de risco (E a H).",
    "Despesa de provisão de 2025 em diante: operações de crédito, arrendamento e transações de pagamento. As outras operações com características de concessão de crédito ficam na versão "
    "ampla, porque a carteira do perfil não as inclui.",
    "A DRE é do conglomerado prudencial, com o exterior; até 12/2024 a carteira é a do conglomerado financeiro. A despesa é líquida de reversões e não inclui a recuperação de baixados. "
    "O IF.data não publica as baixas.",
    "Carteira constante: o motor não tem o crescimento da carteira, que aumenta a despesa publicada."]


def conjunto_na_data(conj: conjunto.ConjuntoParametros, db: date, ctx: Contexto, cambio: pd.Series, expectativas: pd.DataFrame) -> conjunto.ConjuntoParametros:
    """O conjunto com o estado observado em `db`; os parâmetros não mudam."""
    c, m = copy.copy(conj), f"{db:%Y-%m}"
    t = c.tabelas = dict(conj.tabelas)
    c.data_base = db
    ate = lambda d: d[d.mes.astype(str) <= m].reset_index(drop=True)  # noqa: E731
    t["macro_mensal"], t["variantes_indice"] = ate(t["macro_mensal"]), ate(t["variantes_indice"])
    d = t["pd_celula_mensal"]
    p, pdc = d[d.mes == m].set_index("celula"), t["pd_celula"].copy()
    prim = d.sort_values("mes").drop_duplicates("celula").set_index("celula")
    total = d[d.celula == "PJ|TOTAL"].set_index("mes").pd_anual
    pdc["pd_12m"] = pdc.celula.map(p.pd_anual).fillna(pdc.celula.map(prim.pd_anual / prim.mes.map(total) * total[m]))
    pdc["carteira"] = pdc.celula.map(p.carteira_ativa).fillna(0.0)
    t["pd_celula"] = pdc.reset_index(drop=True)
    M = simulacao.macro_mensal(c)
    t["focus_ancoras"] = regimes.ancoras_focus(focus.vigentes(expectativas, db), M, cambio, db).astype({"mes": str})
    return c


def fator_na_data(ctx: Contexto, painel, cnpj: str, anomes: int) -> pd.DataFrame:
    """Fator do banco só com trimestres até a data; guarda em dados/publicos/fator_banco/<cnpj>_<anomes>_backtest."""
    nome = f"{cnpj}_{anomes}_backtest"
    if not ctx.em_cache(fator_banco.FONTE, nome):
        p = painel()
        ctx.salvar(fator_banco.fatores(p[p.anomes <= anomes], cnpj), fator_banco.FONTE, nome, ifdata.BASE, str(anomes), cnpj=cnpj)
    return ctx.ler(fator_banco.FONTE, nome)


def _rodada(cfg: RodadaConfig, base: pd.DataFrame, escala, conj, data_regra, cenarios: int, curva, ettj) -> dict:
    mc = cfg.motor.model_copy(update={"cenarios": cenarios})
    cart = preparacao.preparar(base, conj, cfg.cnpj_banco, cfg.segmento, data_regra, 1, mc, "mercado", escala, curva, ettj)
    cen = simulacao.gerar_cenarios(conj, mc, 1, cfg.semente)
    r = simulacao.simular(cart, cen, conj, mc, True, cfg.semente)
    d = perdas.distribuicao(r, cfg.semente)
    # correção proposta para o estágio 3 sem atraso acima de 90 dias, à parte
    prop = simulacao.simular(cart, cen, conj, mc.model_copy(update={"estoque_problematico": "piso_atual"}), True, cfg.semente)
    dp = perdas.distribuicao(prop, cfg.semente)
    e3 = cart.ops[cart.ops.estagio == 3]
    v = cart.ops[cart.ops.estagio < 3]
    return {"saldo": float(cart.ops.saldo.sum()), "estagio3": float(e3.saldo.sum()), "estagio3_sem_atraso_90": float(e3.saldo[e3.dias_atraso <= 90].sum()),
            "contabil_proposta": float(dp.contabil.mean()), "complemento_proposta": float(dp.estoque_contabil.mean()), "provisao": float(cart.ops.provisao.sum()),
            "pd_media": float(np.average(v.pd_inicial, weights=v.saldo)), "contabil": float(d.contabil.mean()), "p05": float(d.contabil.quantile(.05)), "p95": float(d.contabil.quantile(.95)),
            "baixas": float(d.baixas.mean()), "complemento_estoque": float(d.estoque_contabil.mean()),
            "variacao_provisao_1_2": float((r.saida[:, 0, perdas.POS["provisao"]] - r.provisao_inicial).mean()), "economica": float(d.economica.mean())}


def historico(cfg: RodadaConfig, conj: conjunto.ConjuntoParametros, ctx: Contexto, serie: pd.DataFrame, cenarios: int = 2000, operacoes: int = 5000, desde: int = 201409) -> tuple[pd.DataFrame, list[str]]:
    """Uma linha por data-base em que o perfil pode ser montado; e as datas puladas, com o motivo."""
    from prismo.motor.__main__ import curvas
    fim, linhas, puladas = ifdata.anomes_de(cfg.data_base), [], []
    painel = lru_cache(lambda: fator_banco.painel(ctx, fim)[0])                 # só se faltar algum fator no cache
    salto = set(serie.anomes[serie.carteira_ajustada])
    cambio, exp = macro._mensal(ctx.ler("sgs", "series"), macro.CAMBIO, pd.Timestamp(cfg.data_base)), ctx.ler("focus", "expectativas_anuais")
    esc, cv = tabela_escala_prismo(), curvas()
    for am in ifdata.trimestres(desde, fim)[:-1]:
        db = ifdata.fim_trimestre(am)
        try:
            if am in salto:
                raise ErroColeta("carteira do IF.data mais de 15% acima dos trimestres vizinhos")
            p = perfil_ifdata.construir(cfg.cnpj_banco, db, ctx, cfg.segmento).perfil
            regra = max(db, REGRA)
            c = RodadaConfig(**(cfg.model_dump() | {"data_base": regra, "horizonte_anos": 1, "segmento": p.segmento, "n_operacoes_hipoteticas": operacoes}))
            base = gerar_base(p, c)
            cj = conjunto_na_data(conj, db, ctx, cambio, exp)
            cj.tabelas["fator_banco"] = fator_na_data(ctx, painel, cfg.cnpj_banco, am).assign(cnpj=cfg.cnpj_banco)
            linhas.append({"anomes": am, "data_base": db.isoformat(), **_rodada(c, base, esc, cj, regra, cenarios, *cv)})
        except (ErroColeta, ValueError, KeyError) as exc:
            puladas.append(f"{db.isoformat()}: {exc}")
    return comparar(pd.DataFrame(linhas), serie), puladas


def comparar(d: pd.DataFrame, serie: pd.DataFrame) -> pd.DataFrame:
    """Junta a DRE: despesa dos 4 trimestres até a data-base e dos 4 seguintes, em R$ e em % da carteira total média do mesmo período.
    O erro em R$ é o erro em p.p. sobre essa carteira: a despesa publicada cobre o exterior e o motor, só a doméstica."""
    d = d.copy()
    d["motor_pct"] = 100 * d.contabil / d.saldo
    if "contabil_proposta" in d:
        d["proposta_pct"] = 100 * d.contabil_proposta / d.saldo
    for k, seg in (("anteriores", False), ("seguintes", True)):
        for col, suf in (("despesa", ""), ("despesa_ampla", "_ampla")):
            d[f"dre_{k}{suf}"] = [dre.quatro_trimestres(serie, a, seg, col) for a in d.anomes]
        media = np.array([dre.quatro_trimestres(serie, a, seg, "carteira_total") / 4 for a in d.anomes])
        d[f"dre_{k}_pct"] = 100 * d[f"dre_{k}"] / media
        d[f"dre_{k}_ampla_pct"] = 100 * d[f"dre_{k}_ampla"] / media
        d[f"erro_{k}"] = d.motor_pct - d[f"dre_{k}_pct"]
        d[f"erro_{k}_mi"] = d[f"erro_{k}"] / 100 * media / 1e6
        if "proposta_pct" in d:
            d[f"erro_proposta_{k}"] = d.proposta_pct - d[f"dre_{k}_pct"]
    return d


def resumo(d: pd.DataFrame) -> pd.DataFrame:
    """Erro médio, erro absoluto médio (p.p. da carteira e R$ mi), razão das médias e correlação, contra os 4 trimestres seguintes e os anteriores."""
    linhas = []
    for k in ("seguintes", "anteriores"):
        x = d.dropna(subset=[f"erro_{k}"])
        for nome, g in (("toda a série", x), ("até 2024 (2.682)", x[x.anomes <= 202412]), ("2025 em diante", x[x.anomes > 202412])):
            if len(g):
                e = g[f"erro_{k}"]
                linhas.append({"comparacao": k, "periodo": nome, "datas": len(g), "motor_pct": g.motor_pct.mean(), "dre_pct": g[f"dre_{k}_pct"].mean(), "erro_medio": e.mean(),
                               "erro_absoluto": e.abs().mean(), "erro_medio_mi": g[f"erro_{k}_mi"].mean(), "erro_absoluto_mi": g[f"erro_{k}_mi"].abs().mean(),
                               **({"proposta_pct": g.proposta_pct.mean(), "erro_medio_proposta": g[f"erro_proposta_{k}"].mean(), "erro_absoluto_proposta": g[f"erro_proposta_{k}"].abs().mean()} if "proposta_pct" in g else {}),
                               "razao": g.motor_pct.mean() / g[f"dre_{k}_pct"].mean(), "correlacao": g.motor_pct.corr(g[f"dre_{k}_pct"]) if len(g) > 4 else np.nan})
    return pd.DataFrame(linhas)


def main(argv: list[str] | None = None) -> int:
    from prismo.motor.__main__ import carregar_rodada, curvas
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="prismo.benchmarks.backtest_dre")
    ap.add_argument("--config", required=True)
    ap.add_argument("--base", required=True, help="base hipotética da data-base final")
    ap.add_argument("--cnpj")
    ap.add_argument("--cenarios", type=int, default=2000)
    ap.add_argument("--operacoes", type=int, default=5000, help="operações das bases hipotéticas da série histórica")
    ap.add_argument("--so-data-base", action="store_true")
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    cfg, base, escala, pasta = carregar_rodada(a.config, a.base, a.cnpj)
    pasta.mkdir(parents=True, exist_ok=True)
    ctx, conj = Contexto(offline=True), conjunto.carregar(cfg.data_base)
    am = ifdata.anomes_de(cfg.data_base)
    try:
        serie = ctx.ler(dre.FONTE, cfg.cnpj_banco)
    except ErroColeta:
        raise SystemExit(f"sem DRE no cache: rode `python -m prismo.coleta dre --config {a.config} --cnpj {cfg.cnpj_banco}`") from None
    hoje = comparar(pd.DataFrame([{"anomes": am, "data_base": cfg.data_base.isoformat(), **_rodada(cfg, base, escala, conj, cfg.data_base, a.cenarios, *curvas())}]), serie)
    puladas = []
    if not a.so_data_base:
        h, puladas = historico(cfg, conj, ctx, serie, a.cenarios, a.operacoes)
        hoje = pd.concat([h, hoje], ignore_index=True)
        r = resumo(hoje)
        r.to_csv(pasta / "backtest_dre_resumo.csv", index=False, encoding="utf-8-sig")
        print(r.to_string(index=False, float_format="{:,.3f}".format))
    hoje.to_csv(pasta / "backtest_dre.csv", index=False, encoding="utf-8-sig")
    (pasta / "backtest_dre.json").write_text(json.dumps({"premissas": PREMISSAS, "datas_puladas": puladas}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(cfg.nome_banco, f"{time.perf_counter() - t0:.3f} s; puladas: {puladas or 'nenhuma'}")
    print(hoje.tail(1).T.to_string(header=False, float_format="{:,.3f}".format))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
