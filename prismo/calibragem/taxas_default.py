"""Taxas de default históricas por célula ("o filme"), a partir do SCR.data.

Células: PF x modalidade; PJ x seção CNAE x porte, com células pequenas agrupadas. O SCR.data dá ESTOQUE (inadimplida
arrastada / carteira ativa); a PD anual sai por dois métodos:
(a) residência: PD = taxa x 12 / permanência média no estoque (meses). Em regime estacionário, estoque = fluxo x tempo;
(b) ancoragem de mercado (PJ): PD = taxa x fator. Em cada célula PJ Grande com companhias listadas, o fator é a razão entre a
    média da mediana da EDF e a média da taxa de estoque nas datas comuns (a PD média da célula bate com a da EDF). As
    demais células recebem o fator da sua seção encolhido, em log, para o fator agregado.
Padrão: (a) para PF e (b) para PJ.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from prismo.calibragem.config import Taxas
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.estat import _hac, ep_media, expit, logit, pd_anual, pd_mensal
from prismo.coleta.comum import Contexto

PORTES = ["Micro", "Pequeno", "Médio", "Grande", "Indisponível"]
GRANDE = "Grande"
FAMILIAS = {"A": "A", "B": "BC", "C": "BC", "D": "DE", "E": "DE", "F": "F", "G": "G", "H": "H", "K": "K",
            "O": "OU", "U": "OU", **{s: "serviços" for s in "IJLMNPQRST"}}
VALORES = ["carteira_ativa", "carteira_inadimplida", "n_operacoes"]
PD_MAX = 0.999
PREMISSAS = [
    "SCR.data: linhas com '<= 15' operações contam 8 (ponto médio) no mínimo de operações por célula.",
    "PJ de porte 'Indisponível' (só a partir de 2019) forma uma célula única, sem abertura por seção.",
    "PD por estoque usa a carteira total (adimplente + inadimplida) no denominador, como o SCR.data publica.",
    "O fator de ancoragem é constante no tempo: a taxa de estoque dá a dinâmica e a EDF dá o nível.",
    "A mediana da EDF das listadas representa a PJ Grande da seção (viés de porte e de sobrevivência não corrigido).",
]


def id_pf(modalidade: str) -> str:
    return "PF|" + modalidade.split(" - ", 1)[-1]


def _anos(ctx: Contexto, corte: str, ate: pd.Timestamp) -> pd.DataFrame:
    partes = [ctx.ler("scrdata", f"{corte}_{a}") for a in range(2012, ate.year + 1)]
    d = pd.concat(partes, ignore_index=True)
    if "n_operacoes" not in d:
        raise ValueError("cache do SCR.data sem nº de operações: rode `python -m prismo.coleta bcb`")
    d["mes"] = pd.PeriodIndex(pd.to_datetime(d.data_base), freq="M")
    return d[d.mes <= pd.Period(ate, "M")]


def ler_estoques(ctx: Contexto, data_base) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(PF por mês x modalidade, PJ por mês x seção x porte), todo o SFN."""
    ate = pd.Timestamp(data_base)
    pf = _anos(ctx, "modalidade", ate)
    pf = pf[pf.tipo_pessoa == "PF"].groupby(["mes", "modalidade"], as_index=False)[VALORES].sum()
    pj = _anos(ctx, "pj_cnae", ate)
    pj["cnae_secao"] = pj.cnae_secao.fillna("")
    return pf, pj.groupby(["mes", "cnae_secao", "porte"], as_index=False)[VALORES].sum()


def ler_atraso(ctx: Contexto, data_base) -> pd.DataFrame:
    """Inadimplida arrastada e vencido de 15 a 90 dias por mês e tipo de pessoa (rolagem do nível D)."""
    d = _anos(ctx, "modalidade", pd.Timestamp(data_base))
    return d.groupby(["mes", "tipo_pessoa"], as_index=False)[["carteira_inadimplida", "vencido_15_90_piso"]].sum()


