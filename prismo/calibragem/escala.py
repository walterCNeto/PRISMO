"""Escala de rating do PRISMO (visão de mercado), leitura do AA–H histórico e PD por estágio.

Escala: 20 níveis de adimplentes e o default. A grade é log-espaçada entre o piso e o percentil 99 da EDF das listadas.
O corte entre dois níveis é o quantil da distribuição histórica de EDF que corresponde ao ponto médio (em log) da
grade: fica registrada a probabilidade desse quantil. A PD do nível é a mediana da EDF observada entre os cortes (ou
da PD de célula, onde não houver EDF), encolhida em log para a reta log-linear ajustada às medianas, e depois tornada
monotônica. Nenhum piso regulatório de provisão entra na escala.

AA–H (IF.data, até 12/2024): só leitura histórica, pela faixa de atraso de cada nível na Res. CMN 2.682.
- E, F, G e H (atraso acima de 90 dias): default, PD de 100%.
- D (61 a 90 dias): probabilidade de rolagem para acima de 90 dias, do SCR.data:
      rolagem_t = max(I_t - I_{t-3}, 0) / S_{t-3},
  I = carteira inadimplida arrastada e S = vencido entre 15 e 90 dias (`vencido_15_90_piso`), média até 12/2024. O fluxo
  é líquido de baixas e curas (subestima) e S só conta as parcelas vencidas (superestima a razão); os dois vieses têm
  sinal contrário. Sensibilidades: fluxo líquido sem piso; fluxo bruto, que repõe as saídas I_{t-3}·3/permanência,
  limitado a 100%; e (E+F+G)/(3·D do trimestre anterior) do próprio IF.data.
- AA, A, B e C: fatias, por quantis acumulados, da distribuição de PD dos adimplentes. Essa distribuição é a mistura das
  células (peso = carteira adimplente), cada uma lognormal com média igual à PD da célula. Desvio do log: na PJ, o do log
  da EDF das listadas da seção (média entre trimestres; sem companhias suficientes, o de todas); na PF, premissa.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

from prismo.base import layout
from prismo.base.perfil import RATINGS
from prismo.calibragem.config import Escala
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.estat import ep_media
from prismo.coleta import ifdata
from prismo.coleta.comum import Contexto

DEFAULT = "D"
ADIMPLENTES, INADIMPLENTES = ["AA", "A", "B", "C"], ["E", "F", "G", "H"]


def isotonica(y: np.ndarray, peso: np.ndarray) -> np.ndarray:
    """Regressão isotônica crescente (junção de blocos vizinhos em ordem errada)."""
    blocos: list[list[float]] = []  # [média, peso, tamanho]
    for v, w in zip(y, peso):
        blocos.append([v, w, 1])
        while len(blocos) > 1 and blocos[-2][0] > blocos[-1][0]:
            v2, w2, n2 = blocos.pop()
            v1, w1, n1 = blocos.pop()
            blocos.append([(v1 * w1 + v2 * w2) / (w1 + w2), w1 + w2, n1 + n2])
    return np.repeat([b[0] for b in blocos], [int(b[2]) for b in blocos])


def _monotonica(log_pd: np.ndarray, peso: np.ndarray) -> np.ndarray:
    """Isotônica crescente com passo mínimo, para que níveis vizinhos nunca empatem."""
    passo = 1e-3 * np.arange(len(log_pd))
    return isotonica(log_pd - passo, peso) + passo


def niveis(edf: np.ndarray, pd_celulas: np.ndarray, cfg: Escala, teto: float | None = None) -> pd.DataFrame:
    """Tabela dos níveis de adimplentes (melhor -> pior)."""
    edf, pd_celulas = np.sort(np.asarray(edf, dtype=float)), np.asarray(pd_celulas, dtype=float)
    teto = float(np.quantile(edf, cfg.percentil_teto)) if teto is None else teto
    x = np.linspace(np.log(cfg.piso_pd), np.log(teto), cfg.niveis)
    meio = np.exp((x[1:] + x[:-1]) / 2)
    prob = np.searchsorted(edf, meio, side="right") / len(edf)  # ordem do quantil de cada corte
    dentro = (prob > 0) & (prob < 1)
    cortes = np.where(dentro, np.quantile(edf, np.clip(prob, 0, 1)), meio)
    cortes = np.maximum.accumulate(np.where(dentro, np.clip(cortes, meio * 0.98, meio * 1.02), meio))
    lim = np.concatenate([[0.0], cortes, [1.0]])
    linhas = []
    for k in range(cfg.niveis):
        a = edf[(edf > lim[k]) & (edf <= lim[k + 1])]
        fonte = "EDF"
        if not len(a):
            a, fonte = pd_celulas[(pd_celulas > lim[k]) & (pd_celulas <= lim[k + 1])], "PD de célula"
        linhas.append({"nivel": f"P{k + 1:02d}", "corte_inf": lim[k], "corte_sup": lim[k + 1],
                       "quantil_corte_sup": prob[k] if k < len(prob) else 1.0, "n": len(a),
                       "mediana": float(np.median(a)) if len(a) else np.nan, "fonte": fonte if len(a) else "curva"})
    t = pd.DataFrame(linhas)
    com = t.n > 0
    kk, n = np.arange(cfg.niveis), t.n.to_numpy(float)
    b, a0 = np.polyfit(kk[com], np.log(t.mediana[com]), 1, w=np.sqrt(np.minimum(n[com], cfg.observacoes_encolhimento)))
    t["pd_curva"] = np.exp(a0 + b * kk)
    peso = n / (n + cfg.observacoes_encolhimento)
    log_pd = np.where(com, peso * np.log(t.mediana.fillna(1.0)) + (1 - peso) * np.log(t.pd_curva), np.log(t.pd_curva))
    log_pd = _monotonica(log_pd, np.maximum(n, 1.0))
    log_pd[0] = np.log(cfg.piso_pd)
    t["peso_mediana"], t["pd_12m"] = peso, np.exp(np.clip(log_pd, np.log(cfg.piso_pd), None))
    return t


def escala_com_incerteza(edf: pd.DataFrame, pd_celulas: np.ndarray, cfg: Escala, semente: int,
                         reps: int = 300) -> pd.DataFrame:
    """Níveis com erro-padrão e intervalo por bootstrap de companhias (as datas de uma companhia andam juntas)."""
    t = niveis(edf.edf.to_numpy(), pd_celulas, cfg)
    grupos = [g.to_numpy() for _, g in edf.groupby("cnpj_raiz").edf]
    rng = np.random.default_rng(semente)
    sim = np.array([np.log(niveis(np.concatenate([grupos[i] for i in rng.integers(0, len(grupos), len(grupos))]),
                                  pd_celulas, cfg).pd_12m) for _ in range(reps)])
    t["erro_padrao"] = t.pd_12m * sim.std(axis=0, ddof=1)
    t["ic_inf"], t["ic_sup"] = np.exp(np.quantile(sim, [0.025, 0.975], axis=0))
    t["ic_inf"], t["ic_sup"] = np.minimum(t.ic_inf, t.pd_12m), np.maximum(t.ic_sup, t.pd_12m)
    return t


def nivel_mais_proximo(pd_12m, t: pd.DataFrame) -> np.ndarray:
    x = np.log(t.pd_12m.to_numpy())
    return t.nivel.to_numpy()[np.searchsorted((x[1:] + x[:-1]) / 2, np.log(np.asarray(pd_12m, dtype=float)))]


def fatiar_por_ordem(massa: np.ndarray, pd_massa: np.ndarray, participacoes: np.ndarray) -> np.ndarray:
    """PD média das fatias consecutivas (`participacoes`, somando 1) da carteira ordenada por PD."""
    o = np.argsort(pd_massa, kind="stable")
    acum = np.concatenate([[0.0], np.cumsum(massa[o]) / massa.sum()])
    perda = np.concatenate([[0.0], np.cumsum(massa[o] * pd_massa[o]) / massa.sum()])
    q = np.concatenate([[0.0], np.cumsum(participacoes)])
    q[-1] = 1.0
    F = np.interp(q, acum, perda)
    dq = np.diff(q)
    return np.where(dq > 0, np.diff(F) / np.where(dq > 0, dq, 1.0), np.nan)


def aah_do_sistema(ctx: Contexto, ate: int = 202412) -> pd.DataFrame:
    """Participação AA–H do sistema por trimestre (relatório 8, todas as instituições)."""
    linhas = {}
    for arq in sorted((Path(ctx.dir) / ifdata.FONTE).glob("valores_*.parquet")):
        anomes = int(arq.stem.split("_")[1])
        if anomes > ate:
            continue
        v = pd.read_parquet(arq, columns=["relatorio", "coluna", "saldo"])
        s = v[(v.relatorio == ifdata.REL_RISCO) & v.coluna.isin(RATINGS)].groupby("coluna").saldo.sum()
        if s.sum() > 0:
            linhas[pd.Period(ifdata.fim_trimestre(anomes), "M")] = s.reindex(RATINGS).fillna(0.0) / s.sum()
    return pd.DataFrame(linhas).T


def dispersao_edf(edf: pd.DataFrame, min_companhias: int) -> tuple[pd.DataFrame, float]:
    """(desvio-padrão do log da EDF por seção, média entre trimestres; o mesmo para todas as listadas)."""
    d = edf[edf.usar & edf.edf.notna()].assign(l=lambda x: np.log(x.edf))
    g = d.groupby(["secao_cnae", "data"]).l.agg(["std", "size"])
    g = g[g["size"] >= min_companhias]
    t = g.groupby(level=0).agg(dispersao=("std", "mean"), trimestres=("std", "size"), companhias=("size", "mean"))
    t["erro_padrao"] = [ep_media(g.loc[s, "std"].to_numpy(), 4) for s in t.index]
    return t.reset_index(), float(d.groupby("data").l.std().mean())


def dispersao_celulas(mapa: pd.DataFrame, por_secao: pd.DataFrame, todas: float) -> dict[str, float]:
    """Célula PJ -> desvio do log: média das suas seções pela carteira; seção sem estimativa usa o de todas."""
    s = mapa.cnae_secao.map(por_secao.set_index("secao_cnae").dispersao).fillna(todas)
    w = mapa.carteira_ativa + 1e-9
    return ((s * w).groupby(mapa.celula).sum() / w.groupby(mapa.celula).sum()).to_dict()


def fatiar_mistura(massa: np.ndarray, pd_media: np.ndarray, dispersao: np.ndarray, participacoes: np.ndarray,
                   nos: int = 200) -> np.ndarray:
    """PD média das fatias da mistura de lognormais (média = PD da célula), com PD limitada a 100%."""
    z = norm.ppf((np.arange(nos) + 0.5) / nos)
    p = np.exp(dispersao[:, None] * z)
    p = np.minimum(pd_media[:, None] * p / p.mean(axis=1, keepdims=True), 1.0)
    return fatiar_por_ordem(np.repeat(massa / nos, nos), p.ravel(), participacoes)


def rolagem(estoque: pd.DataFrame, permanencia: dict[str, float], ate: str = "2024-12") -> pd.DataFrame:
    """Rolagem de 61–90 para acima de 90 dias, por tipo de pessoa e no sistema. `estoque`: mes, tipo_pessoa,
    carteira_inadimplida, vencido_15_90_piso."""
    g = estoque.groupby(["mes", "tipo_pessoa"])[["carteira_inadimplida", "vencido_15_90_piso"]].sum().unstack()
    I, S = g["carteira_inadimplida"], g["vencido_15_90_piso"]
    saida = sum(I[p].shift(3) * 3 / permanencia[p] for p in I)
    linhas = []
    for nome, i, s, sai in [*((p, I[p], S[p], I[p].shift(3) * 3 / permanencia[p]) for p in I),
                            ("sistema", I.sum(axis=1), S.sum(axis=1), saida)]:
        fluxo, base = i.diff(3), s.shift(3)
        for metodo, f in (("líquido, não negativo", fluxo.clip(lower=0)), ("líquido, sem piso", fluxo),
                          ("bruto de saídas", fluxo + sai)):
            x = (f / base).loc[:ate].dropna()
            linhas.append({"carteira": nome, "metodo": metodo, "rolagem": float(np.clip(x.mean(), 0, 1)),
                           "sem_limite": float(x.mean()), "erro_padrao": ep_media(x, 12), "meses": len(x)})
    return pd.DataFrame(linhas)


def mapear_aah(aah: pd.DataFrame, pd_celula: pd.DataFrame, escala: pd.DataFrame, dispersao: dict[str, float], cfg: Escala,
               rol: tuple[float, float, int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(mapa AA–H -> escala, PD das fatias AA–C por trimestre). `rol`: rolagem do D, erro-padrão e nº de meses."""
    c = pd_celula[~pd_celula.celula.str.endswith("|TOTAL")]
    series = {}
    for s_pf in sorted({cfg.dispersao_pf, *cfg.sensibilidade_dispersao_pf}):
        fatias = {}
        for mes, part in aah.iterrows():
            d = c[c.mes == mes]
            if d.empty:
                continue
            massa = (d.carteira_ativa - d.carteira_inadimplida).clip(lower=0).to_numpy()
            p = part[ADIMPLENTES].to_numpy(float)
            fatias[mes] = fatiar_mistura(massa, d.pd_anual.to_numpy(), d.celula.map(dispersao).fillna(s_pf).to_numpy(float),
                                         p / p.sum())
        series[s_pf] = pd.DataFrame(fatias, index=ADIMPLENTES).T
    s = series[cfg.dispersao_pf]
    linhas = []
    for r in aah.columns:
        linha = {"aah": r, "participacao_media": aah.loc[s.index, r].mean()}
        if r in ADIMPLENTES:
            x, sens = s[r].to_numpy(), [t[r].mean() for t in series.values()]
            m, ep = x.mean(), ep_media(x, 4)
            linha |= {"pd_implicita": m, "erro_padrao": ep, "ic_inf": max(min(m - 1.96 * ep, *sens), 0.0),
                      "ic_sup": min(max(m + 1.96 * ep, *sens), 1.0), "n": len(x), "metodo":
                      "fatia da mistura das PDs de célula por quantis acumulados; intervalo inclui a sensibilidade à dispersão PF"}
        elif r == "D":
            m, ep, n = rol
            linha |= {"pd_implicita": m, "erro_padrao": ep, "ic_inf": max(m - 1.96 * ep, 0.0), "ic_sup": min(m + 1.96 * ep, 1.0),
                      "n": n, "metodo": "rolagem de 61–90 para acima de 90 dias (SCR.data)"}
        else:
            linha |= {"pd_implicita": 1.0, "erro_padrao": 0.0, "ic_inf": 1.0, "ic_sup": 1.0, "n": len(s),
                      "metodo": "atraso acima de 90 dias: default"}
        linhas.append(linha)
    m = pd.DataFrame(linhas)
    m["nivel"] = np.where(m.aah.isin(INADIMPLENTES), DEFAULT, nivel_mais_proximo(m.pd_implicita, escala))
    for k, t in series.items():
        m[f"pd_dispersao_pf_{k:g}"] = m.aah.map(t.mean())
    return m, s


