"""Validação do núcleo (Parte 5 da sessão 4a). Cada função devolve um dicionário com o medido, a tolerância e `ok`."""
from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd
from scipy.special import ndtri

from prismo.calibragem.conjunto import ConjuntoParametros
from prismo.calibragem.estat import expit, logit
from prismo.motor import perdas, preparacao, simulacao
from prismo.motor.config import MotorConfig

TOL_ESPERADA = 0.05        # perda esperada de 1 ano x analítica: convexidade (PD x LGD, macro) e ruído
TOL_VASICEK = 0.03         # quantis de 50% a 99,9%
TOL_MODOS = {0.5: 0.02, 0.9: 0.03, 0.95: 0.03, 0.99: 0.04, 0.995: 0.05, 0.999: 0.08}   # duas rodadas exatas de 10.000 cenários diferem em até 0,05 no 99,9%


def perda_analitica(cart: preparacao.Carteira, cen: simulacao.Cenarios, conj: ConjuntoParametros, mc: MotorConfig) -> float:
    """Σ PD x LGD x EAD do 1º ano na trajetória macro média, sem fator residual, em runoff e a valor presente. Não usa o núcleo.
    Com arrasto, a PD é a média do cliente (ou grupo), como no modelo."""
    o = cart.ops
    m = simulacao.Cenarios(1, 1, "média", cen.Y[:, :12].mean(axis=0)[None], np.zeros((1, 12), int), {k: v[:, :12].mean(axis=0)[None] for k, v in cen.spreads.items()},
                           cen.normais[:1, :, :1] * 0, cen.setores, cen.crise)
    sat = simulacao.Satelites(conj, mc.sensibilidade)
    ano, _ = simulacao.pd_do_ano(sat.logit_mensal(m, slice(0, 1)), 1)
    p = np.minimum(expit(logit(np.minimum(o.fator * ano[0, o.celula.map(sat.pos).to_numpy(int), 0], mc.pd_maxima)) + o.delta), mc.pd_maxima)
    p = np.asarray(p, float)
    if mc.ligar_grupos and mc.arrasto != "nenhum" and mc.arrasto_preserva_pd:          # a entidade entra em default com a PD média das suas operações
        ordem, _, ent = simulacao.indice_grupos(o, mc)
        d = pd.DataFrame({"e": ent[ordem], "w": o.saldo.to_numpy()[ordem], "pw": (p * o.saldo.to_numpy())[ordem]})
        g = d.groupby("e")[["pw", "w"]].transform("sum")
        p[ordem] = (g.pw / g.w).to_numpy()
    nac = simulacao._grupos_nacionais(conj)
    pn, pj = ano[0, nac.celula.map(sat.pos).to_numpy(int), 0], (nac.tipo_pessoa == "PJ").to_numpy()
    med = lambda i: np.array([[np.average(pn[i], weights=nac.w[i])]])  # noqa: E731
    ml = simulacao.ModeloLgd(conj, cart.combos, mc)
    fc = np.broadcast_to((cen.regime[:, :12] == cen.crise).mean(axis=0)[None], (1, 12))
    A, a, _, c, _ = ml.coeficientes(m.Y, fc, {"PF": med(~pj), "PJ": med(pj), "total": med(np.ones(len(nac), bool))})
    i = lambda v: simulacao.NUCLEO.index(v)  # noqa: E731
    df = np.exp(-np.cumsum(np.log1p(m.Y[0, :, i("selic_real")] / 100) + np.log1p(m.Y[0, :, i("ipca")] / 100)) / 12)
    h, k, total = 1 - (1 - p) ** (1 / 12), o.k.to_numpy(), 0.0
    for d in range(12):
        B = cart.saldo[:, d]
        E = B + np.where(o.estagio == 2, 0.5, o.ccf_ancora) * o.limite * (B > 0)
        lgd = np.clip(A[0, k, d] * np.maximum(1 - o.valor_garantia / np.maximum(E, 1e-9) * a[0, k, d], 0) + c[0, k, d], 0, 1)
        total += float(((1 - h) ** d * h * lgd * E * df[d])[(o.estagio < 3).to_numpy()].sum())
    return total


