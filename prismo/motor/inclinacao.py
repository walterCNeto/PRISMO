"""Amostragem por importância: inclinação exponencial dos choques macro e dos fatores setoriais.

Dado o caminho dos regimes, os choques do VAR e os dos fatores são normais independentes. Inclinar pelo índice I = b·ε + Σ_m c_m·Y_m (fatores ε e macro Y) com intensidade t é
deslocar cada choque por t vezes o gradiente de I: b nos fatores e, nos do VAR, L[s_m]'λ_m, com λ calculado de trás para a frente pelas matrizes do regime de cada mês. O
deslocamento depende do caminho, e o peso é a razão de verossimilhança exata. Os regimes e os choques dos spreads não são inclinados.
1. Índice, por horizonte: regressão do log de uma perda aproximada (Σ carteira x LGD x PD condicional por grupo), que não passa pelo núcleo, nos fatores e nas médias do macro
   por bloco de meses, com cenários sem inclinação.
2. Intensidade: a que leva a perda econômica média ao VaR de 99,9% da rodada piloto do motor (a condição K'(t) = VaR do ponto de sela). A média em função de t vem da perda
   aproximada, ajustada à do piloto por regressão.
3. Mistura (inclinação defensiva): `parcela_neutra` dos cenários fica sem inclinação e o resto se divide entre as inclinações do 1º ano e do horizonte. O peso de cada cenário é
   φ(ξ)/Σ α_j φ(ξ - δ_j), no máximo 1/parcela_neutra antes de normalizar: a perda esperada e os percentis centrais continuam bem estimados.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.special import ndtr, ndtri

from prismo.calibragem.estat import expit, logit
from prismo.motor import perdas, simulacao
from prismo.motor.config import MotorConfig

NIVEL = 0.999                    # nível do piloto
N_PROXY, EPS = 10000, 1e-9
PASSADO = (12, 6, 3)             # incondicional: blocos dos últimos meses do aquecimento (12 a 7, 6 a 4 e 3 a 1 antes da partida)
INICIAL, MAXIMA = 3.0, 4.5       # intensidade da segunda etapa e teto, em desvios-padrão do índice


def gradiente(var, reg: np.ndarray, c: np.ndarray) -> np.ndarray:
    """n x meses x K: derivada de Σ c_m·Y_m nos choques do VAR, dado o caminho dos regimes (sem os pisos das variáveis)."""
    n, T = reg.shape
    K, L = c.shape[1], np.linalg.cholesky(var.S + 1e-10 * np.eye(c.shape[1]))
    A = var.A.reshape(len(var.A), K, var.p, K)                           # regime x equação x defasagem x variável
    lam, g = np.zeros((var.p + 1, n, K)), np.empty((n, T, K))            # lam[l]: λ de l meses à frente
    for m in range(T - 1, -1, -1):
        x = np.broadcast_to(c[m], (n, K)).copy()
        for q in range(1, var.p + 1):
            if m + q < T:
                x += np.einsum("nk,nkj->nj", lam[q], A[reg[:, m + q]][:, :, q - 1])
        g[:, m] = np.einsum("nk,nkj->nj", x, L[reg[:, m]])
        lam[2:], lam[1] = lam[1:-1].copy(), x
    return g


@dataclass
class Inclinacao:
    parcelas: np.ndarray                    # J + 1: fração dos cenários por componente, a primeira sem inclinação
    fatores: np.ndarray                     # J x (setores·anos): deslocamento dos choques dos fatores
    macro: np.ndarray | None = None         # J x meses x K: coeficientes do índice no macro, já vezes a intensidade
    diagnostico: pd.DataFrame = field(default_factory=pd.DataFrame)

    @classmethod
    def mistura(cls, neutra: float, fatores, macro=None, diagnostico: pd.DataFrame | None = None) -> "Inclinacao":
        k = len(fatores)
        return cls(np.r_[neutra, np.full(k, (1 - neutra) / k)], np.array(fatores), None if macro is None else np.array(macro), pd.DataFrame() if diagnostico is None else diagnostico)

    def tamanhos(self, n: int) -> np.ndarray:
        t = np.floor(self.parcelas * n).astype(int)
        t[0] += n - t.sum()
        return t

    def aplicar(self, e: np.ndarray, z: np.ndarray, reg: np.ndarray, var, estratos: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(fatores, choques do VAR, pesos com média 1), já deslocados pelo componente de cada cenário."""
        G = [None] * len(self.fatores) if self.macro is None else [gradiente(var, reg, c) for c in self.macro]
        e, z = e.copy(), z.copy()
        for j, g in enumerate(G):
            i = estratos == j + 1
            e[i] += self.fatores[j]
            if g is not None:
                z[i] += g[i]
        a = np.bincount(estratos, minlength=len(self.parcelas)) / len(e)
        self.projecao = np.zeros((len(e), len(self.parcelas)))
        self.norma2 = np.zeros_like(self.projecao)
        for j, g in enumerate(G):
            self.projecao[:, j + 1] = e @ self.fatores[j] + (0 if g is None else np.einsum("nmk,nmk->n", z, g))
            self.norma2[:, j + 1] = (self.fatores[j] ** 2).sum() + (0 if g is None else (g ** 2).sum(axis=(1, 2)))
        x = self.projecao - self.norma2 / 2 + np.log(np.maximum(a, 1e-300))
        m = x.max(axis=1, keepdims=True)
        w = np.exp(-m[:, 0]) / np.exp(x - m).sum(axis=1)
        return e, z, w / w.mean()


