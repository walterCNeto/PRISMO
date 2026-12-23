"""Correlação residual calibrada DENTRO do motor: a correlação implícita na taxa de default simulada do 1º ano iguala a total do filme.

Medida. O motor (mesmo VAR com regimes, estado da data-base, âncora no Focus, satélites e fatores setoriais) dá, por cenário, a PD anual da célula
    x = Φ⁻¹(PD condicional) = (a - √ρ·Z)/√(1-ρ),   a = Φ⁻¹(PD do satélite no cenário).
O Vasicek ajustado a x tem ρ_implícita = s²/(1+s²), s² = var(x), o mesmo estimador do filme.
Calibragem. Com v = var(a), s² = (v+ρ)/(1-ρ). Impor ρ_implícita = ρ_T dá ρ = ρ_T - v·(1-ρ_T), limitada a [mínimo, 1).
Alvo ρ_T. A total do filme, com log σ encolhido para a média do tipo de pessoa (`fator_residual.encolher`, com o n efetivo mediano da total).
PJ grande. Vale o maior entre essa correlação e a dos retornos de ativo da seção.
Leitura incondicional. Mesma conta, com a variância macro de quem parte da distribuição estacionária: `rho_incondicional`.
Entre setores. A correlação é a das taxas observadas (`setores_total`), porque o fator cobre também o macro que o motor não gera no 1º ano. Do 2º ano em diante o macro
volta a variar; por isso a correlação implícita da taxa agregada ACUMULADA de 1 a 5 anos é medida e, se passar do limite superior do filme do agregado, o componente comum
do choque setorial é multiplicado por κ < 1 a partir do 2º ano (`fator_comum`).
Entre anos. Z segue um AR(1) anual por tipo de pessoa, estimado pela autocorrelação de 12 meses dos resíduos dos satélites.
A versão anterior (resíduo dentro da amostra, anos independentes) fica como sensibilidade `residual_amostra`.
"""
from __future__ import annotations

import hashlib
import inspect

import numpy as np
import pandas as pd
from scipy.special import ndtr, ndtri

from prismo.calibragem import fator_residual, regimes
from prismo.calibragem.config import CalibragemConfig, ResidualMotor
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.macro import NUCLEO

SENSIBILIDADE, EPS = "residual_amostra", 1e-9
FONTES = {
    "base": "Motor da 4a (base da comparação)", "sem_ancora": "Sem ancoragem no Focus", "var_sem_encolhimento": "VAR sem o encolhimento de 72 meses",
    "regime_sem_persistencia": "Regimes sem persistência (sorteio mensal independente)", "partida_incondicional": "Partida incondicional (10 anos antes, sem âncora)",
    "residual_mensal": "Fator residual AR(1) mensal, em vez de constante no ano", "residual_persistente": "Fator residual persistente entre anos",
    "sem_residual": "Só o macro, sem fator residual"}


def implicita(x: np.ndarray) -> np.ndarray:
    """Correlação de Vasicek ajustada às taxas (em probit) por coluna; primeira dimensão = cenários."""
    return implicita_de(x.var(axis=0))


def implicita_de(v):
    return v / (1 + v)


def correlacao_necessaria(alvo, v, minimo: float):
    return np.clip(np.asarray(alvo) - np.asarray(v) * (1 - np.asarray(alvo)), minimo, 0.99)


def codigo_motor() -> str:
    """Hash das funções do motor que entram na calibragem: vai para a versão do conjunto."""
    from prismo.motor import simulacao as S
    fs = (S.sobol, S.correlacao_setores, S.rho_por_grupo, S.persistencia_setores, S.fator_comum, S.fatores_setoriais, S.estado_estacionario, S.gerar_cenarios, S.macro_mensal, S.Satelites, S.pd_do_ano, S._grupos_nacionais)
    return hashlib.sha256("".join(inspect.getsource(f) for f in fs).encode()).hexdigest()


