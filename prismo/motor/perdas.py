"""Distribuições de perda e medidas de risco.

Perda econômica(h), contra o valor contábil líquido na data-base = Σ perdas de default até h, descontadas + variação de valor dos sobreviventes por
migração em h + estoque em estágio 3 pela diferença entre a perda econômica (EAD x LGD) e a provisão existente, negativa quando a provisão sobra.
A provisão existente dos estágios 1 e 2 não é abatida: é uma constante, informada à parte, que baixa a perda esperada e o VaR e não muda o capital.
A variação de valor compara, na mesma data h, os fluxos remanescentes descontados à curva do nível atual e à do nível de origem
(prefixada + spread por nível e prazo); a passagem do tempo e a curva de juros não entram.
Perda contábil(h) = provisão dos estágios 1 e 2 em h - a da data-base (as duas pelo modelo) + defaults até h (provisão do estágio 3 ou baixa) + complemento
do estoque em estágio 3. Abre-se em baixas a prejuízo (perda das operações baixadas) e despesa de provisão (variação do saldo de provisão: a baixa consome
provisão, então a despesa pode ser negativa). No default de idade a meses: antes do fim da recuperação, max(EAD x LGD, piso da Res. BCB 352 na idade a); depois, EAD x LGD.
Modo condicional: perda = média condicional + desvio condicional x normal; o mesmo choque serve às duas perdas e a todos os horizontes.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.special import ndtri
from scipy.stats import binom

from prismo.motor.nucleo import SAIDAS
from prismo.motor.simulacao import Resultado

POS = {s: i for i, s in enumerate(SAIDAS)}
MEDIDAS = ["economica", "contabil", "default"]


def distribuicao(r: Resultado, semente: int) -> pd.DataFrame:
    """Uma linha por cenário e horizonte. `default` = perdas de default da carteira viva, descontadas, sem o estoque."""
    n, anos, _ = r.saida.shape
    x = lambda k: r.saida[:, :, POS[k]]  # noqa: E731
    e = np.random.default_rng([semente, 4]).standard_normal(n)[:, None]
    com = lambda m: x(f"{m}_media") + (0 if r.exato else np.sqrt(np.maximum(x(f"{m}_var"), 0)) * e)  # noqa: E731
    d = np.maximum(com("default"), 0.0)
    d = np.maximum.accumulate(d, axis=1)                                      # perda acumulada não cai
    out = {"cenario": np.repeat(np.arange(n), anos), "horizonte_anos": np.tile(np.arange(1, anos + 1), n), "default": d,
           "economica": com("economica") + x("estoque_economica") - r.provisao_estoque, "contabil": com("contabil") - np.reshape(r.provisao_inicial, (-1, 1)) + x("estoque_contabil"),
           "migracao": x("migracao_media"), "estoque_economica": x("estoque_economica"), "estoque_liquido": x("estoque_economica") - r.provisao_estoque, "estoque_contabil": x("estoque_contabil"),
           "provisao_estagios_1_2": x("provisao"), "baixas": x("baixas") + x("estoque_baixas"), "ead_default": x("ead_default"), "saldo_vivo": x("saldo_vivo"),
           "saldo_estagio2": x("saldo_estagio2"), "pd_agregada_sistema": r.pd_agregada}
    out["despesa_provisao"] = out["contabil"] - out["baixas"]
    return pd.DataFrame({k: np.asarray(v).ravel() for k, v in out.items()})


def estoque_inadimplido(r: Resultado) -> dict[str, float]:
    """Operações já em estágio 3 na data-base, à parte."""
    e = float(r.saida[:, 0, POS["estoque_economica"]].mean())
    return {"saldo": r.saldo_estoque, "provisao": r.provisao_estoque, "perda_economica": e, "perda_liquida": e - r.provisao_estoque}


def contabil_por_ano(dist: pd.DataFrame, cauda: float = 0.01) -> pd.DataFrame:
    """Fluxo de cada ano da perda contábil, na média e nos piores cenários do horizonte final (fração `cauda`)."""
    c = ["despesa_provisao", "baixas", "contabil"]
    p = dist.pivot(index="cenario", columns="horizonte_anos", values=c)
    ult = p["contabil"].iloc[:, -1]
    linhas = []
    for nome, q in (("média", p), (f"{100 * cauda:.0f}% piores", p[ult >= ult.quantile(1 - cauda)])):
        m = q.mean().unstack(0)[c]
        f = m.diff().fillna(m)
        linhas.append(f.reset_index(names="ano").assign(cenarios=nome))
    t = pd.concat(linhas, ignore_index=True)
    return t[["cenarios", "ano", *c]]


def medidas(x: np.ndarray, nivel: float) -> dict[str, float]:
    """Perda esperada, VaR, ES e capital, com o intervalo de 95% do VaR pelas estatísticas de ordem."""
    s, n = np.sort(np.asarray(x, float)), len(x)
    k = min(int(np.ceil(n * nivel)) - 1, n - 1)
    lo, hi = (int(np.clip(binom.ppf(p, n, nivel), 0, n - 1)) for p in (0.025, 0.975))
    return {"perda_esperada": float(s.mean()), "var": float(s[k]), "es": float(s[k:].mean()), "capital": float(s[k] - s.mean()),
            "var_ic_inf": float(s[lo]), "var_ic_sup": float(s[hi])}


def tabela_medidas(dist: pd.DataFrame, niveis: list[float], capital: dict[str, float]) -> pd.DataFrame:
    """Medidas por horizonte, perda e nível, em R$ e em % do PR, do capital principal e do RWA de crédito (vazio quando o banco não publica)."""
    linhas = []
    for h, g in dist.groupby("horizonte_anos"):
        for m in MEDIDAS:
            for a in niveis:
                v = medidas(g[m].to_numpy(), a)
                linha = {"horizonte_anos": h, "perda": m, "nivel": a, **v}
                for nome, ref in capital.items():
                    ok = ref is not None and np.isfinite(ref) and ref > 0
                    linha |= {f"{k}_pct_{nome}": 100 * v[k] / ref if ok else np.nan for k in ("perda_esperada", "var", "es", "capital")}
                linhas.append(linha)
    return pd.DataFrame(linhas)


# ------------------------------------------------------------------ referências analíticas
def quantil_vasicek(pd_, rho: float, nivel):
    from scipy.special import ndtr
    return ndtr((ndtri(pd_) + np.sqrt(rho) * ndtri(np.asarray(nivel, float))) / np.sqrt(1 - rho))
