"""Distribuições de perda e medidas de risco.

Perda econômica(h), contra o valor contábil líquido na data-base = Σ perdas de default até h, descontadas + variação de valor dos sobreviventes por
migração em h + estoque em estágio 3 pela diferença entre a perda econômica (EAD x LGD) e a provisão existente, negativa quando a provisão sobra.
A provisão existente dos estágios 1 e 2 não é abatida: é uma constante, informada à parte, que baixa a perda esperada e o VaR e não muda o capital.
A variação de valor compara, na mesma data h, os fluxos remanescentes descontados à curva do nível atual e à do nível de origem
(prefixada + spread por nível e prazo); a passagem do tempo e a curva de juros não entram.
Perda contábil(h) = provisão dos estágios 1 e 2 em h - a da data-base (as duas pelo modelo) + defaults até h (provisão do estágio 3 ou baixa) + complemento
do estoque em estágio 3. Abre-se em baixas a prejuízo (perda das operações baixadas) e despesa de provisão (variação do saldo de provisão: a baixa consome
provisão, então a despesa pode ser negativa). No default de idade a meses: antes do fim da recuperação, max(EAD x LGD, piso da Res. BCB 352 na idade a); depois, EAD x LGD.
Modo condicional: perda = média condicional + desvio condicional x choque. O choque é o desvio padronizado da perda de default granular no quantil sorteado, pelo ponto
de sela (ou a própria normal); o mesmo quantil serve a todos os horizontes, e o mesmo choque, às duas perdas.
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


def distribuicao(r: Resultado) -> pd.DataFrame:
    """Uma linha por cenário e horizonte. `default` = perdas de default da carteira viva, descontadas, sem o estoque."""
    n, anos, _ = r.saida.shape
    x = lambda k: r.saida[:, :, POS[k]]  # noqa: E731
    com = lambda m: x(f"{m}_media") + (0 if r.exato else np.sqrt(np.maximum(x(f"{m}_var"), 0)) * x("choque"))  # noqa: E731
    d = np.maximum(com("default"), 0.0)
    d = np.maximum.accumulate(d, axis=1)                                      # perda acumulada não cai
    out = {"cenario": np.repeat(np.arange(n), anos), "horizonte_anos": np.tile(np.arange(1, anos + 1), n), "default": d,
           "economica": com("economica") + x("estoque_economica") - r.provisao_estoque, "contabil": com("contabil") - np.reshape(r.provisao_inicial, (-1, 1)) + x("estoque_contabil"),
           "migracao": x("migracao_media"), "estoque_economica": x("estoque_economica"), "estoque_liquido": x("estoque_economica") - r.provisao_estoque, "estoque_contabil": x("estoque_contabil"),
           "provisao_estagios_1_2": x("provisao"), "baixas": x("baixas") + x("estoque_baixas"), "ead_default": x("ead_default"), "saldo_vivo": x("saldo_vivo"),
           "saldo_estagio2": x("saldo_estagio2"), "pd_agregada_sistema": r.pd_agregada}
    out["peso"] = np.repeat(np.ones(n) if r.pesos is None else r.pesos, anos)
    out["estrato"] = np.repeat(np.zeros(n, int) if r.estratos is None else r.estratos, anos)
    out["despesa_provisao"] = out["contabil"] - out["baixas"]
    return pd.DataFrame({k: np.asarray(v).ravel() for k, v in out.items()})


def estoque_inadimplido(r: Resultado) -> dict[str, float]:
    """Operações já em estágio 3 na data-base, à parte."""
    e = float(np.average(r.saida[:, 0, POS["estoque_economica"]], weights=r.pesos))
    return {"saldo": r.saldo_estoque, "provisao": r.provisao_estoque, "perda_economica": e, "perda_liquida": e - r.provisao_estoque}


def contabil_por_ano(dist: pd.DataFrame, cauda: float = 0.01) -> pd.DataFrame:
    """Fluxo de cada ano da perda contábil, na média e nos piores cenários do horizonte final (fração `cauda`)."""
    c = ["despesa_provisao", "baixas", "contabil"]
    p, w = dist.pivot(index="cenario", columns="horizonte_anos", values=c), dist.groupby("cenario").peso.first()
    ult = p["contabil"].iloc[:, -1]
    corte = medidas(ult.to_numpy(), 1 - cauda, w.to_numpy())["var"]
    linhas = []
    for nome, q in (("média", p), (f"{100 * cauda:.0f}% piores", p[ult >= corte])):
        m = (q.mul(w[q.index], axis=0).sum() / w[q.index].sum()).unstack(0)[c]
        f = m.diff().fillna(m)
        linhas.append(f.reset_index(names="ano").assign(cenarios=nome))
    t = pd.concat(linhas, ignore_index=True)
    return t[["cenarios", "ano", *c]]


def _corte(acumulado: np.ndarray, nivel: float) -> int:
    """Posição do VaR na ordem decrescente: primeira perda cuja probabilidade acumulada passa de 1 - nível."""
    return min(int(np.searchsorted(acumulado, (1 - nivel) * (1 + 1e-9), side="right")), len(acumulado) - 1)


def medidas(x: np.ndarray, nivel: float, pesos: np.ndarray | None = None) -> dict[str, float]:
    """Perda esperada, VaR, ES e capital. Com `pesos` (verossimilhança), VaR = menor perda x com P(L > x) <= 1 - nível, a mesma definição da estatística de
    ordem usada sem eles. Sem pesos, traz o intervalo de 95% do VaR pelas estatísticas de ordem; com pesos, o intervalo vem de `erros`."""
    x = np.asarray(x, float)
    if pesos is None or np.ptp(pesos) == 0:
        s, n = np.sort(x), len(x)
        k = min(int(np.ceil(n * nivel)) - 1, n - 1)
        lo, hi = (int(np.clip(binom.ppf(p, n, nivel), 0, n - 1)) for p in (0.025, 0.975))
        return {"perda_esperada": float(s.mean()), "var": float(s[k]), "es": float(s[k:].mean()), "capital": float(s[k] - s.mean()),
                "var_ic_inf": float(s[lo]), "var_ic_sup": float(s[hi])}
    o = np.argsort(-x)
    s, w = x[o], np.asarray(pesos, float)[o] / np.sum(pesos)
    k = _corte(np.cumsum(w), nivel)
    m = float(w @ s)
    return {"perda_esperada": m, "var": float(s[k]), "es": float(w[: k + 1] @ s[: k + 1] / w[: k + 1].sum()), "capital": float(s[k] - m)}


def reamostrar(rng: np.random.Generator, estrato: np.ndarray) -> np.ndarray:
    """Multiplicadores de bootstrap por cenário, com a soma de cada estrato fixa no seu tamanho."""
    v = rng.poisson(1.0, len(estrato)).astype(float)
    return v * (np.bincount(estrato) / np.maximum(np.bincount(estrato, weights=v), 1))[estrato]


def erros(x: np.ndarray, nivel: float, pesos: np.ndarray | None = None, estrato: np.ndarray | None = None, reamostragens: int = 400, semente: int = 0) -> dict[str, float]:
    """Erro-padrão da perda esperada, do VaR, do ES e do capital por bootstrap dos cenários com os seus pesos, dentro de cada componente da mistura
    (`estrato`), e o intervalo de 95% do VaR. Trata os cenários como independentes: com a sequência de Sobol, é conservador para a perda esperada."""
    x = np.asarray(x, float)
    w = np.ones(len(x)) if pesos is None else np.asarray(pesos, float)
    o = np.argsort(-x)
    s, w, rng, k0 = x[o], w[o], np.random.default_rng(semente), np.zeros(len(x), int) if estrato is None else np.asarray(estrato, int)[o]
    B = np.empty((reamostragens, 4))
    for b in range(reamostragens):
        v = w * reamostrar(rng, k0)
        v /= v.sum()
        c = np.cumsum(v)
        k, m = _corte(c, nivel), v @ s
        B[b] = m, s[k], v[: k + 1] @ s[: k + 1] / max(c[k], 1e-300), s[k] - m
    ep = B.std(axis=0, ddof=1)
    return {"ep_perda_esperada": float(ep[0]), "ep_var": float(ep[1]), "ep_es": float(ep[2]), "ep_capital": float(ep[3]),
            "var_ic_inf": float(np.quantile(B[:, 1], .025)), "var_ic_sup": float(np.quantile(B[:, 1], .975))}


def tabela_medidas(dist: pd.DataFrame, niveis: list[float], capital: dict[str, float]) -> pd.DataFrame:
    """Medidas por horizonte, perda e nível, acumuladas e anualizadas (acumulada / nº de anos; perdas sem margem financeira), em R$ e em % do PR, do capital principal e do RWA de crédito (vazio quando o banco não publica)."""
    linhas = []
    for h, g in dist.groupby("horizonte_anos"):
        for m in MEDIDAS:
            for a in niveis:
                v = medidas(g[m].to_numpy(), a, g.peso.to_numpy())
                v = erros(g[m].to_numpy(), a, g.peso.to_numpy(), g.estrato.to_numpy()) | v
                linha = {"horizonte_anos": h, "perda": m, "nivel": a, **v, **{f"{k}_anual": v[k] / h for k in ("perda_esperada", "var", "es", "capital")}}
                for nome, ref in capital.items():
                    ok = ref is not None and np.isfinite(ref) and ref > 0
                    linha |= {f"{k}_pct_{nome}": 100 * v[k] / ref if ok else np.nan for k in ("perda_esperada", "var", "es", "capital")}
                linhas.append(linha)
    return pd.DataFrame(linhas)


# ------------------------------------------------------------------ referências analíticas
def quantil_vasicek(pd_, rho: float, nivel):
    from scipy.special import ndtr
    return ndtr((ndtri(pd_) + np.sqrt(rho) * ndtri(np.asarray(nivel, float))) / np.sqrt(1 - rho))
