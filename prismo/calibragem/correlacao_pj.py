"""Correlação de ativos da PJ, dos retornos mensais das companhias listadas e canceladas (desde 02/2004).

1. Retorno de ativo. O painel do KMV só tem o valor do ativo por trimestre, e a variação dele inclui dívida nova e emissões;
   a frequência mensal vem do retorno da ação, convertido pela relação de Merton com o V do KMV:
       r_V = r_E · E / (V · N(d1)),   d1 = DD + σ_V  (T = 1),   com E, V, DD e σ_V do último trimestre anterior ao mês.
   Sem KMV: r_V = r_E · E / (E + D), D = ativo total - patrimônio líquido do último balanço recebido (opção de default
   desprezada: N(d1) = 1). Sem balanço (antes de 2011 ou companhia fora da base): a primeira alavancagem conhecida da
   companhia; na falta, a mediana da seção no ano; na falta, a da seção. A variação trimestral de V fica só como conferência.
2. Fatores. Com z = retorno padronizado da companhia (aparado):
       z_it = β_i F_t + γ_i G_{s(i),t} + ε_it,   F, G ~ N(0, 1) independentes, Var(ε_i) = 1 - β_i² - γ_i²,
   por máxima verossimilhança (EM) com os dados ausentes tratados exatamente. Seção com menos companhias que o mínimo não
   tem fator próprio identificável.
3. Correlação de ativos da seção (par médio): ρ_s = β̄_s² + γ̄_s². Encolhida: ρ*_s = w ρ_s + (1 - w) ρ_agregado,
   w = N_s / (N_s + min_companhias · meses_encolhimento), N_s = companhias-mês da seção. Seção sem fator próprio entra com
   ρ_s = β̄_s² + γ² do agregado. Agregado = média das seções com fator, ponderada pelas companhias-mês.
4. Crise e fora dela: a mesma estimação com cada mês pesado pela probabilidade suavizada do regime e os retornos
   padronizados dentro do regime.
5. Acoplamento ao macro: F_t e G_{s,t} (médias a posteriori) regredidos no nível do índice de estresse e das variáveis do
   VAR e nas suas variações mensais, contemporâneas e futuras (o mercado antecipa o macro; o motor conhece a trajetória
   inteira). Seleção pelo BIC com sinais impostos, até 4 variáveis e t Newey-West. A parte explicada (R²) entra pelo macro;
   o resíduo vira fator de mercado e fator de seção próprios:
       ρ_macro = β̄² R²_F + γ̄² R²_G,   ρ_residual = ρ* - ρ_macro.
Erros-padrão por reamostragem de blocos de meses. Médio e pequeno porte: Parte 2 (correlacao_filme.py).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

from prismo.calibragem import paralelo
from prismo.calibragem.config import CorrelacaoPJ, Satelites
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.macro import NUCLEO
from prismo.calibragem.satelites import ajustar
from prismo.coleta import kmv
from prismo.coleta.comum import Contexto

SINAIS = {"indice": -1, "atividade": 1, "desemprego": -1, "selic_real": -1, "ipca": -1, "cambio": -1, "icbr": 1, "imoveis": 1,
          "spread": -1}
VAR_MINIMA = 0.05          # piso da variância idiossincrática


# ------------------------------------------------------------------ retornos de ativo
def _raiz14(cnpj: pd.Series) -> pd.Series:
    return kmv.cnpj_raiz(cnpj).astype(object)


def alavancagem_kmv(painel: pd.DataFrame) -> pd.DataFrame:
    """(cnpj_raiz, data, razao): r_V / r_E pelo Merton."""
    d = painel[painel.V.notna() & painel.E.notna() & painel.DD.notna()].copy()
    d["razao"] = (d.E / (d.V * norm.cdf(d.DD.astype(float) + d.sigma_V.astype(float)))).clip(0.01, 1.0)
    d["cnpj_raiz"] = _raiz14(d.cnpj)
    return d[["cnpj_raiz", "data", "razao"]].drop_duplicates(["cnpj_raiz", "data"], keep="last")


def alavancagem_balanco(escores: pd.DataFrame) -> pd.DataFrame:
    """(cnpj_raiz, data = recebimento, divida)."""
    d = escores[escores.AT.notna() & escores.PL.notna()].assign(divida=lambda x: (x.AT - x.PL).clip(lower=0.0))
    d["cnpj_raiz"], d["data"] = _raiz14(d.cnpj), pd.to_datetime(d.dt_receb.fillna(d.data_balanco + pd.Timedelta(days=90)))
    return d.sort_values(["data", "data_balanco"])[["cnpj_raiz", "data", "divida"]].drop_duplicates(["cnpj_raiz", "data"], keep="last")


def retornos_de_ativo(ret: pd.DataFrame, painel: pd.DataFrame, escores: pd.DataFrame, cfg: CorrelacaoPJ, data_base) -> pd.DataFrame:
    """mes, cnpj_raiz, secao_cnae, retorno_ativo e a fonte da alavancagem."""
    r = ret[~ret.parcial & (ret.pregoes >= cfg.min_pregoes) & ret.secao_cnae.notna()].copy()
    r["mes"] = pd.PeriodIndex(r.mes, freq="M")
    r = r[(r.mes >= pd.Period(cfg.inicio, "M")) & (r.mes <= pd.Period(data_base, "M"))]
    r = r[r.groupby("cnpj_raiz").mes.transform("size") >= cfg.min_meses]
    r["inicio"] = r.mes.dt.start_time.astype("datetime64[ns]")
    r = r.sort_values("inicio")
    k = alavancagem_kmv(painel).assign(data=lambda x: x.data.astype("datetime64[ns]")).sort_values("data")
    b = alavancagem_balanco(escores).assign(data=lambda x: x.data.astype("datetime64[ns]"))
    r = pd.merge_asof(r, k, left_on="inicio", right_on="data", by="cnpj_raiz", tolerance=pd.Timedelta(days=190)).drop(columns="data")
    r = pd.merge_asof(r, b, left_on="inicio", right_on="data", by="cnpj_raiz", tolerance=pd.Timedelta(days=550)).drop(columns="data")
    bal = (r.vm_anterior / (r.vm_anterior + r.divida)).where(r.vm_anterior > 0).clip(0.01, 1.0)
    r["fonte"] = np.select([r.razao.notna(), bal.notna()], ["KMV", "balanço"], "")
    r["razao"] = r.razao.fillna(bal)
    primeira = r.dropna(subset=["razao"]).groupby("cnpj_raiz").razao.first()
    ano = r.inicio.dt.year
    por_ano = r.razao.groupby([r.secao_cnae, ano]).transform("median")
    for nome, v in (("primeira da companhia", r.cnpj_raiz.map(primeira)), ("mediana da seção no ano", por_ano),
                    ("mediana da seção", r.groupby("secao_cnae").razao.transform("median")),
                    ("mediana geral", pd.Series(r.razao.median(), index=r.index))):
        falta = r.razao.isna() & v.notna()
        r.loc[falta, "fonte"], r.loc[falta, "razao"] = nome, v[falta]
    r["retorno_ativo"] = r.retorno * r.razao
    return r[["mes", "cnpj_raiz", "secao_cnae", "retorno", "razao", "fonte", "retorno_ativo"]]


def matriz(r: pd.DataFrame, cfg: CorrelacaoPJ, col: str = "retorno_ativo") -> tuple[pd.DataFrame, pd.Series]:
    """(meses x companhias, aparada e ainda não padronizada; seção de cada companhia)."""
    X = r.pivot(index="mes", columns="cnpj_raiz", values=col)
    med = X.median()
    mad = 1.4826 * (X - med).abs().median()
    X = X.loc[:, mad > 0]
    med, mad = med[X.columns], mad[X.columns]
    return X.clip(med - cfg.corte_mad * mad, med + cfg.corte_mad * mad, axis=1), \
        r.drop_duplicates("cnpj_raiz", keep="last").set_index("cnpj_raiz").secao_cnae.reindex(X.columns)


# ------------------------------------------------------------------ modelo de fatores
@dataclass
class ModeloFatores:
    beta: np.ndarray
    gama: np.ndarray           # zero nas companhias de seção sem fator
    secao: np.ndarray          # índice do fator de seção (-1 = sem)
    fatores: np.ndarray        # T x (1 + S), médias a posteriori
    log_veros: float
    iteracoes: int


def padronizar(X: np.ndarray, w: np.ndarray) -> np.ndarray:
    W = np.isfinite(X) * w[:, None]
    n = W.sum(axis=0)
    m = np.where(np.isfinite(X), X, 0.0)
    media = (W * m).sum(axis=0) / n
    dp = np.sqrt((W * (m - media) ** 2).sum(axis=0) / n)
    return (X - media) / np.where(dp > 0, dp, np.nan)


def ajustar_fatores(Z: np.ndarray, secao: np.ndarray, w: np.ndarray | None = None, inicial: tuple | None = None,
                    max_iter: int = 600, tol: float = 1e-4) -> ModeloFatores:
    """EM acelerado (SQUAREM) do modelo de mercado + seção. `Z`: T x N padronizada, NaN = ausente; `w`: peso de cada mês.

    Para quando a maior variação de carga em um passo do EM fica abaixo de `tol`. O critério é nas cargas, e não na
    verossimilhança: com parada frouxa as reamostras ficam presas ao ponto de partida e o erro-padrão sai subestimado."""
    T, N = Z.shape
    S, w = int(secao.max()) + 1, np.ones(T) if w is None else w
    obs = np.isfinite(Z)
    z, O = np.where(obs, Z, 0.0), obs.astype(float)
    tem, I, idx = secao >= 0, np.arange(N), np.maximum(secao, 0)
    D = (secao[:, None] == np.arange(S)).astype(float)
    peso = O * w[:, None]
    pz, n_i = peso * z, peso.sum(axis=0)
    z2, n_t, zq = (peso * z ** 2).sum(axis=0), O.sum(axis=1), z ** 2 * O

    def passo(x):
        """Um passo do EM: (novos parâmetros, log-verossimilhança em x, fatores a posteriori em x)."""
        b, g, psi = x[0], x[1], np.maximum(np.exp(x[2]), VAR_MINIMA)
        # precisão a posteriori em seta (mercado x seções diagonais): inversa e determinante fechados
        A00, A0, As = 1 + O @ (b ** 2 / psi), O @ (D * (b * g / psi)[:, None]), 1 + O @ (D * (g ** 2 / psi)[:, None])
        q = A0 / As
        k = A00 - (A0 * q).sum(axis=1)
        h0, hs = z @ (b / psi), z @ (D * (g / psi)[:, None])
        f0 = (h0 - (q * hs).sum(axis=1)) / k
        fs = hs / As - q * f0[:, None]
        ll = float(-0.5 * (w * (zq @ (1 / psi) - h0 * f0 - (hs * fs).sum(axis=1) + np.log(k) + np.log(As).sum(axis=1)
                                + O @ np.log(psi) + n_t * np.log(2 * np.pi))).sum())
        a11, c1 = peso.T @ (1 / k + f0 ** 2), pz.T @ f0
        a22 = (peso.T @ (1 / As + q ** 2 / k[:, None] + fs ** 2))[I, idx]
        a12, c2 = (peso.T @ (f0[:, None] * fs - q / k[:, None]))[I, idx], (pz.T @ fs)[I, idx]
        det = np.where(tem, a11 * a22 - a12 ** 2, 1.0)
        nb = np.where(tem, (a22 * c1 - a12 * c2) / det, c1 / a11)
        ng = np.where(tem, (a11 * c2 - a12 * c1) / det, 0.0)
        return np.array([nb, ng, np.log(np.maximum((z2 - nb * c1 - ng * c2) / n_i, VAR_MINIMA))]), ll, np.column_stack([f0, fs])

    b, g = (np.full(N, 0.5), np.where(tem, 0.3, 0.0)) if inicial is None else inicial
    x = np.array([b, g, np.log(np.maximum(1 - b ** 2 - g ** 2, VAR_MINIMA))])
    it = 0
    while it < max_iter:
        x1, ll, _ = passo(x)
        x2, ll1, _ = passo(x1)
        it += 2
        if np.abs(x2[:2] - x1[:2]).max() < tol:
            x = x2
            break
        r, v = x1 - x, x2 - 2 * x1 + x
        a = min(-np.sqrt((r ** 2).sum() / max((v ** 2).sum(), 1e-300)), -1.0)
        y = x - 2 * a * r + a ** 2 * v
        y, lly, _ = passo(y)              # estabiliza a extrapolação
        it += 1
        x = y if np.isfinite(lly) and lly >= ll1 else x2
    _, ll, f = passo(x)
    b, g = x[0].copy(), x[1].copy()
    # orientação: carga média positiva
    if b.sum() < 0:
        b, f[:, 0] = -b, -f[:, 0]
    for s in range(S):
        m = secao == s
        if g[m].sum() < 0:
            g[m], f[:, s + 1] = -g[m], -f[:, s + 1]
    return ModeloFatores(b, g, np.asarray(secao), f, ll, it)


def correlacoes(m: ModeloFatores, letra: np.ndarray, com_fator: list[str], n_obs: np.ndarray, k0: float) -> pd.DataFrame:
    """Correlação por seção, bruta e encolhida; a linha 'agregado' é a média das seções com fator."""
    linhas = []
    for s in sorted(set(letra)):
        i = letra == s
        w = n_obs[i]
        linhas.append({"secao": s, "companhias": int(i.sum()), "companhias_mes": float(w.sum()), "beta2": np.average(m.beta[i], weights=w) ** 2,
                       "gama2": np.average(m.gama[i], weights=w) ** 2 if s in com_fator else np.nan})
    t = pd.DataFrame(linhas)
    a = t[t.secao.isin(com_fator)]
    ab, ag = (float(np.average(a[c], weights=a.companhias_mes)) for c in ("beta2", "gama2"))
    t = pd.concat([t, pd.DataFrame([{"secao": "agregado", "companhias": len(letra), "companhias_mes": float(n_obs.sum()), "beta2": ab,
                                     "gama2": ag}])], ignore_index=True)
    t["fator_proprio"] = t.gama2.notna()
    t["rho_bruto"] = t.beta2 + t.gama2.fillna(ag)
    t["peso_proprio"] = np.where(t.secao == "agregado", 1.0, t.companhias_mes / (t.companhias_mes + k0))
    for c, x, alvo in (("beta2_encolhido", t.beta2, ab), ("gama2_encolhido", t.gama2.fillna(ag), ag)):
        t[c] = t.peso_proprio * x + (1 - t.peso_proprio) * alvo
    t["rho"] = t.beta2_encolhido + t.gama2_encolhido
    return t


def _estimar(X: np.ndarray, letra: np.ndarray, com_fator: list[str], w: np.ndarray, k0: float, inicial: tuple | None,
             min_meses: float) -> tuple[pd.DataFrame, ModeloFatores, np.ndarray]:
    ok = (np.isfinite(X) * w[:, None]).sum(axis=0) >= min_meses
    ok[ok] = np.isfinite(padronizar(X[:, ok], w)).any(axis=0)  # retorno constante não tem correlação
    sec = np.array([com_fator.index(s) if s in com_fator else -1 for s in letra])
    m = ajustar_fatores(padronizar(X[:, ok], w), sec[ok], w, None if inicial is None else tuple(v[ok] for v in inicial))
    return correlacoes(m, letra[ok], com_fator, (np.isfinite(X[:, ok]) * w[:, None]).sum(axis=0), k0), m, ok


def _reamostrar(X, letra, com_fator, pesos, k0, iniciais, minimos, bloco, semente) -> list[pd.Series]:
    """Uma reamostra de blocos de meses: ρ encolhido em cada conjunto de pesos."""
    rng, T = np.random.default_rng(semente), len(X)
    i = (rng.integers(0, T - bloco + 1, T // bloco + 1)[:, None] + np.arange(bloco)).ravel()[:T]
    return [_estimar(X[i], letra, com_fator, w[i], k0, ini, mi)[0].set_index("secao").rho
            for w, ini, mi in zip(pesos, iniciais, minimos)]


# ------------------------------------------------------------------ macro
def candidatas(macro: pd.DataFrame, indice: pd.Series, antecipacao: int) -> pd.DataFrame:
    """Níveis (contemporâneos) e variações mensais de 0 a `antecipacao` meses à frente: 'var@nivel' e 'var@d+h'."""
    b = macro[NUCLEO].assign(indice=indice)
    out = {f"{v}@nivel": b[v] for v in b}
    for v in b:
        for h in range(antecipacao + 1):
            out[f"{v}@d+{h}"] = b[v].diff().shift(-h)
    return pd.DataFrame(out)


def acoplar(fatores: pd.DataFrame, cand: pd.DataFrame) -> pd.DataFrame:
    """Regressão de cada fator no macro; R² = parte que entra pelo macro. Sem variável aceita, R² = 0."""
    linhas, cfg = [], Satelites()
    for c in fatores:
        d = cand.join(fatores[c].rename("y"), how="inner").dropna()
        y, X = d.pop("y"), d
        y = (y - y.mean()) / y.std(ddof=0)
        m = ajustar(y, X, SINAIS, cfg)
        if m is None:
            linhas.append({"fator": c, "termo": "constante", "coeficiente": 0.0, "erro_padrao": 1 / np.sqrt(len(y)), "r2": 0.0, "n": len(y)})
            continue
        for nome, v, s in zip(["constante", *m["colunas"]], m["coef"], m["ep"]):
            linhas.append({"fator": c, "termo": nome, "coeficiente": v, "erro_padrao": s, "r2": m["r2"], "n": len(y)})
    return pd.DataFrame(linhas)


# ------------------------------------------------------------------ Basileia
def faixa_basileia(pd_12m) -> np.ndarray:
    """Correlação da fórmula IRB para corporativo (Basileia, CRE31): 0,12 a 0,24, decrescente na PD."""
    k = (1 - np.exp(-50 * np.asarray(pd_12m, dtype=float))) / (1 - np.exp(-50))
    return 0.12 * k + 0.24 * (1 - k)


def conferencia_trimestral(painel: pd.DataFrame, letra: pd.Series, cfg: CorrelacaoPJ) -> tuple[float, int]:
    """Correlação média entre pares da variação trimestral do V do KMV (inclui dívida nova e emissões)."""
    d = painel[painel.V.notna()].assign(cnpj_raiz=lambda x: _raiz14(x.cnpj))
    V = np.log(d.drop_duplicates(["data", "cnpj_raiz"]).pivot(index="data", columns="cnpj_raiz", values="V").astype(float)).diff()
    V = V.loc[:, V.notna().sum() >= 16]
    med = V.median()
    mad = 1.4826 * (V - med).abs().median()
    C = V.clip(med - cfg.corte_mad * mad, med + cfg.corte_mad * mad, axis=1).corr(min_periods=16).to_numpy()
    x = C[np.triu_indices(len(C), 1)]
    return float(np.nanmean(x)), V.shape[1]


def calibrar(ctx: Contexto, cfg: CorrelacaoPJ, macro: pd.DataFrame, reg: dict, conj: ConjuntoParametros) -> pd.DataFrame:
    pub = Path(ctx.dir)
    painel, escores = (pd.read_parquet(pub / "snapshot_kmv" / f"{a}.parquet") for a in ("kmv_painel", "escores_painel"))
    painel = painel[pd.to_datetime(painel.data) <= pd.Timestamp(conj.data_base)]
    r = retornos_de_ativo(ctx.ler("retornos", "companhias_mensal"), painel, escores, cfg, conj.data_base)
    Xd, secao = matriz(r, cfg)
    X, letra = Xd.to_numpy(float), secao.to_numpy(str)
    media = pd.Series(np.isfinite(X).sum(axis=0)).groupby(letra).sum() / len(X)
    com = sorted(media.index[media >= cfg.min_companhias])
    prob = reg["modelo"].suavizadas.iloc[:, -1].reindex(Xd.index)
    prob = prob.fillna(0.0).to_numpy()
    k0 = cfg.min_companhias * cfg.meses_encolhimento
    pesos, minimos = [np.ones(len(X)), prob, 1 - prob], [cfg.min_meses, cfg.min_meses_regime, cfg.min_meses]
    res = [_estimar(X, letra, com, w, k0, None, mi) for w, mi in zip(pesos, minimos)]
    iniciais = []
    for _, m, ok in res:
        b, g = np.full(len(letra), 0.5), np.where(np.isin(letra, com), 0.3, 0.0)
        b[ok], g[ok] = m.beta, m.gama
        iniciais.append((b, g))
    boot = paralelo.mapear(_reamostrar, [(X, letra, com, pesos, k0, iniciais, minimos, cfg.bloco_meses, conj.semente + 1 + i)
                                         for i in range(cfg.reamostragens)])
    nomes = ["geral", "crise", "fora_da_crise"]
    t = res[0][0]
    for j, nome in enumerate(nomes):
        a, B = res[j][0].set_index("secao"), pd.DataFrame([x[j] for x in boot])
        t[f"rho_{nome}"] = t.secao.map(a.rho)
        t[f"ep_{nome}"] = t.secao.map(B.std(ddof=1))
        lo, hi = B.quantile(0.025), B.quantile(0.975)
        t[f"ic_inf_{nome}"] = np.minimum(t.secao.map(lo), t[f"rho_{nome}"])
        t[f"ic_sup_{nome}"] = np.maximum(t.secao.map(hi), t[f"rho_{nome}"])
        t[f"companhias_mes_{nome}"] = t.secao.map(a.companhias_mes)
    dif = pd.DataFrame([x[1] - x[2] for x in boot])
    t["dif_crise"] = t.rho_crise - t.rho_fora_da_crise
    t["ep_dif_crise"] = t.secao.map(dif.std(ddof=1))

    m = res[0][1]
    fat = pd.DataFrame(m.fatores, index=Xd.index, columns=["mercado", *[f"secao_{s}" for s in com]])
    ac = acoplar(fat, candidatas(macro, reg["indice"], cfg.antecipacao_maxima))
    r2 = ac.groupby("fator").r2.first()
    r2s = t.secao.map(lambda s: r2.get(f"secao_{s}", np.nan))
    r2s = r2s.fillna(np.average([r2[f"secao_{s}"] for s in com], weights=[media[s] for s in com]))
    t["rho_macro"] = t.beta2_encolhido * r2["mercado"] + t.gama2_encolhido * r2s
    t["rho_residual"] = t.rho - t.rho_macro
    # correlação IRB com a PD média histórica da célula Grande da seção
    ag, cel = conj.tabelas["agrupamentos"], conj.tabelas["pd_celula"].set_index("celula").pd_12m_media
    pdg = ag[ag.porte == "Grande"].drop_duplicates("cnae_secao").set_index("cnae_secao").celula.map(cel)
    pdg["agregado"] = cel["PJ|TOTAL"]
    t["pd_media_grande"] = t.secao.map(pdg).fillna(pdg["agregado"])
    t["rho_basileia"] = faixa_basileia(t.pd_media_grande)
    t["dentro_da_faixa"] = t.rho.between(0.12, 0.24)

    M, met = "correlacao_pj", "EM de mercado + seção sobre retornos de ativo; blocos de 12 meses"
    for x in t.itertuples():
        for nome in nomes:
            conj.parametro(M, f"rho_ativos_{nome}", f"PJ|{x.secao}|Grande", getattr(x, f"rho_{nome}"), getattr(x, f"companhias_mes_{nome}"),
                           met + ("" if x.fator_proprio else "; seção sem fator próprio, encolhida para o agregado"),
                           erro_padrao=getattr(x, f"ep_{nome}"), ic=(getattr(x, f"ic_inf_{nome}"), getattr(x, f"ic_sup_{nome}")))
        esc = x.ep_geral / x.rho
        for nome, v in (("rho_macro", x.rho_macro), ("rho_residual", x.rho_residual)):
            conj.parametro(M, nome, f"PJ|{x.secao}|Grande", v, x.companhias_mes, "parte explicada pelo macro (R² dos fatores) e resíduo; "
                           "erro-padrão proporcional ao da correlação total", erro_padrao=v * esc)
    for x in ac.itertuples():
        conj.parametro(M, f"acoplamento_{x.termo}", x.fator, x.coeficiente, x.n, "MQO do fator padronizado no macro, Newey-West(12)",
                       erro_padrao=x.erro_padrao)
    ok = res[0][2]
    n_i = np.isfinite(X[:, ok]).sum(axis=0)
    cargas = pd.DataFrame({"cnpj_raiz": Xd.columns[ok], "secao": letra[ok], "carga_mercado": m.beta, "carga_secao": m.gama, "meses": n_i})
    cargas["ep_aproximado"] = np.sqrt((1 - m.beta ** 2 - m.gama ** 2).clip(VAR_MINIMA) / n_i)
    cv, cn = conferencia_trimestral(painel, secao, cfg)
    fontes = r.groupby("fonte").size() / len(r)
    conj.tabelas |= {"correlacao_pj": t, "correlacao_pj_cargas": cargas, "correlacao_pj_acoplamento": ac,
                     "correlacao_pj_fatores": fat.rename_axis("mes").reset_index().astype({"mes": str}),
                     "correlacao_pj_fontes": fontes.rename("fracao").reset_index(),
                     "correlacao_pj_conferencia": pd.DataFrame([{"metodo": "variação trimestral do V do KMV", "correlacao_media_pares": cv,
                                                                 "companhias": cn}])}
    conj.premissa("Correlação PJ: retorno de ativo = retorno da ação x E/(V·N(d1)) com o V do KMV; sem KMV, x E/(E + dívida contábil); sem "
                  f"balanço, alavancagem repetida ou mediana da seção ({100 * fontes.get('KMV', 0):.3f}% das observações usam o KMV e "
                  f"{100 * fontes.get('balanço', 0):.3f}% o balanço). O V trimestral não é usado direto porque inclui dívida nova e emissões.")
    conj.premissa(f"Correlação PJ: seção com menos de {cfg.min_companhias:g} companhias em média (I, M e R entre elas) não tem fator próprio; "
                  f"toda seção é encolhida para o agregado com peso N/(N + {k0:g}), N = companhias-mês.")
    conj.premissa("Correlação PJ: a das listadas vale para o porte Grande; retornos com menos de "
                  f"{cfg.min_pregoes} pregões no mês saem e os demais são aparados em ±{cfg.corte_mad:g} MAD.")
    conj.premissa(f"Correlação PJ: os fatores são ligados ao macro contemporâneo e ao de até {cfg.antecipacao_maxima} meses à frente (o mercado "
                  "antecipa); a parte explicada entra pelo macro e só o resíduo é fator próprio.")
    return t
