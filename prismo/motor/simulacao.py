"""Cenários (macro, fatores residuais, LGD) e perdas por cenário.

Ordem dos sorteios de Sobol embaralhado (uma sequência por dimensão): fatores residuais, cadeia de regimes, choques do VAR, choques das pontes de spread.
As primeiras dimensões, de melhor uniformidade, ficam com os fatores que mais pesam na cauda.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd
from scipy.special import ndtr, ndtri
from scipy.stats import qmc

from prismo.calibragem import correlacao_filme, lgd as L, regimes, satelites
from prismo.calibragem.ccf import ccf as _ccf
from prismo.calibragem.config import Ccf, Lgd
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.estat import logit, pd_mensal
from prismo.calibragem.macro import NUCLEO
from prismo.motor import migracao, nucleo
from prismo.motor.config import MotorConfig
from prismo.motor.preparacao import SEM, Carteira

ICAAP = {"icaap_base": "base", "icaap_estresse": "estresse"}
PORTES = ("Micro", "Pequeno", "Médio", "Grande")
GRADE = 65                # pontos da LGD base na tabela de Frye-Jacobs
FOLGA = 96                # meses além do horizonte para o prazo de recuperação
EPS = 1e-9
AQUECIMENTO = 120         # meses até o VAR esquecer o ponto de partida, na leitura incondicional


@dataclass
class Cenarios:
    n: int
    anos: int
    nome: str
    Y: np.ndarray                      # n x H x variáveis do VAR
    regime: np.ndarray                 # n x H, índice do regime
    spreads: dict[str, np.ndarray]
    normais: np.ndarray                # n x setores nacionais x anos, já correlacionados
    setores: list[str]
    crise: int
    choque: np.ndarray | None = None   # setores x anos, deslocamento de probit (NGFS)
    premissas: list[str] = field(default_factory=list)
    leitura: str = "condicional"
    passado: tuple[np.ndarray, dict[str, np.ndarray]] | None = None    # incondicional: 13 meses até a partida (n x 13 x variáveis; spreads n x 13)
    pesos: np.ndarray | None = None    # verossimilhança, média 1, quando os choques são inclinados
    estratos: np.ndarray | None = None # componente da mistura de cada cenário
    fracao_crise: np.ndarray | None = None   # n x H, no lugar do indicador do regime (trajetória macro média)
    choques: np.ndarray | None = None  # n x (setores·anos), normais independentes dos fatores (só com `guardar`)


def sobol(n: int, d: int, semente: int) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")            # n que não é potência de 2: a sequência continua não viesada
        return np.clip(qmc.Sobol(d, scramble=True, seed=semente).random(n), 1e-12, 1 - 1e-12)


# ------------------------------------------------------------------ dependência
def correlacao_setores(conj: ConjuntoParametros, sensibilidade: str = "padrao") -> tuple[list[str], np.ndarray]:
    """Correlação entre fatores setoriais (PF: modalidade; PJ: seção): média das correlações entre as células, com peso da carteira."""
    t = conj.tabelas
    nome = "correlacao_celulas" + {"residual_cobertura": "_residual_cobertura", "setores_residual": "", "residual_amostra": ""}.get(sensibilidade, "_total")
    Cc = t[nome].pivot(index="celula_a", columns="celula_b", values="correlacao")
    a = t["agrupamentos"]
    pf = sorted(c for c in Cc.index if c.startswith("PF|"))
    W = pd.concat([pd.DataFrame({"setor": pf, "celula": pf, "w": 1.0}),
                   pd.DataFrame({"setor": "PJ|" + a.cnae_secao.astype(str), "celula": a.celula, "w": np.maximum(a.carteira_ativa.astype(float), 1.0)})])
    W = W[W.celula.isin(Cc.index)].pivot_table(index="setor", columns="celula", values="w", aggfunc="sum", fill_value=0.0)
    W = W.div(W.sum(axis=1), axis=0)
    R = W.to_numpy() @ Cc.loc[W.columns, W.columns].to_numpy() @ W.to_numpy().T
    np.fill_diagonal(R, 1.0)
    R = correlacao_filme.positiva(R)
    return list(W.index), R


def rho_por_grupo(conj: ConjuntoParametros, ops: pd.DataFrame, sensibilidade: str, leitura: str = "condicional") -> np.ndarray:
    """Correlação residual dado o macro por operação: célula na PF; seção x porte na PJ. Na leitura incondicional, a calibrada com a variância macro dela."""
    m = conj.tabelas["correlacao_motor"]
    col = {"residual_cobertura": "rho_residual_cobertura", "residual_amostra": "rho_residual_amostra"}.get(
        sensibilidade, "rho_incondicional" if leitura == "incondicional" and "rho_incondicional" in m else "rho_condicional")
    pf = m[m.tipo_pessoa == "PF"].set_index("celula")[col].astype(float)
    if sensibilidade == "varejo_basileia":
        pf = conj.tabelas["sensibilidade_correlacao_pf"].set_index("celula").rho_basileia.reindex(pf.index)
    pj = m[m.tipo_pessoa == "PJ"].drop_duplicates(["secao", "porte"]).set_index(["secao", "porte"])[col].astype(float)
    r = ops.celula.map(pf)
    i = ops.tipo_pessoa == "PJ"
    r[i] = pj.reindex(pd.MultiIndex.from_arrays([ops.setor[i].str[3:], ops.segmento[i]])).to_numpy()
    media = m[m.tipo_pessoa == "PJ"].groupby("celula")[col].mean()
    return r.fillna(ops.celula.map(media)).fillna(float(m[m.tipo_pessoa == "PJ"][col].median())).to_numpy(float)


# ------------------------------------------------------------------ macro
def persistencia_setores(conj: ConjuntoParametros, setores: list[str], sensibilidade: str) -> np.ndarray:
    """AR(1) anual do fator por setor; zero nas versões anteriores à 4b (anos independentes)."""
    t = conj.tabelas.get("persistencia_anual")
    if t is None or sensibilidade in ("residual_amostra", "residual_cobertura"):
        return np.zeros(len(setores))
    return pd.Series([s[:2] for s in setores]).map(t.set_index("tipo_pessoa").phi).to_numpy(float)


def fator_comum(conj: ConjuntoParametros, setores: list[str], anos: int, sensibilidade: str, leitura: str) -> np.ndarray:
    """κ por setor x ano: parcela do componente comum que fica no choque do fator setorial (1 = sem redução), do teste por horizonte da calibragem."""
    k, t = np.ones((len(setores), anos)), conj.tabelas.get("fator_comum")
    if t is None or sensibilidade in ("setores_residual", "residual_amostra", "residual_cobertura"):
        return k
    p = np.array([s[:2] for s in setores])
    for r in t[(t.leitura == leitura) & (t.ano <= anos)].itertuples():
        k[p == r.tipo_pessoa, int(r.ano) - 1] = r.kappa
    return k


def fatores_setoriais(E: np.ndarray, R: np.ndarray, phi: np.ndarray, kappa: np.ndarray) -> np.ndarray:
    """n x setores x anos a partir de normais independentes: choques do ano com correlação √κ_i·√κ_j·R_ij entre setores e AR(1) anual; variância 1 em todo ano."""
    N, iguais = np.empty_like(E), {}
    for a in range(E.shape[2]):
        q = np.sqrt(kappa[:, a])
        if (c := q.tobytes()) not in iguais:
            C = R * np.outer(q, q)
            np.fill_diagonal(C, 1.0)
            iguais[c] = np.linalg.cholesky(C)
        N[..., a] = E[..., a] @ iguais[c].T
        if a:
            N[..., a] = phi * N[..., a - 1] + np.sqrt(1 - phi ** 2) * N[..., a]
    return N


def estado_estacionario(var, P: np.ndarray, pontes: pd.DataFrame, macro: pd.DataFrame, sorteios: tuple[np.ndarray, np.ndarray, np.ndarray]) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    """(regime no último mês, macro n x AQUECIMENTO x K, spreads): o regime parte da distribuição estacionária e o VAR esquece o ponto de partida no aquecimento."""
    u, z, zs = sorteios
    n, nR = len(u), len(P)
    h = macro[NUCLEO].dropna().to_numpy(float)[-var.p:]
    Y, reg = regimes.simular(var, P, np.broadcast_to(h, (n, *h.shape)), np.broadcast_to(regimes.estacionaria(P), (n, nR)), AQUECIMENTO, None, (u, z))
    return reg[:, -1], Y, regimes.simular_spreads(pontes, Y, var, macro, None, zs)


def gerar_cenarios(conj: ConjuntoParametros, mc: MotorConfig, anos: int, semente: int, cenario: str | None = None, choques: pd.DataFrame | None = None,
                   modelo=None, leitura: str = "condicional", inclinacao=None, guardar: bool = False) -> Cenarios:
    """`leitura`: condicional parte do estado da economia na data-base; incondicional sorteia o estado da distribuição estacionária e não usa o Focus.
    `inclinacao` (prismo.motor.inclinacao) desloca os choques normais e devolve os pesos; `guardar` mantém os dos fatores.
    `modelo` = (VAR, transição, probabilidades) no lugar do modelo do conjunto, nos diagnósticos."""
    t, n, H = conj.tabelas, mc.cenarios, 12 * anos
    var, P, prob = modelo or regimes.carregar_variante(t, mc.indice_regimes)
    macro = macro_mensal(conj)
    pontes, K, nR = t["pontes_spread"], len(NUCLEO), len(P)
    series = [c for c, _ in pontes.groupby("serie")]
    setores, R = correlacao_setores(conj, mc.sensibilidade)
    F = len(setores)
    d = F * anos + (0 if cenario in ICAAP else H + 1 + H * K + H * len(series))
    partes = [n] if inclinacao is None else inclinacao.tamanhos(n)
    U = np.concatenate([sobol(m, d, semente + 1009 * j) for j, m in enumerate(partes)])
    E, X, aq, pesos, estratos, regimes_ = ndtri(U[:, : F * anos]), ndtri(U[:, F * anos + H + 1:]), None, None, None, None
    if cenario not in ICAAP:
        u, z, zs = U[:, F * anos: F * anos + H + 1], X[:, : H * K].reshape(n, H, K), X[:, H * K:].reshape(n, H, len(series))
        p0 = np.broadcast_to(prob.iloc[-1].to_numpy(), (n, nR))
        if leitura == "incondicional":
            rng = np.random.default_rng([semente, 7])
            aq = [rng.random((n, AQUECIMENTO + 1)), rng.standard_normal((n, AQUECIMENTO, K)), rng.standard_normal((n, AQUECIMENTO, len(series)))]
            r = regimes.caminho(P, np.broadcast_to(regimes.estacionaria(P), (n, nR)), aq[0])
            p0 = np.eye(nR)[r[:, -1]]
        if inclinacao is not None or guardar:
            regimes_ = regimes.caminho(P, p0, u) if aq is None else np.hstack([r, regimes.caminho(P, p0, u)])
    if inclinacao is not None and cenario in ICAAP:                       # macro único: só os fatores são inclinados (inclinacao.so_parte)
        estratos = np.repeat(np.arange(len(partes)), partes)
        E, _, pesos = inclinacao.aplicar(E, np.zeros((n, 0, K)), None, var, estratos)
    elif inclinacao is not None:
        estratos = np.repeat(np.arange(len(partes)), partes)
        E, z, pesos = inclinacao.aplicar(E, z if aq is None else np.hstack([aq[1], z]), regimes_, var, estratos)
        if aq is not None:
            aq[1], z = z[:, :AQUECIMENTO], z[:, AQUECIMENTO:]
    N = fatores_setoriais(E.reshape(n, F, anos), R, persistencia_setores(conj, setores, mc.sensibilidade), fator_comum(conj, setores, anos, mc.sensibilidade, leitura))
    crise = list(prob.columns).index("crise")
    prem, choque, passado = [], None, None
    if cenario in ICAAP:
        leitura = "condicional"
        d = t["cenarios_icaap"]
        d = d[d.cenario == ICAAP[cenario]].sort_values("mes")
        cheio = lambda x: np.concatenate([x, np.repeat(x[-1:], max(H - len(x), 0), axis=0)])[:H]  # noqa: E731
        Y = np.broadcast_to(cheio(d[NUCLEO].to_numpy(float)), (n, H, K))
        reg = np.broadcast_to(cheio(np.array([list(prob.columns).index(r) for r in d.regime])), (n, H))
        sp = {c: np.broadcast_to(cheio(d[c].to_numpy(float)), (n, H)) for c in series}
        prem.append(f"Cenário {cenario}: trajetória macro única; só os fatores residuais variam. Depois de {d.mes.iloc[-1]} repete o último mês.")
    else:
        s0 = None
        if leitura == "incondicional":
            _, Y0, s0 = estado_estacionario(var, P, pontes, macro, aq)
            h = Y0[:, -var.p:]
            passado = (Y0[:, -13:], {c: x[:, -13:] for c, x in s0.items()})
            prem.append("Leitura incondicional: regime inicial da distribuição estacionária da cadeia e macro do VAR depois de " + str(AQUECIMENTO) + " meses de aquecimento; sem Focus "
                        "e sem o ajuste de partida dos satélites. A carteira é remarcada ao estado sorteado: a PD e a provisão de partida são as dele, e a perda mede só o que acontece no horizonte.")
        else:
            h = np.broadcast_to(macro[NUCLEO].dropna().to_numpy(float)[-var.p:], (n, var.p, K))
        Y, reg = regimes.simular(var, P, h, p0, H, None, (u, z))
        if mc.ancora_focus and leitura == "condicional":
            alvos = t["focus_ancoras"].assign(mes=lambda x: pd.PeriodIndex(x.mes, freq="M"))
            Y, _ = regimes.ancorar(Y, var, alvos, macro.index[-1], pesos)
            prem.append("Macro: a média das trajetórias passa pelas medianas do Focus (IPCA, Selic, câmbio e PIB), como na calibragem.")
        sp = regimes.simular_spreads(pontes, Y, var, macro, None, zs, None if s0 is None else {c: x[:, -1] for c, x in s0.items()})
        if cenario:
            nome = cenario.removeprefix("ngfs_")
            x = choques[choques.cenario.str.lower() == nome.lower()]
            if x.empty:
                raise ValueError(f"cenário desconhecido: {cenario}; use {', '.join(ICAAP)} ou ngfs_<{'|'.join(sorted(choques.cenario.unique()))}>")
            choque = _choque_ngfs(x, setores, macro.index[-1], anos)
            prem.append(f"NGFS {nome}: choque de probit da PD por seção CNAE e ano-calendário somado às trajetórias macro; a PF não recebe choque.")
    return Cenarios(n, anos, cenario or "estocastico", np.asarray(Y), np.asarray(reg), sp, N, setores, crise, choque, prem, leitura, passado, pesos, estratos, choques=E if guardar else None)


def _choque_ngfs(x: pd.DataFrame, setores: list[str], base: pd.Period, anos: int) -> np.ndarray:
    p = x.pivot(index="secao", columns="ano", values="delta_probit")
    ano = np.minimum(np.array([(base + d + 1).year for d in range(12 * anos)]), p.columns.max())
    D = np.zeros((len(setores), anos))
    for i, s in enumerate(setores):
        if s[:3] == "PJ|" and s[3:] in p.index:
            D[i] = p.loc[s[3:], ano].to_numpy().reshape(anos, 12).mean(axis=1)
    return D


def macro_mensal(conj: ConjuntoParametros) -> pd.DataFrame:
    m = conj.tabelas["macro_mensal"].set_index("mes")
    m.index = pd.PeriodIndex(m.index, freq="M")
    return m


class Satelites:
    """PD mensal das células nas trajetórias, com ajuste de partida que decai com a persistência do resíduo."""

    def __init__(self, conj: ConjuntoParametros, sensibilidade: str = "padrao"):
        t = conj.tabelas
        co = t["satelites_coeficientes" + ("_elasticidade_encolhida" if sensibilidade == "elasticidade_encolhida" else "")]
        pdc = t["pd_celula"].set_index("celula")
        self.celulas = [c for c in pdc.index if c in set(co.celula)]
        self.pos = {c: i for i, c in enumerate(self.celulas)}
        self.macro = macro_mensal(conj).ffill()
        self.const = np.array([float(co[(co.celula == c) & (co.variavel == "constante")].coeficiente.iloc[0]) for c in self.celulas])
        self.termos = [(self.pos[r.celula], r.serie_macro, int(r.defasagem), float(r.coeficiente)) for r in co[co.variavel != "constante"].itertuples()]
        self.pd_base = pdc.pd_12m.reindex(self.celulas).to_numpy(float)
        sat = np.array([float(satelites.prever_pd(co, self.macro, c).iloc[-1]) for c in self.celulas])
        self.partida = logit(np.clip(pd_mensal(self.pd_base), 1e-9, 1 - 1e-9)) - logit(np.clip(sat, 1e-9, 1 - 1e-9))
        phi = t["correlacao_filme"].set_index("celula").phi_residual.reindex(self.celulas)
        self.phi = phi.fillna(phi.median()).clip(0, 0.99).to_numpy(float)

    @staticmethod
    def _passado(cen: Cenarios, s: slice, serie: str) -> np.ndarray:
        return cen.passado[0][s][:, :, NUCLEO.index(serie)] if serie in NUCLEO else cen.passado[1][serie][s]

    def pd_partida(self, cen: Cenarios, s: slice) -> np.ndarray:
        """S x células: PD anual da célula na partida: a da data-base ou, na leitura incondicional, a do satélite no estado sorteado."""
        S = len(cen.Y[s])
        if cen.passado is None:
            return np.broadcast_to(self.pd_base, (S, len(self.celulas))).copy()
        z = np.broadcast_to(self.const[None], (S, len(self.celulas))).copy()
        for c, serie, lag, b in self.termos:
            z[:, c] += b * self._passado(cen, s, serie)[:, 12 - lag]
        return -np.expm1(-12 * np.logaddexp(0.0, z))

    def logit_mensal(self, cen: Cenarios, s: slice) -> np.ndarray:
        """S x células x H."""
        Y = cen.Y[s]
        S, H = Y.shape[:2]
        z = np.broadcast_to(self.const[None, :, None], (S, len(self.celulas), H)).copy()
        cache = {}
        for c, serie, lag, b in self.termos:
            if serie not in cache:
                h = np.broadcast_to(self.macro[serie].to_numpy(float)[-12:], (S, 12))
                if cen.passado is not None:
                    h = self._passado(cen, s, serie)[:, 1:]
                x = Y[:, :, NUCLEO.index(serie)] if serie in NUCLEO else cen.spreads[serie][s]
                cache[serie] = np.concatenate([h, x], axis=1)
            z[:, c] += b * cache[serie][:, 12 - lag: 12 - lag + H]
        if cen.passado is not None:                                       # o resíduo da data-base não faz parte do estado sorteado
            return z
        return z + (self.partida[:, None] * self.phi[:, None] ** np.arange(1, H + 1))[None]


def pd_do_ano(z: np.ndarray, anos: int) -> tuple[np.ndarray, np.ndarray]:
    """(PD de cada ano = 1 - Π(1 - p_m), PD anualizada do último mês de cada ano)."""
    lq = -np.logaddexp(0.0, z)                                    # ln(1 - p_m)
    x = lq.reshape(*z.shape[:-1], anos, 12)
    return -np.expm1(x.sum(axis=-1)), -np.expm1(12 * x[..., -1])


# ------------------------------------------------------------------ LGD
def reversao_taxa_real(conj: ConjuntoParametros, meia_vida: float | None = None) -> tuple[float, float]:
    """(média histórica da Selic real, fração ao ano; persistência mensal do desvio). Sem `meia_vida`, a persistência é a autocorrelação de 12 meses elevada a 1/12."""
    x = macro_mensal(conj).selic_real.dropna()
    return float(x.mean()) / 100, 0.5 ** (1 / meia_vida) if meia_vida else float(np.clip(x.autocorr(12), 0.0, 1.0)) ** (1 / 12)


class ModeloLgd:
    """Coeficientes A, a, c e prazo da LGD por combinação (garantia, segmento), nas premissas centrais da calibragem (lgd.calcular)."""

    def __init__(self, conj: ConjuntoParametros, combos: pd.DataFrame, mc: MotorConfig):
        t = conj.tabelas
        self.cfg, self.combos, self.ponte, self.mc = Lgd(**conj.config["lgd"]), combos, t["lgd_ponte_transportes"], mc
        b = t["lgd_macro"].set_index("cenario").loc["base"]
        self.base = {"PF": float(b.pd_PF), "PJ": float(b.pd_PJ), "total": float(b.pd_total)}
        self.taxa_media, self.taxa_phi = reversao_taxa_real(conj, mc.meia_vida_taxa_real) if mc.taxa_real_apos_horizonte == "media_historica" else (0.0, 1.0)
        self.Y0 = L.caminho_icaap(t["cenarios_icaap"], "base", list(NUCLEO), 60 + FOLGA)

    def coeficientes(self, Y: np.ndarray, crise: np.ndarray, pds: dict[str, np.ndarray]) -> tuple[np.ndarray, ...]:
        """Y: S x H x K; crise: S x H (0/1); pds: S x anos. Devolve A, a, a sem índice (garantia nova), c e prazo, S x combos x H."""
        cfg, (S, H) = self.cfg, Y.shape[:2]
        q = cfg.recessao
        mes = np.repeat(np.arange(H // 12), 12)
        pd_m = {k: v[:, mes] for k, v in pds.items()}
        x = np.maximum(np.log(pd_m["total"] / self.base["total"]), 0.0)
        i = np.maximum(Y[:, :, NUCLEO.index("selic_real")] / 100, 0.0)
        i = np.concatenate([i, self.taxa_media + (i[:, -1:] - self.taxa_media) * self.taxa_phi ** np.arange(1, FOLGA + 1)], axis=1)
        acum = np.concatenate([np.zeros((S, 1)), np.cumsum(np.log1p(i + cfg.premio_desconto[0]), axis=1) / 12], axis=1)
        idx = L.indices(Y, list(NUCLEO), self.ponte)
        fj = lambda v, p: L.frye_jacobs(v, self.base[p], pd_m[p])  # noqa: E731
        sem = {s: fj(v[0], "PF" if s == "PF" else "PJ") for s, v in cfg.sem_garantia.items()}
        A, a, an, c, W = (np.zeros((S, len(self.combos), H), dtype=np.float32) for _ in range(5))
        dn, lin, feitos = np.arange(1, H + 1), np.arange(S)[:, None], {}
        for j, r in enumerate(self.combos.itertuples()):
            if r.tipo_garantia == SEM:
                A[:, j], W[:, j] = sem[r.segmento], self.mc.workout_sem_garantia
                continue
            if r.tipo_garantia not in feitos:
                g = cfg.garantias[r.tipo_garantia]
                h = np.full((S, H), g.haircut[0])
                if L.CREDITO.get(r.tipo_garantia):
                    h = fj(h, L.CREDITO[r.tipo_garantia])
                w = np.full((S, H), float(g.workout[0]))
                if r.tipo_garantia in L.INDICE:
                    h = 1 - (1 - h) * (1 - q.venda_forcada[0] * crise) * np.exp(-q.haircut_pd[0] * x)
                if r.tipo_garantia not in L.SEM_CONGESTIONAMENTO:
                    w = w * (1 + q.workout_crise[0] * crise) * np.exp(q.workout_pd[0] * x)
                w = np.minimum(np.rint(w), FOLGA - 1).astype(int)
                fd = np.exp(acum[lin, dn[None] + w] - acum[:, dn])
                val = np.exp(idx[L.INDICE[r.tipo_garantia]]) if r.tipo_garantia in L.INDICE else 1.0
                novo = (1 - h) / fd
                feitos[r.tipo_garantia] = (novo * val * (1 - g.depreciacao[0]) ** (dn / 12), novo, g.custo[0] / fd, w, g.residual)
            a[:, j], an[:, j], c[:, j], W[:, j], res = feitos[r.tipo_garantia]
            A[:, j] = 1 - res * (1 - sem[r.segmento])
        return A, a, an, c, W

    def piso_fj(self, pds: dict[str, np.ndarray]) -> np.ndarray:
        """S x anos x (PF, PJ) x grade: LGD base levada à PD do cenário; zero onde a PD não passa da base (sem piso)."""
        x = np.linspace(0, 1, GRADE)
        out = np.zeros((*pds["PF"].shape, 2, GRADE), dtype=np.float32)
        for k, p in enumerate(("PF", "PJ")):
            v = pds[p][:, :, None]
            out[:, :, k] = np.where(v > self.base[p], L.frye_jacobs(np.clip(x, 1e-6, 1), self.base[p], v), 0.0)
        return out

    def lgd_base(self, o: pd.DataFrame, B: np.ndarray, H: int) -> np.ndarray:
        """n x (anos + 1): LGD da operação no cenário base: na data-base (coluna 0) e no meio de cada ano, com a cobertura do saldo da data."""
        T = self.Y0.shape[1] - FOLGA                                       # sempre o caminho inteiro: a LGD base não depende do horizonte da rodada
        um = {k: np.full((1, T // 12), v) for k, v in self.base.items()}
        A, a, _, c, _ = self.coeficientes(self.Y0[:, :T], np.zeros((1, T)), um)
        k, out = o.k.to_numpy(), []
        for d in [0, *range(5, H, 12)]:
            b = np.where(B[:, d] > 0, B[:, d], B[:, 0])
            out.append(np.clip(A[0, k, d] * np.maximum(1 - o.valor_garantia / b * a[0, k, d], 0) + c[0, k, d], 0, 1))
        out = np.column_stack(out)
        li = o.lgd_int.to_numpy() if "lgd_int" in o else np.full(len(o), -1.0)        # LGD interna substitui a construída pela garantia
        return np.where(li[:, None] >= 0, li[:, None], out)


# ------------------------------------------------------------------ rodada
@dataclass
class Resultado:
    saida: np.ndarray                  # cenários x anos x len(SAIDAS)
    pd_pool: np.ndarray                # cenários x pools x anos: PD condicional média
    provisao_inicial: float | np.ndarray   # provisão do modelo na partida, estágios 1 e 2; por cenário na leitura incondicional
    pd_agregada: np.ndarray            # cenários x anos, PD agregada do sistema na trajetória
    pd_celula_ano: np.ndarray          # cenários x grupos x anos, média condicional ao macro
    exato: bool = False
    provisao_estoque: float = 0.0      # provisão existente das operações em estágio 3 na data-base
    saldo_estoque: float = 0.0
    provisao_banco: float = 0.0        # provisão existente dos estágios 1 e 2 (informativa)
    pesos: np.ndarray | None = None    # verossimilhança por cenário; None = iguais
    estratos: np.ndarray | None = None
    contribuicoes: np.ndarray | None = None   # cenários x recortes x 4 (econômica, contábil; as mesmas das reposições), no horizonte final


def macro_medio(cen: Cenarios, ref: Cenarios) -> Cenarios:
    """`cen` com a trajetória macro média (ponderada) de `ref` em todos os cenários; a crise entra pela frequência do regime em cada mês."""
    w = np.ones(ref.n) if ref.pesos is None else ref.pesos
    med = lambda x: np.broadcast_to(np.average(x, axis=0, weights=w), (cen.n, *x.shape[1:]))  # noqa: E731
    return replace(cen, Y=med(ref.Y), spreads={k: med(v) for k, v in ref.spreads.items()}, fracao_crise=med((ref.regime == ref.crise).astype(float)))


def _grupos_nacionais(conj: ConjuntoParametros) -> pd.DataFrame:
    a = conj.tabelas["agrupamentos"]
    p = conj.tabelas["pd_celula"]
    pf = p[p.celula.str.startswith("PF|") & ~p.celula.str.endswith("|TOTAL")]
    g = pd.concat([pd.DataFrame({"celula": pf.celula, "setor": pf.celula, "segmento": "PF", "tipo_pessoa": "PF", "w": pf.carteira}),
                   pd.DataFrame({"celula": a.celula, "setor": "PJ|" + a.cnae_secao.astype(str), "segmento": a.porte, "tipo_pessoa": "PJ", "w": a.carteira_ativa})])
    return g[g.w > 0].reset_index(drop=True)


def indice_grupos(o: pd.DataFrame, mc: MotorConfig) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(operações vivas dos grupos com mais de uma, ordenadas por grupo e entidade; início de cada grupo; entidade de arrasto por operação)."""
    g, cli = pd.factorize(o.grupo_economico)[0], pd.factorize(o.cliente)[0]
    ent = {"nenhum": np.arange(len(o)), "cliente": cli, "grupo": g}[mc.arrasto]
    viva = np.flatnonzero(o.estagio.to_numpy() < 3)
    if not mc.ligar_grupos:
        viva = viva[:0]
    n = np.bincount(g[viva], minlength=g.max() + 1)
    viva = viva[n[g[viva]] > 1]
    ordem = viva[np.lexsort((ent[viva], g[viva]))]
    corte = np.flatnonzero(np.diff(g[ordem])) + 1
    return ordem.astype(np.int64), np.r_[0, corte, len(ordem)].astype(np.int64) if len(ordem) else np.zeros(1, np.int64), ent.astype(np.int64)


