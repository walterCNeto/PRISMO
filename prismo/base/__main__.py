"""CLI: python -m prismo.base {gerar,validar,template}"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from prismo.base import template
from prismo.config import carregar_config


def _gerar(a) -> int:
    from prismo.base.escala_rating import tabela_escala_prismo
    from prismo.base.gerador import gerar_base, gravar_base
    from prismo.base.perfil import PerfilBanco, comparar
    from prismo.base.validador import validar

    cfg = carregar_config(a.config)
    perfil = PerfilBanco.carregar(a.perfil)
    df = gerar_base(perfil, cfg)
    destino = Path(a.saida) / f"base_hipotetica_{Path(a.perfil).stem}_{cfg.data_base.isoformat()}.csv"
    destino, escala = gravar_base(df, destino)
    comp = comparar(df, perfil, cfg.data_base)
    rel = validar(df, cfg, tabela_escala_prismo())
    print(f"Escala de rating gravada em {escala}")
    print(f"Base hipotética gravada em {destino} ({len(df)} operações; saldo total {df.saldo_devedor.sum():.3f})")
    print(f"Desvio relativo máximo das marginais: {comp.desvio_rel.max():.3f}")
    for c, v in df.attrs["concentracao"].items():
        print(f"Concentração {c}: {v:.3f}% (alvo {df.attrs['concentracao_alvo'][c]:.3f}%, "
              f"{df.attrs['concentracao_origem'][c]})")
    por_estagio = df.groupby("estagio_4966").saldo_devedor.sum() / df.saldo_devedor.sum()
    print("Saldo por estágio: " + ", ".join(f"{k}={v:.3f}" for k, v in por_estagio.items()))
    for av in df.attrs["avisos"]:
        print(f"AVISO: {av}")
    print(rel.resumo())
    return 0 if rel.ok else 1


def _validar(a) -> int:
    from prismo.base import escala_rating, internos
    from prismo.base.validador import carregar_base, validar
    from prismo.uso import execucao

    cfg = carregar_config(a.config)
    arq = Path(a.arquivo)
    df = carregar_base(arq)
    definicoes = internos.ler_definicoes(Path(a.definicoes).read_bytes()) if a.definicoes else None
    curva = execucao.ler_curva(Path(a.curva).read_bytes(), a.curva) if a.curva else None
    rel = validar(df, cfg, escala_rating.carregar(a.escala) if a.escala else None, definicoes, curva)
    print(rel.resumo())
    for ach in rel.erros + rel.alertas:
        print(f"  [{ach.severidade}] {ach.campo}: {ach.regra} — {ach.n_linhas} linhas; ex.: {', '.join(ach.exemplos)}")
    base = Path(a.saida) / f"validacao_{arq.stem}"
    print(f"Relatórios: {rel.exportar_csv(base.with_suffix('.csv'))} | {rel.exportar_xlsx(base.with_suffix('.xlsx'))}")
    if rel.ok and internos.tem_parametro_interno(df):
        destino = Path(a.saida) / f"conciliacao_{arq.stem}.csv"
        internos.conciliar(df).to_csv(destino, index=False, encoding="utf-8-sig", float_format="%.3f")
        print(f"Conciliação da provisão: {destino}")
    return 0 if rel.ok else 1


def _template(_a) -> int:
    print(f"Template: {template.gerar_template()}")
    print(f"Documentação: {template.gerar_docs()}")
    return 0


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m prismo.base", description="PRISMO — base interna")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gerar", help="gera base hipotética a partir de um perfil")
    g.add_argument("--config", required=True)
    g.add_argument("--perfil", required=True)
    g.add_argument("--saida", default="dados/hipoteticos/")
    g.set_defaults(f=_gerar)
    v = sub.add_parser("validar", help="valida uma base (csv|xlsx) contra o layout")
    v.add_argument("--config", required=True)
    v.add_argument("--arquivo", required=True)
    v.add_argument("--escala", help="arquivo opcional escala_rating (csv|xlsx)")
    v.add_argument("--definicoes", help="arquivo de definições dos parâmetros internos (yaml)")
    v.add_argument("--curva", help="tabela anexa curva_lgd (csv|xlsx)")
    v.add_argument("--saida", default="saida/")
    v.set_defaults(f=_validar)
    t = sub.add_parser("template", help="regenera template Excel e docs/layout.md")
    t.set_defaults(f=_template)
    a = ap.parse_args(argv)
    return a.f(a)


if __name__ == "__main__":
    raise SystemExit(main())