def esperada_analitica(cart, cen, conj, mc, semente: int = 42) -> dict:
    r = simulacao.simular(cart, cen, conj, mc.model_copy(update={"modo": "exato"}), False, semente)
    x, a = float(r.saida[:, 0, perdas.POS["default_media"]].mean()), perda_analitica(cart, cen, conj, mc)
    return {"teste": "perda esperada de 1 ano: exato x analítica", "exato": x, "analitica": a, "diferenca": x / a - 1, "tolerancia": TOL_ESPERADA, "ok": abs(x / a - 1) <= TOL_ESPERADA}


def base_homogenea(n: int = 5000, saldo: float = 1e6) -> pd.DataFrame:
    """Capital de giro BULLET de 3 anos, sem garantia, comércio (seção G), empresas grandes."""
    return pd.DataFrame({"id_operacao": [f"H{i}" for i in range(n)], "tipo_pessoa": "PJ", "modalidade_bcb": "PJ - Capital de giro", "cnae": "4711301", "porte": "GRANDE",
                         "dias_atraso": 0, "estagio_4966": 1, "saldo_devedor": saldo, "limite_disponivel": 0.0, "provisao": 0.0, "valor_garantia": 0.0,
                         "tipo_garantia": "SEM_GARANTIA", "tipo_amortizacao": "BULLET", "taxa_aa": 0.15, "data_vencimento": "2029-09-30"})


def vasicek(conj: ConjuntoParametros, mc: MotorConfig, n: int = 5000, semente: int = 42) -> dict:
    """Macro fixo (icaap_base) e um setor só: quantis da taxa de default do 1º ano nos dois modos contra a fórmula.

    O fator entra por quantis estratificados, sem erro amostral; o sorteio de Sobol é conferido à parte: o quantil analítico de 99,9% tem de cair no
    intervalo de 95% do VaR simulado."""
    cart = preparacao.preparar(base_homogenea(n), conj, "", "S1", conj.data_base, 1, mc)
    cen = simulacao.gerar_cenarios(conj, mc, 1, semente, "icaap_base")
    q = np.array([0.5, 0.9, 0.95, 0.99, 0.999])
    estrato = np.broadcast_to(ndtri((np.arange(cen.n) + 0.5) / cen.n)[:, None, None], cen.normais.shape)
    sorteado, cen = cen, replace(cen, normais=estrato)
    out = {"teste": "Vasicek: macro fixo e um fator", "niveis": q.tolist(), "tolerancia": TOL_VASICEK}
    for modo in ("condicional", "exato"):
        m = mc.model_copy(update={"modo": modo, "fracao_sorteada": 0.0})
        r = simulacao.simular(cart, cen, conj, m, False, semente)
        p, rho = float(r.pd_celula_ano[0, 0, 0]), float(simulacao.rho_por_grupo(conj, cart.ops, mc.sensibilidade)[0])
        taxa = r.saida[:, 0, perdas.POS["ead_default"]] / cart.ops.saldo.sum()
        out[modo] = (np.quantile(taxa, q) / perdas.quantil_vasicek(p, rho, q) - 1).tolist()
        out |= {"pd": p, "rho": rho, f"media_{modo}": float(taxa.mean() / p - 1)}
    r = simulacao.simular(cart, sorteado, conj, mc.model_copy(update={"fracao_sorteada": 0.0}), False, semente)
    m = perdas.medidas(r.saida[:, 0, perdas.POS["ead_default"]] / cart.ops.saldo.sum(), 0.999)
    a = float(perdas.quantil_vasicek(out["pd"], out["rho"], 0.999))
    out |= {"sorteado_999": m["var"], "ic_999": [m["var_ic_inf"], m["var_ic_sup"]], "analitico_999": a}
    out["ok"] = bool(np.abs(out["condicional"] + out["exato"]).max() <= TOL_VASICEK and m["var_ic_inf"] <= a <= m["var_ic_sup"])
    return out