def aplicar_quebra(s: pd.DataFrame, quebra: pd.DataFrame, pd_col: pd.Series, mes: str) -> pd.DataFrame:
    """Taxas de estoque na base anterior a `mes`, nas células com quebra significativa. `pd_col`: PD mensal sem correção,
    alinhada a `s`. A inadimplida é reescalada e os agregados são refeitos."""
    q = quebra[quebra.significativa & ~quebra.celula.str.endswith("|TOTAL")].set_index("celula").correcao_logit
    s = s.copy()
    delta = s.celula.map(q).fillna(0.0).where(s.mes >= pd.Period(mes, "M"), 0.0).to_numpy()
    p = pd_col.clip(1e-7, 1 - 1e-7).to_numpy()
    s["carteira_inadimplida"] *= np.where(delta != 0, pd_anual(expit(logit(p) - delta)) / pd_anual(p), 1.0)
    tot = s.celula.str.endswith("|TOTAL")
    soma = s[~tot].groupby(["tipo_pessoa", "mes"]).carteira_inadimplida.sum()
    s.loc[tot, "carteira_inadimplida"] = soma.reindex(pd.MultiIndex.from_frame(s.loc[tot, ["tipo_pessoa", "mes"]])).to_numpy()
    s["taxa"] = s.carteira_inadimplida / s.carteira_ativa
    return s


def _tamanho(d: pd.DataFrame, chaves: list[str]) -> pd.DataFrame:
    """Média dos últimos 12 meses de carteira e de operações (mês ausente conta zero)."""
    ult = d[d.mes > d.mes.max() - 12]
    return ult.groupby(chaves)[["carteira_ativa", "n_operacoes"]].sum() / 12


def agrupar_pj(pj: pd.DataFrame, cfg: Taxas) -> pd.DataFrame:
    """(cnae_secao, porte) -> célula, com o motivo. Seção pequena junta-se às pequenas da mesma família; se ainda não
    der o mínimo, vai para 'outros' do mesmo porte; se 'outros' também não der, junta-se à menor célula suficiente."""
    ok = lambda t: t.carteira_ativa >= cfg.min_carteira and t.n_operacoes >= cfg.min_operacoes  # noqa: E731
    tam = _tamanho(pj, ["cnae_secao", "porte"])
    linhas = []
    for porte in PORTES:
        secoes = sorted(pj[pj.porte == porte].cnae_secao.unique())
        if not secoes:
            continue
        if porte == "Indisponível":
            linhas += [(s, porte, "PJ|*|Indisponível", "porte não informado") for s in secoes]
            continue
        t = tam.xs(porte, level="porte").reindex(secoes).fillna(0.0)
        grupos: dict[str, list[str]] = {s: [s] for s in secoes if s and ok(t.loc[s])}
        motivo = dict.fromkeys(grupos, "própria")
        outros = [s for s in secoes if not s]
        familias: dict[str, list[str]] = {}
        for s in secoes:
            if s and s not in grupos:
                familias.setdefault(FAMILIAS.get(s, "outros"), []).append(s)
        for membros in familias.values():
            if len(membros) > 1 and ok(t.loc[membros].sum()):
                grupos["".join(membros)] = membros
                motivo["".join(membros)] = "família"
            else:
                outros += membros
        if outros:
            if ok(t.loc[outros].sum()) or not grupos:
                grupos["outros"], motivo["outros"] = outros, "outros"
            else:
                alvo = min(grupos, key=lambda g: t.loc[grupos[g]].carteira_ativa.sum())
                novo = grupos.pop(alvo) + [s for s in outros]
                nome = "".join(sorted(s for s in novo if s))
                grupos[nome], motivo[nome] = novo, "absorveu seções abaixo do mínimo"
        linhas += [(s, porte, f"PJ|{g}|{porte}", motivo[g]) for g, ms in grupos.items() for s in ms]
    m = pd.DataFrame(linhas, columns=["cnae_secao", "porte", "celula", "motivo"])
    return m.merge(tam.reset_index(), on=["cnae_secao", "porte"], how="left").fillna(
        {"carteira_ativa": 0.0, "n_operacoes": 0.0})


