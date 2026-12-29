"""Reprodução do CreditLens (repositório walterCNeto/creditlens) pelo núcleo do PRISMO num modo degenerado.

CreditLens, engine/multifactor.py, versão gaussiana de um período:
    Y_n = a_s·G + b_s·F_s + d_s·ε_n,   default se Y_n < Φ⁻¹(p_n),   perda = Σ EAD_n·LGD_n·1{default}
    a_s² = ρ_G,s (entre setores), a_s² + b_s² = ρ_S,s (dentro do setor), calibradas para as correlações de DEFAULT alvo (padrão 0,080 e 0,030).
PRISMO: Y_n = √ρ_n·Z_s + √(1-ρ_n)·ε_n. O modelo é o mesmo com ρ_n = ρ_S,s e corr(Z_s, Z_t) = √(ρ_G,s·ρ_G,t)/√(ρ_S,s·ρ_S,t).
Modo degenerado: 1 ano, sem macro nem regimes (a PD condicional só depende dos fatores setoriais), saldo constante, sem limite, garantia, desconto, migração e
grupos econômicos. O saldo da operação é EAD x LGD com LGD unitária, como o CreditLens faz ao formar a severidade c_n. As perdas saem de nucleo.rodar e
os fatores de simulacao.fatores_setoriais, os mesmos das rodadas; as correlações de ativo saem da calibragem do próprio CreditLens, chamada do clone.

O clone é só lido: nada é gravado nele, nem __pycache__. As diferenças de definição estão em DIFERENCAS.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import ndtri

from prismo.coleta.comum import RAIZ
from prismo.motor import nucleo, perdas, simulacao

PADRAO = Path(os.environ.get("PRISMO_CREDITLENS_DIR", RAIZ.parent / "CreditLens" / "CreditLens"))
INTRA, INTER = 0.08, 0.03          # alvos de correlação de default, padrão de run_multifactor_analysis
NIVEIS = (0.99, 0.999)
TOL_ESPERADA = 0.005
LOTE = 4_000_000                   # nomes x cenários por chamada, pela memória
DIFERENCAS = [
    "VaR: o CreditLens lê a posição ceil(α·(M-1)) da amostra ordenada, contada do zero; o PRISMO, ceil(α·M)-1. É uma estatística de ordem de diferença, "
    "sem efeito com muitos cenários.",
    "ES: o CreditLens faz a média da fatia [i : M-1], que deixa de fora a maior perda da amostra; o PRISMO inclui todas. O ES do CreditLens fica um pouco abaixo.",
    "Correlação: o CreditLens recebe alvos de correlação de DEFAULT e os converte em correlação de ativos na PD média da carteira (ou do setor); o PRISMO calibra a "
    "correlação de ativos direto. A reprodução usa a do CreditLens.",
    "Estrutura entre setores: posto 1 (um fator global) no CreditLens; matriz livre no PRISMO.",
    "Perda: c = EAD x LGD fixo e sem desconto no CreditLens. No PRISMO normal, a LGD e o CCF variam com o cenário e a perda é descontada até a data-base.",
    "O CreditLens descarta PD igual a 0 ou 1 (piso de 0,030% e teto de 99,990%); a carteira comum só tem operações fora de default."]


def carregar(caminho: str | Path = PADRAO):
    """(multifactor, cmUtilities) do clone, sem gravar bytecode nele."""
    caminho = Path(caminho)
    if not (caminho / "engine" / "multifactor.py").exists():
        raise FileNotFoundError(f"CreditLens não encontrado em {caminho}")
    antes, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    for p in (caminho / "engine", caminho / "engine" / "bolder"):
        if str(p) not in sys.path:
            sys.path.append(str(p))
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import cmUtilities
            import multifactor
    finally:
        sys.dont_write_bytecode = antes
    return multifactor, cmUtilities


# ------------------------------------------------------------------ carteiras
def sintetica(n: int = 1000, semente: int = 42) -> pd.DataFrame:
    """n operações em 8 setores, exposição lognormal, PD de 0,200% a 15,000% e LGD de 0,200 a 0,900."""
    r = np.random.default_rng(semente)
    return pd.DataFrame({"setor": r.choice([f"S{i}" for i in range(1, 9)], n, p=np.arange(8, 0, -1) / 36), "exposicao": 1e6 * r.lognormal(0, 1.2, n),
                         "pd": np.exp(r.uniform(np.log(.002), np.log(.15), n)), "lgd": r.uniform(.2, .9, n)})


def da_base(cart, conj, mc) -> pd.DataFrame:
    """Operações fora do estágio 3: EAD com CCF, PD de 12 meses e LGD base do PRISMO na data-base; setor = fator residual."""
    from prismo.benchmarks.asrf import por_operacao
    d = por_operacao(cart, conj, mc)
    v = (cart.ops.estagio < 3).to_numpy()
    d = pd.DataFrame({"setor": cart.ops.setor.astype(str), "exposicao": d.ead, "pd": d.pd, "lgd": d.lgd})[v]
    return d[d.exposicao * d.lgd > 0].reset_index(drop=True)


# ------------------------------------------------------------------ CreditLens
def correlacoes(d: pd.DataFrame, mf, tabela: pd.DataFrame | None = None, intra: float = INTRA, inter: float = INTER) -> tuple[np.ndarray, np.ndarray]:
    """(ρ_G, ρ_S) de ativos por setor, na ordem de np.unique, pela calibragem do CreditLens; `tabela` = alvos por setor."""
    c, p, n = (d.exposicao * d.lgd).to_numpy(), d.pd.to_numpy(), d.setor.nunique()
    if tabela is not None:
        return mf.rhos_para_motor(mf.calibrar_por_setor(d.setor, c, p, intra, inter, tabela))
    media = float(np.dot(c / c.sum(), p))
    return np.full(n, mf.calibrate_rho(media, inter)), np.full(n, mf.calibrate_rho(media, intra))


def _lote(args) -> np.ndarray:
    caminho, p, c, rg, rs, idx, tamanhos, semente = args
    mf, _ = carregar(caminho)
    np.random.seed(semente)
    return np.concatenate([mf.simulate_losses(len(p), m, p, c, rg, rs, idx, 10.0, 0)[0] for m in tamanhos])


def rodar_creditlens(d: pd.DataFrame, rg, rs, M: int, semente: int = 42, caminho=PADRAO, processos: int = 3) -> np.ndarray:
    """M perdas de simulate_losses, em lotes e processos com sementes próprias."""
    p, c, idx = d.pd.to_numpy(), (d.exposicao * d.lgd).to_numpy(), np.unique(d.setor, return_inverse=True)[1]
    por = max(LOTE // len(d), 1)
    tam = [por] * (M // por) + ([M % por] if M % por else [])
    partes = [(caminho, p, c, rg, rs, idx, tam[k::processos], semente + k) for k in range(processos) if tam[k::processos]]
    if len(partes) == 1:
        return _lote(partes[0])
    with ProcessPoolExecutor(processos) as ex:
        return np.concatenate(list(ex.map(_lote, partes)))


# ------------------------------------------------------------------ PRISMO degenerado
def rodar_prismo(d: pd.DataFrame, rg, rs, M: int, semente: int = 42, modo: str = "exato", fracao_sorteada: float = 0.05, bloco: int = 1000) -> np.ndarray:
    """M perdas do núcleo do PRISMO no modo degenerado."""
    setores, f = np.unique(d.setor, return_inverse=True)
    n, F, H, K = len(d), len(setores), 12, 20
    c, p, r = (d.exposicao * d.lgd).to_numpy(float), d.pd.to_numpy(float), np.asarray(rs, float)[f]
    s = np.sqrt(np.asarray(rg, float) / np.asarray(rs, float))
    R = np.outer(s, s)
    np.fill_diagonal(R, 1.0)
    Z = simulacao.fatores_setoriais(ndtri(simulacao.sobol(M, F, semente)).reshape(M, F, 1), R, np.zeros(F), np.ones((F, 1)))
    # PD da célula em 1/2 e a da operação inteira no deslocamento de logit
    zero = np.zeros(n)
    op = np.column_stack([c, zero, zero, zero, np.ones(n), p / (1 - p), np.sqrt(r), 1 / np.sqrt(1 - r), p, zero, zero, zero, zero,
                          p / (1 - p), np.full(n, -1.0), zero, np.ones(n), zero, zero, zero])
    grande = np.zeros(n, int)
    grande[np.argsort(-c, kind="stable")[: int(round(fracao_sorteada * n))]] = 1
    ix = np.zeros((n, 14), dtype=np.int64)
    ix[:, 4], ix[:, 5], ix[:, 7], ix[:, 0], ix[:, 10], ix[:, 13] = f, 1, f, f, grande, f
    choque, out = np.random.default_rng([semente, 4]).standard_normal(M), np.empty(M)
    C = np.tile(np.linspace(3, -3, K - 1), (K, 1))
    for i in range(0, M, bloco):
        S = min(bloco, M - i)
        um, nada = np.ones((S, 1, H), np.float32), np.zeros((S, 1, H), np.float32)
        saida = np.zeros((S, 1, nucleo.N_S))
        nucleo.rodar(op, ix, np.repeat(c[:, None], H + 1, axis=1), np.zeros((n, 2, 2)), np.zeros((n, 2, K)), np.zeros((5, 120)), np.full((F, K), 1 / K), C,
                     (1 - 1e-12, 2.0, 3, 0.0, 0.0, 0.0, 24, 0.0), False, modo == "exato", int(semente * 1000003 % 2 ** 31) + i, np.full((S, F, 1), .5), np.full((S, F, 1), .5),
                     np.zeros((S, F, 1)), np.column_stack([np.zeros(F), np.ones(F), np.arange(F, dtype=float)]), np.ascontiguousarray(Z[i: i + S]), um, nada, nada, nada, um,
                     np.zeros((S, 1, 2, simulacao.GRADE), np.float32), np.zeros((n, 1)), simulacao.GRADE, np.ones((S, H)), saida, np.zeros((S, F, 1), np.float32),
                     np.zeros(0, np.int64), np.zeros(1, np.int64), np.arange(n), 0.0, True, np.full((S, F), .5), choque[i: i + S], modo != "exato", np.zeros((0, 0, 4)), np.full((n, 1), -1.0))
        x = saida[:, 0]
        out[i: i + S] = x[:, perdas.POS["default_media"]] + np.sqrt(np.maximum(x[:, perdas.POS["default_var"]], 0)) * x[:, perdas.POS["choque"]]
    return np.maximum(out, 0.0)


# ------------------------------------------------------------------ comparação
def comparar(nome: str, d: pd.DataFrame, M_cl: int, M_pr: int, semente: int = 42, tabela: pd.DataFrame | None = None, caminho=PADRAO, modos=("exato", "condicional"),
             processos: int = 3) -> pd.DataFrame:
    mf, util = carregar(caminho)
    rg, rs = correlacoes(d, mf, tabela)
    analitica = float((d.pd * d.exposicao * d.lgd).sum())
    x = np.sort(rodar_creditlens(d, rg, rs, M_cl, semente, caminho, processos))
    media, _, var, es = util.computeRiskMeasures(len(x), x, np.array(NIVEIS))
    ic = [perdas.medidas(x, a) for a in NIVEIS]
    linhas = []
    for modo in modos:
        y = rodar_prismo(d, rg, rs, M_pr, semente + 7, modo)
        ep = float(np.hypot(x.std() / np.sqrt(len(x)), 0))
        e = {"carteira": nome, "modo_prismo": modo, "operacoes": len(d), "rho_G": float(np.mean(rg)), "rho_S": float(np.mean(rs)), "cenarios_creditlens": len(x), "cenarios_prismo": len(y)}
        linhas.append(e | {"medida": "perda esperada", "creditlens": float(media), "ic_inf": float(media - 1.96 * ep), "ic_sup": float(media + 1.96 * ep), "prismo": float(y.mean()),
                           "diferenca": float(y.mean() / media - 1), "analitica": analitica, "diferenca_analitica": float(y.mean() / analitica - 1),
                           "ok": bool(abs(y.mean() / media - 1) <= TOL_ESPERADA and abs(y.mean() / analitica - 1) <= TOL_ESPERADA)})
        for a, v, i, s in zip(NIVEIS, var, ic, es):
            q = perdas.medidas(y, a)
            linhas.append(e | {"medida": f"VaR {a}", "creditlens": float(v), "ic_inf": i["var_ic_inf"], "ic_sup": i["var_ic_sup"], "prismo": q["var"], "diferenca": q["var"] / v - 1,
                               "ok": bool(i["var_ic_inf"] <= q["var"] <= i["var_ic_sup"])})
            linhas.append(e | {"medida": f"ES {a}", "creditlens": float(s), "creditlens_com_a_maior_perda": i["es"], "ep_creditlens": float(x[x >= v].std() / np.sqrt((x >= v).sum())), "prismo": q["es"], "diferenca": q["es"] / s - 1})
    return pd.DataFrame(linhas)


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="prismo.benchmarks.creditlens")
    for k in ("--config", "--base", "--cnpj"):
        ap.add_argument(k, required=True)
    ap.add_argument("--creditlens", default=str(PADRAO), help="pasta do clone; só leitura")
    ap.add_argument("--cenarios", type=int, default=100000, help="cenários na base; a sintética usa 4 vezes isso")
    ap.add_argument("--so", choices=["sintetica", "base"])
    a = ap.parse_args(argv)
    from prismo.calibragem import conjunto
    from prismo.motor import preparacao
    from prismo.motor.__main__ import carregar_rodada, curvas
    cfg, base, escala, pasta = carregar_rodada(a.config, a.base, a.cnpj)
    partes = []
    if a.so != "base":
        s = sintetica()
        partes.append(comparar("sintética, carga uniforme", s, 4 * a.cenarios, 4 * a.cenarios, caminho=a.creditlens))
        nomes = np.unique(s.setor)
        tab = pd.DataFrame({"setor": nomes, "rho_intra": np.linspace(.04, .14, len(nomes)), "rho_inter": np.linspace(.01, .05, len(nomes))})
        partes.append(comparar("sintética, carga por setor", s, 4 * a.cenarios, 4 * a.cenarios, tabela=tab, caminho=a.creditlens))
    if a.so != "sintetica":
        conj = conjunto.carregar(cfg.data_base)
        cart = preparacao.preparar(base, conj, cfg.cnpj_banco, cfg.segmento, cfg.data_base, 1, cfg.motor, "mercado", escala, *curvas())
        partes.append(comparar(f"base hipotética, {cfg.nome_banco}", da_base(cart, conj, cfg.motor), a.cenarios, a.cenarios, caminho=a.creditlens))
    t = pd.concat(partes, ignore_index=True)
    pasta.mkdir(parents=True, exist_ok=True)
    t.to_csv(pasta / f"creditlens{'_' + a.so if a.so else ''}.csv", index=False, encoding="utf-8-sig")
    (pasta / "creditlens_diferencas.json").write_text(json.dumps(DIFERENCAS, ensure_ascii=False, indent=1), encoding="utf-8")
    print(t[["carteira", "modo_prismo", "medida", "creditlens", "ic_inf", "ic_sup", "prismo", "diferenca", "diferenca_analitica", "ok"]].to_string(index=False, float_format="{:,.4f}".format))
    print(t.groupby("carteira")[["rho_G", "rho_S"]].first())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