def cobertura_pd(cart: preparacao.Carteira, r: simulacao.Resultado, nivel: float = 0.95) -> tuple[pd.DataFrame, dict]:
    """PD da célula na data-base (vezes o fator do banco) dentro do intervalo simulado da taxa de default do 1º ano, por célula."""
    o = cart.ops[cart.ops.estagio < 3]
    alvo = np.minimum(o.fator * o.pd_celula, 0.95)
    w = o.groupby("pool").saldo.sum().reindex(range(len(cart.pools)), fill_value=0.0).to_numpy()
    cel = cart.pools.g.map(cart.grupos.celula)
    linhas = []
    for c in sorted(o.celula.unique()):
        i, j = (cel == c).to_numpy(), o.celula == c
        x = r.pd_pool[:, i, 0] @ w[i] / w[i].sum()
        lo, hi = np.quantile(x, [(1 - nivel) / 2, (1 + nivel) / 2])
        a = float(np.average(alvo[j], weights=o.saldo[j]))
        linhas.append({"celula": c, "saldo": float(w[i].sum()), "pd_data_base": a, "media_simulada": float(x.mean()), "ic_inf": lo, "ic_sup": hi, "coberta": lo <= a <= hi})
    t = pd.DataFrame(linhas)
    f, fs = float(t.coberta.mean()), float(np.average(t.coberta, weights=t.saldo))
    return t, {"teste": "taxa de default do 1º ano cobre a PD da célula", "celulas": len(t), "fracao_celulas": f, "fracao_saldo": fs, "nivel": nivel, "tolerancia": 0.90,
               "fora": t[~t.coberta].celula.tolist(), "ok": f >= 0.90}


def comparar_modos(cart, cen, conj, mc, constante: bool = True, semente: int = 42) -> tuple[pd.DataFrame, dict]:
    """Quantis do modo condicional contra o exato, no mesmo cenário e com sorteios idiossincráticos diferentes. A econômica entra antes de
    abater a provisão do estoque, constante igual nos dois modos: líquida, ela passa por zero e a diferença relativa perde o sentido."""
    d = {}
    for m, s in (("exato", semente), ("condicional", semente + 1)):
        r = simulacao.simular(cart, cen, conj, mc.model_copy(update={"modo": m}), constante, s)
        d[m] = perdas.distribuicao(r, s).assign(economica=lambda x, r=r: x.economica + r.provisao_estoque)
    linhas = [{"horizonte_anos": h, "perda": p, "nivel": q, "exato": (e := float(np.quantile(d["exato"][d["exato"].horizonte_anos == h][p], q))),
               "condicional": (k := float(np.quantile(d["condicional"][d["condicional"].horizonte_anos == h][p], q))), "diferenca": k / e - 1, "tolerancia": tol,
               "ok": abs(k / e - 1) <= tol} for h in range(1, cen.anos + 1) for p in perdas.MEDIDAS for q, tol in TOL_MODOS.items()]
    t = pd.DataFrame(linhas)
    return t, {"teste": "modo condicional x exato até o percentil 99,9", "maior_diferenca": float(t.diferenca.abs().max()), "ok": bool(t.ok.all())}


def sinais(r: simulacao.Resultado, dist: pd.DataFrame, cart: preparacao.Carteira) -> dict:
    o, x = cart.ops, r.saida
    m, f = float(x[:, :, perdas.POS["min_perda"]].min()), float(x[:, :, perdas.POS["min_folga_piso"]].min())
    return {"teste": "perda de default não negativa; provisão no piso ou acima", "minima_perda": m, "minima_distribuicao": float(dist.default.min()), "minima_folga_piso": f,
            "ok": m >= 0 and f >= -1e-6 * float(o.saldo.max()) and bool((dist.default >= 0).all())}


