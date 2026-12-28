"""O que é específico e o que é genérico em cada segmento no pacote publicado.

A calibragem de mercado é comum. A régua regulatória (Res. BCB 352) e a concentração típica têm valor próprio nos cinco segmentos.
Composição típica da carteira e fator da instituição só existem para S1, S3 e S5; S2 e S4 usam a composição genérica (média simples
dos três perfis fictícios) e fator 1.
"""
from __future__ import annotations

from prismo.base.perfil import DIMENSOES, PerfilBanco
from prismo.base.provisao_regulatoria import SEGMENTOS_SIMPLIFICADA
from prismo.base import layout

SEGMENTOS = ("S1", "S2", "S3", "S4", "S5")
COM_PARAMETROS = ("S1", "S3", "S5")
AVISO_GENERICO = "parâmetros genéricos para este segmento"


def generico(segmento: str) -> bool:
    return segmento not in COM_PARAMETROS


def regua(segmento: str) -> str:
    return "simplificada (piso adicional do art. 78)" if segmento in SEGMENTOS_SIMPLIFICADA else "completa (piso só do ativo inadimplido)"


def _perfil_exemplo(segmento: str) -> PerfilBanco:
    return PerfilBanco.carregar(layout.DIR_BASE / "perfis_exemplo" / f"banco_{segmento.lower()}_ficticio.json")


def perfil(segmento: str) -> PerfilBanco:
    """Perfil fictício do segmento; em S2 e S4, a média dos três, com o saldo do vizinho e a concentração do próprio segmento."""
    if not generico(segmento):
        return _perfil_exemplo(segmento)
    ps = [_perfil_exemplo(s) for s in COM_PARAMETROS]
    media = {d: {k: sum(getattr(p, d).get(k, 0.0) for p in ps) / 3 for k in dict.fromkeys(k for p in ps for k in getattr(p, d))} for d in DIMENSOES}
    saldo = {"S2": 2.0e11, "S4": 5.0e9}[segmento]
    taxa = sum(p.provisao_total / p.saldo_total for p in ps) / 3
    return PerfilBanco(nome=f"Perfil genérico {segmento} fictício", origem="FICTICIO — média dos perfis fictícios S1, S3 e S5", segmento=segmento,
                       saldo_total=saldo, provisao_total=round(saldo * taxa, 2), **media)
