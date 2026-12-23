"""Reprodução do CreditLens pelo núcleo do PRISMO (sessão 4d)."""
import numpy as np
import pandas as pd
import pytest

from prismo.benchmarks import creditlens as C
from prismo.motor import nucleo


def test_sela_no_suporte_com_menos_de_um_default_esperado():
    """Quantis baixos de uma soma quase sempre nula: a perda é zero, sem NaN."""
    r = np.random.default_rng(0)
    p, x = r.uniform(1e-5, 6e-4, 950), r.lognormal(0, 1.2, 950)
    m, s = p @ x, np.sqrt((p * (1 - p)) @ x ** 2)
    e = np.linspace(-4, 4, 81)
    L = np.array([m + s * nucleo.choque_sela(p.copy(), x.copy(), len(p), v) for v in e])
    assert p.sum() < 1 and np.isfinite(L).all() and (L >= -1e-9).all() and L[0] == pytest.approx(0, abs=1e-9) and L[-1] > m


def test_modo_degenerado_reproduz_o_modelo_de_dois_fatores():
    """Sem o CreditLens: contra uma simulação direta de Y = a·G + b·F + d·ε."""
    d = C.sintetica(400)
    n, M, F, f = len(d), 20000, d.setor.nunique(), np.unique(d.setor, return_inverse=True)[1]
    rg, rs, c = np.linspace(.05, .15, F), np.linspace(.2, .3, F), (d.exposicao * d.lgd).to_numpy()
    r = np.random.default_rng(1)
    from scipy.special import ndtri
    G, S = r.standard_normal((M, 1)), r.standard_normal((M, F))
    ref = np.concatenate([((np.sqrt(rg)[f] * G[i:i + 2000] + np.sqrt(rs - rg)[f] * S[i:i + 2000, f] + np.sqrt(1 - rs)[f] * r.standard_normal((2000, n))) < ndtri(d.pd.to_numpy())) @ c
                          for i in range(0, M, 2000)])
    for modo in ("exato", "condicional"):
        x = C.rodar_prismo(d, rg, rs, M, modo=modo)
        assert np.isfinite(x).all() and x.mean() == pytest.approx(float((d.pd * c).sum()), rel=.01)
        assert np.quantile(x, .99) == pytest.approx(np.quantile(ref, .99), rel=.05)


@pytest.mark.skipif(not (C.PADRAO / "engine" / "multifactor.py").exists(), reason="sem o clone do CreditLens")
def test_reproduz_o_creditlens_sem_gravar_no_clone():
    antes = {p: p.stat().st_mtime for p in C.PADRAO.rglob("__pycache__/*")}
    t = C.comparar("sintética", C.sintetica(300), 60000, 60000, processos=1, modos=("exato",)).set_index("medida")
    assert t.loc["perda esperada", "diferenca_analitica"] == pytest.approx(0, abs=.005)
    assert abs(t.loc["VaR 0.99", "diferenca"]) < .03 and abs(t.loc["VaR 0.999", "diferenca"]) < .07
    assert {p: p.stat().st_mtime for p in C.PADRAO.rglob("__pycache__/*")} == antes
