"""CLI do motor: python -m prismo.motor rodar --config config/exemplo.yaml --base <arquivo> [--cenario ...] [--modo exato|condicional]"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from prismo.base import escala_rating, internos as base_internos
from prismo.calibragem import conjunto, regimes
from prismo.coleta.comum import DIR_PUBLICOS, RAIZ
from prismo.config import RodadaConfig, carregar_config
from prismo.motor import cauda, inclinacao, interno, perdas, preparacao, relatorio, simulacao
from prismo.motor.config import MotorConfig

CAPITAL = {"pr": "pr", "capital_principal": "capital_principal", "rwa_credito": "rwa_credito"}


def ler_base(caminho: str | Path) -> pd.DataFrame:
    p, tipos = Path(caminho), {"cnpj_raiz": str, "cnpj_tomador": str, "cnae": str, "rating_interno": str}
    return pd.read_excel(p, dtype=tipos) if p.suffix.lower() == ".xlsx" else pd.read_csv(p, dtype=tipos, encoding="utf-8-sig")


def ler_escala(base: str | Path, escala: str | Path | None = None) -> pd.DataFrame | None:
    """A escala dada ou, sem ela, <base>_escala_rating.csv ao lado da base."""
    lado = Path(base).with_name(Path(base).stem + "_escala_rating.csv")
    esc = Path(escala) if escala else (lado if lado.exists() else None)
    t = escala_rating.carregar(esc) if esc else None
    if t is not None and (p := escala_rating.problemas(t)):
        raise ValueError(f"escala_rating inválida: {p}")
    return t


def _banco(cfg: RodadaConfig, cnpj: str | None) -> dict:
    if not cnpj:
        return {}
    p = json.loads((DIR_PUBLICOS / "perfis" / f"{cnpj}_{cfg.data_base.isoformat()}.json").read_text(encoding="utf-8"))
    return {"cnpj_banco": cnpj, "nome_banco": p["nome"], "segmento": p["segmento"]}


def carregar_rodada(config: str, base: str, cnpj: str | None = None) -> tuple[RodadaConfig, pd.DataFrame, pd.DataFrame | None, Path]:
    """(config com o banco trocado, base, escala, pasta de saída)."""
    cfg = carregar_config(config)
    cfg = RodadaConfig(**(cfg.model_dump() | _banco(cfg, cnpj)))
    return cfg, ler_base(base), ler_escala(base), RAIZ / "saida" / "motor" / f"{cfg.cnpj_banco}_{cfg.data_base.isoformat()}"


def entradas_internas(cfg: RodadaConfig) -> interno.Internos | None:
    """None no modo mercado; no interno, o arquivo de definições (obrigatório) e a curva_lgd (opcional)."""
    if cfg.modo == "mercado":
        return None
    if cfg.arquivo_definicoes is None:
        raise ValueError("modo interno: informe o arquivo de definições (--definicoes ou arquivo_definicoes no config)")
    d = base_internos.ler_definicoes(Path(cfg.arquivo_definicoes).read_bytes())
    c = None
    if cfg.arquivo_curva_lgd is not None:
        from prismo.uso.execucao import ler_curva
        c = ler_curva(Path(cfg.arquivo_curva_lgd).read_bytes(), Path(cfg.arquivo_curva_lgd).name)
    return interno.Internos(d, c)


def curvas(pub: Path = DIR_PUBLICOS) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(spread por nível e prazo, prefixada)."""
    return pd.read_parquet(Path(pub) / "spreads" / "curva.parquet"), pd.read_parquet(Path(pub) / "anbima" / "ettj_vertices.parquet")


def capital_do_banco(cnpj: str, data_base, pub: Path = DIR_PUBLICOS) -> dict[str, float]:
    arq = Path(pub) / "capital" / f"{cnpj}.parquet"
    if not arq.exists():
        return {k: np.nan for k in CAPITAL}
    d = pd.read_parquet(arq)
    d = d[pd.to_datetime(d.data_base) == pd.Timestamp(data_base)]
    return {k: float(d[c].iloc[-1]) if len(d) else np.nan for k, c in CAPITAL.items()}