def provisao_inicial(cart: Carteira, conj: ConjuntoParametros, l0: np.ndarray, mc: MotorConfig, pd_ini: np.ndarray, por_operacao: bool = False) -> np.ndarray:
    """Provisão do modelo na partida por cenário; pd_ini: cenários x grupos. `por_operacao`: a de cada operação, no primeiro cenário."""
    o, q = cart.ops, Ccf(**conj.config["ccf"])
    e = o.estagio.to_numpy()
    cc = _ccf(o.ccf_ancora, q.maximo[0], np.where(o.ccf_w2 == 1, np.minimum(e, 2), 1), 1.0, q.kappa[0], [0.0, q.peso_estagio2[0], 1.0])
    ead = o.saldo + cc * o.limite
    out = np.zeros(len(o) if por_operacao else len(pd_ini))
    (nucleo.provisao_operacao if por_operacao else nucleo.provisao_partida)(pd_ini[0].copy() if por_operacao else pd_ini, o.g.to_numpy(np.int64), o.fator.to_numpy(float), np.exp(o.delta.to_numpy(float)), np.exp(o.delta2.to_numpy(float)), mc.pd_maxima, np.ascontiguousarray(cart.vida[:, 0]),
                            (l0 * ead).to_numpy(float), (o[["piso1", "piso2"]].to_numpy(float) * o.saldo.to_numpy()[:, None]).copy(), e.astype(np.int64), out)
    return out


