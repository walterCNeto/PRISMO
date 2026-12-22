"""CCF por produto e EAD = saldo utilizado + CCF · limite não utilizado.

Âncora c0 (estágio 1, PD igual à da concessão): fatores de conversão do art. 21 da Res. BCB 229/2022.
CCF crescente com o estágio e com a piora da PD, para o limite ser sacado antes do default:
    CCF = c0 + (c_max - c0) · [1 - (1 - w_s) · exp(-κ · max(ln(PD_t/PD_0), 0))],   w_1 = 0 ≤ w_2 ≤ w_3 = 1.
Estágio 1 sem piora = c0; no default (estágio 3) = c_max. Com c_max < c0 vale c0. A forma, w_2, κ e c_max são premissas.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from prismo.calibragem.config import Ccf
from prismo.calibragem.conjunto import ConjuntoParametros

RAZOES_PD = [1.0, 2.0, 5.0, 10.0]
NORMA = "Res. BCB 229/2022, art. 21, {}"


def ccf(ancora, maximo, estagio, razao_pd, kappa, pesos_estagio) -> np.ndarray:
    """`razao_pd` = PD atual / PD da concessão; `pesos_estagio` = [w1, w2, w3]."""
    c0 = np.asarray(ancora, float)
    w = np.asarray(pesos_estagio, float)[np.asarray(estagio, int) - 1]
    x = np.maximum(np.log(np.maximum(np.asarray(razao_pd, float), 1e-12)), 0.0)
    return np.clip(c0 + np.maximum(np.asarray(maximo, float) - c0, 0.0) * (1 - (1 - w) * np.exp(-kappa * x)), 0.0, 1.0)


def ead(saldo, limite_disponivel, fator) -> np.ndarray:
    return np.asarray(saldo, float) + np.asarray(fator, float) * np.asarray(limite_disponivel, float)


def calibrar(cfg: Ccf, conj: ConjuntoParametros) -> pd.DataFrame:
    M, linhas, grade = "ccf", [], []
    centro, minimo, maximo = ([f[i] for f in (cfg.kappa, cfg.peso_estagio2, cfg.maximo)] for i in range(3))
    for nome, p in cfg.produtos.items():
        def f(s, r, v):
            return float(ccf(p.ancora, v[2], s, r, v[0], [0.0, v[1], 1.0]))
        for s in (1, 2, 3):
            for r in RAZOES_PD:
                v, lo, hi = (f(s, r, x) for x in (centro, minimo, maximo))
                grade.append({"produto": nome, "estagio": s, "razao_pd": r, "ccf": v, "minimo": lo, "maximo": hi})
                if r in (1.0, 5.0):
                    conj.parametro(M, f"ccf_estagio{s}_pd_x{r:g}", nome, v, 0, "âncora regulatória e função de piora (premissa); intervalo pelas "
                                   "faixas de κ, w2 e c_max", ic=(lo, hi))
        linhas.append({"produto": nome, "ancora": p.ancora, "dispositivo": NORMA.format(p.dispositivo), "modalidades": "; ".join(p.modalidades),
                       **{f"estagio{s}": f(s, 1.0, centro) for s in (1, 2, 3)}, "estagio1_pd_x5": f(1, 5.0, centro),
                       "estagio2_pd_x5": f(2, 5.0, centro)})
    for nome, (c, a, b) in (("kappa", cfg.kappa), ("peso_estagio2", cfg.peso_estagio2), ("ccf_maximo", cfg.maximo)):
        conj.parametro(M, nome, "todos", c, 0, "premissa com faixa", ic=(a, b))
    t = pd.DataFrame(linhas)
    conj.tabelas |= {"ccf": t, "ccf_grade": pd.DataFrame(grade)}
    conj.premissa(f"CCF: sobe da âncora regulatória até {cfg.maximo[0]:.3f} no default ({cfg.maximo[1]:.3f} a {cfg.maximo[2]:.3f}), com "
                  f"κ = {cfg.kappa[0]:.3f} ({cfg.kappa[1]:.3f} a {cfg.kappa[2]:.3f}) sobre o log da piora da PD e peso {cfg.peso_estagio2[0]:.3f} "
                  f"({cfg.peso_estagio2[1]:.3f} a {cfg.peso_estagio2[2]:.3f}) no estágio 2; sem dado público de saque, a função é premissa.")
    conj.premissa("CCF: cartão, cheque especial e conta garantida tratados como limites canceláveis incondicional e unilateralmente (10%); se o "
                  "contrato não permitir, a âncora é 40%.")
    conj.premissa("CCF: âncoras da Res. BCB 229 na redação vigente na data-base; a Res. BCB 609/2026 altera o art. 21 a partir de 01/07/2027 e "
                  "não foi aplicada.")
    return t
