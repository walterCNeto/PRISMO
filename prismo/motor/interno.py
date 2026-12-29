"""Modo interno: o parâmetro do banco dá o nível de cada operação; o PRISMO dá a dinâmica. O modo mercado não passa por aqui.

PD. Âncora por operação, no cenário s e ano t:  logit PD_i(s,t) = logit PD_PIT,i + Δlogit_célula(s,t),
  com Δlogit_célula(s,t) = logit PD_célula(s,t) - logit PD_célula(partida). É o δ da preparação com o fator da instituição igual a 1:
  δ_i = logit PD_PIT,i - logit PD_célula(partida).
TTC → PIT:  logit PD_PIT = logit PD_TTC + [logit PD_célula(partida) - logit PD_célula(longo prazo)], a de longo prazo sendo a média da PD mensal dos
  satélites em todo o histórico macro, anualizada. Vale para pd_12m e pd_lifetime.
Horizonte da PD ≠ 12 meses (definições):  PD_12 = 1 - (1 - PD_h)^(12/h).
Estrutura a termo, com M = maturidade em meses:  h = 1 - [(1 - PD_life) / (1 - PD_12)]^(12/(M-12)), intensidade marginal anual após o 1º ano
  (M <= 12: h = PD_12). Sem pd_lifetime, h = PD_12: a migração de mercado parte do nível P01-P20 da PD_12. Sem pd_12m,
  PD_12 = 1 - (1 - PD_life)^(12/max(M,12)), com flag. Sem as duas, a PD é a de mercado da célula, sem fator da instituição.
LGD (estágios 1 e 2). Longo prazo: max(LGD, Frye-Jacobs(LGD, PD_base, PD_cenário)); downturn: fixa. Sem lgd, a de mercado (garantia).
CCF. EAD = saldo + ccf x limite não utilizado na partida; dali em diante sobe com a piora da PD até o máximo, como no mercado.
Estágio 3 (fora do sorteio). O nível é o do banco e a variação é a da curva, com a = meses_em_default e a curva_lgd da modalidade (ou "todos"):
  LGD(h) = min(1, max(0, lgd_default_atual + curva(a + 12h) - curva(a))); sem lgd_default_atual, curva(a + 12h). A ela se somam a piora da LGD pela
  garantia no cenário e o vínculo de Frye-Jacobs. Sem curva, lgd_default_atual, com o piso da Res. BCB 352 por idade na perda contábil (como na v1).
  Sem os dois, a regra de mercado.
Reposições da carteira constante: a concessão nova usa a PD de 12 meses da operação original na partida (δ do 1º ano), com o Δlogit do cenário no ano
  da reposição, e não a intensidade depois do 1º ano. No modo mercado o δ é constante, e é isso que a v1 já faz.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from prismo.base import internos, layout
from prismo.calibragem import satelites
from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.estat import expit, logit, pd_mensal

MODOS = ("mercado", "interno")
EPS = 1e-9


@dataclass
class Internos:
    """Entradas do modo interno: o arquivo de definições (obrigatório) e a tabela anexa curva_lgd (opcional)."""
    definicoes: dict
    curva: pd.DataFrame | None = None

    def __post_init__(self):
        if not self.definicoes:
            raise ValueError("o modo interno exige o arquivo de definições")
        if p := internos.problemas_definicoes(self.definicoes):
            raise ValueError(f"arquivo de definições inválido: {p}")
        if self.curva is not None and (p := [x for x in internos.problemas_curva(self.curva) if x[0] == "erro"]):
            raise ValueError(f"curva_lgd inválida: {p}")

    @property
    def limiar(self) -> float:
        """Razão de PD lifetime contra a partida que leva ao estágio 2; 0 = regra do PRISMO."""
        v = self.definicoes["regra_sicr"].get("limiar")
        return 0.0 if v is None else float(v)


def longo_e_partida(conj: ConjuntoParametros, sensibilidade: str = "padrao") -> pd.DataFrame:
    """Por célula: PD anual de longo prazo (média dos satélites) e na partida; NaN no longo prazo onde não há satélite."""
    t = conj.tabelas
    co = t["satelites_coeficientes" + ("_elasticidade_encolhida" if sensibilidade == "elasticidade_encolhida" else "")]
    macro = t["macro_mensal"].set_index("mes")
    macro.index = pd.PeriodIndex(macro.index, freq="M")
    macro, base = macro.ffill(), t["pd_celula"].set_index("celula").pd_12m
    out = {}
    for c in base.index:
        longo = np.nan if c not in set(co.celula) else -np.expm1(12 * np.log1p(-float(satelites.prever_pd(co, macro, c).dropna().mean())))
        out[c] = (float(longo), float(-np.expm1(12 * np.log1p(-float(pd_mensal(base[c]))))))
    return pd.DataFrame.from_dict(out, orient="index", columns=["longo", "partida"])


def desvio_partida(conj: ConjuntoParametros, sensibilidade: str = "padrao") -> pd.Series:
    """Deslocamento TTC→PIT por célula: logit PD(partida) - logit PD(longo prazo dos satélites). Zero onde não há satélite."""
    t = longo_e_partida(conj, sensibilidade)
    return pd.Series(logit(np.clip(t.partida, EPS, 1 - EPS)) - logit(np.clip(t.longo.fillna(t.partida), EPS, 1 - EPS)), index=t.index)


def tabela_ttc_pit(conj: ConjuntoParametros, o: pd.DataFrame, ttc: np.ndarray, pit: np.ndarray, sensibilidade: str) -> pd.DataFrame:
    """Por célula com PD interna: deslocamento em logit e a PD equivalente (longo prazo → partida; média informada → convertida, peso: saldo), em %."""
    t, desvio = longo_e_partida(conj, sensibilidade), desvio_partida(conj, sensibilidade)
    usa = ~np.isnan(ttc)
    d = pd.DataFrame({"celula": o.celula.to_numpy()[usa], "saldo": o.saldo.to_numpy()[usa], "ttc": ttc[usa], "pit": pit[usa]})
    linhas = []
    for c, g in d.groupby("celula"):
        linhas.append({"celula": c, "operacoes": len(g), "deslocamento_logit": desvio[c], "pd_longo_prazo_pct": 100 * t.longo[c], "pd_partida_pct": 100 * t.partida[c],
                       "pd_informada_ttc_pct": 100 * np.average(g.ttc, weights=g.saldo), "pd_convertida_pit_pct": 100 * np.average(g.pit, weights=g.saldo)})
    return pd.DataFrame(linhas)


def _numero(b: pd.DataFrame, c: str) -> np.ndarray:
    return pd.to_numeric(b[c], errors="coerce").to_numpy(float) if c in b else np.full(len(b), np.nan)


def _texto(b: pd.DataFrame, c: str) -> np.ndarray:
    return b[c].astype("string").str.strip().fillna("").to_numpy(dtype=object) if c in b else np.full(len(b), "", dtype=object)


def curva_na_idade(curva: pd.DataFrame | None, modalidade: np.ndarray, idade: np.ndarray) -> np.ndarray:
    """LGD da curva da modalidade (na falta, a de "todos") na idade em meses, linear entre os pontos e constante além deles; NaN sem curva."""
    out = np.full(idade.shape, np.nan)
    if curva is None:
        return out
    c = curva.assign(modalidade=curva.modalidade.astype(str).str.strip(), mes=pd.to_numeric(curva.mes_em_default), v=pd.to_numeric(curva.lgd))
    pontos = {m: g.sort_values("mes") for m, g in c.groupby("modalidade")}
    for i, m in enumerate(modalidade):
        g = pontos.get(m, pontos.get("todos"))
        if g is not None:
            out[i] = np.interp(idade[i], g.mes.to_numpy(float), g.v.to_numpy(float))
    return out


def estrutura_a_termo(pd12: np.ndarray, vida: np.ndarray, meses: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(PD_12, intensidade marginal anual após o 1º ano, flag de PD_12 derivada). NaN = não informado; devolve NaN sem as duas PDs."""
    pd12, vida, meses = (np.asarray(x, float) for x in (pd12, vida, meses))
    M = np.where(np.isnan(meses), 12.0, meses)
    derivada = np.isnan(pd12) & ~np.isnan(vida)
    with np.errstate(invalid="ignore", divide="ignore"):
        p = np.where(derivada, 1 - (1 - vida) ** (12 / np.maximum(M, 12)), pd12)
        h = np.where(~np.isnan(vida) & (M > 12), 1 - np.clip((1 - vida) / np.maximum(1 - p, EPS), 0, 1) ** (12 / np.maximum(M - 12, EPS)), p)
    return p, h, derivada


