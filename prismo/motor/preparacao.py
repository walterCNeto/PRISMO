"""Carteira pronta para o motor: célula, PD inicial, deslocamento de logit, cronograma, garantia, piso e preço por nível.

Com `internos` (modo interno, ver prismo.motor.interno), o fator da instituição vale 1 e os parâmetros do banco substituem, operação a operação, PD, LGD,
CCF, maturidade e a LGD do estágio 3; o que faltar segue a regra abaixo.

PD anual da operação i na trajetória: logit PD_i(t) = logit(f_i · PD_célula(t)) + δ_i, com f_i = fator do banco na modalidade e δ_i constante.
- Visão interna: δ_i = logit(PD do rating na escala do banco) - logit(f_i · PD_célula na data-base).
- Visão de mercado: δ_i = logit(PD do rating) - a_c, com a_c tal que a PD média da célula na carteira (peso: saldo) seja f · PD_célula. A escala
  do banco só ordena o risco dentro da célula; o nível é o de mercado. Sem escala, δ_i = 0.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.optimize import brentq

from prismo.base.perfil import secao_cnae
from prismo.base.provisao_regulatoria import CARTEIRAS, classificar_carteira, piso_provisao
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.estat import expit, logit
from prismo.calibragem.visao import PORTE_SCR, celulas_da_base
from prismo.motor import interno, migracao
from prismo.motor.config import MotorConfig

MESES_MAX = 480
SEM = "SEM_GARANTIA"
IDADE_MAX = 120           # meses desde o default nas tabelas de piso


@dataclass
class Carteira:
    ops: pd.DataFrame                    # uma linha por operação, na ordem dos vetores
    grupos: pd.DataFrame                 # (celula, setor)
    setores: list[str]
    combos: pd.DataFrame                 # (tipo_garantia, segmento da LGD sem garantia)
    pools: pd.DataFrame                  # (grupo, modalidade): origem das operações de reposição
    saldo: np.ndarray                    # n x (meses + 1): saldo programado
    vida: np.ndarray                     # n x (anos + 1) x 2: anos equivalentes de exposição (12 meses, vida inteira)
    preco: np.ndarray                    # n x (anos + 1) x 20: valor dos fluxos remanescentes por nível
    piso_default: np.ndarray             # 5 x idade: piso do ativo inadimplido por carteira e meses desde o default
    niveis_origem: np.ndarray            # grupos x 20: distribuição de níveis da base (peso: saldo)
    premissas: list[str] = field(default_factory=list)
    interno: bool = False
    lgd3: np.ndarray | None = None       # modo interno: n x anos, LGD do estágio 3 por horizonte; -1 = regra de mercado
    limiar_sicr: float = 0.0             # modo interno: razão de PD lifetime que leva ao estágio 2; 0 = regra do PRISMO
    ttc_pit: pd.DataFrame | None = None  # modo interno com PD TTC: deslocamento por célula


def cronograma(saldo, taxa_aa, meses, tipo, T: int) -> np.ndarray:
    """Saldo no fim de cada mês 0..T, sem default. PRICE, SAC, BULLET e ROTATIVO (os dois últimos: tudo no vencimento)."""
    B0, n = np.asarray(saldo, float)[:, None], np.maximum(np.asarray(meses, int), 1)[:, None]
    r = (1 + np.maximum(np.asarray(taxa_aa, float), 1e-6)[:, None]) ** (1 / 12)
    t = np.arange(T + 1)[None]
    tipo = np.asarray(tipo, dtype=object)[:, None]
    k = np.minimum(t, n)
    with np.errstate(over="ignore", invalid="ignore"):
        price = (1 - r ** (k - n)) / (1 - r ** (-n.astype(float)))
    f = np.where(tipo == "PRICE", price, np.where(tipo == "SAC", 1 - k / n, 1.0))
    return B0 * np.where(t >= n, 0.0, f)


def _nivel_mercado(q: np.ndarray, alvo: np.ndarray, saldo: np.ndarray, celula: np.ndarray) -> np.ndarray:
    """δ da visão de mercado, por célula."""
    d = np.zeros(len(q))
    for c in np.unique(celula):
        i = celula == c
        w, lq, la = saldo[i] / saldo[i].sum(), logit(q[i]), logit(alvo[i])
        f = lambda a: float(w @ expit(la + lq - a) - w @ alvo[i])  # noqa: E731
        d[i] = lq - brentq(f, lq.min() - 30, lq.max() + 30, xtol=1e-12)
    return d


def preparar(base: pd.DataFrame, conj: ConjuntoParametros, cnpj: str, segmento: str, data_base, anos: int, mc: MotorConfig, visao: str = "mercado",
             escala_banco: pd.DataFrame | None = None, curva: pd.DataFrame | None = None, ettj: pd.DataFrame | None = None,
             internos: interno.Internos | None = None) -> Carteira:
    if visao == "interna" and escala_banco is None:
        raise ValueError("a visão interna precisa da escala_rating do banco")
    t, pj = conj.tabelas, base.tipo_pessoa == "PJ"
    db, H = pd.Timestamp(data_base), 12 * anos
    atraso, est = base.dias_atraso.astype(int).to_numpy(), base.estagio_4966.astype(int).to_numpy()
    est = np.maximum(est, np.where(atraso > 90, 3, np.where(atraso > 30, 2, 1)))
    o = pd.DataFrame({"id_operacao": base.id_operacao.to_numpy(), "tipo_pessoa": base.tipo_pessoa.to_numpy(), "modalidade": base.modalidade_bcb.to_numpy(),
                      "celula": celulas_da_base(base, t["agrupamentos"]).to_numpy(), "estagio": est, "dias_atraso": atraso,
                      "saldo": base.saldo_devedor.astype(float).to_numpy(), "limite": base.limite_disponivel.fillna(0).astype(float).to_numpy(),
                      "provisao": base.provisao.astype(float).to_numpy(), "valor_garantia": base.valor_garantia.fillna(0).astype(float).to_numpy(),
                      "tipo_garantia": base.tipo_garantia.fillna(SEM).to_numpy(), "tipo_amortizacao": base.tipo_amortizacao.to_numpy(),
                      "taxa_aa": base.taxa_aa.astype(float).to_numpy()})
    ident = lambda c, alt: base[c].astype("string").fillna(alt).to_numpy(dtype=object) if c in base else alt.to_numpy(dtype=object)  # noqa: E731
    o["cliente"] = ident("id_cliente", "op:" + base.id_operacao.astype("string"))
    o["grupo_economico"] = ident("id_grupo_economico", pd.Series(o.cliente, index=base.index).astype("string"))
    o["setor"] = np.where(pj, "PJ|" + secao_cnae(base.cnae).fillna("").astype(str).to_numpy(dtype=object), o.celula)
    o["segmento"] = np.where(pj, base.porte.map(PORTE_SCR).fillna("Médio"), "PF")
    o["meses"] = np.clip(np.ceil((pd.to_datetime(base.data_vencimento) - db).dt.days.to_numpy() / 30.4375), 1, MESES_MAX).astype(int)

    fb = t.get("fator_banco", pd.DataFrame(columns=["cnpj", "modalidade", "fator"]))
    fb = fb[fb.cnpj == cnpj].set_index("modalidade").fator
    o["fator"] = o.modalidade.map(fb).astype(float).fillna(1.0)
    qi, lgd3, premissas, ttc_pit = None, None, [], None
    # maturidade informada pelo banco, para a régua ASRF nos dois modos; o motor só a usa no modo interno
    o["maturidade_meses"] = pd.to_numeric(base.maturidade_meses, errors="coerce").to_numpy(float) if "maturidade_meses" in base else np.nan
    if internos is not None:
        o["fator"] = 1.0                                                    # a PD interna já carrega o nível da instituição
        qi, lgd3, premissas, ttc_pit = interno.parametros(base, o, conj, internos, anos, mc.sensibilidade)
        m = qi.meses_int.to_numpy()
        o["meses"] = np.where(np.isnan(m), o.meses, np.clip(np.ceil(np.nan_to_num(m)), 1, MESES_MAX)).astype(int)
    pdc = t["pd_celula"].set_index("celula").pd_12m
    o["pd_celula"] = o.celula.map(pdc).astype(float)
    if o.pd_celula.isna().any():
        raise ValueError(f"células sem PD: {sorted(set(o.celula[o.pd_celula.isna()]))}")
    alvo = np.clip(o.fator * o.pd_celula, 1e-6, mc.pd_maxima).to_numpy()
    cel, alvo = alvo, np.where((o.estagio == 2) & (mc.multiplicador_estagio2 is not None), np.clip(alvo * (mc.multiplicador_estagio2 or 1.0), 1e-6, mc.pd_maxima), alvo)
    viva, delta = (o.estagio < 3).to_numpy(), np.zeros(len(o))
    if escala_banco is not None:
        q = base.rating_interno.map(escala_banco.assign(p=pd.to_numeric(escala_banco.pd_12m)).set_index("rating_interno").p).to_numpy(float)
        sem = viva & np.isnan(q)
        q = np.clip(np.where(np.isnan(q), alvo, q), 1e-5, mc.pd_maxima)
        delta[viva] = (_nivel_mercado(q[viva], alvo[viva], o.saldo.to_numpy()[viva], o.celula.to_numpy()[viva]) if visao == "mercado"
                       else (logit(q) - logit(alvo))[viva])
        delta[sem] = 0.0
    o["delta"] = delta + logit(alvo) - logit(cel)
    o["pd_inicial"] = expit(logit(alvo) + delta)
    o["delta2"] = o.delta                                                   # δ depois do 1º ano (estrutura a termo)
    o["lgd_int"], o["lgd_fj"], o["ccf_w2"], o["e3_piso"], o["pd12_derivada"] = -1.0, 0, 1, 0, False
    if qi is not None:
        tem = qi.pd1.notna().to_numpy() & viva
        p1, p2 = (np.clip(qi[c].to_numpy()[tem], 1e-7, mc.pd_maxima) for c in ("pd1", "pd2"))
        o.loc[tem, "delta"], o.loc[tem, "delta2"], o.loc[tem, "pd_inicial"] = logit(p1) - logit(cel[tem]), logit(p2) - logit(cel[tem]), p1
        o["lgd_int"], o["lgd_fj"], o["e3_piso"], o["pd12_derivada"] = qi.lgd_int, qi.lgd_fj, qi.e3_piso, qi.pd12_derivada
    o["nivel"] = migracao.nivel_indice(o.pd_inicial, t["escala"])

    o["carteira_352"] = classificar_carteira(o.modalidade, o.tipo_garantia, db)
    o["cart"] = o.carteira_352.map({c: i for i, c in enumerate(CARTEIRAS)})
    piso = lambda dias, e: piso_provisao(o.carteira_352, np.full(len(o), dias), np.full(len(o), e), o.modalidade, segmento)  # noqa: E731
    o["piso1"], o["piso2"] = piso(0, 1), piso(0, 2)
    o["piso_hoje"] = piso_provisao(o.carteira_352, o.dias_atraso, o.estagio, o.modalidade, segmento)
    idade = np.arange(IDADE_MAX)
    pd_ = np.stack([piso_provisao(np.full(IDADE_MAX, c), 91 + 30 * idade, np.full(IDADE_MAX, 3), np.full(IDADE_MAX, "PJ - Capital de giro"), segmento)
                    for c in CARTEIRAS])

    prod = {m: p["ancora"] for p in conj.config["ccf"]["produtos"].values() for m in p.get("modalidades", [])}
    o["ccf_ancora"] = o.modalidade.map(prod).astype(float).fillna(mc.ccf_ancora_sem_produto)
    o["ccf_reposicao"] = o.ccf_ancora                                       # concessão nova, em estágio 1
    if qi is not None:
        tem = qi.ccf_int.notna().to_numpy()
        o.loc[tem, "ccf_ancora"] = qi.ccf_int[tem]
        o.loc[tem & (o.estagio != 2).to_numpy(), "ccf_reposicao"] = qi.ccf_int[tem & (o.estagio != 2).to_numpy()]
        o.loc[tem & (o.estagio == 2).to_numpy(), "ccf_w2"] = 0            # o CCF informado já é o do estágio 2

    grupos = o[["celula", "setor"]].drop_duplicates().sort_values(["celula", "setor"]).reset_index(drop=True)
    combos = o[["tipo_garantia", "segmento"]].drop_duplicates().sort_values(["tipo_garantia", "segmento"]).reset_index(drop=True)
    setores = sorted(grupos.setor.unique())
    o["g"] = pd.MultiIndex.from_frame(grupos).get_indexer(pd.MultiIndex.from_frame(o[["celula", "setor"]]))
    o["f"] = o.setor.map({s: i for i, s in enumerate(setores)})
    o["k"] = pd.MultiIndex.from_frame(combos).get_indexer(pd.MultiIndex.from_frame(o[["tipo_garantia", "segmento"]]))
    pools = o[["g", "modalidade"]].drop_duplicates().sort_values(["g", "modalidade"]).reset_index(drop=True)
    o["pool"] = pd.MultiIndex.from_frame(pools).get_indexer(pd.MultiIndex.from_frame(o[["g", "modalidade"]]))
    # reposições: no modo interno, só se juntam operações com a mesma PD de concessão (δ do 1º ano)
    o["pool_repo"] = o.pool if internos is None else pd.factorize(pd.MultiIndex.from_arrays([o.pool, o.delta.round(8)]))[0]

    B = cronograma(o.saldo, o.taxa_aa, o.meses, o.tipo_amortizacao, MESES_MAX)
    rm = (1 + o.taxa_aa.to_numpy()[:, None]) ** (1 / 12)
    fluxo = B[:, :-1] * rm - B[:, 1:]                                    # juros e principal do mês
    DF = (curva if isinstance(curva, np.ndarray) else migracao.fatores_desconto(curva, ettj, MESES_MAX) if curva is not None
          else np.ones((MESES_MAX, migracao.NIVEIS)))                  # `curva` pronta: os fatores do pacote publicado
    vida, preco = np.zeros((len(o), anos + 1, 2)), np.zeros((len(o), anos + 1, migracao.NIVEIS))
    desc = rm ** -(np.arange(MESES_MAX)[None] + 0.5)                      # taxa efetiva, meio do mês
    for a in range(anos + 1):
        s, b = 12 * a, B[:, 12 * a]
        x = np.divide(B[:, s:-1] * desc[:, : MESES_MAX - s] / 12, b[:, None], out=np.zeros((len(o), MESES_MAX - s)), where=b[:, None] > 0)
        vida[:, a, 0], vida[:, a, 1] = x[:, :12].sum(axis=1), x.sum(axis=1)
        preco[:, a] = fluxo[:, s:] @ DF[: MESES_MAX - s]
    pi = np.zeros((len(grupos), migracao.NIVEIS))
    np.add.at(pi, (o.g.to_numpy()[viva], o.nivel.to_numpy()[viva]), o.saldo.to_numpy()[viva])
    s = pi.sum(axis=1, keepdims=True)
    pi = np.where(s > 0, pi / np.where(s > 0, s, 1), 1 / migracao.NIVEIS)
    return Carteira(o, grupos, setores, combos, pools, B[:, : H + 1], vida, preco, pd_, pi, premissas, internos is not None, lgd3,
                    0.0 if internos is None else internos.limiar, ttc_pit)
