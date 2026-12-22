import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from prismo.coleta import spreads

ESCALA_KMV = pd.DataFrame({"grau": ["G1", "G2"], "edf_min": [0.0, 0.01], "edf_max": [0.01, 1.0]})


def curvas_kmv(alpha=-0.6, beta=0.9, lgd=0.7):
    linhas = []
    for grau, p1 in (("G1", 0.002), ("G2", 0.05)):
        for T, mult in ((1.0, 1.0), (3.0, 3.5 if grau == "G1" else 2.0), (5.0, 7.0 if grau == "G1" else 2.5)):
            p = p1 * mult
            q = norm.cdf(alpha + beta * norm.ppf(p))
            h = -np.log1p(-q) / T
            linhas.append({"grau": grau, "T": T, "cpd_p_migracao": p, "cpd_p_efetiva": p, "cpd_q": q,
                           "hazard_q": h, "spread_quirografaria": lgd * h, "l_di": 0.005})
    return pd.DataFrame(linhas)


def test_parametros_e_curva_reproduzem_a_pd_do_nivel():
    par = spreads.parametros_data(curvas_kmv())
    assert (par["alpha"], par["beta"], par["lgd"]) == pytest.approx((-0.6, 0.9, 0.7), abs=1e-6)
    escala = pd.DataFrame({"nivel": ["P01", "P02"], "pd_12m": [0.0005, 0.08]})
    c = spreads.curva(escala, ESCALA_KMV, par)
    um = c[c.prazo_anos == 1].set_index("nivel")
    assert um.cpd_p.tolist() == pytest.approx([0.0005, 0.08])
    assert um.grau_kmv.tolist() == ["G1", "G2"]
    assert (c.spread_total_bps > c.spread_credito_bps).all()
    assert (c.pivot(index="prazo_anos", columns="nivel", values="cpd_p").diff(axis=1).P02 >= 0).all()


def test_relacao_p_q_fora_do_esperado_e_recusada():
    d = curvas_kmv()
    d.loc[0, "cpd_q"] = 0.5
    with pytest.raises(Exception, match="P->Q"):
        spreads.parametros_data(d)
