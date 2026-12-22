import json

import numpy as np
import pandas as pd
import pytest

from prismo.coleta import fator_banco as fb
from prismo.coleta.comum import Contexto


def painel(n_bancos=30, n=20, semente=1):
    rng = np.random.default_rng(semente)
    linhas = []
    for b in range(n_bancos):
        nivel = rng.normal(0, 0.6)
        saldo = 1e8 if b else 1e11
        for t in range(n):
            y = (np.log(2.0) if b == 0 else nivel) + rng.normal(0, 0.1 if b == 0 else 0.4)
            linhas.append({"entidade": f"{b:08d}", "modalidade": "PF - Veículos", "anomes": 202000 + t,
                           "saldo": saldo, "razao": np.exp(y), "y": y})
    return pd.DataFrame(linhas)


def test_banco_grande_e_estavel_fica_perto_da_propria_razao():
    f = fb.fatores(painel(), "00000000").iloc[0]
    assert f.peso > 0.95 and f.fator == pytest.approx(2.0, rel=0.1)
    assert f.ic_inf < f.fator < f.ic_sup


def test_historico_curto_encolhe_para_um():
    p = painel()
    curto = p[(p.entidade != "00000001") | (p.anomes < 202002)].copy()
    curto.loc[curto.entidade == "00000001", "y"] = [2.0, 0.5]
    f = fb.fatores(curto, "00000001").iloc[0]
    assert f.peso < 0.9 and abs(np.log(f.fator)) < abs(f.m)


def test_anexar_ao_perfil(tmp_path):
    ctx = Contexto(tmp_path, offline=True)
    f = fb.fatores(painel(), "00000000").assign(saldo=1.0, ate=202019, desde=202000)
    ctx.salvar(f, fb.FONTE, "00000000_202019", "teste", "202019")
    arq = tmp_path / "00000000_2020-19-30.json"
    arq.write_text("{}", encoding="utf-8")
    assert fb.anexar_ao_perfil(ctx, arq)
    bloco = json.loads(arq.read_text(encoding="utf-8"))[fb.CHAVE_PERFIL]
    assert set(bloco["modalidades"]["PF - Veículos"]) >= {"fator", "ic_inf", "ic_sup", "peso_dados"}
