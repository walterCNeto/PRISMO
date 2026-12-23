"""Modelo macro com regimes: índice de estresse, Markov switching, VAR por regime e simulador mensal.

1. Índice de estresse. Padrão: índice de crédito, o macro pesado pelo efeito na PD agregada (indice_credito.py). Variantes de
   sensibilidade: 1º componente principal das variáveis padronizadas, orientado para que atividade mais fraca signifique mais
   estresse.
2. Markov switching (média e variância por regime) no índice. Escolha: menor BIC entre os modelos interpretáveis, isto é, em que
   o regime de maior média é minoritário (até 35% dos meses). No índice de crédito, com 2, 3 e 4 regimes, o pior regime também
   precisa cumprir o critério de aceite (PD agregada mais alta, desemprego e spread em alta, atividade em queda, 2015-16 incluído), e
   o 4º regime só entra se isolar o choque com estímulo de 2020. Regimes em ordem de média.
3. VAR(p) por regime por mínimos quadrados ponderados pelas probabilidades suavizadas, com p até 3 pelo BIC. Como a
   crise tem poucos meses, as defasagens de cada regime são encolhidas para o VAR agrupado (equivalente a
   `encolhimento_var` observações) e o raio espectral é limitado; médias e covariâncias são próprias de cada regime.
   No índice de crédito, o intercepto é c_r = (I - ΣA_l)·μ_r: a trajetória converge à média do regime. Com o intercepto de mínimos
   quadrados, a persistência alta faz a expansão simulada chegar a juro, spread e PD maiores que os da crise.
4. Simulador: sorteia a cadeia de regimes e propaga o VAR do regime do mês. Com âncora no Focus, a trajetória média passa
   pelas medianas anuais: soma-se a todas as trajetórias um deslocamento determinístico (o ajuste de intercepto
   equivalente), linear entre âncoras; depois da última, ele decai com a persistência dominante do VAR médio.

O spread de corporativos da América Latina é só variável de apoio (correlação com o índice): a série começa em
12/2023 e não entra em nenhuma estimação.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd
from statsmodels.tsa.regime_switching.markov_regression import MarkovRegression

from prismo.calibragem import indice_credito, paralelo
from prismo.calibragem.config import Regimes
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.estat import pd_anual
from prismo.calibragem.macro import NUCLEO

CRISES = {"2008-09": ("2008-10", "2009-09"), "2015-16": ("2015-01", "2016-12"), "2020": ("2020-03", "2020-12")}
NOMES = {2: ["normal", "crise"], 3: ["expansão", "normal", "crise"], 4: ["expansão", "normal", "alerta", "crise"]}
MAX_CRISE = 0.35
PISOS = {"desemprego": 2.0}


# ---------------------------------------------------------------- índice e regimes
def indice_estresse(macro: pd.DataFrame, cfg: Regimes) -> tuple[pd.Series, pd.DataFrame, float]:
    """(índice, cargas com erro-padrão por bootstrap em blocos, parcela da variância explicada)."""
    X = macro.assign(desemprego_d12=macro.desemprego.diff(12))[cfg.variaveis_indice]
    X = X[X.index >= pd.Period(cfg.inicio, "M")].dropna()
    ref = cfg.variaveis_indice.index("atividade")

    def cargas(A):
        w, v = np.linalg.eigh(np.corrcoef(A, rowvar=False))
        return v[:, -1] * (-1 if v[ref, -1] > 0 else 1), w[-1] / w.sum()

    c, expl = cargas(X.to_numpy())
    rng, n, b = np.random.default_rng(0), len(X), 24
    sim = []
    for _ in range(500):
        i = (rng.integers(0, n - b, n // b + 1)[:, None] + np.arange(b)).ravel()[:n]
        sim.append(cargas(X.to_numpy()[i])[0])
    Z = (X - X.mean()) / X.std(ddof=0)
    t = pd.DataFrame({"variavel": X.columns, "carga": c, "erro_padrao": np.std(sim, axis=0, ddof=1),
                      "media": X.mean().to_numpy(), "desvio_padrao": X.std(ddof=0).to_numpy()})
    return (Z @ c).rename("indice"), t, float(expl)


@dataclass
class ModeloRegimes:
    k: int
    mu: np.ndarray
    sigma: np.ndarray
    ep_mu: np.ndarray
    ep_sigma: np.ndarray
    P: np.ndarray             # P[i, j] = Pr(regime j no mês seguinte | regime i)
    contagens: np.ndarray     # transições esperadas
    suavizadas: pd.DataFrame
    bic: float
    aic: float
    nomes: list[str]

    @property
    def duracao(self) -> np.ndarray:
        return 1 / np.maximum(1 - np.diag(self.P), 1e-12)


def ajustar_markov(y: pd.Series, k: int, semente: int, buscas: int = 30) -> ModeloRegimes:
    estado = np.random.get_state()
    try:
        np.random.seed(semente)  # o statsmodels sorteia os pontos de partida no gerador global
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            r = MarkovRegression(y.to_numpy(), k_regimes=k, switching_variance=True).fit(search_reps=buscas, disp=0)
            bse = np.asarray(r.bse)
    finally:
        np.random.set_state(estado)
    par = pd.Series(np.asarray(r.params), index=r.model.param_names)
    ep = pd.Series(bse, index=r.model.param_names)
    mu = np.array([par[f"const[{i}]"] for i in range(k)])
    s2 = np.array([par[f"sigma2[{i}]"] for i in range(k)])
    o = np.argsort(mu)
    P = np.asarray(r.regime_transition)[:, :, 0].T[np.ix_(o, o)]
    P = np.clip(P, 0, None) / np.clip(P, 0, None).sum(axis=1, keepdims=True)
    prob = np.asarray(r.smoothed_marginal_probabilities)[:, o]
    n = prob.sum(axis=0)
    # erro-padrão aproximado pelas observações efetivas quando a hessiana não é invertível na fronteira
    ep_mu = np.array([ep[f"const[{i}]"] for i in o])
    ep_s2 = np.array([ep[f"sigma2[{i}]"] for i in o])
    s = np.sqrt(s2[o])
    ep_mu = np.where(np.isfinite(ep_mu) & (ep_mu > 0), ep_mu, s / np.sqrt(n))
    ep_s2 = np.where(np.isfinite(ep_s2) & (ep_s2 > 0), ep_s2, s2[o] * np.sqrt(2 / n))
    nomes = NOMES[k]
    return ModeloRegimes(k, mu[o], s, ep_mu, ep_s2 / (2 * s), P, prob[:-1].sum(axis=0)[:, None] * P,
                         pd.DataFrame(prob, index=y.index, columns=nomes), float(r.bic), float(r.aic), nomes)


def escolher(modelos: list[ModeloRegimes]) -> ModeloRegimes:
    bons = [m for m in modelos if m.suavizadas.iloc[:, -1].mean() <= MAX_CRISE]
    return min(bons or modelos, key=lambda m: m.bic)


def conferir_crises(prob: pd.DataFrame) -> pd.DataFrame:
    p = prob.iloc[:, -1]
    linhas = []
    for nome, (a, b) in CRISES.items():
        x = p[(p.index >= pd.Period(a, "M")) & (p.index <= pd.Period(b, "M"))]
        linhas.append({"crise": nome, "inicio": a, "fim": b, "fracao_meses_em_crise": float((x > 0.5).mean()),
                       "prob_media": float(x.mean()), "identificada": bool((x > 0.5).mean() >= 0.5)})
    return pd.DataFrame(linhas)


def episodios(prob: pd.DataFrame) -> list[tuple[str, str]]:
    on = prob.iloc[:, -1] > 0.5
    g = (on != on.shift()).cumsum()
    return [(str(x.index[0]), str(x.index[-1])) for _, x in on.groupby(g) if x.iloc[0]]


# ---------------------------------------------------------------- VAR por regime
@dataclass
class VarRegimes:
    variaveis: list[str]
    p: int
    c: np.ndarray             # (R, K)
    A: np.ndarray             # (R, K, K*p)
    S: np.ndarray             # (R, K, K)
    ep_c: np.ndarray
    ep_A: np.ndarray
    medias: np.ndarray        # médias ponderadas por regime
    ep_medias: np.ndarray
    n_efetivo: np.ndarray
    criterios: pd.DataFrame = field(default_factory=pd.DataFrame)
    A_media: np.ndarray | None = None


def _defasar(Y: np.ndarray, p: int) -> np.ndarray:
    return np.hstack([Y[p - l: len(Y) - l] for l in range(1, p + 1)])


def raio(A: np.ndarray) -> float:
    K, Kp = A.shape
    C = np.zeros((Kp, Kp))
    C[:K] = A
    C[K:, :-K] = np.eye(Kp - K)
    return float(np.abs(np.linalg.eigvals(C)).max())


def _limitar(A: np.ndarray, maximo: float) -> np.ndarray:
    """Encolhe A_l por f^l, o que multiplica todas as raízes por f."""
    r, K = raio(A), len(A)
    if r <= maximo:
        return A
    f = maximo / r
    return A * np.repeat(f ** np.arange(1, A.shape[1] // K + 1), K)


def _var(Y: np.ndarray, W: np.ndarray, p: int, cfg: Regimes) -> dict:
    X, y, W = _defasar(Y, p), Y[p:], W[p:]
    n = len(y)
    xm, ym = X.mean(axis=0), y.mean(axis=0)
    G = (X - xm).T @ (X - xm) / n
    A0 = _limitar(np.linalg.solve(G + 1e-8 * np.diag(np.diag(G)), (X - xm).T @ (y - ym) / n).T, cfg.raio_maximo)
    k0, out, ll = cfg.encolhimento_var, {q: [] for q in ("c", "A", "S", "ep_c", "ep_A", "medias", "ep_medias", "n")}, 0.0
    dens = []
    for r in range(W.shape[1]):
        w = W[:, r]
        N = w.sum()
        xr, yr = w @ X / N, w @ y / N
        Xc, yc = X - xr, y - yr
        M = (Xc * w[:, None]).T @ Xc + k0 * G
        A = np.linalg.solve(M, (Xc * w[:, None]).T @ yc + k0 * G @ A0.T).T
        A = _limitar(A, cfg.raio_maximo)
        e = yc - Xc @ A.T
        e0 = (y - ym) - (X - xm) @ A0.T
        S = ((e * w[:, None]).T @ e + k0 * e0.T @ e0 / n) / (N + k0)
        inv = np.linalg.inv(M)
        ep_A = np.sqrt(np.outer(np.diag(S), np.diag(inv)))
        out["c"].append(yr - A @ xr); out["A"].append(A); out["S"].append(S); out["ep_A"].append(ep_A)
        out["ep_c"].append(np.sqrt(np.diag(S) * (1 / N + xr @ inv @ xr)))
        out["medias"].append(yr); out["n"].append(N)
        out["ep_medias"].append(np.sqrt(np.maximum((w[:, None] * yc ** 2).sum(axis=0) / N, 1e-12) / max(N / 12, 1)))
        q = np.einsum("ij,jk,ik->i", e, np.linalg.inv(S), e)
        dens.append(-0.5 * (q + np.linalg.slogdet(S)[1] + len(S) * np.log(2 * np.pi)))
    ll = float((W * np.array(dens).T).sum())
    return {q: np.array(v) for q, v in out.items()} | {"ll": ll, "T": n, "A0": A0}


def ajustar_var(dados: pd.DataFrame, prob: pd.DataFrame, cfg: Regimes) -> VarRegimes:
    """`dados` e `prob` mensais; usa só os meses comuns."""
    d = dados.join(prob, how="inner").dropna()
    Y, W = d[dados.columns].to_numpy(float), d[prob.columns].to_numpy(float)
    K, R = Y.shape[1], W.shape[1]
    linhas, melhor = [], None
    for p in range(1, cfg.max_p + 1):
        corte = cfg.max_p - p  # mesma amostra efetiva em todos os p
        r = _var(Y[corte:], W[corte:], p, cfg)
        k = R * (K * (K * p + 1) + K * (K + 1) / 2)
        bic, aic = -2 * r["ll"] + k * np.log(r["T"]), -2 * r["ll"] + 2 * k
        linhas.append({"p": p, "bic": bic, "aic": aic, "log_veros": r["ll"], "parametros": k, "meses": r["T"]})
        if melhor is None or bic < melhor[0]:
            melhor = (bic, p)
    p = melhor[1]
    r = _var(Y, W, p, cfg)
    peso = r["n"] / r["n"].sum()
    return VarRegimes(list(dados.columns), p, r["c"], r["A"], r["S"], r["ep_c"], r["ep_A"], r["medias"], r["ep_medias"],
                      r["n"], pd.DataFrame(linhas), np.tensordot(peso, r["A"], axes=1))


# ---------------------------------------------------------------- simulador
def estacionaria(P: np.ndarray) -> np.ndarray:
    """Distribuição estacionária da cadeia de regimes."""
    w, v = np.linalg.eig(P.T)
    p = np.real(v[:, np.argmin(np.abs(w - 1))])
    return p / p.sum()


def caminho(P: np.ndarray, prob_inicial: np.ndarray, U: np.ndarray) -> np.ndarray:
    """Regimes N x meses com os mesmos sorteios de `simular` (uniformes N x (meses + 1)); não dependem do macro."""
    ac_P, R = np.cumsum(P, axis=1), len(P)
    s = np.minimum((U[:, :1] > np.cumsum(prob_inicial, axis=1)).sum(axis=1), R - 1)
    E = np.empty((len(U), U.shape[1] - 1), dtype=np.int8)
    for t in range(E.shape[1]):
        s = np.minimum((U[:, t + 1, None] > ac_P[s]).sum(axis=1), R - 1)
        E[:, t] = s
    return E


def simular(var: VarRegimes, P: np.ndarray, historico: np.ndarray, prob_inicial: np.ndarray, meses: int,
            rng: np.random.Generator | None, sorteios: tuple[np.ndarray, np.ndarray] | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(trajetórias N x meses x K, regimes N x meses). `historico`: N x p x K, do mais antigo ao mais recente;
    `prob_inicial`: N x R no mês da data-base. `sorteios` = (uniformes N x (meses + 1), normais N x meses x K) no lugar do `rng`."""
    U, Z = sorteios if sorteios is not None else (None, None)
    N, K, R = len(historico), len(var.variaveis), len(P)
    L = np.linalg.cholesky(var.S + 1e-10 * np.eye(K))
    ac_P, ac0 = np.cumsum(P, axis=1), np.cumsum(prob_inicial, axis=1)
    s = np.minimum(((rng.random(N) if U is None else U[:, 0])[:, None] > ac0).sum(axis=1), R - 1)
    h = historico[:, ::-1].reshape(N, -1).copy()  # defasagem 1 primeiro
    Y, E = np.empty((N, meses, K)), np.empty((N, meses), dtype=np.int8)
    pisos = np.array([PISOS.get(v, -np.inf) for v in var.variaveis])
    for t in range(meses):
        s = np.minimum(((rng.random(N) if U is None else U[:, t + 1])[:, None] > ac_P[s]).sum(axis=1), R - 1)
        z = rng.standard_normal((N, K)) if Z is None else Z[:, t]
        y = var.c[s] + np.einsum("nij,nj->ni", var.A[s], h) + np.einsum("nij,nj->ni", L[s], z)
        y = np.maximum(y, pisos)
        Y[:, t], E[:, t] = y, s
        h = np.hstack([y, h[:, :-K]]) if var.p > 1 else y
    return Y, E