def parametros(base: pd.DataFrame, o: pd.DataFrame, conj: ConjuntoParametros, ent: Internos, anos: int, sensibilidade: str) -> tuple[pd.DataFrame, np.ndarray, list[str], pd.DataFrame | None]:
    """(colunas por operação, LGD do estágio 3 por horizonte n x anos com -1 = regra de mercado, premissas, deslocamento TTC→PIT por célula ou None).
    `base` e `o` na mesma ordem."""
    b = layout.unificar_descontinuados(base.reset_index(drop=True))
    d, n, e = ent.definicoes, len(b), o.estagio.to_numpy()
    meses = _numero(b, "maturidade_meses")
    pd12, vida = _numero(b, "pd_12m"), _numero(b, "pd_lifetime")
    pd12, vida = np.where(e < 3, pd12, np.nan), np.where(e < 3, vida, np.nan)          # no estágio 3, PD = 1
    hor = float(d["horizonte_pd_meses"])
    pd12 = 1 - (1 - pd12) ** (12 / hor)
    p1, p2, derivada = estrutura_a_termo(pd12, vida, meses)
    tem_pd = ~np.isnan(p1)
    ttc_pit, informada = None, p1
    if d["tipo_pd"] == "TTC":
        desvio = o.celula.map(desvio_partida(conj, sensibilidade)).to_numpy(float)
        converte = lambda p: expit(logit(np.clip(p, EPS, 1 - EPS)) + desvio)  # noqa: E731
        p1, p2 = converte(p1), converte(p2)
        ttc_pit = tabela_ttc_pit(conj, o, np.where(e < 3, informada, np.nan), p1, sensibilidade)
    q = pd.DataFrame(index=o.index)
    q["pd1"], q["pd2"] = np.where(tem_pd, p1, np.nan), np.where(tem_pd, p2, np.nan)
    q["pd12_derivada"] = derivada
    q["meses_int"] = meses

    lgd = np.where(e < 3, _numero(b, "lgd"), np.nan)
    tipo = _texto(b, "tipo_lgd")
    tipo = np.where(tipo == "", d["tipo_lgd_padrao"], tipo)
    q["lgd_int"] = np.where(np.isnan(lgd), -1.0, lgd)
    q["lgd_fj"] = (~np.isnan(lgd) & (tipo == "longo_prazo")).astype(int)

    ccf = _numero(b, "ccf")
    q["ccf_int"] = np.where(e < 3, ccf, np.nan)

    idade = _numero(b, "meses_em_default")
    idade = np.where(np.isnan(idade), np.maximum(o.dias_atraso.to_numpy() - 90, 0) / 30.4375, idade)
    atual = _numero(b, "lgd_default_atual")
    mod = o.modalidade.to_numpy(dtype=object)
    hoje = curva_na_idade(ent.curva, mod, idade)
    curva = np.column_stack([curva_na_idade(ent.curva, mod, idade + 12 * h) for h in range(1, anos + 1)])
    usa_curva = (e == 3) & ~np.isnan(hoje)
    ancorada = usa_curva & ~np.isnan(atual)                                             # nível do banco, variação da curva
    usa_atual = (e == 3) & ~usa_curva & ~np.isnan(atual)
    lgd3 = np.full((n, anos), -1.0)
    lgd3[usa_curva] = curva[usa_curva]
    lgd3[ancorada] = np.clip(atual[ancorada, None] + curva[ancorada] - hoje[ancorada, None], 0.0, 1.0)
    lgd3[usa_atual] = atual[usa_atual, None]
    q["e3_piso"] = usa_atual.astype(int)

    viva = e < 3
    prem = [f"Modo interno: fator da instituição desligado. PD informada como {d['tipo_pd']}" + (", convertida para PIT pelo desvio atual de cada célula." if d["tipo_pd"] == "TTC" else "."),
            f"PD interna em {int((viva & tem_pd).sum())} das {int(viva.sum())} operações adimplentes; PD de 12 meses derivada da lifetime em {int(derivada.sum())}.",
            f"LGD interna em {int((q.lgd_int >= 0).sum())} operações ({int(q.lgd_fj.sum())} de longo prazo); CCF interno em {int(q.ccf_int.notna().sum())}.",
            f"Estágio 3: curva de LGD em {int(usa_curva.sum())} operações ({int(ancorada.sum())} ancoradas em lgd_default_atual), só lgd_default_atual em {int(usa_atual.sum())}, regra de mercado em {int(((e == 3) & ~usa_curva & ~usa_atual).sum())}.",
            "Transferência de estágio: " + (f"PD lifetime a partir de {ent.limiar:g} vezes a da partida (regra_sicr)." if ent.limiar else "regra do PRISMO (regra_sicr sem limiar).")]
    if d["definicao_default"] == "estagio_3_4966":
        prem.append("Definição de default do banco: estágio 3; o motor não reescala a PD entre definições.")
    return q, lgd3, prem, ttc_pit
