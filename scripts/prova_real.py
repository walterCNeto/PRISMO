"""Prova de ponta a ponta: perfil real -> base hipotética -> validação.

python scripts/prova_real.py 60872504 62232889 37395399   (raízes de CNPJ; --offline usa só o cache)
"""
import logging
import sys
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from prismo.base.escala_rating import tabela_escala_prismo  # noqa: E402
from prismo.base.gerador import gerar_base, gravar_base  # noqa: E402
from prismo.base.perfil import comparar  # noqa: E402
from prismo.base.validador import validar  # noqa: E402
from prismo.coleta import fator_banco, ifdata, perfil_ifdata  # noqa: E402
from prismo.coleta.__main__ import imprimir  # noqa: E402
from prismo.coleta.comum import Contexto  # noqa: E402
from prismo.config import RodadaConfig  # noqa: E402


def main(argv: list[str]) -> int:
    cnpjs = [a for a in argv if a != "--offline"]
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.ERROR)
    ctx = Contexto(offline="--offline" in argv)
    ultima = ifdata.fim_trimestre(ifdata.ultimo_disponivel(ctx, ifdata.anomes_de(date.today())))
    saida = RAIZ / "dados" / "hipoteticos"
    reprovadas = 0
    for cnpj in cnpjs:
        r = perfil_ifdata.construir(cnpj, ultima, ctx)
        fator_banco.anexar_ao_perfil(ctx, Path(ctx.dir) / "perfis" / f"{cnpj}_{r.data_base.isoformat()}.json")
        cfg = RodadaConfig(cnpj_banco=cnpj, nome_banco=r.perfil.nome, segmento=r.perfil.segmento,
                           data_base=r.data_base, horizonte_anos=3, evolucao_carteira="constante", semente=42)
        df = gerar_base(r.perfil, cfg)
        destino = saida / f"base_hipotetica_{cnpj}_{r.data_base.isoformat()}.csv"
        gravar_base(df, destino)
        rel = validar(df, cfg, tabela_escala_prismo())
        reprovadas += not rel.ok
        comp = comparar(df, r.perfil, r.data_base)
        imprimir(r)
        print(f"  {rel.resumo()}")
        for a in rel.erros + rel.alertas:
            print(f"    [{a.severidade}] {a.campo}: {a.regra} ({a.n_linhas})")
        dim = comp.groupby("dimensao")["observado"].sum()
        abs_ = comp.assign(d=(comp.observado - comp.alvo).abs()).groupby("dimensao")["d"].sum()
        tv = (abs_ / dim / 2).drop("total")
        print(f"  base x perfil: saldo mal alocado por dimensão (máx.) {tv.max():.3%} ({tv.idxmax()}); "
              f"provisão base/perfil {df.provisao.sum() / r.perfil.provisao_total:.3f}")
        for aviso in df.attrs["avisos"]:
            print(f"  aviso do gerador: {aviso}")
        print()
    return 1 if reprovadas else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