def series_estoque(pf: pd.DataFrame, pj: pd.DataFrame, mapa: pd.DataFrame) -> pd.DataFrame:
    """mes x celula: carteira, inadimplida, operações e taxa; inclui os agregados PF|TOTAL e PJ|TOTAL."""
    a = pf.assign(celula=pf.modalidade.map(id_pf), tipo_pessoa="PF")
    b = pj.merge(mapa[["cnae_secao", "porte", "celula"]], on=["cnae_secao", "porte"]).assign(tipo_pessoa="PJ")
    d = pd.concat([a, b])[["mes", "tipo_pessoa", "celula", *VALORES]]
    tot = d.assign(celula=d.tipo_pessoa + "|TOTAL")
    s = pd.concat([d, tot]).groupby(["tipo_pessoa", "celula", "mes"], as_index=False)[VALORES].sum()
    s = s[s.carteira_ativa > 0]
    s["taxa"] = s.carteira_inadimplida / s.carteira_ativa
    return s


@dataclass
class Ancoragem:
    secoes: pd.DataFrame      # por célula Grande: fator, erros, datas, encolhimento
    fator: float
    ep_log: float
    tau: float
    pares: pd.DataFrame       # taxa e mediana da EDF nas datas comuns


def razao_de_medias(m: np.ndarray, r: np.ndarray, defasagens: int = 4) -> tuple[float, float]:
    """(fator, erro-padrão do log) de média(m)/média(r), pelo método delta com Newey-West."""
    f = m.mean() / r.mean()
    u = (m / m.mean() - r / r.mean())[:, None]
    return float(f), float(np.sqrt(max(_hac(u, defasagens)[0, 0], 0.0)) / len(m))


def ancorar(estoque: pd.DataFrame, mapa: pd.DataFrame, edf: pd.DataFrame, cfg: Taxas, semente: int) -> Ancoragem:
    """Estima os fatores por célula PJ Grande e o agregado. `edf`: data, secao_cnae, edf, usar (tabela do pd_mercado)."""
    g = mapa[mapa.porte == GRANDE]
    e = edf[edf.usar & edf.secao_cnae.notna()].merge(g[["cnae_secao", "celula"]], left_on="secao_cnae",
                                                     right_on="cnae_secao")
    med = e.groupby(["celula", "data"]).edf.agg(edf_mediana="median", companhias="size").reset_index()
    med["mes"] = pd.PeriodIndex(med.data, freq="M")
    med = med.sort_values("data").drop_duplicates(["celula", "mes"], keep="last")
    pares = med[med.companhias >= cfg.min_companhias].merge(estoque[["celula", "mes", "taxa", "carteira_ativa"]],
                                                          on=["celula", "mes"])
    linhas = []
    for cel, d in pares.groupby("celula"):
        if len(d) >= cfg.min_trimestres and d.taxa.mean() > 0:
            f, ep = razao_de_medias(d.edf_mediana.to_numpy(), d.taxa.to_numpy())
            linhas.append({"celula": cel, "fator": f, "ep_log": ep, "datas_comuns": len(d),
                           "companhias_medias": d.companhias.mean(), "taxa_media": d.taxa.mean(),
                           "edf_media": d.edf_mediana.mean(), "carteira_media": d.carteira_ativa.mean()})
    s = pd.DataFrame(linhas)
    if s.empty:
        raise ValueError("nenhuma célula PJ Grande com âncora de mercado")
    # agregado: razão entre as médias ponderadas pela carteira (não explode com taxa de estoque quase nula)
    w = s.carteira_media.to_numpy()
    razao = lambda i: np.log((w[i] * s.edf_media.to_numpy()[i]).sum() / (w[i] * s.taxa_media.to_numpy()[i]).sum())  # noqa: E731
    log_f = float(razao(np.arange(len(s))))
    rng = np.random.default_rng(semente)
    boot = np.array([razao(rng.integers(0, len(s), len(s))) for _ in range(2000)])
    # heterogeneidade entre seções (DerSimonian-Laird em torno do agregado)
    y, v = np.log(s.fator.to_numpy()), s.ep_log.to_numpy() ** 2
    q = ((y - log_f) ** 2 / v).sum()
    c = (1 / v).sum() - (1 / v ** 2).sum() / (1 / v).sum() if len(s) > 1 else np.inf
    tau2 = max((q - (len(s) - 1)) / c, 0.0)
    s["peso_proprio"] = tau2 / (tau2 + v)
    s["log_encolhido"] = s.peso_proprio * y + (1 - s.peso_proprio) * log_f
    s["ep_log_encolhido"] = np.sqrt(s.peso_proprio ** 2 * v + (1 - s.peso_proprio) ** 2 * boot.var(ddof=1))
    lo, hi = np.log(cfg.limites_fator)
    s["fator_emprestado"] = np.exp(s.log_encolhido.clip(lo, hi))
    s["limitado"] = ~s.log_encolhido.between(lo, hi)
    return Ancoragem(s, float(np.exp(log_f)), float(boot.std(ddof=1)), float(np.sqrt(tau2)), pares)


