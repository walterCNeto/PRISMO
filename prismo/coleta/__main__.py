"""CLI: python -m prismo.coleta {bcb,perfil,status}"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date
from pathlib import Path

from prismo.coleta import focus, ifdata, perfil_ifdata, scrdata, sgs
from prismo.coleta.comum import DIR_PUBLICOS, Contexto, ErroColeta
from prismo.config import carregar_config


def _contexto(a) -> Contexto:
    return Contexto(dir=Path(a.dir), offline=a.offline, forcar=getattr(a, "forcar", False))


def _bcb(a) -> int:
    cfg = carregar_config(a.config)
    ctx = _contexto(a)
    falhas: list[str] = []

    def ifd():
        ultimo = ifdata.ultimo_disponivel(ctx, ifdata.anomes_de(date.today()))
        base = ifdata.ultimo_disponivel(ctx, ifdata.anomes_de(cfg.data_base))
        print(f"IF.data: data-base da rodada {base}; última publicada {ultimo}")
        ok = ifdata.coletar_historico(ctx, ultimo)
        print(f"IF.data: {len(ok)} trimestres em cache ({ok[0]} a {ok[-1]})")
        return []

    for nome, fonte in (("IF.data", ifd), ("SCR.data", lambda: scrdata.coletar(ctx)),
                        ("SGS", lambda: sgs.coletar(ctx)), ("Focus", lambda: focus.coletar(ctx))):
        try:
            falhas += fonte()
            print(f"{nome}: concluído")
        except ErroColeta as exc:
            falhas.append(f"{nome}: {exc}")
    for f in falhas:
        print(f"FALHA: {f}")
    return 1 if falhas else 0


def _perfil(a) -> int:
    cfg = carregar_config(a.config)
    try:
        r = perfil_ifdata.construir(a.cnpj or cfg.cnpj_banco, cfg.data_base, _contexto(a))
    except ErroColeta as exc:
        print(f"ERRO: {exc}")
        return 1
    if not a.cnpj and r.perfil.segmento != cfg.segmento:
        print(f"AVISO: segmento do config ({cfg.segmento}) difere do cadastro ({r.perfil.segmento}); "
              "usando o do cadastro")
    if not a.cnpj and r.banco.nome.casefold() != cfg.nome_banco.casefold():
        print(f"AVISO: o CNPJ {cfg.cnpj_banco} é de '{r.banco.nome}', e o config diz '{cfg.nome_banco}'")
    imprimir(r)
    return 0


def imprimir(r: perfil_ifdata.Resultado) -> None:
    pior = r.maior_desvio
    print(f"{r.perfil.nome} | {r.perfil.segmento} | data-base {r.data_base} | saldo total R$ {r.perfil.saldo_total:,.3f}")
    print(f"  aberturas imputadas: {r.n_imputadas} | maior desvio de conciliação: {pior.diferenca_pct:.3f}% "
          f"({pior.abertura})")
    print(f"  exterior excluído: R$ {r.perfil.saldo_exterior_excluido:,.3f} ({r.perfil.pct_exterior_excluido:.3f}%) | "
          f"rating {r.perfil.data_base_rating} (defasado: {'sim' if r.perfil.rating_defasado else 'não'}) | "
          f"provisão {r.perfil.provisao_total / r.perfil.saldo_total:.3%}")
    for x in r.conciliacao.itertuples():
        print(f"    {x.abertura:14s} {x.data_base} {x.situacao:22s} dif {x.diferenca_pct:8.3f}%"
              f"{'  ALERTA' if x.alerta else ''}")
    print(f"  perfil gravado em {r.arquivo}")


def _status(a) -> int:
    raiz = Path(a.dir)
    manifestos = sorted(raiz.rglob("*.manifest.json"))
    if not manifestos:
        print(f"cache vazio em {raiz}")
    fontes: dict[str, list[dict]] = {}
    for m in manifestos:
        fontes.setdefault(m.parent.name, []).append(json.loads(m.read_text(encoding="utf-8")))
    for fonte, itens in fontes.items():
        datas = sorted({i["data_base"] for i in itens})
        print(f"{fonte}: {len(itens)} arquivos, {sum(i['n_linhas'] for i in itens)} linhas, "
              f"coletado até {max(i['coletado_em'] for i in itens)}")
        print(f"  datas-base: {', '.join(datas)}")
    for p in sorted((raiz / "perfis").glob("*.json")):
        print(f"perfil: {p.name}")
    return 0


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    ap = argparse.ArgumentParser(prog="python -m prismo.coleta", description="PRISMO — coleta de dados públicos")
    comum = argparse.ArgumentParser(add_help=False)
    comum.add_argument("--dir", default=str(DIR_PUBLICOS), help="pasta do cache")
    comum.add_argument("--offline", action="store_true", help="só lê do cache")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bcb", parents=[comum], help="IF.data + SCR.data + SGS + Focus")
    b.add_argument("--config", required=True)
    b.add_argument("--forcar", action="store_true", help="rebaixa mesmo o que está em cache")
    b.set_defaults(f=_bcb)
    p = sub.add_parser("perfil", parents=[comum], help="gera o perfil real do banco")
    p.add_argument("--config", required=True)
    p.add_argument("--cnpj", help="raiz do CNPJ (substitui a do config)")
    p.set_defaults(f=_perfil)
    s = sub.add_parser("status", parents=[comum], help="lista o cache e as datas-base")
    s.set_defaults(f=_status)
    a = ap.parse_args(argv)
    return a.f(a)


if __name__ == "__main__":
    raise SystemExit(main())
