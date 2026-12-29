"""O modo mercado não pode mudar: números gravados com o motor da v1 (commit 159f87a), antes do modo interno.

Regravar (só se a v1 mudar de propósito): python -m tests.test_regressao_v1
"""
import json
from pathlib import Path

import numpy as np
import pytest

from prismo.base import escala_rating
from prismo.motor import inclinacao, perdas, preparacao, simulacao
from prismo.motor.config import MotorConfig
from prismo.uso import execucao

pytestmark = pytest.mark.lento
ARQUIVO = Path(__file__).parent / "dados" / "regressao_v1.json"
# (nome, base com campos internos, visão, escala do banco, anos, carteira constante, modo de cálculo)
RODADAS = (("um_ano", False, "mercado", False, 1, True, "condicional"), ("um_ano_campos_internos", True, "mercado", False, 1, True, "condicional"),
           ("tres_anos_runoff", False, "mercado", True, 3, False, "condicional"), ("visao_interna", False, "interna", True, 2, True, "condicional"),
           ("exato", False, "mercado", False, 1, True, "exato"))
MEDIDAS = ("economica", "contabil", "default")


def calcular() -> dict:
    conj, desconto = execucao.carregar_parametros()
    out = {}
    for nome, internos, visao, com_escala, anos, constante, modo in RODADAS:
        base = execucao.tipar(execucao.ler_arquivo(execucao.base_exemplo("S3", com_internos=internos), "base.csv"))
        mc = MotorConfig(cenarios=400, cenarios_piloto=200, leituras=["condicional"], modo=modo)
        escala = escala_rating.tabela_escala_prismo() if com_escala else None
        cart = preparacao.preparar(base, conj, "S3", "S3", conj.data_base, anos, mc, visao, escala, desconto)
        inc = inclinacao.escolher(cart, conj, mc, constante, 42, "condicional", anos)
        r = simulacao.simular(cart, simulacao.gerar_cenarios(conj, mc, anos, 42, inclinacao=inc), conj, mc, constante, 42)
        d = perdas.distribuicao(r)
        saldo = float(base.saldo_devedor.sum())
        linha = {"provisao_inicial": float(r.provisao_inicial) / saldo}
        for h, g in d.groupby("horizonte_anos"):
            for p in MEDIDAS:
                m = perdas.medidas(g[p].to_numpy(), 0.999, g.peso.to_numpy())
                linha |= {f"{p}_{k}_{h}": m[k] / saldo for k in ("perda_esperada", "var", "es", "capital")}
            linha[f"saldo_estagio2_{h}"] = float(np.average(g.saldo_estagio2, weights=g.peso)) / saldo
        out[nome] = linha
    return out


def test_modo_mercado_igual_a_v1():
    antes, agora = json.loads(ARQUIVO.read_text(encoding="utf-8")), calcular()
    assert antes.keys() == agora.keys()
    for nome, linha in antes.items():
        assert agora[nome] == pytest.approx(linha, rel=1e-7, abs=1e-10), nome


if __name__ == "__main__":
    ARQUIVO.write_text(json.dumps(calcular(), indent=1), encoding="utf-8")
    print(f"gravado {ARQUIVO}")
