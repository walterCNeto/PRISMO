import pandas as pd
import pytest
from scipy.stats import norm

from prismo.coleta import climatico


def test_choque_por_secao_media_das_classes():
    linhas = []
    for setor, delta in (("Oil", 10.0), ("Coal", 30.0)):
        for var, valor in (("pd_adjustment", delta), ("baseline_pd", 40.0)):
            linhas.append({"Scenario": "SWUC", "Region": climatico.REGIAO, "Variable": f"{var}|{setor}",
                           "2027": valor})
    depara = pd.DataFrame({"classe": ["1", "2", "3"], "secao": ["B", "B", "B"],
                           "setor_climacred": ["Oil", "Oil", "Coal"]})
    d = climatico.choques(pd.DataFrame(linhas), depara).iloc[0]
    assert d.delta_pd_pp == pytest.approx(50 / 3) and d.classes == 3
    assert d.delta_probit == pytest.approx((2 * norm.ppf(0.5) + norm.ppf(0.7)) / 3 - norm.ppf(0.4))


def test_depara_cobre_todas_as_classes():
    d = pd.read_csv(climatico.DEPARA, dtype=str)
    assert d.classe.is_unique and d.setor_climacred.notna().all() and d.secao.nunique() == 21