def fatores_por_celula(mapa: pd.DataFrame, anc: Ancoragem) -> pd.DataFrame:
    """Fator de cada célula PJ: Grande com âncora = o próprio; demais = média (por carteira) dos fatores encolhidos das
    suas seções; seção sem âncora = agregado."""
    grande = mapa[mapa.porte == GRANDE].set_index("cnae_secao").celula
    s = anc.secoes.set_index("celula")
    linhas = []
    for cel, d in mapa.groupby("celula"):
        if cel in s.index:
            linhas.append((cel, s.fator[cel], s.ep_log[cel], "âncora própria"))
            continue
        w = d.carteira_ativa.to_numpy() + 1e-9
        lf, v, tem = [], [], False
        for sec in d.cnae_secao:
            g = grande.get(sec)
            if g in s.index and cel != "PJ|*|Indisponível":
                lf.append(np.log(s.fator_emprestado[g])); v.append(s.ep_log_encolhido[g] ** 2); tem = True
            else:
                lf.append(np.log(anc.fator)); v.append(anc.ep_log ** 2)
        w = w / w.sum()
        linhas.append((cel, float(np.exp(w @ np.array(lf))), float(np.sqrt(w @ np.array(v))),
                       "encolhido para o agregado" if tem else "agregado"))
    return pd.DataFrame(linhas, columns=["celula", "fator", "ep_log", "origem_fator"])