class Medidor:
    """PD anual das células nacionais (PF: modalidade; PJ: seção x porte) nas trajetórias do motor."""

    def __init__(self, conj: ConjuntoParametros, sensibilidade: str = "padrao"):
        from prismo.motor import simulacao as S                    # o motor importa a calibragem
        self.S, self.conj, self.sens = S, conj, sensibilidade
        self.g = S._grupos_nacionais(conj)
        self.sat = S.Satelites(conj)
        self.c = self.g.celula.map(self.sat.pos).to_numpy(int)
        self.w, self.pj = self.g.w.to_numpy(float), (self.g.tipo_pessoa == "PJ").to_numpy()

    def cenarios(self, n: int, anos: int, ancora: bool = True, modelo=None, leitura: str = "condicional"):
        from prismo.motor.config import MotorConfig
        return self.S.gerar_cenarios(self.conj, MotorConfig(cenarios=n, ancora_focus=ancora, sensibilidade=self.sens), anos, self.conj.semente, modelo=modelo, leitura=leitura)

    def macro(self, cen) -> tuple[np.ndarray, np.ndarray]:
        """(probit da PD anual, logit mensal), cenários x grupos x anos ou meses."""
        z = np.concatenate([self.sat.logit_mensal(cen, slice(i, i + 500))[:, self.c].astype(np.float32) for i in range(0, cen.n, 500)])
        return ndtri(np.clip(self.S.pd_do_ano(z.astype(float), cen.anos)[0], EPS, 1 - EPS)), z

    def fatores(self, cen) -> np.ndarray:
        return cen.normais[:, self.g.setor.map({s: i for i, s in enumerate(cen.setores)}).to_numpy(int)]

    def media(self, v: np.ndarray, p: str) -> float:
        i = self.pj if p == "PJ" else ~self.pj
        return float(np.average(np.asarray(v)[i], weights=self.w[i]))

    def agregada(self, x: np.ndarray, p: str) -> float:
        i = self.pj if p == "PJ" else ~self.pj
        return float(implicita(ndtri(ndtr(x[:, i]) @ self.w[i] / self.w[i].sum())[:, None])[0])


def condicional(a: np.ndarray, rho: np.ndarray, Z: np.ndarray) -> np.ndarray:
    r = rho.reshape(1, -1, *([1] * (a.ndim - 2)))
    return (a - np.sqrt(r) * Z) / np.sqrt(1 - r)


def acumulada(x: np.ndarray) -> np.ndarray:
    """Probit da taxa de default acumulada em todos os anos."""
    return ndtri(np.clip(1 - np.prod(1 - ndtr(x), axis=2), EPS, 1 - EPS))


# ------------------------------------------------------------------ persistência anual
def persistencia(residuos: pd.DataFrame, carteira: pd.Series) -> pd.DataFrame:
    """AR(1) anual por tipo de pessoa: autocorrelação de 12 meses média das células, com peso da carteira. O n efetivo desconta a correlação entre células."""
    linhas = []
    for p in ("PF", "PJ"):
        U = residuos[[c for c in residuos if c.startswith(p) and not c.endswith("|TOTAL")]]
        E = U - U.mean()
        phi, w = (E.shift(-12) * E).mean() / (E ** 2).mean(), carteira[U.columns] / carteira[U.columns].sum()
        R = U.corr().fillna(0).to_numpy()
        n = len(U) / 12 / float(w @ R ** 2 @ w)                     # var da média ponderada de autocorrelações com correlação r² entre células
        v = float(np.clip(w @ phi, 0, 0.95))
        ep = float(np.sqrt((1 - v ** 2) / n))
        linhas.append({"tipo_pessoa": p, "celulas": U.shape[1], "phi": v, "erro_padrao": ep, "n_ef": n, "t": v / ep, "significativa": v / ep > 1.96, "minimo": phi.min(),
                       "maximo": phi.max()})
    return pd.DataFrame(linhas)


# ------------------------------------------------------------------ fontes de amortecimento
def var_sem_encolhimento(conj: ConjuntoParametros, cfg: CalibragemConfig):
    t = conj.tabelas
    var, P, prob = regimes.carregar_variante(t, "credito")
    m = t["macro_mensal"].set_index("mes")[NUCLEO]
    m.index = pd.PeriodIndex(m.index, freq="M")
    q = prob.copy()
    q.index = pd.PeriodIndex(q.index.astype(str), freq="M")
    novo = regimes.ajustar_var(m[m.index >= pd.Period(cfg.regimes.inicio, "M")], q, cfg.regimes.model_copy(update={"encolhimento_var": 0}))
    return regimes.convergir_a_media(novo), P, prob