def pd_por_estagio(resumo: pd.DataFrame, cfg: Escala) -> pd.DataFrame:
    """PD de 12 meses por célula e estágio; o estágio 2 usa um multiplicador (premissa) e o 3 é 100%."""
    lo, hi = min(cfg.sensibilidade_estagio2), max(cfg.sensibilidade_estagio2)
    linhas = []
    for r in resumo.itertuples():
        inf, sup = ((r.pd_ancorada_inf, r.pd_ancorada_sup) if r.tipo_pessoa == "PJ" else
                    (r.pd_residencia_inf, r.pd_residencia_sup))
        base, inf, sup = (max(x, cfg.piso_pd) for x in (r.pd_12m, inf, sup))
        linhas.append((r.celula, 1, base, inf, sup, "PD de 12 meses da célula"))
        linhas.append((r.celula, 2, min(base * cfg.multiplicador_estagio2, 1.0), min(inf * lo, 1.0), min(sup * hi, 1.0),
                       f"PD de 12 meses x {cfg.multiplicador_estagio2:g} (intervalo com {lo:g} a {hi:g}); vida inteira no motor"))
        linhas.append((r.celula, 3, 1.0, 1.0, 1.0, "ativo problemático"))
    t = pd.DataFrame(linhas, columns=["celula", "estagio", "pd_12m", "ic_inf", "ic_sup", "metodo"])
    for k in cfg.sensibilidade_estagio2:
        t[f"pd_mult_{k:g}"] = np.where(t.estagio == 2, np.minimum(
            t.celula.map(resumo.set_index("celula").pd_12m).clip(lower=cfg.piso_pd) * k, 1.0), t.pd_12m)
    return t


