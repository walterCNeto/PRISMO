import pandas as pd

from prismo.coleta import sinais

A, B = "00000001", "00000002"


def snap(tmp_path):
    pd.DataFrame({"cnpj": ["00.000.001/0001-00"] * 3, "data_balanco": ["2019-12-31", "2020-03-31", "2020-06-30"],
                  "dt_receb": pd.to_datetime(["2020-03-01", "2020-05-10", "2020-08-10"]),
                  "altman_zem": [3.0, 1.0, -2.0], "zona_altman_zem": ["segura", "distress", "distress"],
                  "rating_altman_zem": ["B", "CCC", "D"]}).to_parquet(tmp_path / "escores_painel.parquet")
    pd.DataFrame({"cnpj_kmv": ["00.000.002/0001-00"], "empresa": ["B"], "residuo_medio_bps": [300.0],
                  "gap_pd_pp": [2.0]}).to_csv(tmp_path / "sinal_emissor_2026-12-18.csv", index=False)
    pd.DataFrame({"cnpj": ["00.000.001/0001-00"], "data_evento": ["2020-07-01"],
                  "tipo": ["inadimplemento"]}).to_csv(tmp_path / "defaults.csv", index=False)
    return tmp_path


def test_enriquece_sem_criar_eventos_e_sem_olhar_o_futuro(tmp_path):
    e = pd.DataFrame({"cnpj_raiz": [B, A], "data": pd.to_datetime(["2027-01-10", "2020-06-01"]),
                      "tipo": ["recuperacao_judicial"] * 2})
    d = sinais.enriquecer(e, snap(tmp_path))
    assert len(d) == 2 and d.cnpj_raiz.tolist() == [B, A]
    assert d.z_altman_em[1] == 1.0 and d.zona_z[1] == "distress" and pd.isna(d.z_altman_em[0])
    assert d.sinal_residuo_bps[0] == 300.0 and pd.isna(d.sinal_residuo_bps[1])
    assert len(sinais.enriquecer(d, tmp_path).columns) == len(d.columns)
    t = sinais.tabela_sinais(d, tmp_path).set_index("sinal")
    assert bool(t.loc["documento_kmv", "evento_na_base"]) and bool(t.loc["sinal_emissor", "evento_na_base"])