def simular_da_data_base(var: VarRegimes, modelo: ModeloRegimes, dados: pd.DataFrame, cfg: Regimes, semente: int,
                         n: int | None = None, meses: int | None = None):
    n, meses = n or cfg.simulacoes, meses or cfg.horizonte
    h = dados[var.variaveis].dropna().to_numpy(float)[-var.p:]
    p0 = modelo.suavizadas.iloc[-1].to_numpy()
    return simular(var, modelo.P, np.broadcast_to(h, (n, *h.shape)), np.broadcast_to(p0, (n, len(p0))), meses,
                   np.random.default_rng(semente))


def ancoras_focus(focus_vigente: pd.DataFrame, macro: pd.DataFrame, cambio_mensal: pd.Series, data_base) -> pd.DataFrame:
    """Alvos (mes, variavel, alvo) da média das trajetórias.

    IPCA, Selic e câmbio: dezembro de cada ano. PIB: crescimento médio do ano, posto em dezembro como variação em 12 meses
    da atividade (aproximação, porque o IBC-Br não é o PIB). O ano corrente entra porque dezembro ainda não ocorreu."""
    f = focus_vigente.assign(ano=focus_vigente.DataReferencia.astype(int)).pivot_table(
        index="ano", columns="Indicador", values="Mediana")
    base = pd.Period(pd.Timestamp(data_base), "M")
    linhas = []
    antes = float(cambio_mensal[pd.Period(f"{f.index.min() - 1}-12", "M")])
    for ano, r in f.iterrows():
        mes = pd.Period(f"{ano}-12", "M")
        alvos = {"ipca": r.get("IPCA"), "atividade": 100 * np.log1p(r["PIB Total"] / 100),
                 "selic_real": 100 * ((1 + r["Selic"] / 100) / (1 + r["IPCA"] / 100) - 1),
                 "cambio": 100 * np.log(r["Câmbio"] / antes)}
        antes = r["Câmbio"]
        if mes > base:
            linhas += [{"mes": mes, "variavel": v, "alvo": float(a)} for v, a in alvos.items() if np.isfinite(a)]
    return pd.DataFrame(linhas)


