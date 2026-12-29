"""Régua ASRF: capital pela fórmula de Basileia (CRE31) e pelo Vasicek com a correlação do filme, contra o motor, na mesma base.

    K = LGD · [Φ((Φ⁻¹(PD) + √R·Φ⁻¹(0,999))/√(1-R)) - PD] · ajuste de prazo
- Corporativo (toda a PJ): R = 0,12·w + 0,24·(1-w) - 0,04·(1 - (S-5)/45), w = (1-e^(-50·PD))/(1-e^(-50)), S = receita anual em € milhões, de 5 a 50.
  Ajuste de prazo (1 + (M-2,5)·b)/(1-1,5·b), b = (0,11852 - 0,05478·ln PD)², M de 1 a 5 anos: maturidade_meses/12 quando a base informa e, na
  falta, o prazo médio do principal. As colunas _sem_ajuste ficam ao lado.
- Varejo (toda a PF): habitacional 0,15; rotativo 0,04; demais varejo R = 0,03·g + 0,16·(1-g), g = (1-e^(-35·PD))/(1-e^(-35)). Sem ajuste de prazo.
"Vasicek-filme": a mesma conta com a correlação total do filme da célula no lugar de R. As duas somam o capital das operações, isto é, supõem um único fator
comum a todas as células; o motor diversifica entre setores.
PD de 12 meses, LGD base e EAD são os do PRISMO na data-base. Estágio 3 não tem capital. Exposição = saldo devedor total, com o estágio 3.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import ndtr, ndtri

from prismo.calibragem.ccf import ccf as _ccf
from prismo.calibragem.config import Ccf
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.sensibilidades import CLASSES, HABITACIONAL, ROTATIVO, demais_varejo
from prismo.motor import inclinacao, perdas, preparacao, simulacao
from prismo.motor.config import MotorConfig

PD_MINIMA = 0.0005
RECEITA = {"Micro": 5.0, "Pequeno": 5.0, "Médio": 6.3, "Grande": 50.0, "Indisponível": 6.3}   # € milhões
PREMISSAS = ["Receita anual por porte: micro e pequeno no mínimo da fórmula (€ 5 milhões, acima do teto de R$ 4,8 milhões do porte pequeno); médio em € 6,3 milhões (média "
             "geométrica de R$ 4,8 e R$ 300 milhões a R$ 6 por euro); grande sem ajuste.",
             "Toda a PJ é tratada como corporativo, inclusive micro e pequena, que poderiam ser varejo.",
             "Prazo efetivo: maturidade_meses informada ou, na falta, a média do principal pelo cronograma, de 1 a 5 anos. PD mínima de 0,050%.",
             "Capital do motor por tipo de pessoa: carteira de cada tipo sozinha; a soma dos dois passa do total pela diversificação."]


def correlacao_corporativa(pd_, receita):
    w = (1 - np.exp(-50 * np.asarray(pd_, float))) / (1 - np.exp(-50))
    return 0.12 * w + 0.24 * (1 - w) - 0.04 * (1 - (np.clip(receita, 5, 50) - 5) / 45)


def ajuste_prazo(pd_, m):
    b = (0.11852 - 0.05478 * np.log(pd_)) ** 2
    return (1 + (np.clip(m, 1, 5) - 2.5) * b) / (1 - 1.5 * b)


def capital(pd_, lgd, rho, nivel: float = 0.999, ajuste=1.0):
    """Capital por unidade de EAD: perda inesperada do Vasicek de um fator."""
    return lgd * (ndtr((ndtri(pd_) + np.sqrt(rho) * ndtri(nivel)) / np.sqrt(1 - np.asarray(rho))) - pd_) * ajuste


def por_operacao(cart: preparacao.Carteira, conj: ConjuntoParametros, mc: MotorConfig) -> pd.DataFrame:
    o, q = cart.ops, Ccf(**conj.config["ccf"])
    l0 = simulacao.ModeloLgd(conj, cart.combos, mc).lgd_base(o, cart.saldo, 12)[:, 0]
    e = np.minimum(o.estagio.to_numpy(), 2)
    ead = o.saldo + _ccf(o.ccf_ancora, q.maximo[0], e, 1.0, q.kappa[0], [0.0, q.peso_estagio2[0], 1.0]) * o.limite
    B = preparacao.cronograma(o.saldo, o.taxa_aa, o.meses, o.tipo_amortizacao, preparacao.MESES_MAX)
    prazo = B[:, :-1].sum(axis=1) / 12 / o.saldo.to_numpy()
    informada = o.maturidade_meses.to_numpy(float) / 12 if "maturidade_meses" in o else np.full(len(o), np.nan)
    prazo = np.where(np.isfinite(informada), informada, prazo)
    p, pj = np.clip(o.pd_inicial.to_numpy(float), PD_MINIMA, 0.999), (o.tipo_pessoa == "PJ").to_numpy()
    classe = np.where(pj, "corporativo", o.celula.map(CLASSES).fillna("demais varejo"))
    R = np.select([pj, classe == "habitacional", classe == "rotativo"],
                  [correlacao_corporativa(p, o.segmento.map(RECEITA).fillna(6.3).to_numpy(float)), HABITACIONAL, ROTATIVO], demais_varejo(p))
    filme = o.celula.map(conj.tabelas["correlacao_filme"].set_index("celula").rho_total).to_numpy(float)
    aj, viva = np.where(pj, ajuste_prazo(p, prazo), 1.0), (o.estagio < 3).to_numpy()
    d = pd.DataFrame({"tipo_pessoa": o.tipo_pessoa, "celula": o.celula, "classe": classe, "saldo": o.saldo, "ead": np.where(viva, ead, 0.0), "pd": p, "lgd": l0,
                      "prazo": np.clip(prazo, 1, 5), "ajuste_prazo": aj, "rho_basileia": R, "rho_filme": filme})
    for nome, rho in (("asrf", R), ("vasicek_filme", filme)):
        d[nome] = d.ead * capital(p, l0, rho, ajuste=aj)
        d[nome + "_sem_ajuste"] = d.ead * capital(p, l0, rho)
    return d


def resumo(d: pd.DataFrame, chaves: list[str]) -> pd.DataFrame:
    linhas = []
    for k, g in [*d.groupby(chaves), (("Total",), d)]:
        w, s = g.ead, g.saldo.sum()
        med = lambda c: float(np.average(g[c], weights=w)) if w.sum() > 0 else np.nan  # noqa: E731
        linhas.append(dict(zip(chaves, k if isinstance(k, tuple) else (k,))) | {"saldo": s, "ead": w.sum()} | {c: med(c) for c in ("pd", "lgd", "prazo", "rho_basileia", "rho_filme")}
                      | {f"{c}_pct": 100 * g[c].sum() / s for c in ("asrf", "vasicek_filme", "asrf_sem_ajuste", "vasicek_filme_sem_ajuste")})
    return pd.DataFrame(linhas)


def recortar(cart: preparacao.Carteira, i: np.ndarray) -> preparacao.Carteira:
    """Carteira com parte das operações; grupos, combinações e fatores ficam com os mesmos índices."""
    from dataclasses import replace
    return replace(cart, ops=cart.ops[i].reset_index(drop=True), saldo=cart.saldo[i], vida=cart.vida[i], preco=cart.preco[i],
                   lgd3=None if cart.lgd3 is None else cart.lgd3[i])


def capital_motor(cart: preparacao.Carteira, conj: ConjuntoParametros, mc: MotorConfig, semente: int, constante: bool = True, nivel: float = 0.999,
                  leitura: str = "condicional") -> dict[str, float]:
    """Capital econômico de 1 ano por tipo de pessoa e total, em % do saldo."""
    out = {}
    tipos = cart.ops.tipo_pessoa.to_numpy()
    for k in ("PF", "PJ", "Total"):
        i = np.ones(len(tipos), bool) if k == "Total" else tipos == k
        if not i.any():
            continue
        c = recortar(cart, i)
        inc = inclinacao.escolher(c, conj, mc, constante, semente, leitura, 1) if mc.inclinacao else None
        cen = simulacao.gerar_cenarios(conj, mc, 1, semente, leitura=leitura, inclinacao=inc)
        d = perdas.distribuicao(simulacao.simular(c, cen, conj, mc, constante, semente))
        out[k] = 100 * perdas.medidas(d.economica.to_numpy(), nivel, d.peso.to_numpy())["capital"] / c.ops.saldo.sum()
    return out


def comparar(cfg, base: pd.DataFrame, escala: pd.DataFrame | None, conj: ConjuntoParametros, coluna: str = "motor_pct") -> tuple[pd.DataFrame, pd.DataFrame]:
    """(por tipo de pessoa, por célula)."""
    from prismo.motor.__main__ import curvas, entradas_internas
    cart = preparacao.preparar(base, conj, cfg.cnpj_banco, cfg.segmento, cfg.data_base, 1, cfg.motor, "mercado", escala, *curvas(), internos=entradas_internas(cfg))
    d = por_operacao(cart, conj, cfg.motor)
    t = resumo(d, ["tipo_pessoa"])
    for q in cfg.motor.leituras:
        t[coluna if q == "condicional" else f"{coluna}_{q}"] = t.tipo_pessoa.map(capital_motor(cart, conj, cfg.motor, cfg.semente, leitura=q))
    return t, resumo(d, ["tipo_pessoa", "celula"])


def main(argv: list[str] | None = None) -> int:
    from prismo.calibragem import conjunto
    from prismo.motor.__main__ import carregar_rodada
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="prismo.benchmarks.asrf")
    ap.add_argument("--config", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--cnpj")
    ap.add_argument("--saida", help="pasta; sem ela, a do motor")
    a = ap.parse_args(argv)
    cfg, base, escala, pasta = carregar_rodada(a.config, a.base, a.cnpj)
    pasta = Path(a.saida) if a.saida else pasta
    pasta.mkdir(parents=True, exist_ok=True)
    t, c = comparar(cfg, base, escala, conjunto.carregar(cfg.data_base))
    t.to_csv(pasta / "asrf.csv", index=False, encoding="utf-8-sig")
    c.to_csv(pasta / "asrf_celulas.csv", index=False, encoding="utf-8-sig")
    (pasta / "asrf_premissas.json").write_text(json.dumps(PREMISSAS, ensure_ascii=False, indent=1), encoding="utf-8")
    print(cfg.nome_banco)
    print(t.to_string(index=False, float_format="{:,.3f}".format))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
