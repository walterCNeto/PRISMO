import json
from datetime import date, datetime, timezone

import pandas as pd
import pytest

from prismo.coleta import correcoes, cvm, eventos, retornos
from prismo.coleta.comum import Contexto


def test_arquivos_versionados_validos_e_com_btg():
    a = correcoes.ativas()
    btg = [x for x in a["ligacao_ticker_cnpj"] if "30306294" in x]
    assert len(btg) == 3 and all("cadastro CVM" in x for x in btg)
    assert all("memória do modelo, conferir" in x for x in a["paridade_on_pn"])


def test_ligacao_manual_prevalece():
    p = pd.DataFrame({"ticker": ["BPAC11", "BPAC11"], "emissor": ["BPAC", "OUTR"], "cnpj_raiz": [None, "1" * 8],
                      "regra": [None, "fca"], "semelhanca": [0.5, None]})
    d = correcoes.aplicar_ligacao(p)
    assert d.cnpj_raiz.tolist() == ["30306294", "1" * 8] and d.regra.tolist() == ["manual", "fca"]


def test_eventos_incluir_e_excluir():
    base = pd.DataFrame({"cnpj_raiz": ["00000001", "00000002"], "tipo": ["falencia"] * 2,
                         "data": pd.to_datetime(["2020-01-01", "2020-01-01"]), "conciliacao": "ambas"})
    c = pd.DataFrame({"cnpj": ["00.000.001/0001-00", "00000003"], "data": ["2020-06-01", "2021-01-01"],
                      "tipo": ["falencia", "recuperacao_judicial"], "fonte": ["DOU"] * 2,
                      "acao": ["excluir", "incluir"]})
    d = correcoes.aplicar_eventos(base, c)
    assert d.cnpj_raiz.tolist() == ["00000002", "00000003"] and d.conciliacao.tolist() == ["ambas", "manual"]


def test_marcacao_da_amostra_de_estimacao(tmp_path):
    (tmp_path / "edf_calibragem.json").write_text(json.dumps({"data_estimacao": "2026-12-09"}), encoding="utf-8")
    pd.DataFrame({"cnpj": ["00.000.001/0001-00"], "data": pd.to_datetime(["2019-09-30"]),
                  "default_12m": [True]}).to_parquet(tmp_path / "kmv_painel.parquet")
    d = pd.DataFrame({"cnpj_raiz": ["00000001", "00000002", "00000003"],
                      "data": pd.to_datetime(["2020-01-01", "2020-01-01", "2026-12-15"]),
                      "data_kmv": pd.to_datetime(["2020-01-01", None, "2026-12-15"])})
    m = eventos.marcar_estimacao(d, tmp_path)
    assert m.fora_da_estimacao.tolist() == [False, True, True]
    assert m.rotulou_painel.tolist() == [True, False, False]


def test_itr_novo_no_servidor_rebaixa(tmp_path):
    class Cliente:
        def modificado(self, url):
            return datetime(2999, 1, 1, tzinfo=timezone.utc)

    ctx = Contexto(tmp_path, cliente=Cliente())
    membros = cvm._membros("itr", date.today().year)
    ctx.salvar(pd.DataFrame({"a": [1]}), cvm.FONTE, next(iter(membros)), "x", "2026")
    assert cvm._mudou(ctx, "itr", date.today().year, "u", membros, date.today())
    assert not cvm._mudou(ctx, "fre", date.today().year, "u", membros, date.today())


def test_status_do_ano_corrente(tmp_path):
    ctx = Contexto(tmp_path, offline=True)
    assert retornos.status_ano_corrente(ctx) == []
    ctx.salvar(pd.DataFrame({"ano": [2025, 2026], "extrapolado": [1.0, 18.626]}), "retornos", "cobertura_acoes", "x",
               "2026-12", ultima_composicao="2026-09-30", meses_extrapolados=["2026-11", "2026-12"])
    texto = "\n".join(retornos.status_ano_corrente(ctx))
    assert "18.626%" in texto and "2026-09-30" in texto and "2026-11, 2026-12" in texto
    assert retornos.meses_extrapolados(pd.DataFrame(
        {"mes": ["2026-10", "2026-11"], "vm_fonte": ["interpolado", "extrapolado"]})) == ["2026-11"]