def ancorar(Y: np.ndarray, var: VarRegimes, alvos: pd.DataFrame, base: pd.Period, pesos: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(trajetórias ancoradas, deslocamento meses x K). `pesos`: verossimilhança, quando as trajetórias vêm de choques inclinados."""
    media, T = np.average(Y, axis=0, weights=pesos), Y.shape[1]
    rho = min(raio(var.A_media), 0.99)
    D = np.zeros((T, Y.shape[2]))
    for v, a in alvos.groupby("variavel"):
        k = var.variaveis.index(v)
        h = np.array([(m - base).n for m in a.mes])
        ok = (h >= 1) & (h <= T)
        h, alvo = h[ok], a.alvo.to_numpy()[ok]
        if not len(h):
            continue
        o = np.argsort(h)
        h, alvo = h[o], alvo[o]
        passos = np.arange(1, T + 1)
        D[:, k] = np.interp(passos, np.r_[0, h], np.r_[0.0, alvo - media[h - 1, k]])
        depois = passos > h[-1]
        D[depois, k] = D[h[-1] - 1, k] * rho ** (passos[depois] - h[-1])
    return Y + D, D


def cobertura_historica(var: VarRegimes, modelo: ModeloRegimes, dados: pd.DataFrame, semente: int, n: int = 400,
                        horizonte: int = 12, passo: int = 3) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Parte de cada trimestre da história, simula 12 meses e mede quanto do realizado cai no intervalo de 5% a 95%.
    Parâmetros e probabilidades são os da amostra inteira: é uma conferência dentro da amostra."""
    d = dados[var.variaveis].dropna()
    d = d[d.index.isin(modelo.suavizadas.index)]
    Y = d.to_numpy(float)
    prob = modelo.suavizadas.reindex(d.index).to_numpy()
    orig = np.arange(var.p - 1, len(Y) - horizonte, passo)
    H = np.repeat(np.stack([Y[o - var.p + 1: o + 1] for o in orig]), n, axis=0)
    S, _ = simular(var, modelo.P, H, np.repeat(prob[orig], n, axis=0), horizonte, np.random.default_rng(semente))
    F = S[:, -1].reshape(len(orig), n, -1)
    real = Y[orig + horizonte]
    lo, hi = np.quantile(F, [0.05, 0.95], axis=1)
    pit = (F < real[:, None]).mean(axis=1)
    dentro = (real >= lo) & (real <= hi)
    r = pd.DataFrame({"variavel": var.variaveis, "cobertura_90": dentro.mean(axis=0), "abaixo_p5": (real < lo).mean(axis=0),
                      "acima_p95": (real > hi).mean(axis=0), "pit_medio": pit.mean(axis=0), "origens": len(orig)})
    det = pd.concat([pd.DataFrame({"origem": d.index[orig].astype(str), "mes": d.index[orig + horizonte].astype(str),
                                   "variavel": v, "realizado": real[:, k], "p5": lo[:, k], "p95": hi[:, k]})
                     for k, v in enumerate(var.variaveis)], ignore_index=True)
    return r, det


# ---------------------------------------------------------------- spreads por modalidade
def pontes_spread(macro: pd.DataFrame) -> pd.DataFrame:
    """Cada spread de modalidade segue s_t = a + b1·spread_t + b2·selic_real_t + rho·s_{t-1} + e (MQO), para o
    simulador alimentar os satélites."""
    linhas = []
    for col in [c for c in macro.columns if c.startswith("spread_")]:
        d = pd.DataFrame({"y": macro[col], "spread": macro.spread, "selic_real": macro.selic_real,
                          "ar": macro[col].shift(1)}).dropna()
        X = np.column_stack([np.ones(len(d)), d.spread, d.selic_real, d.ar])
        b, *_ = np.linalg.lstsq(X, d.y.to_numpy(), rcond=None)
        if b[3] > 0.98:  # raiz quase unitária: fixa a persistência e reestima o resto
            b = np.r_[np.linalg.lstsq(X[:, :3], d.y.to_numpy() - 0.98 * d.ar.to_numpy(), rcond=None)[0], 0.98]
        e = d.y.to_numpy() - X @ b
        s2 = e @ e / (len(d) - 4)
        ep = np.sqrt(np.diag(s2 * np.linalg.inv(X.T @ X)))
        for nome, v, s in zip(("constante", "spread", "selic_real", "ar1"), b, ep):
            linhas.append({"serie": col, "termo": nome, "coeficiente": v, "erro_padrao": s, "n": len(d),
                           "sigma": float(np.sqrt(s2))})
    return pd.DataFrame(linhas)


def simular_spreads(pontes: pd.DataFrame, Y: np.ndarray, var: VarRegimes, macro: pd.DataFrame,
                    rng: np.random.Generator | None, normais: np.ndarray | None = None, inicial: dict[str, np.ndarray] | None = None) -> dict[str, np.ndarray]:
    """`normais` (N x meses x séries, na ordem das pontes) no lugar do `rng`; `inicial`: spread de partida por trajetória (padrão: o último observado)."""
    i, j = var.variaveis.index("spread"), var.variaveis.index("selic_real")
    out = {}
    for k, (col, g) in enumerate(pontes.groupby("serie")):
        b = g.set_index("termo").coeficiente
        z = (rng.standard_normal(Y.shape[:2]) if normais is None else normais[:, :, k]) * g.sigma.iloc[0]
        s, ant = np.empty(Y.shape[:2]), np.full(len(Y), macro[col].dropna().iloc[-1]) if inicial is None else inicial[col]
        for t in range(Y.shape[1]):
            ant = b.constante + b.spread * Y[:, t, i] + b.selic_real * Y[:, t, j] + b.ar1 * ant + z[:, t]
            s[:, t] = ant
        out[col] = s
    return out


# ---------------------------------------------------------------- calibragem
def leque(Y: np.ndarray, variaveis: list[str], base: pd.Period, rotulo: str) -> pd.DataFrame:
    q = np.quantile(Y, [0.05, 0.25, 0.5, 0.75, 0.95], axis=0)
    return pd.concat([pd.DataFrame({"trajetoria": rotulo, "variavel": v, "mes": [str(base + h + 1) for h in range(Y.shape[1])],
                                    "media": Y[:, :, k].mean(axis=0), **{n: q[i, :, k] for i, n in enumerate(
                                        ("p5", "p25", "p50", "p75", "p95"))}}) for k, v in enumerate(variaveis)],
                     ignore_index=True)


def _wilson(p: float, n: float) -> tuple[float, float]:
    z2 = 1.96 ** 2
    m = (p + z2 / (2 * n)) / (1 + z2 / n)
    d = 1.96 * np.sqrt(p * (1 - p) / n + z2 / (4 * n ** 2)) / (1 + z2 / n)
    return max(min(m - d, p), 0.0), min(max(m + d, p), 1.0)


def convergir_a_media(var: VarRegimes) -> VarRegimes:
    """Troca o intercepto de cada regime por (I - ΣA_l)·μ_r."""
    K = len(var.variaveis)
    B = np.eye(K) - var.A.reshape(len(var.A), K, var.p, K).sum(axis=2)
    return replace(var, c=np.einsum("rij,rj->ri", B, var.medias), ep_c=np.sqrt(np.einsum("rij,rj->ri", B ** 2, var.ep_medias ** 2)))


def estimar_credito(cfg: Regimes, macro: pd.DataFrame, semente: int, coefs: pd.DataFrame, pd_celula: pd.DataFrame,
                    pd_mensal: pd.DataFrame) -> dict:
    """O mesmo que `estimar`, com o índice de crédito, 2 a 4 regimes e o critério de aceite."""
    y, cargas = indice_credito.indice(macro, coefs, pd_celula, cfg.inicio, cfg.lambda_hp)
    w = indice_credito.pesos_celulas(pd_celula)
    observada = pd_observada(pd_mensal)
    prevista = indice_credito.pd_agregada(coefs, w, indice_credito._completar_spreads(macro))
    prevista = prevista.where(prevista.index >= observada.index[0])  # antes disso os satélites extrapolam (juro secular mais alto)
    modelos = paralelo.mapear(ajustar_markov, [(y, k, semente) for k in (2, 3, 4)])
    linhas = []
    for m in modelos:
        md = indice_credito.medias_por_regime(m.suavizadas, macro, prevista, observada)
        ok = indice_credito.aceite(md, m.suavizadas)
        linhas.append({"regimes": m.k, "bic": m.bic, "aic": m.aic, "fracao_crise": m.suavizadas.iloc[:, -1].mean(),
                       "crises_identificadas": int(conferir_crises(m.suavizadas).identificada.sum()), **ok, "aceite": all(ok.values()),
                       "separa_estimulo": indice_credito.separa_estimulo(md, m.suavizadas) if m.k == 4 else True})
    sel = pd.DataFrame(linhas)
    bons = [m for m, r in zip(modelos, sel.itertuples()) if r.aceite and r.separa_estimulo]
    if not bons:
        raise ValueError(f"nenhum modelo de regimes cumpre o aceite do pior regime de crédito:\n{sel.to_string()}")
    m = escolher(bons)
    dados = macro[NUCLEO]
    var = ajustar_var(dados[dados.index >= pd.Period(cfg.inicio, "M")], m.suavizadas,
                      cfg.model_copy(update={"encolhimento_var": cfg.encolhimento_var_credito}))
    return {"y": y, "cargas": cargas, "expl": np.nan, "m": m, "sel": sel.assign(escolhido=[x is m for x in modelos]),
            "var": convergir_a_media(var), "prevista": prevista, "observada": observada}


def pd_observada(pd_mensal: pd.DataFrame) -> pd.Series:
    """PD anual agregada das séries de default (média das células pela carteira do mês)."""
    d = pd_mensal[~pd_mensal.celula.str.endswith("|TOTAL")]
    d = d.assign(mes=pd.PeriodIndex(d.mes.astype(str), freq="M"), num=pd_anual(d.pd_mensal) * d.carteira_ativa)
    g = d.groupby("mes")[["num", "carteira_ativa"]].sum()
    return g.num / g.carteira_ativa


def simular_por_regime(e: dict, macro: pd.DataFrame, pontes: pd.DataFrame, coefs: pd.DataFrame, w: pd.Series, semente: int,
                       n: int = 1000, meses: int = 36) -> pd.DataFrame:
    """Trajetória média com cada regime imposto desde a data-base: médias dos meses 13 a 24 e PD agregada por ano."""
    var, m = e["var"], e["m"]
    H, I, linhas = macro[var.variaveis].dropna().to_numpy(float)[-var.p:], np.eye(m.k), []
    for r, nome in enumerate(m.nomes):
        Y, _ = simular(var, I, np.broadcast_to(H, (n, *H.shape)), np.broadcast_to(I[r], (n, m.k)), meses, np.random.default_rng(semente))
        q = projetar_macro(macro, Y.mean(axis=0), var.variaveis, pontes)
        p = 100 * indice_credito.pd_agregada(coefs, w, q).iloc[-meses:]
        linhas.append({"regime": nome, **{v: float(Y[:, 12:24, k].mean()) for k, v in enumerate(var.variaveis)},
                       **{f"pd_ano_{a + 1}": float(p.iloc[12 * a: 12 * a + 12].mean()) for a in range(meses // 12)}})
    return pd.DataFrame(linhas)


def projetar_macro(macro: pd.DataFrame, media: np.ndarray, variaveis: list[str], pontes: pd.DataFrame) -> pd.DataFrame:
    """História mais uma trajetória (meses x K), com os spreads por modalidade pelas pontes."""
    q = pd.DataFrame(media, columns=variaveis, index=pd.period_range(macro.index[-1] + 1, periods=len(media), freq="M"))
    for c, g in pontes.groupby("serie"):
        b, s, x = g.set_index("termo").coeficiente, float(macro[c].dropna().iloc[-1]), []
        for r in q.itertuples():
            s = b.constante + b.spread * r.spread + b.selic_real * r.selic_real + b.ar1 * s
            x.append(s)
        q[c] = x
    return pd.concat([macro.ffill(), q])


def estimar(cfg: Regimes, macro: pd.DataFrame, semente: int) -> dict:
    """Variante por componente principal: índice, modelos de regime, o escolhido e o VAR por regime."""
    y, cargas, expl = indice_estresse(macro, cfg)
    modelos = [ajustar_markov(y, k, semente) for k in (2, 3)]
    m = escolher(modelos)
    sel = pd.DataFrame([{"regimes": x.k, "bic": x.bic, "aic": x.aic, "fracao_crise": x.suavizadas.iloc[:, -1].mean(),
                         "crises_identificadas": int(conferir_crises(x.suavizadas).identificada.sum()),
                         "escolhido": x is m} for x in modelos])
    dados = macro[NUCLEO]
    var = ajustar_var(dados[dados.index >= pd.Period(cfg.inicio, "M")], m.suavizadas, cfg)
    return {"y": y, "cargas": cargas, "expl": expl, "m": m, "sel": sel, "var": var}


def registrar(conj: ConjuntoParametros, M: str, e: dict) -> pd.DataFrame:
    """Parâmetros do índice, dos regimes e do VAR no módulo `M`; devolve os coeficientes do VAR em tabela."""
    y, cargas, m, var = e["y"], e["cargas"], e["m"], e["var"]
    for r in cargas.itertuples():
        conj.parametro(M, "carga_indice", r.variavel, r.carga, len(y), "efeito de um desvio-padrão no logit da PD agregada "
                       "(satélites, peso da carteira)" if "serie_macro" in cargas else "1º componente principal; bootstrap em blocos de 24 meses",
                       erro_padrao=r.erro_padrao)
    for i, a in enumerate(m.nomes):
        met = "Markov switching (statsmodels), média e variância por regime"
        conj.parametro(M, "media_indice", a, m.mu[i], len(y), met, erro_padrao=m.ep_mu[i])
        conj.parametro(M, "dp_indice", a, m.sigma[i], len(y), met, erro_padrao=m.ep_sigma[i])
        ni = m.contagens[i].sum()
        for j, b in enumerate(m.nomes):
            p = m.P[i, j]
            conj.parametro(M, "transicao", f"{a}->{b}", p, ni, "Markov switching; intervalo de Wilson pelas transições esperadas",
                           erro_padrao=float(np.sqrt(p * (1 - p) / ni)), ic=_wilson(p, ni))
        lo, hi = _wilson(m.P[i, i], ni)
        conj.parametro(M, "duracao_media_meses", a, m.duracao[i], ni, "1/(1-p_ii)", ic=(1 / (1 - lo), 1 / max(1 - hi, 1e-6)))
    linhas = []
    nomes_x = [f"{v}@{l}" for l in range(1, var.p + 1) for v in var.variaveis]
    for r, reg in enumerate(m.nomes):
        met = "MQP com probabilidades suavizadas, encolhido para o VAR agrupado"
        for i, v in enumerate(var.variaveis):
            conj.parametro(M, f"media_{v}", reg, var.medias[r, i], var.n_efetivo[r], "média ponderada; 1 obs. efetiva a cada 12 meses",
                           erro_padrao=var.ep_medias[r, i])
            conj.parametro(M, f"var_const_{v}", reg, var.c[r, i], var.n_efetivo[r], met, erro_padrao=var.ep_c[r, i])
            linhas.append((reg, v, "constante", var.c[r, i], var.ep_c[r, i]))
            for j, x in enumerate(nomes_x):
                conj.parametro(M, f"var_{v}<-{x}", reg, var.A[r, i, j], var.n_efetivo[r], met, erro_padrao=var.ep_A[r, i, j])
                linhas.append((reg, v, x, var.A[r, i, j], var.ep_A[r, i, j]))
            for j in range(i + 1):
                s = var.S[r]
                conj.parametro(M, f"cov_{v}|{var.variaveis[j]}", reg, s[i, j], var.n_efetivo[r], "covariância dos resíduos; "
                               "erro-padrão de Wishart", erro_padrao=float(np.sqrt((s[i, i] * s[j, j] + s[i, j] ** 2)
                                                                                  / var.n_efetivo[r])))
    return pd.DataFrame(linhas, columns=["regime", "equacao", "termo", "coeficiente", "erro_padrao"])


def tabelas_variantes(estimados: dict[str, dict], coefs: dict[str, pd.DataFrame], padrao: str) -> dict[str, pd.DataFrame]:
    """Tudo o que o motor precisa para rodar cada variante do índice (lido por `carregar_variante`)."""
    out: dict[str, list] = {k: [] for k in ("resumo", "indice", "transicao", "var", "covariancias", "cargas")}
    for v, e in estimados.items():
        m, var = e["m"], e["var"]
        ep = episodios(m.suavizadas)
        out["resumo"].append(pd.DataFrame([{
            "variante": v, "padrao": v == padrao, "variaveis": ", ".join(dict.fromkeys(e["cargas"].get("serie_macro", e["cargas"].variavel))), "regimes": m.k, "defasagens_var": var.p,
            "variancia_explicada": e["expl"], "fracao_crise": m.suavizadas.iloc[:, -1].mean(),
            "interpretavel": bool(m.suavizadas.iloc[:, -1].mean() <= MAX_CRISE),
            "crises_identificadas": int(conferir_crises(m.suavizadas).identificada.sum()), "duracao_crise_meses": m.duracao[-1],
            "prob_crise_data_base": m.suavizadas.iloc[-1, -1], "meses_em_crise": "; ".join(f"{a} a {b}" for a, b in ep)}]))
        x = m.suavizadas.rename_axis("mes").reset_index().melt("mes", var_name="regime", value_name="probabilidade")
        out["indice"].append(x.assign(variante=v, indice=x.mes.map(e["y"])).astype({"mes": str}))
        out["transicao"].append(pd.DataFrame([{"variante": v, "de": a, "para": b, "ordem_de": i, "ordem_para": j,
                                               "probabilidade": m.P[i, j], "transicoes": m.contagens[i, j]}
                                              for i, a in enumerate(m.nomes) for j, b in enumerate(m.nomes)]))
        out["var"].append(coefs[v].assign(variante=v))
        out["covariancias"].append(pd.concat([pd.DataFrame(var.S[r], columns=var.variaveis).assign(
            regime=g, variavel=var.variaveis, n_efetivo=var.n_efetivo[r]) for r, g in enumerate(m.nomes)]).assign(variante=v))
        out["cargas"].append(e["cargas"].assign(variante=v))
    return {f"variantes_{k}": pd.concat(x, ignore_index=True) for k, x in out.items()}


def carregar_variante(tabelas: dict[str, pd.DataFrame], nome: str) -> tuple[VarRegimes, np.ndarray, pd.DataFrame]:
    """(VAR por regime, matriz de transição, probabilidades suavizadas) de uma variante gravada no conjunto."""
    f = lambda k: tabelas[f"variantes_{k}"][lambda d: d.variante == nome]  # noqa: E731
    if f("resumo").empty:
        raise KeyError(f"variante desconhecida: {nome}")
    P = f("transicao").pivot(index="ordem_de", columns="ordem_para", values="probabilidade").to_numpy()
    nomes = f("transicao").drop_duplicates("ordem_de").sort_values("ordem_de").de.tolist()
    p, co, S = int(f("resumo").defasagens_var.iloc[0]), f("var"), f("covariancias")
    termos = [f"{v}@{l}" for l in range(1, p + 1) for v in NUCLEO]
    t = {c: np.stack([co[co.regime == g].pivot(index="equacao", columns="termo", values=c).loc[NUCLEO, ["constante", *termos]]
                      .to_numpy() for g in nomes]) for c in ("coeficiente", "erro_padrao")}
    n = S.groupby("regime").n_efetivo.first()[nomes].to_numpy()
    A, vazio = t["coeficiente"][:, :, 1:], np.full((len(nomes), len(NUCLEO)), np.nan)
    var = VarRegimes(list(NUCLEO), p, t["coeficiente"][:, :, 0], A,
                     np.stack([S[S.regime == g].set_index("variavel").loc[NUCLEO, NUCLEO].to_numpy() for g in nomes]),
                     t["erro_padrao"][:, :, 0], t["erro_padrao"][:, :, 1:], vazio, vazio, n,
                     A_media=np.tensordot(n / n.sum(), A, axes=1))
    prob = f("indice").pivot(index="mes", columns="regime", values="probabilidade")[nomes]
    return var, P, prob


def calibrar(cfg: Regimes, macro: pd.DataFrame, conj: ConjuntoParametros, focus_vigente: pd.DataFrame,
             cambio_mensal: pd.Series, apoio: pd.Series | None = None) -> dict:
    M, base = "regimes", pd.Period(conj.data_base, "M")
    coefs_sat, pdc = conj.tabelas["satelites_coeficientes"], conj.tabelas["pd_celula"]
    padrao, credito = cfg.indice_padrao, cfg.indice_padrao == "credito"
    e = (estimar_credito(cfg, macro, conj.semente, coefs_sat, pdc, conj.tabelas["pd_celula_mensal"]) if credito else
         estimar(cfg.model_copy(update={"variaveis_indice": cfg.variantes_indice[padrao]}), macro, conj.semente))
    y, cargas, expl, m, sel, var = (e[k] for k in ("y", "cargas", "expl", "m", "sel", "var"))
    coefs = registrar(conj, M, e)
    dados = macro[NUCLEO]
    outras = {k: v for k, v in cfg.variantes_indice.items() if k != padrao}
    est_v = {padrao: e} | dict(zip(outras, paralelo.mapear(estimar, [
        (cfg.model_copy(update={"variaveis_indice": v}), macro, conj.semente) for v in outras.values()])))
    conj.tabelas |= tabelas_variantes(est_v, {k: coefs if k == padrao else registrar(conj, f"regimes_{k}", x)
                                              for k, x in est_v.items()}, padrao)
    pontes = pontes_spread(macro)
    for r in pontes.itertuples():
        conj.parametro(M, f"ponte_{r.termo}", r.serie, r.coeficiente, r.n, "MQO do spread da modalidade", erro_padrao=r.erro_padrao)
    livre, est = simular_da_data_base(var, m, dados, cfg, conj.semente)
    alvos = ancoras_focus(focus_vigente, macro, cambio_mensal, conj.data_base)
    anc, desloc = ancorar(livre, var, alvos, base)
    cob, det = cobertura_historica(var, m, dados, conj.semente)
    crises = conferir_crises(m.suavizadas)
    apoio_txt = np.nan
    if apoio is not None:
        c = pd.concat([y, apoio], axis=1, join="inner").dropna()
        apoio_txt = float(c.iloc[:, 0].corr(c.iloc[:, 1])) if len(c) > 3 else np.nan
    if credito:
        w = indice_credito.pesos_celulas(pdc)
        partes = [indice_credito.medias_por_regime(x["m"].suavizadas, macro, e["prevista"], e["observada"]).assign(indice=k)
                  for k, x in est_v.items()]
        sim = simular_por_regime(e, macro, pontes, coefs_sat, w, conj.semente)
        conj.tabelas |= {"regimes_medias_credito": pd.concat(partes, ignore_index=True), "regimes_simulados": sim}
        for r in sim.itertuples():
            conj.parametro(M, "pd_agregada_ano_2", r.regime, r.pd_ano_2, 1000, "satélites na trajetória média com o regime imposto (%); intervalo "
                           "entre o 1º e o 3º ano", ic=(min(r.pd_ano_1, r.pd_ano_2, r.pd_ano_3), max(r.pd_ano_1, r.pd_ano_2, r.pd_ano_3)))
    fr = np.stack([(est == r).mean(axis=0) for r in range(m.k)], axis=1)
    conj.tabelas |= {
        "indice_estresse": m.suavizadas.add_prefix("prob_").assign(indice=y).rename_axis("mes").reset_index().astype({"mes": str}),
        "indice_cargas": cargas.assign(variancia_explicada=expl), "regimes_selecao": sel,
        "regimes_transicao": pd.DataFrame(m.P, columns=m.nomes).assign(de=m.nomes, duracao_meses=m.duracao)[
            ["de", *m.nomes, "duracao_meses"]],
        "regimes_crises": crises, "regimes_episodios": pd.DataFrame(episodios(m.suavizadas), columns=["inicio", "fim"]),
        "var_criterios": var.criterios, "var_coeficientes": coefs,
        "var_covariancias": pd.concat([pd.DataFrame(var.S[r], columns=var.variaveis).assign(regime=reg, variavel=var.variaveis)
                                       for r, reg in enumerate(m.nomes)], ignore_index=True),
        "regimes_medias": pd.DataFrame(var.medias, columns=var.variaveis).assign(regime=m.nomes, meses=var.n_efetivo),
        "pontes_spread": pontes, "focus_ancoras": alvos.astype({"mes": str}),
        "focus_deslocamento": pd.DataFrame(desloc, columns=var.variaveis).assign(mes=[str(base + h + 1) for h in range(len(desloc))]),
        "simulacao_leque": pd.concat([leque(livre, var.variaveis, base, "livre"), leque(anc, var.variaveis, base, "Focus")],
                                     ignore_index=True),
        "simulacao_regimes": pd.DataFrame(fr, columns=m.nomes).assign(mes=[str(base + h + 1) for h in range(len(fr))]),
        "cobertura_12m": cob, "cobertura_12m_detalhe": det,
        "apoio_externo": pd.DataFrame([{"serie": "spread de corporativos da América Latina", "uso": "apoio, fora das estimações",
                                        "correlacao_com_indice": apoio_txt}])}
    if credito:
        conj.premissa("Índice de estresse de crédito: macro pesado pelo efeito na PD agregada (coeficientes dos satélites com as defasagens, "
                      "média pela carteira). Desemprego, Selic real e spreads entram como desvio da tendência HP "
                      f"(λ = {cfg.lambda_hp:g}): em nível, o juro real domina e o pior regime vira 2005-07, sem PD observada.")
        conj.premissa("Regimes: a transformação do índice e o número de regimes foram escolhidos para o pior regime cumprir o critério de aceite "
                      "(PD agregada mais alta, desemprego e spread em alta, atividade em queda, 2015-16 incluído); cumprir o critério não é teste "
                      "independente. O 4º regime só entraria se isolasse o choque com estímulo de 2020.")
        conj.premissa(f"Regimes: a PD agregada implícita por regime usa só os meses com PD observada (desde {e['observada'].index[0]}); antes "
                      "disso os satélites extrapolam para um juro real secularmente mais alto.")
        conj.premissa("Regimes: 2008-09 e 2020 deixam de ser crise de crédito, porque o estímulo segurou a PD; o VaR nas variantes por "
                      "componente principal cobre essa leitura.")
        conj.premissa(f"VAR do índice de crédito: encolhido com peso de {cfg.encolhimento_var_credito:g} observações e com intercepto que leva à "
                      "média observada de cada regime.")
        conj.premissa(f"Variantes do índice: além do de crédito, as {len(est_v) - 1} por componente principal da sessão 3a (lista recuperada da "
                      "transcrição daquela sessão e conferida: completa), cada uma com seus regimes e VAR. A '3var' era o índice padrão "
                      "até a sessão 3b, escolhida por separar as crises conhecidas.")
    conj.premissa(f"Regime de crise interpretável = o de maior média do índice, presente em até {MAX_CRISE:.0%} dos meses.")
    conj.premissa(f"VAR do regime nas variantes: encolhido para o VAR agrupado com peso de {cfg.encolhimento_var:g} observações; raio espectral "
                  f"limitado a {cfg.raio_maximo:g}; desemprego simulado com piso de {PISOS['desemprego']:g}%.")
    conj.premissa("Os regimes seguem uma cadeia exógena: a trajetória macro simulada não altera a probabilidade de transição.")
    conj.premissa("Focus: IPCA, Selic e câmbio em dezembro; PIB anual como variação em 12 meses da atividade em dezembro; variáveis "
                  "sem expectativa não são deslocadas; após a última âncora o ajuste decai com a persistência do VAR médio.")
    conj.premissa("Desemprego antes de 03/2012: PME deslocada pela diferença média para a PNADC no período comum (até 02/2016).")
    conj.premissa("Spread de corporativos da América Latina só como apoio (série desde 12/2023), fora de toda estimação.")
    return {"modelo": m, "var": var, "livre": livre, "ancorada": anc, "estados": est, "pontes": pontes, "indice": y}