def calibrar(ctx: Contexto, cfg: Escala, edf: pd.DataFrame, est: pd.DataFrame, conj: ConjuntoParametros,
             estoque: pd.DataFrame, permanencia: dict[str, float]) -> pd.DataFrame:
    e = edf[edf.usar & edf.edf.notna()]
    celulas = est[~est.celula.str.endswith("|TOTAL")]
    t = escala_com_incerteza(e[["cnpj_raiz", "edf"]], celulas.pd_anual.to_numpy(), cfg, conj.semente)
    m = "escala"
    for r in t.itertuples():
        conj.parametro(m, "pd_nivel", r.nivel, r.pd_12m, max(r.n, 1), f"mediana ({r.fonte}) encolhida para a curva "
                       "log-linear; bootstrap por companhia", erro_padrao=r.erro_padrao, ic=(r.ic_inf, r.ic_sup))
    conj.parametro(m, "pd_nivel", DEFAULT, 1.0, 1, "default por definição", erro_padrao=0.0)
    aah = aah_do_sistema(ctx)
    secoes, todas = dispersao_edf(edf, cfg.min_companhias_dispersao)
    disp = dispersao_celulas(conj.tabelas["agrupamentos"], secoes, todas)
    rol = rolagem(estoque, permanencia)
    x = aah[INADIMPLENTES[:3]].sum(axis=1) / (3 * aah["D"].shift(1))
    x = x.dropna().to_numpy()
    rol = pd.concat([rol, pd.DataFrame([{"carteira": "sistema", "metodo": "IF.data: (E+F+G)/3D", "rolagem": min(x.mean(), 1.0),
                                         "sem_limite": x.mean(), "erro_padrao": ep_media(x, 4), "meses": len(x)}])],
                    ignore_index=True)
    r0 = rol[(rol.carteira == "sistema") & (rol.metodo == "líquido, não negativo")].iloc[0]
    mapa, serie = mapear_aah(aah, est, t, disp, cfg, (r0.rolagem, r0.erro_padrao, int(r0.meses)))
    for r in mapa.itertuples():
        conj.parametro(m, "pd_implicita_aah", r.aah, r.pd_implicita, r.n, r.metodo, erro_padrao=r.erro_padrao,
                       ic=(r.ic_inf, r.ic_sup))
    for r in rol.itertuples():
        ep = min(r.erro_padrao, 1.0)
        conj.parametro(m, "rolagem_61_90", f"{r.carteira}|{r.metodo}", r.rolagem, r.meses, "média até 12/2024; Newey-West",
                       erro_padrao=ep, ic=(max(r.rolagem - 1.96 * ep, 0.0), min(r.rolagem + 1.96 * ep, 1.0)))
    for r in secoes.itertuples():
        conj.parametro(m, "dispersao_log_pd", f"PJ|{r.secao_cnae}", r.dispersao, r.trimestres,
                       "desvio do log da EDF das listadas da seção, média entre trimestres", erro_padrao=r.erro_padrao)
    conj.parametro(m, "dispersao_log_pd", "PF", cfg.dispersao_pf, 1, "premissa; intervalo = faixa da sensibilidade",
                   ic=(min(cfg.sensibilidade_dispersao_pf), max(cfg.sensibilidade_dispersao_pf)))
    estagios = pd_por_estagio(conj.tabelas["pd_celula"], cfg)
    for r in estagios.itertuples():
        conj.parametro(m, f"pd_estagio{r.estagio}", r.celula, r.pd_12m, 1, r.metodo, ic=(r.ic_inf, r.ic_sup))
    topo = pd.DataFrame([{"nivel": DEFAULT, "pd_12m": 1.0, "fonte": "definição", "erro_padrao": 0.0, "ic_inf": 1.0,
                          "ic_sup": 1.0}])
    conj.tabelas |= {"escala": pd.concat([t, topo], ignore_index=True), "aah_mapa": mapa, "pd_estagio": estagios, "aah_rolagem": rol, "dispersao_pj": secoes,
                     "aah_serie": serie.rename_axis("mes").reset_index().astype({"mes": str}),
                     "aah_participacao": aah.rename_axis("mes").reset_index().astype({"mes": str})}
    conj.premissa(f"Estágio 2: PD de 12 meses x {cfg.multiplicador_estagio2:g} (sensibilidade "
                  f"{', '.join(f'{k:g}' for k in cfg.sensibilidade_estagio2)}); sem dado público de migração de estágio.")
    conj.premissa(f"PD por estágio com piso igual ao da escala ({cfg.piso_pd:.3%}), para células quase sem inadimplência.")
    conj.premissa("Estágio 1 = PD média da célula (que inclui o estágio 2): sem renormalização, levemente conservador.")
    conj.premissa("AA–H histórico (só para ler perfis até 12/2024): E, F, G e H em default (atraso acima de 90 dias).")
    alt = rol[rol.carteira == "sistema"].set_index("metodo").rolagem
    conj.premissa(f"AA–H, nível D = rolagem de 61–90 para acima de 90 dias: aumento trimestral não negativo da inadimplida "
                  f"arrastada sobre o vencido de 15 a 90 dias do trimestre anterior, {r0.rolagem:.3f} (sensibilidade: "
                  f"{alt['líquido, sem piso']:.3f} sem o piso; {alt['IF.data: (E+F+G)/3D']:.3f} pelo IF.data; "
                  f"{alt['bruto de saídas']:.3f} com as saídas repostas, já no limite de 1).")
    conj.premissa("O vencido de 15 a 90 dias do SCR.data conta só parcelas vencidas e é um piso: por isso a rolagem com fluxo bruto "
                  "passa de 100% e não é usada como padrão.")
    conj.premissa(f"AA, A, B e C: quantis acumulados da mistura das PDs de célula; dispersão do log da PD dentro da célula = "
                  f"{cfg.dispersao_pf:g} na PF (sensibilidade {', '.join(f'{k:g}' for k in cfg.sensibilidade_dispersao_pf)}) e a "
                  "da EDF das listadas da seção na PJ, aplicada também aos portes menores.")
    conj.premissa(f"Níveis da escala com menos de {cfg.observacoes_encolhimento:g} observações pesam menos que a curva "
                  "log-linear; nível sem EDF usa a PD de célula ou a curva. P01 é fixado no piso.")
    return t


def publicar(conj: ConjuntoParametros, pasta: Path | None = None) -> None:
    """Grava a escala e a leitura do AA–H nos domínios usados pelo gerador."""
    pasta = pasta or layout.DIR_DOMINIOS
    origem = f"calibragem {conj.data_base.isoformat()}"
    e = conj.tabelas["escala"][["nivel", "pd_12m"]].assign(origem=origem)
    a = conj.tabelas["aah_mapa"][["aah", "pd_implicita", "nivel"]].assign(origem=origem)
    e.to_csv(pasta / "escala_prismo.csv", index=False, float_format="%.6f", lineterminator="\n")
    a.to_csv(pasta / "aah_para_prismo.csv", index=False, float_format="%.6f", lineterminator="\n")
    layout.tabela_dominio.cache_clear()