def so_parte(inc: Inclinacao, parte: str) -> Inclinacao:
    """A mesma intensidade só nos fatores setoriais ou só no macro, para quando a outra parte está desligada."""
    t, pm = inc.diagnostico.intensidade.to_numpy(), inc.diagnostico.parte_macro.to_numpy()
    if parte == "fatores":
        return Inclinacao.mistura(inc.parcelas[0], [b * a / max(np.linalg.norm(b), 1e-9) for a, b in zip(t, inc.fatores)])
    return Inclinacao.mistura(inc.parcelas[0], [0 * b for b in inc.fatores], [c / np.sqrt(max(p, 1e-6)) for c, p in zip(inc.macro, pm)])


class PerdaAproximada:
    """Perda de default acumulada por horizonte com a PD condicional média de cada grupo (célula x setor) da carteira."""

    def __init__(self, cart, conj, mc: MotorConfig, leitura: str, constante: bool):
        o = cart.ops[cart.ops.estagio < 3]
        self.sat, self.g = simulacao.Satelites(conj, mc.sensibilidade), cart.grupos
        l0 = simulacao.ModeloLgd(conj, cart.combos, mc).lgd_base(cart.ops, cart.saldo, cart.saldo.shape[1] - 1)[:, 0][cart.ops.estagio.to_numpy() < 3]
        G, rho = len(self.g), simulacao.rho_por_grupo(conj, o.reset_index(drop=True), mc.sensibilidade, leitura)
        soma = lambda v: np.bincount(o.g, weights=v, minlength=G)  # noqa: E731
        s = soma(o.saldo)
        self.ok = s > 0
        d = np.where(self.ok, s, 1.0)
        self.rho = np.clip(soma(rho * o.saldo) / d, 0, 0.99)
        self.cel = self.g.celula.map(self.sat.pos).to_numpy(int)
        self.delta = logit(np.clip(soma(o.pd_inicial * o.saldo) / d, 1e-6, .95)) - logit(np.clip(self.sat.pd_base[self.cel], 1e-6, .95))
        # peso por ano: saldo do começo de cada ano x LGD (constante: o saldo é reposto)
        B = cart.saldo[cart.ops.estagio.to_numpy() < 3]
        self.w = np.column_stack([soma((o.saldo if constante else B[:, 12 * a + 5]) * l0) for a in range((B.shape[1] - 1) // 12)])

    def __call__(self, cen) -> np.ndarray:
        f = self.g.setor.map({x: i for i, x in enumerate(cen.setores)}).to_numpy(int)
        out, r = np.zeros((cen.n, cen.anos)), self.rho[None, :, None]
        for i in range(0, cen.n, 500):
            s = slice(i, min(i + 500, cen.n))
            ano = simulacao.pd_do_ano(self.sat.logit_mensal(cen, s), cen.anos)[0][:, self.cel]
            p = ndtri(np.clip(expit(logit(np.clip(ano, EPS, 1 - EPS)) + self.delta[None, :, None]), EPS, 1 - EPS))
            out[s] = np.einsum("sga,ga->sa", ndtr((p - np.sqrt(r) * cen.normais[s][:, f]) / np.sqrt(1 - r)), self.w)
        return np.cumsum(out, axis=1)


def _blocos(H: int, h: int, aquecimento: int) -> list[slice]:
    """Blocos de meses do índice até o fim do ano h (0 = 1º): três no fim do aquecimento, trimestres no 1º ano e anos depois."""
    a = [slice(aquecimento - x, aquecimento - y) for x, y in zip(PASSADO, (*PASSADO[1:], 0))] if aquecimento else []
    return a + [slice(aquecimento + q, aquecimento + q + 3) for q in range(0, 12, 3)] + [slice(aquecimento + 12 * k, aquecimento + 12 * k + 12) for k in range(1, h + 1)]


def indice(L: np.ndarray, cen, h: int) -> tuple[np.ndarray, np.ndarray]:
    """(b, c) do índice da perda acumulada até o ano h, por mínimos quadrados no log da perda."""
    n, H, K = cen.Y.shape
    F, aq = cen.choques.shape[1] // cen.anos, simulacao.AQUECIMENTO if cen.passado is not None else 0
    Y = np.hstack([np.zeros((n, aq - 13, K)), cen.passado[0], cen.Y]) if aq else cen.Y
    usa = np.tile(np.arange(cen.anos) <= h, F)                            # fatores dos anos até h
    bl = _blocos(H, h, aq)
    M = np.stack([Y[:, s].mean(axis=1) for s in bl], axis=1).reshape(n, -1)
    dp = M.std(axis=0)
    X = np.column_stack([np.ones(n), cen.choques[:, usa], (M - M.mean(axis=0)) / dp])
    q = np.linalg.solve(X.T @ X + np.diag(np.r_[0, np.zeros(usa.sum()), np.full(M.shape[1], 1e-3 * n)]), X.T @ np.log(L[:, h]))
    b, c = np.zeros(len(usa)), np.zeros((H + aq, K))
    b[usa] = q[1: 1 + usa.sum()]
    for s, v in zip(bl, (q[1 + usa.sum():] / dp).reshape(len(bl), K)):
        c[s] += v / (s.stop - s.start)
    return b, c


def escolher(cart, conj, mc: MotorConfig, constante: bool, semente: int, leitura: str, anos: int) -> Inclinacao:
    """Mistura com a inclinação do 1º ano e a do horizonte final, pelo piloto."""
    gerar = lambda n, s, inc: simulacao.gerar_cenarios(conj, mc.model_copy(update={"cenarios": n}), anos, s, leitura=leitura, inclinacao=inc, guardar=True)  # noqa: E731
    aprox, hs = PerdaAproximada(cart, conj, mc, leitura, constante), sorted({0, anos - 1})
    c0 = gerar(N_PROXY, semente + 11, None)
    L0 = aprox(c0)
    ind = [indice(L0, c0, h) for h in hs]
    # intensidade 1 = um desvio-padrão médio do índice
    zero = Inclinacao.mistura(0.999, [b for b, _ in ind], [c for _, c in ind])
    gerar(N_PROXY, semente + 11, zero)
    ind = [(b / s, c / s) for (b, c), s in zip(ind, np.sqrt(zero.norma2[:, 1:].mean(axis=0)))]
    m1 = Inclinacao.mistura(0.25, [INICIAL * b for b, _ in ind], [INICIAL * c for _, c in ind])
    piloto = gerar(mc.cenarios_piloto, semente + 13, m1)
    d = perdas.distribuicao(simulacao.simular(cart, piloto, conj, mc, constante, semente + 13))
    Lp, linhas, ts = aprox(piloto), [], []
    c1 = gerar(N_PROXY, semente + 12, m1)
    L1, w = aprox(c1), c1.pesos
    for j, h in enumerate(hs):
        y = d[d.horizonte_anos == h + 1].economica.to_numpy()
        var = perdas.medidas(y, NIVEL, piloto.pesos)["var"]
        a1, a0 = np.polyfit(Lp[:, h], y, 1, w=np.sqrt(piloto.pesos))
        proj, n2 = m1.projecao[:, j + 1] / INICIAL, m1.norma2[:, j + 1] / INICIAL ** 2

        def media(t):                       # E_t[perda], repesando os cenários da segunda etapa
            x = np.log(w) + t * proj - t * t * n2 / 2
            q = np.exp(x - x.max())
            return a0 + a1 * float(q @ L1[:, h]) / q.sum()
        lo, hi = 0.0, MAXIMA
        for _ in range(30):
            t = (lo + hi) / 2
            lo, hi = (t, hi) if media(t) < var else (lo, t)
        ts.append(t)
        linhas.append({"leitura": leitura, "horizonte_anos": h + 1, "var_piloto": var, "media_neutra": media(0.0), "media_inclinada": media(t), "intensidade": t,
                       "r2_aproximada": float(np.corrcoef(Lp[:, h], y)[0, 1] ** 2), "parte_macro": 1 - float((ind[j][0] ** 2).sum())})
    return Inclinacao.mistura(mc.parcela_neutra, [t * b for t, (b, _) in zip(ts, ind)], [t * c for t, (_, c) in zip(ts, ind)], pd.DataFrame(linhas))
