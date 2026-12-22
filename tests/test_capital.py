import math

import pandas as pd
import pytest

from prismo.coleta import capital_regulatorio as cap


def valores(cod="C1", contas=None):
    contas = contas or {"79649": 150.0, "79647": 120.0, "79645": 100.0, "79665": 1000.0, "138232": 800.0,
                        "79664": 0.15, "92999": 25.0, "79661": 0.0}
    return pd.DataFrame({"cod_inst": cod, "conta": list(contas), "valor": list(contas.values())})


def test_linha_de_capital_e_percentuais():
    r = cap.linha_de(valores(), "C1")
    assert (r["pr"], r["rwa_credito"], r["acp_pct_rwa"]) == (150.0, 800.0, pytest.approx(0.025))
    assert math.isnan(r["razao_alavancagem"]) and math.isnan(r["nivel_2"])
    pct = cap.pct_capital(30.0, pd.Series(r))
    assert pct == pytest.approx({"pr": 20.0, "nivel_1": 25.0, "capital_principal": 30.0})
    assert cap.linha_de(valores(), "C2") is None


def test_codigo_prudencial():
    cad = pd.DataFrame({"cod_inst": ["123", "456"], "cod_prudencial": ["C9", None]})
    assert cap.codigo_prudencial(cad, "123") == "C9" and cap.codigo_prudencial(cad, "456") == "456"
