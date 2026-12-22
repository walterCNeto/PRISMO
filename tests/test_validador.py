import pandas as pd
import pytest

from prismo.base.validador import validar


@pytest.fixture
def base_ok(bases):
    return bases["banco_s3_ficticio"].head(200).copy()


def _regras(rel, sev="erros"):
    return {a.regra for a in getattr(rel, sev)}


def _linha(df, **kw):
    """Retorna cópia com a 1ª operação PJ alterada."""
    df = df.copy()
    i = df.index[df.tipo_pessoa == "PJ"][0]
    for k, v in kw.items():
        df[k] = df[k].astype(object)
        df.loc[i, k] = v
    return df, df.loc[i, "id_operacao"]


def test_base_limpa_passa(base_ok, cfg):
    rel = validar(base_ok, cfg)
    assert rel.ok and not rel.alertas


def test_coluna_ausente(base_ok, cfg):
    rel = validar(base_ok.drop(columns=["saldo_devedor"]), cfg)
    assert "coluna obrigatória ausente" in _regras(rel)


def test_tipo_invalido(base_ok, cfg):
    df, oid = _linha(base_ok, saldo_devedor="abc")
    rel = validar(df, cfg)
    ach = [a for a in rel.erros if a.campo == "saldo_devedor" and a.regra.startswith("tipo inválido")]
    assert ach and ach[0].exemplos == [oid]


def test_dominio(base_ok, cfg):
    df, _ = _linha(base_ok, uf="XX")
    assert "valor fora do domínio" in _regras(validar(df, cfg))


def test_id_duplicado(base_ok, cfg):
    df = base_ok.copy()
    df.loc[df.index[1], "id_operacao"] = df.loc[df.index[0], "id_operacao"]
    ach = [a for a in validar(df, cfg).erros if a.regra == "id_operacao duplicado"]
    assert ach and ach[0].n_linhas == 2


def test_datas(base_ok, cfg):
    df, _ = _linha(base_ok, data_concessao=pd.Timestamp("2099-01-01"))
    assert "data_concessao <= data_base" in _regras(validar(df, cfg))
    df, _ = _linha(base_ok, data_vencimento=pd.Timestamp("2020-01-01"), dias_atraso=0)
    assert "data_base < data_vencimento (salvo atraso)" in _regras(validar(df, cfg))
    # com atraso, vencimento passado é aceito
    df, _ = _linha(base_ok, data_vencimento=pd.Timestamp("2025-12-01"), dias_atraso=30, estagio_4966=2)
    assert "data_base < data_vencimento (salvo atraso)" not in _regras(validar(df, cfg))


def test_saldo_positivo(base_ok, cfg):
    df, _ = _linha(base_ok, saldo_devedor=0.0, provisao=0.0)
    assert "saldo_devedor > 0" in _regras(validar(df, cfg))


def test_atraso_90_exige_estagio_3(base_ok, cfg):
    df, _ = _linha(base_ok, dias_atraso=120, estagio_4966=2)
    assert "dias_atraso > 90 implica estagio_4966 = 3" in _regras(validar(df, cfg))


def test_rating_h_sem_atraso_alerta(base_ok, cfg):
    df, _ = _linha(base_ok, rating_interno="H", dias_atraso=10)
    rel = validar(df, cfg)
    assert "rating H com dias_atraso <= 90" in _regras(rel, "alertas")
    assert "rating H com dias_atraso <= 90" not in _regras(rel, "erros")


def test_provisao_limites(base_ok, cfg):
    df, _ = _linha(base_ok, provisao=1e30)
    assert "0 <= provisao <= saldo_devedor" in _regras(validar(df, cfg))


def test_pj_exige_cnae_e_porte(base_ok, cfg):
    df, _ = _linha(base_ok, cnae=None)
    assert "PJ exige cnae" in _regras(validar(df, cfg))
    df, _ = _linha(base_ok, porte="PF")
    assert "PJ exige porte diferente de PF" in _regras(validar(df, cfg))


def test_pf_exige_porte_pf(base_ok, cfg):
    df = base_ok.copy()
    i = df.index[df.tipo_pessoa == "PF"][0]
    df.loc[i, "porte"] = "ME"
    assert "PF exige porte = PF" in _regras(validar(df, cfg))


def test_garantia_valor_e_avaliacao(base_ok, cfg):
    df = base_ok.copy()
    i = df.index[df.tipo_garantia != "SEM_GARANTIA"][0]
    df.loc[i, "valor_garantia"] = 0.0
    assert "valor_garantia > 0 se tipo_garantia != SEM_GARANTIA" in _regras(validar(df, cfg))
    df = base_ok.copy()
    df.loc[i, "data_avaliacao_garantia"] = pd.Timestamp("2020-01-01")
    rel = validar(df, cfg)
    assert "garantia avaliada há mais de 24 meses" in _regras(rel, "alertas") and rel.ok


def test_exportacao(base_ok, cfg, tmp_path):
    df, _ = _linha(base_ok, uf="XX")
    rel = validar(df, cfg)
    csv, xlsx = rel.exportar_csv(tmp_path / "r.csv"), rel.exportar_xlsx(tmp_path / "r.xlsx")
    assert len(pd.read_csv(csv)) == len(rel.erros) + len(rel.alertas)
    assert set(pd.ExcelFile(xlsx).sheet_names) == {"Resumo", "Achados"}
