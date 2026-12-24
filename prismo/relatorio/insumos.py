"""Insumos das figuras que o motor não grava: distribuição do ICAAP estresse e trajetórias macro mensais.

Chama o motor sem alterá-lo, com os mesmos sorteios das rodadas gravadas, e grava em saida/relatorio/insumos/<cnpj>_<data_base>/. Cada reconstrução é conferida
contra o que o motor já gravou (cauda_*.csv e cenarios.csv); se não reproduzir, falha em vez de desenhar uma figura que não corresponde às tabelas.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from prismo.calibragem import conjunto, regimes
from prismo.calibragem.macro import NUCLEO
from prismo.coleta.comum import RAIZ
from prismo.motor import cauda, comparacoes, inclinacao, perdas, preparacao, simulacao

CENARIOS_COMPARACAO = 4000          # o de prismo.motor.comparacoes, que gerou cenarios.csv
QUANTIS = (0.05, 0.25, 0.50, 0.75, 0.95)
RODADA = "estocastico_constante_mercado"
TOLERANCIA = 1e-6


def pasta_insumos(cnpj: str, data_base: str) -> Path:
    return RAIZ / "saida" / "relatorio" / "insumos" / f"{cnpj}_{data_base}"


def quantis_ponderados(x: np.ndarray, w: np.ndarray, qs) -> np.ndarray:
    """x: cenários x meses; quantis por mês com os pesos de verossimilhança."""
    o = np.argsort(x, axis=0)
    ac = np.cumsum(w[o], axis=0) / w.sum()
    xs = np.take_along_axis(x, o, axis=0)
    return np.stack([xs[np.minimum((ac < q).sum(axis=0), len(w) - 1), np.arange(x.shape[1])] for q in qs])


def _conferir(novo: pd.DataFrame, gravado: pd.DataFrame, chaves: list[str], colunas: list[str], nome: str) -> float:
    m = gravado.merge(novo, on=chaves, suffixes=("_g", "_n"))
    if len(m) != len(gravado):
        raise ArithmeticError(f"{nome}: linhas diferentes das gravadas")
    a, b = m[[c + "_g" for c in colunas]].to_numpy(float), m[[c + "_n" for c in colunas]].to_numpy(float)
    desvio = float(np.nanmax(np.abs(a - b) / np.maximum(np.abs(a), 1.0)))
    if desvio > TOLERANCIA:
        raise ArithmeticError(f"{nome}: a reconstrução difere do gravado em {desvio:.2e}")
    return desvio


def _rodada(config, cnpj: str, data_base: str):
    """Carteira, inclinação e cenários da rodada estocástica constante condicional, com os mesmos sorteios do motor."""
    from prismo.motor.__main__ import carregar_rodada, curvas
    base_csv = RAIZ / "dados" / "hipoteticos" / f"base_hipotetica_{cnpj}_{data_base}.csv"
    cfg, base, escala, motor = carregar_rodada(str(config), str(base_csv), cnpj)
    conj, s, anos = conjunto.carregar(cfg.data_base), cfg.semente, cfg.horizonte_anos
    info = json.loads((motor / f"rodada_{RODADA}.json").read_text(encoding="utf-8"))
    mc = cfg.motor.model_copy(update={"cenarios": info["motor"]["cenarios"]})
    cart = preparacao.preparar(base, conj, cfg.cnpj_banco, cfg.segmento, cfg.data_base, anos, mc, "mercado", escala, *curvas())
    inc = inclinacao.escolher(cart, conj, mc, True, s, "condicional", anos)
    cen = simulacao.gerar_cenarios(conj, mc, anos, s, inclinacao=inc)
    return cfg, motor, conj, s, anos, mc, cart, cen


def gerar(config: str | Path, cnpj: str, data_base: str, forcar: bool = False) -> Path:
    pasta = pasta_insumos(cnpj, data_base)
    if not forcar and (pasta / "conferencia.json").exists():
        return pasta
    cfg, motor, conj, s, anos, mc, cart, cen = _rodada(config, cnpj, data_base)
    pasta.mkdir(parents=True, exist_ok=True)

    # trajetórias da cauda: a mesma função do motor sobre a distribuição gravada
    dist = pd.read_parquet(motor / f"distribuicao_{RODADA}.parquet")
    nomes = list(regimes.carregar_variante(conj.tabelas, mc.indice_regimes)[2].columns)
    novo = pd.concat([cauda.trajetorias(cen, dist, nomes, h, p).assign(tipo=p) for h in sorted({1, anos}) for p in cauda.PERDAS], ignore_index=True)
    gravado = pd.read_csv(motor / f"cauda_{RODADA}.csv", encoding="utf-8-sig", dtype={"cenario": str})
    conf = {"cauda": _conferir(novo, gravado, ["tipo", "horizonte_anos", "cenario", "ano"], ["perda", "selic_real", "desemprego", "atividade", "fator_PF"], "cauda")}

    w = cen.pesos if cen.pesos is not None else np.ones(cen.n)
    meses = pd.period_range(simulacao.macro_mensal(conj).index[-1] + 1, periods=12 * anos, freq="M").astype(str)
    leque, caminhos = [], []
    for j, v in enumerate(NUCLEO):
        q = quantis_ponderados(np.asarray(cen.Y[:, :, j]), w, QUANTIS)
        leque.append(pd.DataFrame({"variavel": v, "mes": meses, **{f"p{int(100 * k):02d}": q[i] for i, k in enumerate(QUANTIS)}}))
    for h in sorted({1, anos}):
        x = dist[dist.horizonte_anos == h]
        L, pw = x.economica.to_numpy(), x.peso.to_numpy() / x.peso.sum()
        o = np.argsort(-L)
        na_cauda = o[L[o] >= perdas.medidas(L, cauda.NIVEL, x.peso.to_numpy())["var"]]
        pesados = na_cauda[np.argsort(-(pw * L)[na_cauda], kind="stable")][:10]
        for r, i in enumerate(pesados):
            for j, v in enumerate(NUCLEO):
                caminhos.append(pd.DataFrame({"horizonte_anos": h, "cenario": f"E{r + 1}", "variavel": v, "mes": meses, "valor": np.asarray(cen.Y[i, :, j])}))
    pd.concat(leque).to_csv(pasta / "leque.csv", index=False, encoding="utf-8-sig")
    pd.concat(caminhos).to_csv(pasta / "cauda_mensal.csv", index=False, encoding="utf-8-sig")
    del cen

    # ICAAP estresse: mesma chamada de prismo.motor.comparacoes
    mc4 = cfg.motor.model_copy(update={"cenarios": CENARIOS_COMPARACAO})
    inc4 = inclinacao.escolher(cart, conj, mc4, True, s, "condicional", anos)
    c = simulacao.gerar_cenarios(conj, mc4, anos, s, "icaap_estresse", None, inclinacao=inclinacao.so_parte(inc4, "fatores"))
    d = perdas.distribuicao(simulacao.simular(cart, c, conj, mc4, True, s))
    d.to_parquet(pasta / "distribuicao_icaap_estresse.parquet", index=False)
    ref = pd.read_csv(motor / "cenarios.csv", encoding="utf-8-sig")
    conf["icaap_estresse"] = _conferir(comparacoes.medidas(d), ref[ref.cenario == "icaap_estresse"], ["horizonte_anos", "perda"],
                                       ["perda_esperada", "var_999", "capital_999"], "icaap_estresse")
    (pasta / "conferencia.json").write_text(json.dumps(conf, indent=1), encoding="utf-8")
    return pasta


def _anos_do_cenario(cen, nomes: list[str], i: int, h: int, perda: float) -> list[dict]:
    """As mesmas colunas por ano de prismo.motor.cauda.trajetorias, para um cenário qualquer."""
    pf = np.array([x.startswith("PF") for x in cen.setores])
    linhas = []
    for a in range(h):
        q = slice(12 * a, 12 * a + 12)
        f = np.array([(cen.regime[i, q] == k).mean() for k in range(len(nomes))])
        linhas.append({"horizonte_anos": h, "perda": perda, "ano": a + 1, "regime": nomes[int(np.argmax(f))], "meses_em_crise": 12 * float(f[cen.crise]),
                       **{k: float(cen.Y[i, 12 * a + 11, j] if k in cauda.FIM else cen.Y[i, q, j].mean()) for j, k in enumerate(NUCLEO)},
                       "fator_PF": float(cen.normais[i][pf, a].mean()), "fator_PJ": float(cen.normais[i][~pf, a].mean())})
    return linhas


def crise(config: str | Path, cnpj: str, data_base: str, forcar: bool = False) -> Path:
    """Cenário de maior peso no ES entre os da cauda com pelo menos 12 meses em crise, por horizonte (cauda_crise.csv e .json)."""
    pasta = pasta_insumos(cnpj, data_base)
    if not forcar and (pasta / "cauda_crise.json").exists():
        return pasta
    cfg, motor, conj, s, anos, mc, cart, cen = _rodada(config, cnpj, data_base)
    dist = pd.read_parquet(motor / f"distribuicao_{RODADA}.parquet")
    gravado = pd.read_csv(motor / f"cauda_{RODADA}.csv", encoding="utf-8-sig", dtype={"cenario": str})
    nomes = list(regimes.carregar_variante(conj.tabelas, mc.indice_regimes)[2].columns)
    em_crise = np.isin(cen.regime, np.atleast_1d(np.arange(len(nomes))[cen.crise]))
    linhas, info, conferidos = [], {}, []
    for h in sorted({1, anos}):
        x = dist[dist.horizonte_anos == h]
        L, pw = x.economica.to_numpy(), x.peso.to_numpy() / x.peso.sum()
        o = np.argsort(-L)
        na_cauda = o[L[o] >= perdas.medidas(L, cauda.NIVEL, x.peso.to_numpy())["var"]]
        ordem = na_cauda[np.argsort(-(pw * L)[na_cauda], kind="stable")]
        conferidos += [r | {"cenario": "E1"} for r in _anos_do_cenario(cen, nomes, int(ordem[0]), h, float(L[ordem[0]]))]
        meses = em_crise[ordem, :12 * h].sum(axis=1)
        com = np.flatnonzero(meses >= 12)
        info[str(h)] = {"na_cauda": int(len(ordem)), "com_crise": int(len(com)), "posicao": int(com[0]) + 1 if len(com) else None}
        if len(com):
            i = int(ordem[com[0]])
            linhas += _anos_do_cenario(cen, nomes, i, h, float(L[i]))
    g = gravado[(gravado.tipo == "economica") & (gravado.cenario == "E1")]
    _conferir(pd.DataFrame(conferidos), g, ["horizonte_anos", "cenario", "ano"], ["perda", "meses_em_crise", "selic_real", "desemprego", "atividade", "fator_PF", "fator_PJ"], "cauda de crise")
    pasta.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(linhas).to_csv(pasta / "cauda_crise.csv", index=False, encoding="utf-8-sig")
    (pasta / "cauda_crise.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    return pasta
