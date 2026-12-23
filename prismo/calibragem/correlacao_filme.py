"""Correlação pelo "filme": Vasicek nas séries de taxa de default da PF e da PJ não listada, sem contar o macro duas vezes.

1. Total. Com x_t = Φ⁻¹(PD anual_t), o Vasicek de carteira granular dá x_t ~ N(Φ⁻¹(p)/√(1-ρ), ρ/(1-ρ)); a máxima
   verossimilhança é fechada: σ² = var(x), ρ = σ²/(1+σ²), p = Φ(média(x)/√(1+σ²)). A PD do mês cobre 12 meses, então meses
   vizinhos se sobrepõem: a verossimilhança é a composta, média das 12 amostras anuais sem sobreposição (uma por mês de
   partida). O ponto é o mesmo da amostra inteira; o intervalo é o qui-quadrado de σ² com
       n_ef = anos · (1 - φ²)/(1 + φ²),   φ = autocorrelação de x em 12 meses (>= 0), mínimo de 3.
   A série é a corrigida da quebra de 2025.
2. Partição. Satélite: x̂_t = Φ⁻¹(PD anual prevista com o macro realizado); u_t = x_t - x̂_t. Com σ_m² = var(x̂), σ_u² = var(u):
       ρ_macro = σ_m²/(1+σ_m²+σ_u²),   ρ_residual = σ_u²/(1+σ_m²+σ_u²),
   e, dado o macro, o motor usa o Vasicek com ρ_cond = σ_u²/(1+σ_u²) = ρ_residual/(1-ρ_macro). A PD do satélite é o nível
   mediano: a PD média dado o macro é Φ(x̂·√(1-ρ_cond)).
3. Checagem. O macro simulado pelo VAR com regimes desde o início da amostra passa pelos satélites, soma-se o fator residual
   (AR(1) mensal com variância σ_u²) e o mesmo estimador é aplicado a cada trajetória do tamanho da amostra. A mediana de ρ
   deve cair no intervalo da estimativa total.
4. Entre células: correlação dos resíduos u, encolhida para a média do bloco (PF × PF, PF × PJ, PJ × PJ) com a intensidade de
   Schäfer-Strimmer, var(r) = (1-r²)²/(n_ef-1), n_ef = T(1-φ_iφ_j)/(1+φ_iφ_j); depois, projeção para matriz positiva definida.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import chi2, norm

from prismo.calibragem import regimes, satelites
from prismo.calibragem.config import CorrelacaoFilme
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.estat import expit, pd_anual

GRANDE = "Grande"


def probit_anual(pd_mensal, piso: float) -> np.ndarray:
    return norm.ppf(np.clip(pd_anual(pd_mensal), piso, 1 - piso))


# ------------------------------------------------------------------ Vasicek
def vasicek_mle(x: np.ndarray, passo: int = 12) -> dict:
    """MLE composta de (ρ, p) com `passo` observações sobrepostas por período; intervalo qui-quadrado de σ²."""
    x = np.asarray(x, dtype=float)
    e = x - x.mean()
    s2 = float(np.mean(e ** 2))
    anos = len(x) / passo
    phi = float(np.clip((e[passo:] * e[:-passo]).mean() / s2, 0, 0.95)) if len(x) > 2 * passo else 0.0
    n = max(anos * (1 - phi ** 2) / (1 + phi ** 2), 3.0)
    lo, hi = n * s2 / chi2.ppf(0.975, n - 1), n * s2 / chi2.ppf(0.025, n - 1)
    r = lambda v: v / (1 + v)  # noqa: E731
    return {"rho": r(s2), "ic_inf": r(lo), "ic_sup": r(hi), "erro_padrao": float(np.sqrt(2 / (n - 1)) * s2 / (1 + s2) ** 2),
            "pd_longo_prazo": float(norm.cdf(x.mean() / np.sqrt(1 + s2))), "sigma2": s2, "n_ef": n, "anos": anos}


def rho_de_trajetorias(X: np.ndarray) -> np.ndarray:
    """O mesmo estimador, por linha."""
    s2 = X.var(axis=1)
    return s2 / (1 + s2)


# ------------------------------------------------------------------ satélites
def residuos(est: pd.DataFrame, coefs: pd.DataFrame, macro: pd.DataFrame, piso: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(x observado, x̂ do satélite), meses x células, nos meses em que há os dois."""
    obs, prev = {}, {}
    for c, d in est.groupby("celula"):
        p = satelites.prever_pd(coefs, macro, c)
        s = d.set_index("mes").pd_mensal.sort_index()
        i = p.dropna().index.intersection(s.index)
        obs[c] = pd.Series(probit_anual(s[i], piso), index=i)
        prev[c] = pd.Series(probit_anual(p[i], piso), index=i)
    return pd.DataFrame(obs).sort_index(), pd.DataFrame(prev).sort_index()