def amortecimento(conj: ConjuntoParametros, cfg: CalibragemConfig, rho: np.ndarray, phi: pd.Series, phi_mensal: np.ndarray) -> pd.DataFrame:
    """Correlação implícita (média das células e da taxa agregada) mudando uma fonte de cada vez, no 1º ano e acumulada em 5 anos."""
    n, md = cfg.residual_motor.cenarios_diagnostico, Medidor(conj, SENSIBILIDADE)
    var, P, prob = regimes.carregar_variante(conj.tabelas, "credito")
    pi = regimes.estacionaria(P)
    linhas = []

    def medir(nome, a, Z, r=rho):
        x = condicional(a, r, Z)
        for p in ("PF", "PJ"):
            linhas.append({"fonte": nome, "descricao": FONTES[nome], "tipo_pessoa": p, "macro_1a": md.media(implicita(a[..., 0]), p), "implicita_1a": md.media(implicita(x[..., 0]), p),
                           "agregada_1a": md.agregada(x[..., 0], p), "implicita_5a": md.media(implicita(acumulada(x)), p), "agregada_5a": md.agregada(acumulada(x), p)})
    base = md.cenarios(n, 5)
    a, z = md.macro(base)
    Z = md.fatores(base)
    medir("base", a, Z)
    medir("sem_ancora", md.macro(md.cenarios(n, 5, False))[0], Z)
    medir("var_sem_encolhimento", md.macro(md.cenarios(n, 5, True, var_sem_encolhimento(conj, cfg)))[0], Z)
    medir("regime_sem_persistencia", md.macro(md.cenarios(n, 5, True, (var, np.tile(pi, (len(P), 1)), prob)))[0], Z)
    longo = md.cenarios(n // 2, 15, False)
    al, _ = md.macro(longo)
    medir("partida_incondicional", al[..., 10:], md.fatores(longo)[..., 10:])
    f = md.g.tipo_pessoa.map(phi).to_numpy(float)[None, :, None]
    W = np.empty_like(Z)
    W[..., 0] = Z[..., 0]
    for y in range(1, 5):
        W[..., y] = f[..., 0] * W[..., y - 1] + np.sqrt(1 - f[..., 0] ** 2) * Z[..., y]
    medir("residual_persistente", a, W)
    # fator mensal: Vasicek mês a mês sobre a PD anualizada do mês, com choques independentes entre células
    rng, u, r = np.random.default_rng(conj.semente), np.zeros(Z.shape[:2]), rho[None]
    ln = np.zeros((*Z.shape[:2], 5))
    for m in range(60):
        e = rng.standard_normal(u.shape)
        u = e if m == 0 else phi_mensal * u + np.sqrt(1 - phi_mensal ** 2) * e
        pa = np.clip(-np.expm1(-12 * np.logaddexp(0.0, z[..., m])), EPS, 1 - EPS)
        ln[..., m // 12] += np.log1p(-np.clip(ndtr((ndtri(pa) - np.sqrt(r) * u) / np.sqrt(1 - r)), 0, 1 - EPS)) / 12
    x = ndtri(np.clip(-np.expm1(ln), EPS, 1 - EPS))
    for p in ("PF", "PJ"):
        linhas.append({"fonte": "residual_mensal", "descricao": FONTES["residual_mensal"], "tipo_pessoa": p, "macro_1a": md.media(implicita(a[..., 0]), p),
                       "implicita_1a": md.media(implicita(x[..., 0]), p), "agregada_1a": np.nan, "implicita_5a": md.media(implicita(acumulada(x)), p), "agregada_5a": np.nan})
    medir("sem_residual", a, Z, np.zeros_like(rho))
    d = pd.DataFrame(linhas)
    b = d[d.fonte == "base"].set_index("tipo_pessoa")
    for c in ("implicita_1a", "implicita_5a"):
        d["efeito_" + c[-2:]] = d[c] - d.tipo_pessoa.map(b[c])
    return d


# ------------------------------------------------------------------ horizonte
def horizontes(conj: ConjuntoParametros, n: int, passos: int = 12) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(correlação implícita da taxa agregada acumulada por leitura, pessoa e horizonte, antes e depois da redução; κ por leitura, pessoa e ano)."""
    md, filme = Medidor(conj), conj.tabelas["correlacao_filme"].set_index("celula")
    tipos, linhas, kap = ("PF", "PJ"), [], []
    for leitura in ("condicional", "incondicional"):
        cen = md.cenarios(n, 5, leitura=leitura)
        a, rho = md.macro(cen)[0], md.S.rho_por_grupo(conj, md.g, "padrao", leitura)
        pos = md.g.setor.map({s: i for i, s in enumerate(cen.setores)}).to_numpy(int)
        R, phi = md.S.correlacao_setores(conj)[1], md.S.persistencia_setores(conj, cen.setores, "padrao")
        E, inv, ps = np.empty_like(cen.normais), np.linalg.inv(np.linalg.cholesky(R)).T, np.array([s[:2] for s in cen.setores])
        for y in range(5):
            e = cen.normais[..., y] if y == 0 else (cen.normais[..., y] - phi * cen.normais[..., y - 1]) / np.sqrt(1 - phi ** 2)
            E[..., y] = e @ inv
        Rr = md.S.correlacao_setores(conj, "setores_residual")[1]

        def medir(p, k, C=R):
            K = np.ones((len(ps), 5))
            K[ps == p, 1:] = k
            i = (md.g.tipo_pessoa == p).to_numpy()
            x = condicional(a[:, i], rho[i], md.S.fatores_setoriais(E, C, phi, K)[:, pos[i]])
            t, w = np.cumprod(1 - ndtr(x), axis=2), md.w[i] / md.w[i].sum()
            return implicita(ndtri(np.clip(np.einsum("ngh,g->nh", 1 - t, w), EPS, 1 - EPS)))
        for p in tipos:
            f, k = filme.loc[p + "|TOTAL"], 1.0
            antes = medir(p, 1.0)
            if (antes[1:] > f.ic_sup).any():
                lo, hi = 0.0, 1.0
                for _ in range(passos):
                    m = (lo + hi) / 2
                    lo, hi = (m, hi) if (medir(p, m)[1:] <= f.ic_sup).all() else (lo, m)
                k = lo
            depois, residual = medir(p, k), medir(p, 1.0, Rr)
            i = (md.g.tipo_pessoa == p).to_numpy()
            mac = np.cumprod(1 - ndtr(a[:, i]), axis=2)
            mac = implicita(ndtri(np.clip(np.einsum("ngh,g->nh", 1 - mac, md.w[i] / md.w[i].sum()), EPS, 1 - EPS)))
            linhas += [{"leitura": leitura, "tipo_pessoa": p, "horizonte_anos": h + 1, "so_macro": mac[h], "setores_residual": residual[h], "antes": antes[h], "depois": depois[h],
                        "filme": f.rho_total, "ic_inf": f.ic_inf, "ic_sup": f.ic_sup, "kappa": k, "dentro_antes": bool(antes[h] <= f.ic_sup), "dentro_depois": bool(depois[h] <= f.ic_sup)}
                       for h in range(5)]
            kap += [{"leitura": leitura, "tipo_pessoa": p, "ano": y, "kappa": k} for y in range(2, 6)]
    return pd.DataFrame(linhas), pd.DataFrame(kap)


# ------------------------------------------------------------------ calibragem
def calibrar(cfg: CalibragemConfig, conj: ConjuntoParametros) -> pd.DataFrame:
    """Troca `rho_condicional` de `correlacao_motor` pela calibrada no motor; a anterior fica em `rho_residual_amostra`."""
    c: ResidualMotor = cfg.residual_motor
    conj.config["codigo_motor"] = codigo_motor()
    t, M = conj.tabelas, "residual_motor"
    filme = t["correlacao_filme"].set_index("celula")
    cel = [x for x in filme.index if not x.endswith("|TOTAL")]
    motor = t["correlacao_motor"].copy()
    motor["rho_residual_amostra"] = motor.rho_condicional
    t["correlacao_motor"] = motor
    # alvo encolhido no tipo de pessoa
    alvo, lam = {}, {}
    for p in ("PF", "PJ"):
        i = [x for x in cel if x.startswith(p)]
        s, lam[p] = fator_residual.encolher(np.sqrt(filme.rho_total[i] / (1 - filme.rho_total[i])), float(filme.n_ef[i].median()))
        alvo |= (s ** 2 / (1 + s ** 2)).to_dict()
        conj.parametro(M, "intensidade_encolhimento_total", p, lam[p], len(i), "variância amostral do log do desvio total sobre a observada", ic=(0.0, 1.0))
    alvo = pd.Series(alvo)
    res = t["correlacao_filme_residuos"].drop(columns="mes")
    phi = persistencia(res, filme.carteira)
    for r in phi.itertuples():
        conj.parametro(M, "persistencia_anual_residual", r.tipo_pessoa, r.phi, r.n_ef, "autocorrelação de 12 meses dos resíduos dos satélites, média das células pela carteira",
                       erro_padrao=r.erro_padrao)
    t["persistencia_anual"] = phi

    md = Medidor(conj, SENSIBILIDADE)
    g = md.g
    cen = md.cenarios(c.cenarios, 1)
    a, Z = md.macro(cen)[0][..., 0], md.fatores(cen)[..., 0]
    v = a.var(axis=0)
    antes = md.S.rho_por_grupo(conj, g, SENSIBILIDADE)
    v_cel = pd.Series(v, g.celula.to_numpy()).groupby(level=0).first()
    nova = pd.Series(correlacao_necessaria(alvo[v_cel.index], v_cel, c.minimo), v_cel.index)
    lo, hi = (pd.Series(correlacao_necessaria(filme[k][v_cel.index], v_cel, c.minimo), v_cel.index) for k in ("ic_inf", "ic_sup"))
    q = motor.celula.map(nova).fillna(motor.rho_condicional).to_numpy(float)
    piso = motor.rho_retornos_de_ativo.fillna(0).to_numpy(float)
    motor["rho_calibrada_no_motor"] = q
    motor["rho_condicional"] = np.maximum(q, piso)
    v_inc = md.macro(md.cenarios(c.cenarios, 1, leitura="incondicional"))[0][..., 0].var(axis=0)
    v_inc = pd.Series(v_inc, g.celula.to_numpy()).groupby(level=0).first()
    nova_inc = pd.Series(correlacao_necessaria(alvo[v_inc.index], v_inc, c.minimo), v_inc.index)
    motor["rho_incondicional"] = np.maximum(motor.celula.map(nova_inc).fillna(motor.rho_condicional).to_numpy(float), piso)
    motor["rho_residual"] = motor.rho_condicional * (1 - motor.rho_macro)
    motor["fonte"] = np.where(piso > q, "piso dos retornos de ativo", "total do filme reproduzida no motor")
    for x in nova.index:
        conj.parametro(M, "rho_condicional", x, nova[x], filme.n_ef[x], "correlação implícita simulada no 1º ano do motor igual à total do filme encolhida; intervalo pelo da total",
                       ic=(min(lo[x], nova[x]), max(hi[x], nova[x])))
    depois = md.S.rho_por_grupo(conj, g, "padrao")
    xa, xd = condicional(a, antes, Z), condicional(a, depois, Z)
    f = lambda k: g.celula.map(filme[k]).to_numpy(float)  # noqa: E731
    tab = pd.DataFrame({"tipo_pessoa": g.tipo_pessoa, "celula": g.celula, "setor": g.setor, "porte": g.segmento, "carteira": g.w, "rho_total": f("rho_total"), "ic_inf": f("ic_inf"),
                        "ic_sup": f("ic_sup"), "alvo": g.celula.map(alvo).to_numpy(float), "macro": implicita(a), "rho_antes": antes, "rho_depois": depois,
                        "implicita_antes": implicita(xa), "implicita_depois": implicita(xd)})
    for k in ("antes", "depois"):
        tab[f"dentro_{k}"] = tab[f"implicita_{k}"].between(tab.ic_inf, tab.ic_sup)
    # a mesma simulação com a correlação entre setores da taxa total, o padrão
    setores, R = md.S.correlacao_setores(conj, SENSIBILIDADE)
    RT = md.S.correlacao_setores(conj)[1]
    pos = g.setor.map({s: i for i, s in enumerate(setores)}).to_numpy(int)
    ZT = (cen.normais[..., 0] @ np.linalg.inv(np.linalg.cholesky(R)).T @ np.linalg.cholesky(RT).T)[:, pos]
    xt = condicional(a, depois, ZT)
    linhas = []
    for p in ("PF", "PJ"):
        i, tot = (g.tipo_pessoa == p).to_numpy(), filme.loc[p + "|TOTAL"]
        m = {k: md.media(tab[k], p) for k in ("rho_total", "ic_inf", "ic_sup", "alvo", "macro", "rho_antes", "rho_depois", "implicita_antes", "implicita_depois")}
        m |= {"macro_incondicional": md.media(implicita_de(v_inc[g.celula].to_numpy()), p), "rho_incondicional": md.media(md.S.rho_por_grupo(conj, g, "padrao", "incondicional"), p)}
        linhas.append({"tipo_pessoa": p, **m, **{f"celulas_dentro_{k}": float(tab[f"dentro_{k}"][i].mean()) for k in ("antes", "depois")},
                       **{f"aceite_{k}": bool(m["ic_inf"] <= m[f"implicita_{k}"] <= m["ic_sup"]) for k in ("antes", "depois")},
                       "agregada_antes": md.agregada(xa, p), "agregada_setores_residual": md.agregada(xd, p), "agregada_depois": md.agregada(xt, p), "agregada_filme": tot.rho_total, "agregada_ic_inf": tot.ic_inf,
                       "agregada_ic_sup": tot.ic_sup})
    r = pd.DataFrame(linhas)
    am = amortecimento(conj, cfg, antes, phi.set_index("tipo_pessoa").phi, g.celula.map(filme.phi_residual).to_numpy(float))
    t |= {"correlacao_implicita": tab, "correlacao_implicita_resumo": r, "amortecimento": am}
    hz, kap = horizontes(conj, c.cenarios)
    t |= {"correlacao_horizonte": hz, "fator_comum": kap}
    fora = ~np.eye(len(setores), dtype=bool)
    t["correlacao_setores_media"] = pd.DataFrame([{"bloco": f"{p} x {q}", "residuos": float(R[b].mean()), "total": float(RT[b].mean())} for p, q in (("PF", "PF"), ("PF", "PJ"), ("PJ", "PJ"))
                                                  for b in [fora & np.outer([s[:2] == p for s in setores], [s[:2] == q for s in setores])]])
    n3 = lambda v: f"{v:.3f}"  # noqa: E731
    z = r.set_index("tipo_pessoa")
    conj.premissa("Fator residual padrão: correlação residual de cada célula tal que a correlação implícita na taxa de default simulada no 1º ano do motor iguale a total do filme; "
                  "nas PJ grandes, com o piso da correlação dos retornos de ativo.")
    conj.premissa(f"Alvo da correlação total: desvio do probit encolhido para a média do tipo de pessoa, com intensidade {n3(lam['PF'])} na PF e {n3(lam['PJ'])} na PJ.")
    conj.premissa("O fator residual padrão cobre também a parte macro que o motor não gera no 1º ano, porque o estado de partida é conhecido e os satélites têm defasagens de até "
                  "12 meses. Por isso a correlação entre setores é a das taxas de default observadas (setores_total, padrão desde a 4c); só com os resíduos, vira a sensibilidade setores_residual.")
    f = lambda q: "; ".join(f"{x.tipo_pessoa}, leitura {x.leitura}: κ = {n3(x.kappa)}" for x in q.itertuples())  # noqa: E731
    k1 = kap.drop_duplicates(["leitura", "tipo_pessoa"])
    conj.premissa("Teste por horizonte: a correlação implícita da taxa de default agregada acumulada de 1 a 5 anos não pode passar do limite superior do filme do agregado. Componente comum "
                  "do choque setorial multiplicado por κ a partir do 2º ano (1 = sem redução): " + f(k1) + ".")
    conj.premissa("Leitura incondicional: correlação residual recalibrada com a variância macro de quem parte da distribuição estacionária, para a total continuar igual à do filme e o macro não "
                  "contar duas vezes; nas PJ grandes, com o mesmo piso.")
    conj.premissa("Persistência anual do fator residual: AR(1) de " + " e ".join(f"{n3(x.phi)} na {x.tipo_pessoa} (t = {n3(x.t)}, {'significativa' if x.significativa else 'não significativa: premissa'})"
                                                                              for x in phi.itertuples()) + ", sem correção do viés de amostra curta.")
    conj.premissa(f"Sensibilidade {SENSIBILIDADE} (padrão até a sessão 4a): resíduo dentro da amostra, com o mesmo piso nas PJ grandes e anos independentes. A correlação implícita dela é "
                  f"{n3(z.implicita_antes['PF'])} na PF e {n3(z.implicita_antes['PJ'])} na PJ.")
    return r