def validar(cfg, base: pd.DataFrame, escala: pd.DataFrame | None, n_amostra: int = 5000, anos_modos: int = 1) -> tuple[dict, dict[str, pd.DataFrame]]:
    """Todos os testes da Parte 5 para um banco. A comparação dos modos usa amostra de n_amostra operações; cobertura e sinais, a base inteira."""
    from prismo.calibragem import conjunto
    from prismo.coleta.comum import DIR_PUBLICOS
    conj, mc = conjunto.carregar(cfg.data_base), cfg.motor
    curva, ettj = pd.read_parquet(DIR_PUBLICOS / "spreads" / "curva.parquet"), pd.read_parquet(DIR_PUBLICOS / "anbima" / "ettj_vertices.parquet")
    prep = lambda b, h, m: (preparacao.preparar(b, conj, cfg.cnpj_banco, cfg.segmento, cfg.data_base, h, m, "mercado", escala, curva, ettj),  # noqa: E731
                            simulacao.gerar_cenarios(conj, m, h, cfg.semente))
    curto = mc.model_copy(update={"cenarios": 2048})
    cart, cen = prep(base, 1, curto)
    r = simulacao.simular(cart, cen, conj, curto, True, cfg.semente)
    r2 = simulacao.simular(cart, cen, conj, curto, True, cfg.semente)
    cob, res = cobertura_pd(cart, r)
    testes = [esperada_analitica(cart, cen, conj, curto, cfg.semente), vasicek(conj, mc.model_copy(update={"cenarios": 8192}), 5000, cfg.semente), res,
              {"teste": "reprodutibilidade pela semente", "ok": bool(np.array_equal(r.saida, r2.saida))}, sinais(r, perdas.distribuicao(r, cfg.semente), cart)]
    am = base.sample(min(n_amostra, len(base)), random_state=1).reset_index(drop=True)
    modos, res = comparar_modos(*prep(am, anos_modos, mc), conj, mc, True, cfg.semente)
    return {"banco": cfg.nome_banco, "cnpj": cfg.cnpj_banco, "testes": [*testes, res]}, {"cobertura_celulas": cob, "modos": modos}


def main(argv: list[str] | None = None) -> int:
    """python -m prismo.motor.validacao --config config/exemplo.yaml --base <arquivo> --cnpj <raiz>: grava validacao.json e as tabelas na pasta do motor."""
    import argparse
    import json
    import sys
    from pathlib import Path

    from prismo.base import escala_rating
    from prismo.coleta.comum import DIR_PUBLICOS, RAIZ
    from prismo.config import RodadaConfig, carregar_config
    from prismo.motor.__main__ import ler_base
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="prismo.motor.validacao")
    ap.add_argument("--config", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--cnpj", required=True)
    ap.add_argument("--anos-modos", type=int, default=1, help="horizonte da comparação entre os modos exato e condicional")
    a = ap.parse_args(argv)
    cfg = carregar_config(a.config)
    p = json.loads((DIR_PUBLICOS / "perfis" / f"{a.cnpj}_{cfg.data_base.isoformat()}.json").read_text(encoding="utf-8"))
    cfg = RodadaConfig(**(cfg.model_dump() | {"cnpj_banco": a.cnpj, "nome_banco": p["nome"], "segmento": p["segmento"]}))
    esc = Path(a.base).with_name(Path(a.base).stem + "_escala_rating.csv")
    v, tabs = validar(cfg, ler_base(a.base), escala_rating.carregar(esc) if esc.exists() else None, anos_modos=a.anos_modos)
    pasta = RAIZ / "saida" / "motor" / f"{a.cnpj}_{cfg.data_base.isoformat()}"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / f"validacao_{a.anos_modos}a.json").write_text(json.dumps(v, ensure_ascii=False, indent=1, default=lambda x: x.item()), encoding="utf-8")
    for k, t in tabs.items():
        t.to_csv(pasta / f"validacao_{k}_{a.anos_modos}a.csv", index=False, encoding="utf-8-sig")
    for t in v["testes"]:
        print("OK   " if t["ok"] else "FALHA", {k: round(x, 4) if isinstance(x, float) else x for k, x in t.items() if k != "ok"})
    return 0 if all(t["ok"] for t in v["testes"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