def ar1(u: np.ndarray) -> float:
    e = u - u.mean()
    return float(np.clip((e[1:] @ e[:-1]) / (e @ e), 0, 0.995))


def simular_celulas(reg: dict, macro: pd.DataFrame, coefs: pd.DataFrame, u: pd.DataFrame, piso: float, n: int, semente: int,
                    ) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Por célula: (x̂ simulado, x̂ + fator residual), n x meses da célula. O macro parte do início da amostra dos satélites."""
    var, m = reg["var"], reg["modelo"]
    aquec = int(coefs.defasagem.max())
    h = macro[var.variaveis].dropna()
    ini = max(h.index[0] + var.p - 1, u.index[0] - aquec - 1)
    H = h[h.index <= ini].to_numpy(float)[-var.p:]
    p0 = m.suavizadas.loc[ini].to_numpy()
    T = (u.index[-1] - ini).n
    rng = np.random.default_rng(semente)
    Y, _ = regimes.simular(var, m.P, np.broadcast_to(H, (n, *H.shape)), np.broadcast_to(p0, (n, len(p0))), T, rng)
    sp = regimes.simular_spreads(reg["pontes"], Y, var, macro.ffill().bfill()[macro.index <= ini], rng)
    serie = {v: Y[:, :, k] for k, v in enumerate(var.variaveis)} | sp
    out = {}
    for c in u:
        q = coefs[coefs.celula == c]
        z = np.full((n, T - aquec), float(q[q.variavel == "constante"].coeficiente.iloc[0]))
        for r in q[q.variavel != "constante"].itertuples():
            z += r.coeficiente * serie[r.serie_macro][:, aquec - r.defasagem: T - r.defasagem]
        e = u[c].dropna().to_numpy()
        z = z[:, -len(e):]
        x = probit_anual(expit(z), piso)
        phi, s = ar1(e), e.std()
        w = rng.standard_normal(z.shape)
        f = np.empty_like(z)
        f[:, 0] = w[:, 0]
        for t in range(1, z.shape[1]):
            f[:, t] = phi * f[:, t - 1] + np.sqrt(1 - phi ** 2) * w[:, t]
        out[c] = (x, x + s * f)
    return out


# ------------------------------------------------------------------ entre células
def positiva(C: np.ndarray, minimo: float = 1e-4) -> np.ndarray:
    w, v = np.linalg.eigh((C + C.T) / 2)
    if w.min() >= minimo:
        return C
    A = (v * np.maximum(w, minimo)) @ v.T
    d = np.sqrt(np.diag(A))
    return A / np.outer(d, d)


def correlacao_entre_celulas(u: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """(matriz encolhida, matriz amostral, resumo por bloco)."""
    d = u.dropna()
    R, T = np.corrcoef(d.to_numpy(), rowvar=False), len(d)
    phi = np.array([ar1(d[c].to_numpy()) for c in d])
    pp = np.outer(phi, phi)
    nef = np.maximum(T * (1 - pp) / (1 + pp), 4.0)
    v = (1 - R ** 2) ** 2 / (nef - 1)
    pessoa = np.array([c[:2] for c in d])
    C, linhas = R.copy(), []
    fora = ~np.eye(len(R), dtype=bool)
    for a, b in (("PF", "PF"), ("PF", "PJ"), ("PJ", "PJ")):
        M = (np.outer(pessoa == a, pessoa == b) | np.outer(pessoa == b, pessoa == a)) & fora
        if not M.any():
            continue
        alvo = float(R[M].mean())
        disp = float(((R[M] - alvo) ** 2).sum())
        lam = float(np.clip(v[M].sum() / disp, 0, 1)) if disp > 0 else 1.0
        C[M] = lam * alvo + (1 - lam) * R[M]
        # erro-padrão da média do bloco: pares não são independentes; usa o n efetivo de um par
        linhas.append({"bloco": f"{a} x {b}", "correlacao_media": alvo, "erro_padrao": float(np.sqrt(v[M].mean())), "intensidade": lam,
                       "minima": float(C[M].min()), "maxima": float(C[M].max()), "pares": int(M.sum() // 2), "n_ef_medio": float(nef[M].mean())})
    C = positiva(C)
    return pd.DataFrame(C, d.columns, d.columns), pd.DataFrame(R, d.columns, d.columns), pd.DataFrame(linhas)


# ------------------------------------------------------------------ calibragem
def consolidar(filme: pd.DataFrame, pj: pd.DataFrame, agrup: pd.DataFrame) -> pd.DataFrame:
    """Correlação que o motor usa: Grande pela Parte 1 (seção); médio, pequeno, micro e indisponível pelo filme; PF pelo filme."""
    f, p = filme.set_index("celula"), pj.set_index("secao")
    cols = ["rho_total", "rho_macro", "rho_residual", "rho_condicional"]
    linhas = [{"tipo_pessoa": "PF", "secao": "", "porte": "", "celula": c, "fonte": "filme", **f.loc[c, cols]}
              for c in f.index if c.startswith("PF|") and not c.endswith("|TOTAL")]
    for r in agrup.itertuples():
        if r.porte == GRANDE:
            s = r.cnae_secao if r.cnae_secao in p.index else "agregado"
            v = {"rho_total": p.rho[s], "rho_macro": p.rho_macro[s], "rho_residual": p.rho_residual[s],
                 "rho_condicional": p.rho_residual[s] / (1 - p.rho_macro[s])}
            fonte = "retornos de ativo" if s != "agregado" else "retornos de ativo, agregado"
        else:
            v, fonte = f.loc[r.celula, cols].to_dict(), "filme"
        linhas.append({"tipo_pessoa": "PJ", "secao": r.cnae_secao, "porte": r.porte, "celula": r.celula, "fonte": fonte, **v})
    return pd.DataFrame(linhas)


def calibrar(cfg: CorrelacaoFilme, est: pd.DataFrame, macro: pd.DataFrame, reg: dict, conj: ConjuntoParametros) -> pd.DataFrame:
    coefs = conj.tabelas["satelites_coeficientes"]
    X, P = residuos(est, coefs, macro, cfg.piso_pd)
    U = X - P
    sim = simular_celulas(reg, macro, coefs, U, cfg.piso_pd, cfg.simulacoes, conj.semente)
    origem = coefs.drop_duplicates("celula").set_index("celula").origem
    cart = est.sort_values("mes").groupby("celula").carteira_ativa.last()
    linhas, M = [], "correlacao_filme"
    for c in X:
        i = X[c].notna()
        t, r = vasicek_mle(X.loc[i, c].to_numpy()), vasicek_mle(U.loc[i, c].to_numpy())
        sm = float(P.loc[i, c].var(ddof=0))
        su, soma = r["sigma2"], sm + r["sigma2"]
        rs, rm = rho_de_trajetorias(sim[c][1]), rho_de_trajetorias(sim[c][0])
        q = np.quantile(rs, [0.025, 0.5, 0.975])
        linhas.append({"celula": c, "tipo_pessoa": c[:2], "carteira": cart[c], "satelite": origem[c], "meses": int(i.sum()),
                       "n_ef": t["n_ef"], "pd_longo_prazo": t["pd_longo_prazo"], "rho_total": t["rho"], "ep_total": t["erro_padrao"],
                       "ic_inf": t["ic_inf"], "ic_sup": t["ic_sup"], "rho_macro": sm / (1 + soma), "rho_residual": su / (1 + soma),
                       "rho_condicional": r["rho"], "ep_condicional": r["erro_padrao"], "ic_inf_condicional": r["ic_inf"],
                       "ic_sup_condicional": r["ic_sup"], "phi_residual": ar1(U.loc[i, c].to_numpy()), "rho_soma": soma / (1 + soma),
                       "correlacao_macro_residuo": float(np.corrcoef(P.loc[i, c], U.loc[i, c])[0, 1]) if sm > 0 else 0.0,
                       "rho_simulado": q[1], "sim_inf": q[0], "sim_sup": q[2], "rho_macro_simulado": float(np.median(rm)),
                       "reproduz": bool(t["ic_inf"] <= q[1] <= t["ic_sup"])})
        x = linhas[-1]
        met = "MLE composta de Vasicek em amostras anuais sem sobreposição; qui-quadrado com n efetivo"
        conj.parametro(M, "rho_total", c, t["rho"], t["n_ef"], met, erro_padrao=t["erro_padrao"], ic=(t["ic_inf"], t["ic_sup"]))
        conj.parametro(M, "rho_condicional", c, r["rho"], r["n_ef"], "Vasicek no resíduo do satélite (fator do motor, dado o macro)",
                       erro_padrao=r["erro_padrao"], ic=(r["ic_inf"], r["ic_sup"]))
        for nome in ("rho_macro", "rho_residual"):
            conj.parametro(M, nome, c, x[nome], t["n_ef"], "partição da variância do probit; erro-padrão proporcional ao da total",
                           erro_padrao=x[nome] * t["erro_padrao"] / t["rho"])
        conj.parametro(M, "persistencia_residual", c, x["phi_residual"], x["meses"], "autocorrelação mensal do resíduo do satélite",
                       erro_padrao=float(np.sqrt((1 - x["phi_residual"] ** 2) / x["meses"])))
    t = pd.DataFrame(linhas)
    C, R, blocos = correlacao_entre_celulas(U[[c for c in U if not c.endswith("|TOTAL")]])
    for b in blocos.itertuples():
        conj.parametro(M, "correlacao_residual_media", b.bloco, b.correlacao_media, b.n_ef_medio, "correlação dos resíduos dos satélites",
                       erro_padrao=b.erro_padrao)
        conj.parametro(M, "intensidade_encolhimento", b.bloco, b.intensidade, b.pares, "Schäfer-Strimmer com n efetivo", ic=(0.0, 1.0))
    CT = correlacao_entre_celulas(X[[c for c in X if not c.endswith("|TOTAL")]])[0]
    d = t[~t.celula.str.endswith("|TOTAL")].assign(porte=lambda x: x.celula.str.split("|").str[2].fillna(""))
    cols = ["rho_total", "rho_macro", "rho_residual", "rho_condicional", "rho_simulado"]
    res = []
    for (p, porte), g in [*(((p, "todas"), g) for p, g in d.groupby("tipo_pessoa")), *d[d.tipo_pessoa == "PJ"].groupby(["tipo_pessoa", "porte"])]:
        res.append({"tipo_pessoa": p, "porte": porte, "celulas": len(g), **{c: float(np.average(g[c], weights=g.carteira)) for c in cols},
                    **{c + "_mediana": float(g[c].median()) for c in cols}, "fracao_reproduz": float(g.reproduz.mean())})
    longa = lambda A: A.rename_axis("celula_a").reset_index().melt("celula_a", var_name="celula_b", value_name="correlacao")  # noqa: E731
    conj.tabelas |= {"correlacao_filme": t, "correlacao_filme_resumo": pd.DataFrame(res), "correlacao_celulas": longa(C), "correlacao_celulas_total": longa(CT),
                     "correlacao_celulas_amostral": longa(R), "correlacao_celulas_blocos": blocos,
                     "correlacao_filme_residuos": U.rename_axis("mes").reset_index().astype({"mes": str}),
                     "correlacao_motor": consolidar(t, conj.tabelas["correlacao_pj"], conj.tabelas["agrupamentos"])}
    s = d[["reproduz"]].mean().iloc[0]
    conj.premissa("Correlação pelo filme: carteira de cada célula tratada como infinitamente granular; a taxa anual vem do estoque, que já é "
                  "uma média móvel, e por isso a correlação tende a ser subestimada.")
    conj.premissa(f"Correlação pelo filme: PD anual com piso de {100 * cfg.piso_pd:.3f}% no probit.")
    conj.premissa("Correlação pelo filme: o motor soma ao macro só o fator residual da célula (ρ dado o macro); a total é checagem. A soma "
                  f"simulada reproduz a total dentro do intervalo de 95% em {100 * s:.3f}% das células.")
    conj.premissa("Correlação por porte: Grande usa a dos retornos de ativo da seção; médio, pequeno, micro e porte não informado usam a do "
                  "filme da célula.")
    conj.premissa("Correlação entre setores padrão (setores_total): a correlação entre setores vem das taxas de default observadas (macro e resíduo juntos), com o mesmo encolhimento, e não só dos "
                  "resíduos.")
    conj.premissa("Correlação entre células: resíduos dos satélites encolhidos para a média do bloco (PF x PF, PF x PJ, PJ x PJ).")
    return t
