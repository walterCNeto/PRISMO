"""DRE do IF.data (4c): contas, desacumulação e janelas de 4 trimestres."""
import numpy as np
import pandas as pd
import pytest

from prismo.coleta import dre
from prismo.coleta.comum import Contexto


class _Rede:
    def __init__(self, linhas):
        self.linhas = linhas

    def json(self, url):
        return {"value": self.linhas}


def test_contas_e_linhas_repetidas(tmp_path):
    l = [{"CodInst": "C1", "NomeColuna": "Resultado com Perda Esperada de Operações de Crédito \n(f3)", "Saldo": -10.},
         {"CodInst": "C1", "NomeColuna": "Resultado com Perda Esperada de Outras Operações com Características de Concessão de Crédito\n(f5)", "Saldo": -2.},
         {"CodInst": "C1", "NomeColuna": "Resultado com Perda Esperada de TVM \n(f2)", "Saldo": -9.}]
    v = dre.valores(Contexto(tmp_path, cliente=_Rede(l * 3)), 202509)
    assert dict(zip(v.conta, v.valor)) == {"credito": -10., "outras_concessao": -2.}
    assert dre.valores(Contexto(tmp_path / "x", cliente=_Rede([])), 202509) is None


def test_desacumula_o_semestre():
    d = dre.por_trimestre(pd.DataFrame({"credito": [1., 3., 2., 7., 5., 9.]}, index=[202403, 202406, 202409, 202412, 202503, 202512]))
    assert d.credito.iloc[:5].tolist() == [1, 2, 2, 5, 5] and np.isnan(d.credito[202512])     # sem setembro não há 4º trimestre
    s = pd.DataFrame({"anomes": [202403, 202406, 202409, 202412, 202503], "despesa": [1., 2., 2., 5., 5.]})
    assert dre.quatro_trimestres(s, 202412) == 10 and dre.quatro_trimestres(s, 202403, seguintes=True) == 14
    assert np.isnan(dre.quatro_trimestres(s, 202409)) and dre.quatro_trimestres(s, 202503) == pytest.approx(14)


def test_salto_da_carteira_vira_a_media_dos_vizinhos():
    d = dre.corrigir_salto(pd.DataFrame({"carteira_total": [100., 105., 150., 110., 112.], "carteira_domestica": [60., 62., 100., 66., 67.]}))
    assert d.carteira_total.tolist() == [100, 105, 107.5, 110, 112] and d.carteira_domestica[2] == 64 and d.carteira_ajustada.tolist() == [False, False, True, False, False]