def simular(cart: Carteira, cen: Cenarios, conj: ConjuntoParametros, mc: MotorConfig, constante: bool, semente: int, recortes=None) -> Resultado:
    """`recortes`: matriz esparsa recortes x operações; com ela, o resultado traz a perda de cada recorte por cenário no horizonte final (só na leitura condicional)."""
    if recortes is not None and cen.passado is not None:
        raise ValueError("contribuições só na leitura condicional: na incondicional a provisão de partida muda por cenário")
    o, anos, H = cart.ops, cen.anos, 12 * cen.anos
    sat, ml, q = Satelites(conj, mc.sensibilidade), ModeloLgd(conj, cart.combos, mc), Ccf(**conj.config["ccf"])
    rho = rho_por_grupo(conj, o, mc.sensibilidade, cen.leitura) * mc.fatores_setoriais
    fs = {s: i for i, s in enumerate(cen.setores)}
    f_op = o.setor.map(fs)
    if f_op.isna().any():
        raise ValueError(f"setores sem fator residual: {sorted(set(o.setor[f_op.isna()]))}")
    f_op = f_op.to_numpy(int)
    l0 = ml.lgd_base(o, cart.saldo, H)
    op = np.column_stack([o.saldo, o.limite, o.valor_garantia, o.provisao, o.fator, np.exp(o.delta), np.sqrt(rho), 1 / np.sqrt(1 - rho), o.pd_inicial, o.ccf_ancora,
                          o.piso1, o.piso2, o.piso_hoje, np.exp(o.delta2), o.lgd_int, o.lgd_fj, o.ccf_w2, o.e3_piso, l0[:, 0], o.ccf_reposicao]).astype(float)
    lgd3 = np.full((len(o), anos), -1.0) if cart.lgd3 is None else np.ascontiguousarray(cart.lgd3[:, :anos], float)
    pes = (o.tipo_pessoa == "PJ").astype(int)
    grande = np.zeros(len(o), dtype=int)
    grande[np.argsort(-(o.saldo + o.limite).to_numpy(), kind="stable")[: int(round(mc.fracao_sorteada * len(o)))]] = 1
    ordem, ini_g, ent = indice_grupos(o, mc)
    em_grupo = np.zeros(len(o), dtype=int)
    em_grupo[ordem] = 1
    grande = np.maximum(grande, em_grupo)
    ix = np.column_stack([o.g, o.cart, o.k, o.nivel, o.pool, o.estagio, o.dias_atraso // 30, f_op, pes, (o.tipo_garantia != SEM).astype(int), grande, em_grupo, (o.dias_atraso <= 90).astype(int) * (mc.estoque_problematico == "piso_atual"), o.pool_repo]).astype(np.int64)
    # correlação do grupo na migração: média das operações vivas, com peso do saldo
    r_g = (pd.Series(rho * o.saldo).groupby(o.g).sum() / o.saldo.groupby(o.g).sum()).reindex(range(len(cart.grupos)), fill_value=0.0)
    f_g = cart.grupos.setor.map(fs).to_numpy(float)
    sqZ = np.column_stack([np.sqrt(r_g), 1 / np.sqrt(1 - r_g), f_g])
    cel_g = cart.grupos.celula.map(sat.pos).to_numpy(int)
    C = migracao.limiares(migracao.matriz_base(conj.tabelas["edf"], conj.tabelas["escala"], mc.desvio_nucleo_migracao))
    if mc.migracao_neutra:
        e = conj.tabelas["escala"]
        C = migracao.neutralizar(C, e[e.nivel != "D"].pd_12m.to_numpy(float))
    par = (mc.pd_maxima, mc.razao_pd_estagio2, mc.queda_niveis_estagio2, q.kappa[0], q.peso_estagio2[0], q.maximo[0], mc.meses_baixa, float(cart.limiar_sicr))
    nac = _grupos_nacionais(conj)
    rho_n = rho_por_grupo(conj, nac, mc.sensibilidade, cen.leitura) * mc.fatores_setoriais
    cn, fn, wn = nac.celula.map(sat.pos).to_numpy(int), nac.setor.map(fs).to_numpy(int), nac.w.to_numpy(float)
    saida = np.zeros((cen.n, anos, nucleo.N_S))
    pool = np.zeros((cen.n, len(cart.pools), anos), dtype=np.float32)
    agreg, media = np.zeros((cen.n, anos)), np.zeros((cen.n, len(cart.grupos), anos), dtype=np.float32)
    i_s, i_i = NUCLEO.index("selic_real"), NUCLEO.index("ipca")
    preco, prov0 = cart.preco.astype(np.float64), np.zeros(cen.n)
    normal = np.random.default_rng([semente, 4]).standard_normal(cen.n)     # um choque por cenário, o mesmo em todas as perdas e horizontes
    pj, crise = (nac.tipo_pessoa == "PJ").to_numpy(), (cen.regime == cen.crise).astype(float) if cen.fracao_crise is None else cen.fracao_crise

    def agregadas(s: slice, ano: np.ndarray) -> dict[str, np.ndarray]:
        """PD agregada do sistema por cenário e ano, dados o macro e os fatores: PF, PJ e total."""
        choque = 0.0 if cen.choque is None else cen.choque[fn][None]
        pn = ndtri(np.clip(ano[:, cn], EPS, 1 - EPS)) + choque
        cond = ndtr((pn - np.sqrt(rho_n)[None, :, None] * cen.normais[s][:, fn]) / np.sqrt(1 - rho_n)[None, :, None])
        return {"PF": np.einsum("sga,g->sa", cond[:, ~pj], wn[~pj]) / wn[~pj].sum(), "PJ": np.einsum("sga,g->sa", cond[:, pj], wn[pj]) / wn[pj].sum(),
                "total": np.einsum("sga,g->sa", cond, wn) / wn.sum()}
    blocos = [slice(i, min(i + mc.bloco, cen.n)) for i in range(0, cen.n, mc.bloco)]
    fixa, w = None, np.ones(cen.n) if cen.pesos is None else cen.pesos
    if not mc.lgd_estocastica:                                    # LGD na trajetória macro e na PD agregada médias, igual em todos os cenários
        ags = [agregadas(s, pd_do_ano(sat.logit_mensal(cen, s), anos)[0]) for s in blocos]
        media_ag = {k: np.average(np.concatenate([a[k] for a in ags]), axis=0, weights=w)[None] for k in ags[0]}
        fixa = (*ml.coeficientes(np.average(cen.Y, axis=0, weights=w)[None], np.average(crise, axis=0, weights=w)[None], media_ag), ml.piso_fj(media_ag))
    contribs, prov_op = None, None
    if recortes is not None:
        contribs = np.zeros((cen.n, recortes.shape[0], 4))
        prov_op = provisao_inicial(cart, conj, l0[:, 0], mc, sat.pd_partida(cen, slice(0, 1))[:, cel_g], por_operacao=True)
    for s in blocos:
        ini = s.start
        ano, fim = pd_do_ano(sat.logit_mensal(cen, s), anos)
        Z = cen.normais[s]
        ag = agregadas(s, ano)
        ano, fim = ano[:, cel_g], fim[:, cel_g]
        if cen.choque is not None:
            D = cen.choque[f_g.astype(int)][None]
            ano, fim = (ndtr(ndtri(np.clip(v, EPS, 1 - EPS)) + D) for v in (ano, fim))
        pb = ndtri(np.clip(fim, EPS, 1 - EPS))
        p0 = sat.pd_partida(cen, s)[:, cel_g]
        prov0[s] = provisao_inicial(cart, conj, l0[:, 0], mc, p0)
        dm = np.diff(np.concatenate([ndtri(np.clip(p0, EPS, 1 - EPS))[:, :, None], pb], axis=2), axis=2)
        Y = cen.Y[s]
        A, a, an, c, W, pfj = (*ml.coeficientes(Y, crise[s], ag), ml.piso_fj(ag)) if fixa is None else (np.repeat(v, len(Y), axis=0) for v in fixa)
        ct = np.zeros((len(Y) if recortes is not None else 0, len(o), 4))
        curto = np.log1p(np.maximum(Y[:, :, i_s], 0) / 100) + np.log1p(np.maximum(Y[:, :, i_i], 0) / 100)
        df = np.exp(-np.cumsum(curto, axis=1) / 12)
        nucleo.rodar(op, ix, cart.saldo, cart.vida, preco, cart.piso_default, cart.niveis_origem, C, par, constante, mc.modo == "exato", int(semente * 1000003 % 2 ** 31) + ini,
                     ano, fim, dm, sqZ, np.ascontiguousarray(Z), A, a, an, c, W, pfj, l0[:, 1:], GRADE, df, saida[s], pool[s], ordem, ini_g, ent,
                     mc.correlacao_grupo, mc.arrasto_preserva_pd, p0, normal[s], mc.granular == "sela" and mc.modo != "exato", ct, lgd3)
        if recortes is not None:
            ct[:, :, 1] -= prov_op
            contribs[s] = np.stack([(recortes @ ct[:, :, k].T).T for k in range(4)], axis=2)
        agreg[s], media[s] = ag["total"], ano
    e3 = o.estagio == 3
    return Resultado(saida, pool, prov0 if cen.passado is not None else float(prov0[0]), agreg, media, mc.modo == "exato", float(o.provisao[e3].sum()), float(o.saldo[e3].sum()), float(o.provisao[~e3].sum()), cen.pesos, cen.estratos, contribs)
