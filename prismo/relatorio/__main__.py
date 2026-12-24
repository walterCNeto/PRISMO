"""CLI: python -m prismo.relatorio gerar --config config/exemplo.yaml [--anonimizar | --no-anonimizar] [--normalizar] [--cnpj <raiz> ...]

Gera um PDF por instituição com rodada gravada na data-base do config e o volume de metodologia, em saida/relatorio/. Só lê as saídas do
motor e da calibragem; o que o motor não grava (distribuição do ICAAP estresse e trajetórias mensais) é reconstruído em saida/relatorio/insumos/.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from prismo.coleta.comum import RAIZ
from prismo.relatorio import banco, insumos, metodologia
from prismo.relatorio.dados import Calibragem, bancos

DESTINO = RAIZ / "saida" / "relatorio"


def gerar(config: str, anonimizar: bool = True, cnpjs: list[str] | None = None, destino: Path = DESTINO, forcar_insumos: bool = False, volume: bool = True,
          normalizar: bool = False) -> list[Path]:
    data_base = str(yaml.safe_load(Path(config).read_text(encoding="utf-8"))["data_base"])
    cal = Calibragem(data_base)
    todos = bancos(data_base, anonimo=anonimizar)
    if not todos:
        raise SystemExit(f"nenhuma rodada do motor em saida/motor/ na data-base {data_base}")
    saidas = []
    for b in [x for x in todos if not cnpjs or x.cnpj in cnpjs]:
        insumos.gerar(config, b.cnpj, data_base, forcar=forcar_insumos)
        insumos.crise(config, b.cnpj, data_base, forcar=forcar_insumos)
        saidas.append(banco.gerar(b, cal, todos, destino / "tex", destino, normalizar))
        print(saidas[-1], flush=True)
    if volume:
        saidas.append(metodologia.gerar(cal, todos, destino / "tex", destino))
        print(saidas[-1], flush=True)
    return saidas


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="python -m prismo.relatorio")
    sub = p.add_subparsers(dest="comando", required=True)
    g = sub.add_parser("gerar")
    g.add_argument("--config", default="config/exemplo.yaml")
    g.add_argument("--anonimizar", action=argparse.BooleanOptionalAction, default=True, help="o banco aparece só pelo segmento (padrão)")
    g.add_argument("--normalizar", action="store_true", help="valores em índice com a carteira doméstica = 100, sem PR; não gera o volume de metodologia")
    g.add_argument("--cnpj", nargs="+", help="só estas instituições")
    g.add_argument("--refazer-insumos", action="store_true")
    a = p.parse_args(argv)
    gerar(a.config, a.anonimizar, a.cnpj, forcar_insumos=a.refazer_insumos, volume=not a.normalizar, normalizar=a.normalizar)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