def rodar(cfg: RodadaConfig, base: pd.DataFrame, escala: pd.DataFrame | None = None, cenario: str | None = None, visoes: list[str] | None = None,
          conj: conjunto.ConjuntoParametros | None = None, saida: Path | None = None) -> pd.DataFrame:
    """Prepara, simula, mede e grava em saida/motor/<cnpj>_<data_base>/. Devolve as medidas."""
    conj = conj or conjunto.carregar(cfg.data_base)
    if conj.data_base != cfg.data_base:
        raise ValueError(f"data-base do conjunto ({conj.data_base}) diferente da rodada ({cfg.data_base})")
    mc, pub = cfg.motor, DIR_PUBLICOS
    curva, ettj = curvas()
    ngfs = pd.read_parquet(pub / "climatico" / "choques_secao.parquet") if cenario and cenario.startswith("ngfs_") else None
    ent = entradas_internas(cfg)
    visoes = visoes or (["mercado", "interna"] if escala is not None and ent is None else ["mercado"])
    pasta = saida or RAIZ / "saida" / "motor" / f"{cfg.cnpj_banco}_{cfg.data_base.isoformat()}"
    pasta.mkdir(parents=True, exist_ok=True)
    leituras = ["condicional"] if cenario in simulacao.ICAAP else mc.leituras
    cap, partes = capital_do_banco(cfg.cnpj_banco, cfg.data_base), []
    for v, leitura in itertools.product(visoes, leituras):
        t0 = time.perf_counter()
        cart = preparacao.preparar(base, conj, cfg.cnpj_banco, cfg.segmento, cfg.data_base, cfg.horizonte_anos, mc, v, escala, curva, ettj, internos=ent)
        constante = cfg.evolucao_carteira == "constante"
        inc = inclinacao.escolher(cart, conj, mc, constante, cfg.semente, leitura, cfg.horizonte_anos) if mc.inclinacao else None
        if inc is not None and cenario in simulacao.ICAAP:
            inc = inclinacao.so_parte(inc, "fatores")
        cen = simulacao.gerar_cenarios(conj, mc, cfg.horizonte_anos, cfg.semente, cenario, ngfs, leitura=leitura, inclinacao=inc)
        r = simulacao.simular(cart, cen, conj, mc, constante, cfg.semente)
        dist = perdas.distribuicao(r)
        seg = time.perf_counter() - t0
        nome = "_".join([cen.nome, cfg.evolucao_carteira, v] + (["interno"] if ent is not None else []) + ([mc.modo] if mc.modo != "condicional" else [])
                        + ([mc.sensibilidade] if mc.sensibilidade != "padrao" else []) + ([leitura] if leitura != "condicional" else []))
        m = perdas.tabela_medidas(dist, cfg.niveis_confianca, cap)
        m.insert(0, "rodada", nome)
        m.insert(1, "leitura", leitura)
        dist.to_parquet(pasta / f"distribuicao_{nome}.parquet", index=False)
        if cart.ttc_pit is not None:
            cart.ttc_pit.to_csv(pasta / f"ttc_pit_{nome}.csv", index=False, encoding="utf-8-sig", float_format="%.3f")
        perdas.contabil_por_ano(dist).to_csv(pasta / f"contabil_{nome}.csv", index=False, encoding="utf-8-sig")
        m.to_csv(pasta / f"medidas_{nome}.csv", index=False, encoding="utf-8-sig")
        if cenario not in simulacao.ICAAP and cen.n >= 1000:
            regimes_ = list(regimes.carregar_variante(conj.tabelas, mc.indice_regimes)[2].columns)
            tr = [cauda.trajetorias(cen, dist, regimes_, h, p).assign(tipo=p) for h in sorted({1, cfg.horizonte_anos}) for p in cauda.PERDAS]
            pd.concat(tr, ignore_index=True).to_csv(pasta / f"cauda_{nome}.csv", index=False, encoding="utf-8-sig")
        info = {"rodada": nome, "cnpj": cfg.cnpj_banco, "banco": cfg.nome_banco, "segmento": cfg.segmento, "data_base": cfg.data_base.isoformat(),
                "cenario": cen.nome, "leitura": leitura, "evolucao": cfg.evolucao_carteira, "visao": v, "modo": cfg.modo, "premissas_carteira": cart.premissas, "horizonte_anos": cfg.horizonte_anos, "semente": cfg.semente,
                "conjunto": conj.manifesto.get("versao", ""), "segundos": round(seg, 3), "operacoes": len(base), "capital": cap,
                "provisao_inicial_modelo": float(np.average(np.broadcast_to(r.provisao_inicial, cen.n), weights=r.pesos)), "provisao_existente_estagios_1_2": r.provisao_banco, "estoque_inadimplido": perdas.estoque_inadimplido(r), "motor": mc.model_dump(), "resumo_carteira": relatorio.resumo_carteira(cart),
                "minima_perda_default": float(r.saida[:, :, perdas.POS["min_perda"]].min()),
                "minima_folga_piso": float(r.saida[:, :, perdas.POS["min_folga_piso"]].min()), "premissas_cenario": cen.premissas,
                "inclinacao": None if inc is None else inc.diagnostico.to_dict("records"), "amostra_efetiva": None if inc is None else float(1 / np.mean(r.pesos ** 2) * cen.n)}
        (pasta / f"rodada_{nome}.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
        cart.ops.to_parquet(pasta / f"carteira_{v}{'_interno' if ent is not None else ''}.parquet", index=False)
        partes.append(m)
        print(f"{cfg.nome_banco} | {nome}: {seg:.3f} s")
    relatorio.gravar(pasta, conj, mc)
    return pd.concat(partes, ignore_index=True)


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="prismo.motor")
    r = ap.add_subparsers(dest="acao", required=True).add_parser("rodar", help="simula as perdas da carteira e grava as distribuições e medidas")
    r.add_argument("--config", required=True)
    r.add_argument("--base", required=True, help="base da carteira no layout (csv ou xlsx)")
    r.add_argument("--escala", help="escala_rating do banco; sem ela, procura <base>_escala_rating.csv ao lado da base")
    r.add_argument("--cenario", help="icaap_base, icaap_estresse ou ngfs_<nome>; sem ele, macro estocástico")
    r.add_argument("--modo", action="append", choices=["mercado", "interno", "condicional", "exato"], default=[],
                   help="mercado|interno: fonte dos parâmetros de risco; condicional|exato: modo de cálculo (a opção pode ser repetida, uma de cada)")
    r.add_argument("--definicoes", help="arquivo de definições (YAML) do modo interno")
    r.add_argument("--curva-lgd", dest="curva_lgd", help="curva_lgd do modo interno (csv ou xlsx)")
    r.add_argument("--visao", choices=["mercado", "interna"], help="sem ela, roda as duas quando há escala")
    r.add_argument("--leitura", choices=["condicional", "incondicional"], help="estado inicial da economia; sem ela, as do config (as duas por padrão)")
    r.add_argument("--evolucao", choices=["constante", "runoff"])
    r.add_argument("--horizonte", type=int)
    r.add_argument("--cenarios", type=int)
    r.add_argument("--sensibilidade", choices=list(MotorConfig.model_fields["sensibilidade"].annotation.__args__))
    r.add_argument("--cnpj", help="substitui o banco do config (nome e segmento vêm do perfil no cache)")
    a = ap.parse_args(argv)
    cfg = carregar_config(a.config)
    troca = {k: v for k, v in (("evolucao_carteira", a.evolucao), ("horizonte_anos", a.horizonte)) if v is not None}
    troca |= _banco(cfg, a.cnpj)
    calculo = next((m for m in a.modo if m in ("condicional", "exato")), None)
    troca |= {k: v for k, v in (("modo", next((m for m in a.modo if m in interno.MODOS), None)), ("arquivo_definicoes", a.definicoes),
                                ("arquivo_curva_lgd", a.curva_lgd)) if v is not None}
    motor = cfg.motor.model_dump() | {k: v for k, v in (("modo", calculo), ("cenarios", a.cenarios), ("sensibilidade", a.sensibilidade), ("leituras", a.leitura and [a.leitura])) if v is not None}
    cfg = RodadaConfig(**(cfg.model_dump() | troca | {"motor": motor}))
    escala = ler_escala(a.base, a.escala)
    m = rodar(cfg, ler_base(a.base), escala, a.cenario, [a.visao] if a.visao else None)
    x = m[m.horizonte_anos.isin([1, cfg.horizonte_anos])]
    print(x[["rodada", "leitura", "horizonte_anos", "perda", "nivel", "perda_esperada", "var", "es", "capital", "capital_pct_pr"]].to_string(index=False, float_format="{:,.3f}".format))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