def calibrar(ctx: Contexto, cfg: Taxas, edf: pd.DataFrame, conj: ConjuntoParametros,
             quebra: tuple[pd.DataFrame, pd.DataFrame, str] | None = None) -> pd.DataFrame:
    """Calcula tudo, registra parâmetros, premissas e tabelas; devolve a série mensal de PD por célula.
    `quebra`: (testes, série sem correção, mês), para corrigir o degrau contábil antes da ancoragem."""
    pf, pj = ler_estoques(ctx, conj.data_base)
    mapa = agrupar_pj(pj, cfg)
    est = series_estoque(pf, pj, mapa)
    if quebra is not None:
        testes, bruta, mes = quebra
        antes = est[["celula", "mes"]].merge(bruta[["celula", "mes", "pd_mensal"]], on=["celula", "mes"], how="left")
        est = aplicar_quebra(est, testes, antes.pd_mensal.set_axis(est.index), mes)
    anc = ancorar(est, mapa, edf, cfg, conj.semente)
    fat = fatores_por_celula(mapa, anc).set_index("celula")
    perm = est.tipo_pessoa.map(cfg.permanencia_meses)
    est["pd_residencia"] = (est.taxa * 12 / perm).clip(upper=PD_MAX)
    est["fator"] = est.celula.map(fat.fator)
    est["pd_ancorada"] = (est.taxa * est.fator).clip(upper=PD_MAX)
    # agregado PJ ancorado = média das células pela carteira
    cel = est[(est.tipo_pessoa == "PJ") & (est.celula != "PJ|TOTAL")]
    tot = (cel.pd_ancorada * cel.carteira_ativa).groupby(cel.mes).sum() / cel.groupby("mes").carteira_ativa.sum()
    t = est.celula == "PJ|TOTAL"
    est.loc[t, "pd_ancorada"] = est.loc[t, "mes"].map(tot)
    est["metodo_padrao"] = np.where(est.tipo_pessoa == "PJ", "ancoragem", "residência")
    est["pd_anual"] = est.pd_ancorada.where(est.tipo_pessoa == "PJ", est.pd_residencia)
    est["pd_mensal"] = pd_mensal(est.pd_anual)

    m = "taxas_default"
    conj.parametro(m, "fator_ancoragem_agregado", "PJ", anc.fator, len(anc.secoes),
                   "razão de médias ponderada pela carteira; intervalo por bootstrap de seções",
                   erro_padrao=anc.fator * anc.ep_log,
                   ic=(anc.fator * np.exp(-1.96 * anc.ep_log), anc.fator * np.exp(1.96 * anc.ep_log)))
    for c, r in fat.iterrows():
        conj.parametro(m, "fator_ancoragem", c, r.fator, int(anc.secoes.datas_comuns.sum()), r.origem_fator,
                       erro_padrao=r.fator * r.ep_log,
                       ic=(r.fator * np.exp(-1.96 * r.ep_log), r.fator * np.exp(1.96 * r.ep_log)))
    resumo = []
    ep_perm = {p: np.log(max(cfg.sensibilidade_meses) / min(cfg.sensibilidade_meses)) / 4 for p in ("PF", "PJ")}
    ep_fat = {**fat.ep_log.to_dict(), "PJ|TOTAL": anc.ep_log}
    for c, d in est.sort_values("mes").groupby("celula"):
        pessoa, ult = d.tipo_pessoa.iloc[0], d.iloc[-1]
        rel12 = ep_media(d.taxa.tail(12), 11) / max(d.taxa.tail(12).mean(), 1e-12)
        rel = ep_media(d.taxa, 12) / max(d.taxa.mean(), 1e-12)
        linha = {"celula": c, "tipo_pessoa": pessoa, "carteira": ult.carteira_ativa, "n_operacoes": ult.n_operacoes,
                 "taxa_estoque": ult.taxa, "metodo_padrao": ult.metodo_padrao, "meses": len(d)}
        for met, col, ep_met in (("residencia", "pd_residencia", ep_perm[pessoa]),
                                 ("ancorada", "pd_ancorada", ep_fat.get(c, np.nan))):
            if not np.isfinite(ep_met):
                continue
            for nome, v, r_ in (("pd", ult[col], rel12), ("pd_media_historica", d[col].mean(), rel)):
                ep = float(np.hypot(r_, ep_met))
                ic = (v * np.exp(-1.96 * ep), min(v * np.exp(1.96 * ep), 1.0))
                conj.parametro(m, f"{nome}_{met}", c, v, len(d), "Newey-West da taxa + incerteza da conversão (log)",
                               erro_padrao=v * ep, ic=ic)
                linha |= {f"{nome}_{met}": v, f"{nome}_{met}_inf": ic[0], f"{nome}_{met}_sup": ic[1]}
        for k in cfg.sensibilidade_meses:
            linha[f"pd_residencia_{k:g}m"] = min(ult.taxa * 12 / k, PD_MAX)
        padrao = "ancorada" if pessoa == "PJ" else "residencia"
        linha |= {"pd_12m": linha[f"pd_{padrao}"], "pd_12m_media": linha[f"pd_media_historica_{padrao}"]}
        resumo.append(linha)

    ser = est.assign(mes=est.mes.astype(str)).drop(columns="fator")
    conj.tabelas |= {"pd_celula_mensal": ser, "pd_celula": pd.DataFrame(resumo), "agrupamentos": mapa,
                     "ancoragem_secoes": anc.secoes, "fatores": fat.reset_index(),
                     "ancoragem_pares": anc.pares.assign(mes=anc.pares.mes.astype(str))}
    for p, k in cfg.permanencia_meses.items():
        conj.premissa(f"Permanência média no estoque de inadimplência de {p}: {k:g} meses (sensibilidade: "
                      f"{min(cfg.sensibilidade_meses):g} a {max(cfg.sensibilidade_meses):g}); a faixa é tratada como ±2 "
                      "desvios-padrão em log no intervalo da PD.")
    conj.premissa(f"Células PJ com menos de R$ {cfg.min_carteira / 1e9:g} bi ou {cfg.min_operacoes:g} operações (média de 12 "
                  "meses) são agrupadas por família de seções e, na falta, em 'outros' do mesmo porte.")
    conj.premissa(f"Fator emprestado a outras células limitado a {cfg.limites_fator[0]:g}–{cfg.limites_fator[1]:g} "
                  "(permanência implícita de 48 a 3 meses).")
    for x in PREMISSAS:
        conj.premissa(x)
    return est
