"""LGD construída por tipo de garantia, na trajetória macro.

Não há dado público de recuperação por operação. Com EAD = 1 e default no mês d:
    V_d = cobertura · exp(Σ g_t) · (1 - depreciação)^(d/12)          valor da garantia na data do default
    R_g = min(V_d · (1 - h), Π(1 + i_t))                             venda no fim do workout de w meses, limitada à dívida
                                                                     corrigida (o excedente é do devedor)
Tudo em termos reais: a garantia é deflacionada pelo IPCA, a dívida mantém o valor real até o default e o desconto é real.
    VP_g = R_g / Π(1 + i_t),   VP_custos = c / Π(1 + i_t)
    LGD = 1 - VP_g + VP_custos - f · (1 - VP_g) · (1 - LGD_sem garantia)       limitada a [0, 1]
i_t = Selic real da trajetória + prêmio; f = fração da recuperação sem garantia obtida sobre a parte descoberta (zero no
imóvel, porque a dívida se extingue no leilão da alienação fiduciária residencial).

Índice real g da garantia: imóvel = IVG-R deflacionado (variável do VAR); veículo = IPCA Transportes, por uma ponte estimada em
IPCA e câmbio, menos o IPCA; equipamento = preço real constante; as demais não têm índice.
Recessão. Com x = max(ln(PD do cenário / PD base), 0), PD agregada da carteira, e f = fração do tempo em regime de crise:
    1 - h' = (1 - h) · (1 - a·f) · exp(-b·x)      venda forçada (imóvel, veículo e equipamento)
    w'     = w · (1 + c·f) · exp(d·x)             congestionamento da cobrança (todas, menos aplicação financeira)
Sem garantia: LGD a valor presente por tipo de pessoa e porte, com a Grande ancorada nos 45% da IRB-F. Nas recuperações que
dependem de crédito (sem garantia, aval, recebíveis, consignação e fundo garantidor) a perda segue a PD do cenário por Frye-Jacobs:
    L(PD) = Φ(Φ⁻¹(PD) - k)/PD,   k = Φ⁻¹(PD_base) - Φ⁻¹(PD_base · L_base),
que não pede parâmetro além do par base. A mesma relação aplicada à LGD base de cada garantia é um piso da LGD do cenário quando a
PD sobe: a LGD condicional não cai quando a PD do cenário aumenta.

Cenários: "base" e "icaap" = base e estresse do ICAAP, com o último mês repetido depois do fim; "crise" = VAR no pior regime de
crédito até o default (ou pela duração média, se maior) e normal depois; "2015-16" = macro realizado desde 01/2015, de comparação. O
default ocorre no mês `mes_default` (segundo ano: as defasagens dos satélites chegam a 12 meses) e a PD é a média dos 12 meses
anteriores.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

from prismo.base import _tabelas_gerador as tg
from prismo.base.provisao_regulatoria import CARTEIRAS, classificar_carteira
from prismo.calibragem import indice_credito, regimes
from prismo.calibragem.config import Lgd
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.estat import mqo_nw
from prismo.coleta.comum import Contexto

SEM = "SEM_GARANTIA"
IPCA_TRANSPORTES = 1639
INDICE = {"IMOVEL": "imovel", "VEICULO": "veiculo", "EQUIPAMENTO": "equipamento"}     # também as que sofrem venda forçada
SEM_CONGESTIONAMENTO = ("APLICACAO_FINANCEIRA",)
CREDITO = {SEM: None, "AVAL": "PJ", "RECEBIVEIS": "PJ", "CONSIGNACAO": "PF", "FGI": "PJ"}   # pessoa cuja PD move a perda
# segmento e modalidade de referência de cada garantia (parte descoberta e carteira C1–C5)
REFERENCIA = {"IMOVEL": ("PF", "PF - Habitacional"), "VEICULO": ("PF", "PF - Veículos"),
              "EQUIPAMENTO": ("Médio", "PJ - Investimento"), "RECEBIVEIS": ("Médio", "PJ - Operações com recebíveis"),
              "APLICACAO_FINANCEIRA": ("Médio", "PJ - Capital de giro"), "FGI": ("Pequeno", "PJ - Capital de giro"),
              "AVAL": ("Médio", "PJ - Capital de giro"), "CONSIGNACAO": ("PF", "PF - Empréstimo com consignação em folha")}


# ------------------------------------------------------------------ fórmulas
def frye_jacobs(perda, pd_base, pd_cenario):
    """Perda dado o default quando a PD passa de `pd_base` a `pd_cenario`, com o par base preservado."""
    L, p0, p1 = (np.clip(np.asarray(v, float), 1e-9, 1 - 1e-9) for v in (perda, pd_base, pd_cenario))
    return np.clip(norm.cdf(norm.ppf(p1) - norm.ppf(p0) + norm.ppf(p0 * L)) / p1, 0.0, 1.0)


def lgd(cobertura, haircut, custo, fator_desconto, indice=1.0, depreciacao=0.0, meses_default=0, residual=0.0, lgd_sem=1.0):
    """LGD de uma operação com garantia. `fator_desconto` = Π(1+i) no workout; `indice` = valor da garantia no default
    sobre o da data-base, antes da depreciação. Aceita vetores."""
    V = np.asarray(cobertura, float) * indice * (1 - np.asarray(depreciacao, float)) ** (np.asarray(meses_default) / 12)
    vp = np.minimum(V * (1 - np.asarray(haircut, float)), fator_desconto) / fator_desconto
    x = 1 - vp + np.asarray(custo, float) / fator_desconto - residual * (1 - vp) * (1 - np.asarray(lgd_sem, float))
    return np.clip(x, 0.0, 1.0)


# ------------------------------------------------------------------ trajetórias
def ponte_transportes(sgs: pd.DataFrame, macro: pd.DataFrame) -> pd.DataFrame:
    """IPCA Transportes em 12 meses (log, %) = a + b1·IPCA + b2·câmbio + e; proxy do preço de veículos usados."""
    s = sgs[sgs.codigo == IPCA_TRANSPORTES]
    v = pd.Series(np.log1p(s.valor.to_numpy() / 100), index=pd.PeriodIndex(pd.to_datetime(s.data), freq="M")).sort_index()
    y = 100 * v[~v.index.duplicated()].rolling(12).sum()
    d = pd.DataFrame({"y": y, "ipca": macro.ipca, "cambio": macro.cambio}).dropna()
    r = mqo_nw(d.y.to_numpy(), np.column_stack([np.ones(len(d)), d.ipca, d.cambio]), 12)
    s2 = float(np.sqrt(r["residuo"] @ r["residuo"] / (len(d) - 3)))
    return pd.DataFrame({"termo": ["constante", "ipca", "cambio"], "coeficiente": r["coef"], "erro_padrao": r["ep"], "r2": r["r2"],
                         "sigma": s2, "n": len(d)})


def trajetorias(reg: dict, macro: pd.DataFrame, cenario: str, meses: int, n: int, semente: int,
                minimo: int = 0) -> np.ndarray:
    """n x meses x K com a sequência de regimes do cenário imposta (crise por pelo menos `minimo` meses)."""
    var, m = reg["var"], reg["modelo"]
    crise, normal = m.nomes.index("crise"), m.nomes.index("normal")
    dur = max(int(round(m.duracao[crise])), minimo) if cenario == "crise" else 0
    H = macro[var.variaveis].dropna().to_numpy(float)[-var.p:]
    rng, I = np.random.default_rng(semente), np.eye(m.k)
    partes, h = [], np.broadcast_to(H, (n, *H.shape))
    for r, t in ((crise, min(dur, meses)), (normal, meses - min(dur, meses))):
        if t:
            Y, _ = regimes.simular(var, I, h, np.broadcast_to(I[r], (n, m.k)), t, rng)
            partes.append(Y)
            h = np.concatenate([h, Y], axis=1)[:, -var.p:]
    return np.concatenate(partes, axis=1)


def caminho_icaap(tabela: pd.DataFrame, cenario: str, variaveis: list[str], meses: int) -> np.ndarray:
    d = tabela[tabela.cenario == cenario].sort_values("mes")[variaveis].to_numpy(float)
    return np.vstack([d, np.repeat(d[-1:], max(meses - len(d), 0), axis=0)])[None, :meses]


def indices(Y: np.ndarray, variaveis: list[str], ponte: pd.DataFrame) -> dict[str, np.ndarray]:
    """Log acumulado do índice real de cada garantia. A variação em 12 meses entra como 1/12 por mês."""
    v = {k: Y[:, :, variaveis.index(k)] for k in ("imoveis", "ipca", "cambio")}
    b = ponte.set_index("termo").coeficiente
    g = {"imovel": v["imoveis"], "veiculo": b.constante + (b.ipca - 1) * v["ipca"] + b.cambio * v["cambio"],
         "equipamento": np.zeros_like(v["ipca"])}
    return {k: np.cumsum(x, axis=1) / 1200 for k, x in g.items()}


def pd_trajetoria(coefs: pd.DataFrame, w: pd.Series, macro: pd.DataFrame, Y: np.ndarray, variaveis: list[str], pontes: pd.DataFrame,
                  meses: slice) -> dict[str, float]:
    """PD anual média da carteira ("total") e dos dois tipos de pessoa nos `meses`, na trajetória média do cenário."""
    q = regimes.projetar_macro(macro, Y.mean(axis=0), variaveis, pontes)
    grupos = {"total": w, "PF": w[w.index.str.startswith("PF|")], "PJ": w[w.index.str.startswith("PJ|")]}
    return {k: float(indice_credito.pd_agregada(coefs, x, q).iloc[len(macro):].iloc[meses].mean()) for k, x in grupos.items()}


# ------------------------------------------------------------------ montagem
def _sortear(faixa: list[float], u: np.ndarray) -> np.ndarray:
    """Triangular (central, mínimo, máximo) pelo quantil u."""
    c, a, b = faixa
    if b <= a:
        return np.full(len(u), c)
    f = (c - a) / (b - a)
    return np.where(u < f, a + np.sqrt(u * (b - a) * (c - a)), b - np.sqrt((1 - u) * (b - a) * (b - c)))


def _perda_credito(tipo: str, perda, pds: dict, cenario: str, pessoa: str | None = None):
    p = pessoa or CREDITO.get(tipo)
    return perda if p is None or cenario == "base" else frye_jacobs(perda, pds["base"][p], pds[cenario][p])


def calcular(cfg: Lgd, cam: dict, pds: dict, tipo: str, cenario: str, U: np.ndarray | None, consistencia: bool = True, **ajuste) -> np.ndarray:
    """LGD por trajetória. `U` = quantis das premissas (None: valores centrais). `consistencia`: piso de
    Frye-Jacobs sobre a LGD base. `ajuste` substitui premissas (sensibilidade)."""
    n = len(cam[cenario]["desconto"])
    q = lambda faixa, j: np.full(n, faixa[0]) if U is None else _sortear(faixa, U[:, j])  # noqa: E731
    seg = REFERENCIA[tipo][0] if tipo in REFERENCIA else ajuste["segmento"]
    pes = "PF" if seg == "PF" else "PJ"
    base_sem = ajuste.get("lgd_sem", q(cfg.sem_garantia[seg], 5))
    sem = _perda_credito(SEM, base_sem, pds, cenario, pes)
    if tipo == SEM:
        return np.clip(sem, 0, 1)
    g = cfg.garantias[tipo]
    h = _perda_credito(tipo, ajuste.get("haircut", q(g.haircut, 0)), pds, cenario)
    d, c, k = cfg.mes_default, cam[cenario], cfg.recessao
    x, f = max(np.log(pds[cenario]["total"] / pds["base"]["total"]), 0.0), pds[cenario]["crise"]
    s = [ajuste.get(v, q(getattr(k, v), 7 + j)) for j, v in enumerate(("venda_forcada", "haircut_pd", "workout_crise", "workout_pd"))]
    w = ajuste.get("workout", q(g.workout, 2)) * np.ones(n)
    if tipo in INDICE:
        h = 1 - (1 - h) * (1 - s[0] * f) * np.exp(-s[1] * x)
    if tipo not in SEM_CONGESTIONAMENTO:
        w = w * (1 + s[2] * f) * np.exp(s[3] * x)
    w = np.minimum(np.rint(w).astype(int), c["desconto"].shape[1] - d)
    premio = np.broadcast_to(ajuste.get("premio", q(cfg.premio_desconto, 4)), n)[:, None]
    acum = np.hstack([np.zeros((n, 1)), np.cumsum(np.log1p(c["desconto"] + premio), axis=1) / 12])
    i = np.arange(n)
    fd = np.exp(acum[i, d + w] - acum[i, d])
    indice = np.exp(c["indices"][INDICE[tipo]][:, d - 1]) if tipo in INDICE else 1.0
    a, b = tg.VALOR_GARANTIA[tipo]
    cob = ajuste.get("cobertura", (a + b) / 2 if U is None else a + (b - a) * U[:, 6])
    out = lgd(cob, h, ajuste.get("custo", q(g.custo, 1)), fd, indice, q(g.depreciacao, 3), d, g.residual, sem)
    if cenario == "base" or not consistencia or pds[cenario][pes] <= pds["base"][pes]:
        return out
    base = calcular(cfg, cam, pds, tipo, "base", U, **ajuste)
    return np.maximum(out, frye_jacobs(np.clip(base, 1e-6, 1), pds["base"][pes], pds[cenario][pes]))


def _debentures(ctx: Contexto, meses_max: int) -> pd.DataFrame:
    """Preço das debêntures negociadas depois de um evento de default do emissor (até `meses_max` antes do preço)."""
    pub = Path(ctx.dir)
    try:
        deb, snd, ev = (pd.read_parquet(pub / a) for a in ("anbima/debentures.parquet", "anbima/snd.parquet", "eventos/default.parquet"))
    except FileNotFoundError:
        return pd.DataFrame()
    d = deb.merge(snd.drop_duplicates("papel")[["papel", "emissor", "cnpj_emissor"]], on="papel")
    d["cnpj_raiz"], d["data"] = d.cnpj_emissor.astype(str).str.zfill(14).str[:8], pd.to_datetime(d.data)
    e = ev.assign(data_evento=pd.to_datetime(ev.data))[["cnpj_raiz", "tipo", "data_evento"]]
    x = d.merge(e.astype({"cnpj_raiz": object}), on="cnpj_raiz")
    dias = (x.data - x.data_evento).dt.days
    x = x[(dias > 0) & (dias <= 30.4 * meses_max) & x.pct_par.notna()].sort_values("data_evento")
    x = x.drop_duplicates(["papel", "data"], keep="last")
    if x.empty:
        return x
    t = x.groupby(["cnpj_raiz", "emissor", "tipo", "data_evento"]).agg(papeis=("papel", "nunique"), preco=("pct_par", "median"),
                                                                     ultima_data=("data", "max")).reset_index()
    t["lgd_mercado"] = (1 - t.preco / 100).clip(0, 1)
    return t


def calibrar(ctx: Contexto, cfg: Lgd, macro: pd.DataFrame, reg: dict, sgs: pd.DataFrame, conj: ConjuntoParametros) -> pd.DataFrame:
    var, coefs = reg["var"], conj.tabelas["satelites_coeficientes"]
    ponte = ponte_transportes(sgs[pd.to_datetime(sgs.data) <= pd.Timestamp(conj.data_base)], macro)
    T, n = cfg.mes_default + 2 * int(max(g.workout[2] for g in cfg.garantias.values())), cfg.simulacoes
    cam, pds, medias, v = {}, {}, [], var.variaveis
    antes = macro[macro.index < pd.Period("2015-01", "M")]
    icaap = conj.tabelas["cenarios_icaap"]
    fontes = {"base": (caminho_icaap(icaap, "base", v, T), macro), "icaap": (caminho_icaap(icaap, "estresse", v, T), macro),
              "crise": (trajetorias(reg, macro, "crise", T, n, conj.semente, cfg.mes_default), macro),
              "2015-16": (macro[v].ffill()[macro.index >= pd.Period("2015-01", "M")].to_numpy(float)[None, :T], antes)}
    suav = reg["modelo"].suavizadas.iloc[:, -1]
    em_crise = {"base": 0.0, "icaap": float(conj.tabelas["cenarios_icaap"].query("cenario == 'estresse'").regime.eq("crise").mean()), "crise": 1.0,
                "2015-16": float(suav[pd.Period("2015-01", "M"):].iloc[:cfg.mes_default].mean())}
    w_cel = indice_credito.pesos_celulas(conj.tabelas["pd_celula"])
    for cen, (Y, hist) in fontes.items():
        sr = Y[:, :, v.index("selic_real")] / 100
        todos = lambda A: np.broadcast_to(A, (n, T))  # noqa: E731
        cam[cen] = {"desconto": todos(np.maximum(sr, 0.0)),
                    "indices": {k: todos(x) for k, x in indices(Y, v, ponte).items()}}
        pds[cen] = pd_trajetoria(coefs, w_cel, hist, Y, v, reg["pontes"], slice(cfg.mes_default - 12, cfg.mes_default)) | {"crise": em_crise[cen]}
        medias.append({"cenario": cen, "pd_PF": pds[cen]["PF"], "pd_PJ": pds[cen]["PJ"], "pd_total": pds[cen]["total"], "fracao_crise": em_crise[cen],
                       "selic_real_media": float(cam[cen]["desconto"][:, cfg.mes_default:].mean()),
                       **{f"indice_{k}_no_default": float(np.exp(x[:, cfg.mes_default - 1]).mean()) for k, x in cam[cen]["indices"].items()}})
    U = np.random.default_rng(conj.semente + 7).random((n, 11))
    db, M, linhas = conj.data_base.isoformat(), "lgd", []
    pisos = pd.read_csv(Path(tg.__file__).parent / "dominios" / "pisos_perda_incorrida_352.csv")
    alvos = [(t, REFERENCIA[t][0], REFERENCIA[t][1]) for t in cfg.garantias] + [(SEM, s, "") for s in cfg.sem_garantia]
    for tipo, seg, mod in alvos:
        extra = {"segmento": seg} if tipo == SEM else {}
        if tipo == SEM:
            mod = "PF - Empréstimo sem consignação em folha" if seg == "PF" else "PJ - Capital de giro"
        cart = classificar_carteira([mod], [tipo], db)[0]
        col = pisos[CARTEIRAS[CARTEIRAS.index(cart)]].astype(float)
        w = int(cfg.garantias[tipo].workout[0]) if tipo != SEM else 0
        x = {"tipo_garantia": tipo, "segmento": seg, "carteira_352": cart, "piso_mes_0": float(col.iloc[0]),
             "piso_12_meses": float(col.iloc[min(12, len(col) - 1)])}
        for cen in fontes:
            # ponto: premissas centrais e média das trajetórias e da cobertura; intervalo: premissas e macro sorteados
            a, b = tg.VALOR_GARANTIA.get(tipo, (1.0, 1.0))
            cob = {} if tipo == SEM else {"cobertura": a + (b - a) * (np.random.default_rng(1).permutation(n) + .5) / n}
            pt = float(calcular(cfg, cam, pds, tipo, cen, None, **cob, **extra).mean())
            if cen == "2015-16":
                x[f"lgd_{cen}"] = pt
                continue
            s = calcular(cfg, cam, pds, tipo, cen, U, **extra)
            lo, hi = np.quantile(s, [0.025, 0.975])
            if cen != "base":
                x[f"lgd_{cen}_sem_consistencia"] = float(calcular(cfg, cam, pds, tipo, cen, None, consistencia=False, **cob, **extra).mean())
            x |= {f"lgd_{cen}": pt, f"ic_inf_{cen}": min(lo, pt), f"ic_sup_{cen}": max(hi, pt), f"ep_{cen}": float(s.std(ddof=1))}
            conj.parametro(M, f"lgd_{cen}", f"{tipo}|{seg}", pt, n, "LGD construída; intervalo por sorteio das premissas (triangular na faixa), "
                           "e da cobertura, com o macro do cenário", erro_padrao=x[f"ep_{cen}"], ic=(x[f"ic_inf_{cen}"], x[f"ic_sup_{cen}"]))
        x["dif_crise"], x["dif_icaap"], x["workout_meses"] = x["lgd_crise"] - x["lgd_base"], x["lgd_icaap"] - x["lgd_base"], w
        x["lgd_acima_do_piso"] = x["lgd_base"] >= x["piso_mes_0"]
        x["lgd_gerador"] = tg.LGD_GARANTIA[tipo]
        linhas.append(x)
    t = pd.DataFrame(linhas)
    # sensibilidade: uma premissa por vez nos extremos da faixa, demais centrais
    sens, prem = [], []
    for tipo, g in cfg.garantias.items():
        for nome, faixa in (("haircut", g.haircut), ("custo", g.custo), ("workout", g.workout), ("premio", cfg.premio_desconto),
                            ("lgd_sem", cfg.sem_garantia[REFERENCIA[tipo][0]]), ("cobertura", [np.nan, *tg.VALOR_GARANTIA[tipo]]),
                            *((k, getattr(cfg.recessao, k)) for k in type(cfg.recessao).model_fields)):
            for lado, v in (("mínimo", faixa[1]), ("máximo", faixa[2])):
                sens.append({"tipo_garantia": tipo, "premissa": nome, "extremo": lado, "valor": v,
                             **{f"lgd_{c}": float(calcular(cfg, cam, pds, tipo, c, None, **{nome: v}).mean()) for c in ("base", "crise", "icaap")}})
        for nome in ("haircut", "custo", "workout", "depreciacao"):
            c, a, b = getattr(g, nome)
            prem.append({"tipo_garantia": tipo, "premissa": nome, "central": c, "minimo": a, "maximo": b})
            conj.parametro(M, nome, tipo, c, 0, "premissa com faixa (sem dado público de recuperação)", ic=(a, b))
        prem.append({"tipo_garantia": tipo, "premissa": "residual", "central": g.residual, "minimo": g.residual, "maximo": g.residual})
    for s, (c, a, b) in cfg.sem_garantia.items():
        prem.append({"tipo_garantia": f"{SEM}|{s}", "premissa": "lgd", "central": c, "minimo": a, "maximo": b})
    for nome in type(cfg.recessao).model_fields:
        c, a, b = getattr(cfg.recessao, nome)
        prem.append({"tipo_garantia": "recessão", "premissa": nome, "central": c, "minimo": a, "maximo": b})
        conj.parametro(M, f"recessao_{nome}", "todas", c, 0, "premissa com faixa (sem dado público de recuperação)", ic=(a, b))
    for r in ponte.itertuples():
        conj.parametro(M, f"ponte_transportes_{r.termo}", "VEICULO", r.coeficiente, r.n, "MQO do IPCA Transportes em 12 meses, Newey-West(12)",
                       erro_padrao=r.erro_padrao)
    deb = _debentures(ctx, cfg.meses_evento_debenture)
    conj.tabelas |= {"lgd": t, "lgd_sensibilidade": pd.DataFrame(sens), "lgd_premissas": pd.DataFrame(prem), "lgd_macro": pd.DataFrame(medias),
                     "lgd_ponte_transportes": ponte}
    if len(deb):
        g = t[(t.tipo_garantia == SEM) & (t.segmento == "Grande")].iloc[0]
        med = float(deb.lgd_mercado.median())
        conj.tabelas["lgd_checagem_debentures"] = pd.DataFrame([{
            "lgd_mediana_debentures": med, "emissores": len(deb), "lgd_base": g.lgd_base, "lgd_crise": g.lgd_crise, "lgd_icaap": g.lgd_icaap,
            "dentro_do_intervalo_base": bool(g.ic_inf_base <= med <= g.ic_sup_base), "dentro_do_intervalo_crise": bool(g.ic_inf_crise <= med <= g.ic_sup_crise)}])
        conj.tabelas["lgd_debentures"] = deb.assign(data_evento=deb.data_evento.astype(str), ultima_data=deb.ultima_data.astype(str))
    for tipo, g in cfg.garantias.items():
        conj.premissa(f"LGD {tipo}: haircut {g.haircut[0]:.3f} ({g.haircut[1]:.3f} a {g.haircut[2]:.3f}), custos {g.custo[0]:.3f} do EAD "
                      f"({g.custo[1]:.3f} a {g.custo[2]:.3f}), workout de {g.workout[0]:g} meses ({g.workout[1]:g} a {g.workout[2]:g}), "
                      f"depreciação {g.depreciacao[0]:.3f} a.a., recuperação residual {g.residual:.3f} da sem garantia.")
    conj.premissa("LGD sem garantia, a valor presente: " + ", ".join(f"{s} {v[0]:.3f} ({v[1]:.3f} a {v[2]:.3f})" for s, v in cfg.sem_garantia.items())
                  + "; a Grande é a da IRB-F (45%) e as demais são premissa.")
    conj.premissa(f"LGD: valores reais (garantia deflacionada pelo IPCA) e desconto pela Selic real da trajetória mais {cfg.premio_desconto[0]:.3f} ({cfg.premio_desconto[1]:.3f} a "
                  f"{cfg.premio_desconto[2]:.3f}); a recuperação é limitada à dívida corrigida pela mesma taxa.")
    conj.premissa("LGD: em sem garantia, aval, recebíveis, consignação e fundo garantidor a perda sobe com a PD do cenário por Frye-Jacobs.")
    k = cfg.recessao
    conj.premissa(f"LGD na recessão: o regime de crise reduz o valor de venda de imóvel, veículo e equipamento em {k.venda_forcada[0]:.3f} "
                  f"({k.venda_forcada[1]:.3f} a {k.venda_forcada[2]:.3f}) e alonga o workout em {k.workout_crise[0]:.3f} ({k.workout_crise[1]:.3f} a "
                  f"{k.workout_crise[2]:.3f}); as elasticidades à PD agregada são {k.haircut_pd[0]:.3f} ({k.haircut_pd[1]:.3f} a {k.haircut_pd[2]:.3f}) no valor "
                  f"e {k.workout_pd[0]:.3f} ({k.workout_pd[1]:.3f} a {k.workout_pd[2]:.3f}) no prazo. Valores de julgamento, sem estimação.")
    conj.premissa("LGD com garantia: piso de consistência de Frye-Jacobs sobre a LGD base; a LGD do cenário não cai quando a PD sobe.")
    conj.premissa("LGD: a dívida mantém o valor real até o default e o preço real de equipamentos é constante, fora a depreciação.")
    conj.premissa(f"LGD: crise = pior regime de crédito imposto até o default, no mês {cfg.mes_default}; base e ICAAP repetem o último mês do cenário "
                  "depois do fim; o macro realizado de 2015-16 fica de comparação.")
    conj.premissa("LGD: EAD constante até o default, sem amortização; a garantia segue o índice e a depreciação nesse prazo.")
    conj.premissa("LGD de recebíveis: haircut fixado também pela coerência com a carteira C3 da Res. BCB 352 (piso de 45% no 91º dia).")
    conj.premissa("LGD: cobertura (garantia/EAD) uniforme na faixa do gerador da base hipotética; no motor vale a de cada operação.")
    conj.premissa("LGD de veículo: preço do usado pela proxy IPCA Transportes, que inclui combustíveis e passagens e tende a subir com câmbio e "
                  "inflação na crise; a proxy pode subestimar a queda do usado.")
    conj.premissa("LGD: preços de debêntures após o evento são posteriores à data-base e servem só de checagem.")
    return t
