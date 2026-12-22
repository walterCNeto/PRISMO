"""Sensibilidades "residual_amostra" e "residual_cobertura" do fator residual; o padrão desde a 4b está em residual_motor.py.

residual_amostra (padrão na 4a): a correlação residual do filme (resíduo dentro da amostra), com o piso da correlação dos retornos de ativo nas PJ grandes.
A PD do satélite é a média condicional ao macro: PD_cond = Φ((Φ⁻¹(PD) - √ρ·Z)/√(1-ρ)), cuja média em Z é a PD.

Sensibilidade "residual_cobertura" (padrão da sessão 3c): o erro de previsão em crise entra como risco sistêmico. Ela deixou de ser o
padrão porque em 2015-16 o satélite superestimou a PD: a cobertura baixa vinha de erro para cima, e não de cauda subestimada.

Os testes condicionais (estimar até 2014 e até 2019, projetar 2015-16 e 2020-21 com o macro realizado) dão, por célula e mês,
    e_ct = Φ⁻¹(PD realizada) - Φ⁻¹(PD prevista).
A variância residual da 3b vinha do ajuste dentro da amostra e cobria pouco desses erros. Aqui:
1. s_c = raiz da média de e² nas duas janelas. O viés não é descontado: errar o nível na crise é parte do risco.
2. log s_c encolhido para a média do tipo de pessoa com intensidade λ = v/var(log s_c) (0 a 1), v = 1/(2n), n = anos de teste
   (um ano por observação independente).
3. σ_c = k_p · s_c encolhido, com k_p o menor múltiplo (>= 1) que faz a cobertura média das células do tipo p chegar ao alvo em cada
   uma das duas janelas. O intervalo é Φ(x̂ ± 1,96·σ), o do motor: macro realizado mais fator residual. ρ dado o macro = σ²/(1+σ²).
   σ_c nunca fica abaixo do desvio dentro da amostra.
4. Entre células: correlação não centrada dos erros (o viés comum conta), encolhida para a média do bloco.

O ajuste da cobertura lê o satélite como mediana (`pd_mediana` e `pd_media` guardam a diferença); no motor ele é a média.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import norm

from prismo.calibragem import correlacao_filme as cf
from prismo.calibragem.config import FatorResidual
from prismo.calibragem.conjunto import ConjuntoParametros

SENSIBILIDADE = "residual_cobertura"

Z95 = 1.959964


def erros(mensal: pd.DataFrame, piso: float) -> pd.DataFrame:
    d = mensal[~mensal.celula.str.endswith("|TOTAL")]
    q = lambda v: norm.ppf(np.clip(v, piso, 1 - piso))  # noqa: E731
    return d.assign(previsto=q(d.prevista), erro=q(d.realizada) - q(d.prevista), pessoa=d.celula.str[:2])


def encolher(s: pd.Series, anos: float) -> tuple[pd.Series, float]:
    """(desvios encolhidos no log, intensidade) dentro de um tipo de pessoa."""
    l = np.log(s.clip(lower=1e-6))
    lam = float(np.clip(1 / (2 * anos) / l.var(ddof=1), 0, 1)) if len(l) > 1 and l.var(ddof=1) > 0 else 1.0
    return np.exp((1 - lam) * l + lam * l.mean()), lam


def cobertura(e: pd.DataFrame, sigma: pd.Series) -> pd.Series:
    """Média das células, por janela, da fração de meses com |erro| <= 1,96·σ."""
    ok = e.erro.abs() <= Z95 * e.celula.map(sigma)
    return ok.groupby([e.janela, e.celula]).mean().groupby(level=0).mean()


def multiplicador(e: pd.DataFrame, s: pd.Series, alvo: float) -> float:
    """Menor k >= 1 com cobertura >= alvo em todas as janelas. A cobertura só muda em k = |erro|/(1,96·s)."""
    c = np.unique(np.r_[1.0, (e.erro.abs() / (Z95 * e.celula.map(s))).to_numpy()])
    c = c[c >= 1.0]
    a, b = 0, len(c) - 1
    while a < b:
        m = (a + b) // 2
        a, b = (a, m) if cobertura(e, s * c[m] * (1 + 1e-9)).min() >= alvo else (m + 1, b)
    return float(c[a] * (1 + 1e-9))


def correlacao_erros(e: pd.DataFrame, celulas: list[str], anos: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(matriz não centrada encolhida, resumo por bloco). Célula sem teste recebe a média do bloco."""
    X = e.assign(k=e.janela + e.mes).pivot(index="k", columns="celula", values="erro").dropna(axis=1).reindex(columns=celulas)
    A = X.to_numpy()
    q = np.sqrt(np.nansum(A ** 2, axis=0))
    with np.errstate(invalid="ignore", divide="ignore"):
        R = (np.nan_to_num(A).T @ np.nan_to_num(A)) / np.outer(q, q)
    tem, pes = X.notna().all().to_numpy(), np.array([c[:2] for c in celulas])
    C, linhas, fora = np.eye(len(celulas)), [], ~np.eye(len(celulas), dtype=bool)
    for a, b in (("PF", "PF"), ("PF", "PJ"), ("PJ", "PJ")):
        bloco = (np.outer(pes == a, pes == b) | np.outer(pes == b, pes == a)) & fora
        M = bloco & np.outer(tem, tem)
        if not M.any():
            continue
        alvo, v = float(R[M].mean()), (1 - R[M] ** 2) ** 2 / max(anos - 1, 1)
        disp = float(((R[M] - alvo) ** 2).sum())
        lam = float(np.clip(v.sum() / disp, 0, 1)) if disp > 0 else 1.0
        C[bloco] = alvo
        C[M] = lam * alvo + (1 - lam) * R[M]
        linhas.append({"bloco": f"{a} x {b}", "correlacao_media": alvo, "erro_padrao": float(np.sqrt(v.mean())), "intensidade": lam,
                       "minima": float(C[bloco].min()), "maxima": float(C[bloco].max()), "pares": int(bloco.sum() // 2), "n_ef_medio": anos})
    return pd.DataFrame(cf.positiva(C), celulas, celulas), pd.DataFrame(linhas)


def simular_cobertura(e: pd.DataFrame, sigma: pd.Series, C: pd.DataFrame, carteira: pd.Series, n: int, semente: int) -> pd.DataFrame:
    """Conferência por simulação com o fator correlacionado: cobertura média das células e da PD agregada por tipo de pessoa."""
    cel = [c for c in C if c in set(e.celula)]
    Z = np.random.default_rng(semente).standard_normal((n, len(cel))) @ np.linalg.cholesky(C.loc[cel, cel].to_numpy()).T
    S = Z * sigma[cel].to_numpy()
    out = []
    for j, d in e.groupby("janela"):
        xh, er = (d.pivot(index="mes", columns="celula", values=v)[cel] for v in ("previsto", "erro"))
        lo, hi = np.quantile(S, [0.025, 0.975], axis=0)
        ok = (er >= lo) & (er <= hi)
        for p in ("PF", "PJ"):
            i = np.array([c[:2] == p for c in cel])
            w = carteira[cel].to_numpy()[i]
            w = w / w.sum()
            real = norm.cdf((xh + er).to_numpy()[:, i]) @ w
            ag = np.array([np.quantile(norm.cdf(x[i] + S[:, i]) @ w, [0.025, 0.975]) for x in xh.to_numpy()])
            out.append({"janela": j, "pessoa": p, "cobertura_simulada": float(ok.loc[:, i].to_numpy().mean()),
                        "cobertura_agregada": float(((real >= ag[:, 0]) & (real <= ag[:, 1])).mean()),
                        "agregada_abaixo": float((real < ag[:, 0]).mean()), "agregada_acima": float((real > ag[:, 1]).mean())})
    return pd.DataFrame(out)


def calibrar(cfg: FatorResidual, conj: ConjuntoParametros) -> pd.DataFrame:
    """Põe o piso dos retornos de ativo na correlação padrão e grava a calibrada pela cobertura com o sufixo `_residual_cobertura`."""
    t, M = conj.tabelas, SENSIBILIDADE
    f = t["correlacao_filme"].set_index("celula")
    e = erros(t["teste_condicional_mensal"], cfg.piso_pd)
    e = e[e.celula.isin(f.index)]
    anos = e.groupby("celula").mes.nunique().median() / 12
    rms = np.sqrt((e.erro ** 2).groupby(e.celula).mean())
    antes = np.sqrt(f.rho_condicional / (1 - f.rho_condicional))
    celulas = [c for c in f.index if not c.endswith("|TOTAL")]
    sig, kp, lp, base, quadros = {}, {}, {}, {}, []
    for p in ("PF", "PJ"):
        i = [c for c in rms.index if c.startswith(p)]
        s, lp[p] = encolher(rms[i], anos)
        base[p] = s
        kp[p] = multiplicador(e[e.pessoa == p], s, cfg.cobertura)
        sig |= (s * kp[p]).to_dict() | {c: kp[p] * float(np.exp(np.log(s).mean())) for c in celulas if c.startswith(p) and c not in rms.index}
    sig = np.maximum(pd.Series(sig)[celulas], antes[celulas])  # o ajuste nunca reduz o risco residual
    pdc = t["pd_celula"].set_index("celula")
    pd_ref = pdc.pd_12m.reindex(celulas)
    for c in celulas:
        p, s = c[:2], float(sig[c])
        ep = np.sqrt((1 - lp[p]) / (2 * anos) + lp[p] ** 2 / (2 * anos * len(rms)))
        lo, hi = (float((s * np.exp(z * Z95 * ep)) ** 2) for z in (-1, 1))
        rho = s ** 2 / (1 + s ** 2)
        quadros.append({"celula": c, "tipo_pessoa": p, "carteira": f.carteira[c], "testada": c in rms.index, "erro_rms": rms.get(c, np.nan),
                        "sigma_antes": antes[c], "sigma": s, "rho_antes": f.rho_condicional[c], "rho": rho, "ic_inf": lo / (1 + lo), "ic_sup": hi / (1 + hi),
                        "pd_mediana": pd_ref[c], "pd_media": float(norm.cdf(norm.ppf(np.clip(pd_ref[c], 1e-9, 1 - 1e-9)) * np.sqrt(1 - rho)))})
        conj.parametro(M, "rho_condicional", c, rho, anos, "raiz do erro quadrático dos testes condicionais, encolhida no tipo de pessoa e "
                       "ajustada até a cobertura-alvo", ic=(lo / (1 + lo), hi / (1 + hi)))
    r = pd.DataFrame(quadros)
    for p in ("PF", "PJ"):
        conj.parametro(M, "multiplicador_cobertura", p, kp[p], int((e.pessoa == p).sum()), f"menor k com cobertura média >= {cfg.cobertura:.3f} nas "
                       "duas janelas; intervalo por alvo 0,900 e 0,990", ic=_faixa_k(e[e.pessoa == p], base[p], kp[p]))
        conj.parametro(M, "intensidade_encolhimento", p, lp[p], len(rms), "variância amostral do log do desvio sobre a observada", ic=(0.0, 1.0))
    C, blocos = correlacao_erros(e, celulas, anos)
    for b in blocos.itertuples():
        conj.parametro(M, "correlacao_erros_media", b.bloco, b.correlacao_media, anos, "correlação não centrada dos erros condicionais",
                       erro_padrao=b.erro_padrao)
    cob = pd.concat([cobertura(e[e.pessoa == p], s).rename("cobertura").reset_index().assign(pessoa=p, versao=v)
                     for p in ("PF", "PJ") for v, s in (("antes", antes), ("depois", sig))]
                    + [cobertura(e, s).rename("cobertura").reset_index().assign(pessoa="todas", versao=v) for v, s in (("antes", antes), ("depois", sig))])
    sim = simular_cobertura(e, sig, C, f.carteira, cfg.simulacoes, conj.semente)
    cob = cob.pivot(index=["janela", "pessoa"], columns="versao", values="cobertura").reset_index().merge(sim, on=["janela", "pessoa"], how="left")
    cob["celulas"] = cob.pessoa.map(e.drop_duplicates("celula").pessoa.value_counts()).fillna(e.celula.nunique()).astype(int)
    res = []
    for p, g in r.groupby("tipo_pessoa"):
        m = lambda c: float(np.average(g[c], weights=g.carteira))  # noqa: E731
        res.append({"tipo_pessoa": p, "celulas": len(g), "rho_antes": m("rho_antes"), "rho_depois": m("rho"), "rho_antes_mediana": g.rho_antes.median(),
                    "rho_depois_mediana": g.rho.median(), "rho_depois_minimo": g.rho.min(), "rho_depois_maximo": g.rho.max(),
                    "encolhimento": lp[p], "multiplicador": kp[p], "pd_mediana": m("pd_mediana"), "pd_media": m("pd_media")})
    novo = _filme(t["correlacao_filme"], r)
    longa = C.rename_axis("celula_a").reset_index().melt("celula_a", var_name="celula_b", value_name="correlacao")
    motor = cf.consolidar(novo, t["correlacao_pj"], t["agrupamentos"])
    alvo = motor.porte.eq(cf.GRANDE)
    q = r.set_index("celula").rho.reindex(motor.celula).to_numpy()
    maior = (alvo & (q > motor.rho_condicional)).to_numpy()
    padrao = t["correlacao_motor"].copy()
    qf = f.rho_condicional.reindex(padrao.celula).to_numpy()
    acima = (padrao.porte.eq(cf.GRANDE) & (qf > padrao.rho_condicional)).to_numpy()
    padrao["rho_retornos_de_ativo"] = padrao.rho_condicional.where(padrao.porte.eq(cf.GRANDE))
    padrao.loc[acima, "fonte"] = "filme, acima do piso dos retornos de ativo"
    padrao.loc[acima, "rho_condicional"] = qf[acima]
    padrao.loc[acima, "rho_residual"] = qf[acima] * (1 - padrao.rho_macro[acima])
    motor.loc[maior, "fonte"] = motor.fonte[maior] + "; residual pela cobertura"
    motor.loc[maior, "rho_condicional"] = q[maior]
    motor.loc[maior, "rho_residual"] = q[maior] * (1 - motor.rho_macro[maior])
    padrao["rho_residual_cobertura"] = motor.rho_condicional.to_numpy()
    conj.tabelas |= {"correlacao_motor": padrao}
    conj.tabelas |= {f"{k}_{SENSIBILIDADE}": v for k, v in (("correlacao_filme", novo), ("correlacao_celulas", longa),
                                                            ("correlacao_celulas_blocos", blocos), ("correlacao_motor", motor))}
    conj.tabelas |= {
                     "fator_residual": r, "fator_residual_resumo": pd.DataFrame(res), "fator_residual_cobertura": cob}
    conj.premissa("PD do satélite: é a MÉDIA condicional ao macro, não a mediana. O fator residual espalha a PD em torno dela sem mudar a perda "
                  "esperada.")
    conj.premissa(f"Sensibilidade residual_amostra: correlação residual do filme (resíduo dentro da amostra), com o piso da correlação dos retornos de ativo nas "
                  f"PJ grandes; o filme fica acima do piso em {int(acima.sum())} de {int(padrao.porte.eq(cf.GRANDE).sum())} seções.")
    conj.premissa("Sensibilidade residual_cobertura (padrão da sessão 3c, revertido porque em 2015-16 o satélite superestimou a PD): o erro de previsão dos "
                  "satélites em crise (2015-16 e 2020-21, viés incluído) entra como risco sistêmico. A "
                  f"variância de cada célula é ajustada até a cobertura média de {cfg.cobertura:.3f} nas duas janelas, com encolhimento no tipo de pessoa e piso no valor anterior; a "
                  "cobertura é atingida por construção e não é teste independente.")
    conj.premissa("Sensibilidade residual_cobertura: parte do erro de 2015-16 vem do treino curto (34 meses até 12/2014), que os satélites atuais não têm; a "
                  "correlação residual é conservadora.")
    z = sim.set_index(["janela", "pessoa"])
    conj.premissa("Sensibilidade residual_cobertura: calibrado célula a célula, o intervalo da PD agregada fica deslocado para cima: a PD agregada PJ realizada ficou "
                  f"abaixo dele em {z.agregada_abaixo['2015-2016', 'PJ']:.3f} dos meses de 2015-16 e acima em {z.agregada_acima['2015-2016', 'PJ']:.3f}.")
    conj.premissa("Sensibilidade residual_cobertura: nas células Grande vale o maior entre a correlação dos retornos de ativo e a da cobertura condicional.")
    conj.premissa(f"Sensibilidade residual_cobertura: entre células, correlação não centrada dos erros condicionais, com {anos:.0f} anos efetivos, encolhida para a média do bloco.")
    return r


def _faixa_k(e: pd.DataFrame, s: pd.Series, k: float) -> tuple[float, float]:
    return min(multiplicador(e, s, 0.90), k), max(multiplicador(e, s, 0.99), k)


def _filme(t: pd.DataFrame, r: pd.DataFrame) -> pd.DataFrame:
    """Refaz a partição da correlação com a nova variância residual; os agregados não mudam."""
    n = t.set_index("celula").copy()
    q = r.set_index("celula")
    soma0, su = n.rho_soma / (1 - n.rho_soma), (q.rho / (1 - q.rho)).reindex(n.index)
    sm = n.rho_macro * (1 + soma0)
    i = su.notna()
    n["rho_condicional_antes"] = n.rho_condicional
    for col, v in (("rho_macro", sm / (1 + sm + su)), ("rho_residual", su / (1 + sm + su)), ("rho_condicional", su / (1 + su)),
                   ("rho_total", (sm + su) / (1 + sm + su)), ("rho_soma", (sm + su) / (1 + sm + su)),
                   ("ic_inf_condicional", q.ic_inf), ("ic_sup_condicional", q.ic_sup)):
        n.loc[i, col] = v.reindex(n.index)[i]
    return n.reset_index()
