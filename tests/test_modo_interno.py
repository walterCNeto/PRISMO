"""v2-2: modo interno. Peças (TTC→PIT, estrutura a termo, estágio 3, LGD downturn, fator desligado) e consistência com o modo mercado."""
import numpy as np
import pandas as pd
import pytest

from prismo.base import internos, layout
from prismo.calibragem.estat import expit, logit
from prismo.motor import inclinacao, interno, perdas, preparacao, simulacao
from prismo.motor.config import MotorConfig
from prismo.uso import execucao, layout_publico

POS = perdas.POS
CURVA = pd.DataFrame({"modalidade": ["todos"] * 3, "mes_em_default": [0, 12, 36], "lgd": [0.4, 0.6, 0.9]})


@pytest.fixture(scope="module")
def ambiente():
    return execucao.carregar_parametros()


@pytest.fixture(scope="module")
def defs():
    return internos.ler_definicoes(layout_publico.modelo_definicoes()) | {"tipo_pd": "PIT", "regra_sicr": {"texto": "regra do PRISMO"}}


@pytest.fixture(scope="module")
def base():
    return execucao.tipar(execucao.ler_arquivo(execucao.base_exemplo("S3", com_internos=True), "b.csv"), com_internos=True)


def preparar(base, ambiente, ent=None, anos=1, mc=None):
    conj, desconto = ambiente
    return preparacao.preparar(base, conj, "S3", "S3", conj.data_base, anos, mc or MotorConfig(), "mercado", None, desconto, internos=ent)


def rodar(cart, ambiente, anos=1, cenarios=400, inc=None, semente=42, **motor):
    conj = ambiente[0]
    mc = MotorConfig(cenarios=cenarios, cenarios_piloto=200, leituras=["condicional"], **motor)
    inc = inc or inclinacao.escolher(cart, conj, mc, True, semente, "condicional", anos)
    return simulacao.simular(cart, simulacao.gerar_cenarios(conj, mc, anos, semente, inclinacao=inc), conj, mc, True, semente)


def sem_fator(ambiente):
    """O mesmo conjunto com o fator da instituição igual a 1."""
    import copy
    conj = copy.copy(ambiente[0])
    conj.tabelas = dict(conj.tabelas) | {"fator_banco": conj.tabelas["fator_banco"].assign(fator=1.0)}
    return conj, ambiente[1]


# ------------------------------------------------------------------ peças
def test_estrutura_a_termo():
    p, h, flag = interno.estrutura_a_termo([0.02, 0.02, 0.03, np.nan, np.nan], [0.10, 0.02, np.nan, 0.19, np.nan], [60, 8, 60, 24, 60])
    assert 1 - (1 - p[0]) * (1 - h[0]) ** (48 / 12) == pytest.approx(0.10)          # a intensidade devolve a PD lifetime
    assert h[1] == p[1] == 0.02 and h[2] == 0.03                                    # M <= 12 e sem lifetime
    assert p[3] == pytest.approx(1 - 0.81 ** 0.5) and h[3] == pytest.approx(p[3]) and flag.tolist() == [False, False, False, True, False]
    assert np.isnan(p[4]) and np.isnan(h[4])


def test_ttc_para_pit(base, ambiente, defs):
    desvio = interno.desvio_partida(ambiente[0])
    assert desvio.notna().all() and (desvio != 0).any()
    pit, ttc = (preparar(base, ambiente, interno.Internos(defs | {"tipo_pd": t})).ops for t in ("PIT", "TTC"))
    i = (pit.estagio < 3) & (pit.pd_inicial < 0.3)
    assert logit(ttc.pd_inicial[i]) == pytest.approx(logit(pit.pd_inicial[i]) + pit.celula[i].map(desvio).to_numpy(), abs=1e-9)
    assert pit.pd_inicial[i].to_numpy() == pytest.approx(pd.to_numeric(base.pd_12m).to_numpy()[i.to_numpy()])


def test_ancora_e_delta_da_celula(base, ambiente, defs):
    """logit PD no cenário - logit PD interna = Δlogit da célula: com a PD da célula na partida, devolve a PD interna."""
    o = preparar(base, ambiente, interno.Internos(defs)).ops
    cel = o.celula.map(ambiente[0].tabelas["pd_celula"].set_index("celula").pd_12m).to_numpy(float)
    i = (o.estagio < 3).to_numpy()
    for delta, pd_ in (("delta", o.pd_inicial), ("delta2", None)):
        x = expit(logit(cel) + o[delta].to_numpy())
        if pd_ is not None:
            assert x[i] == pytest.approx(pd_.to_numpy()[i])
    assert (o.delta2[i] != o.delta[i]).any()


def test_horizonte_da_pd(base, ambiente, defs):
    o = preparar(base, ambiente, interno.Internos(defs | {"horizonte_pd_meses": 24})).ops
    i = (o.estagio < 3).to_numpy()
    assert o.pd_inicial.to_numpy()[i] == pytest.approx(1 - (1 - pd.to_numeric(base.pd_12m).to_numpy()[i]) ** 0.5, rel=1e-6)


def test_fator_desligado(base, ambiente, defs):
    conj = ambiente[0]
    fb = conj.tabelas["fator_banco"]
    assert (fb[fb.cnpj == "S3"].fator != 1).any() and (preparar(base, ambiente).ops.fator != 1).any()      # ligado no modo mercado
    assert (preparar(base, ambiente, interno.Internos(defs)).ops.fator == 1).all()
    assert (preparar(layout_publico_tipado(), ambiente, interno.Internos(defs)).ops.fator == 1).all()        # também sem parâmetro na linha


def layout_publico_tipado():
    return execucao.tipar(execucao.ler_arquivo(layout_publico.modelo_csv(), "m.csv"), com_internos=True)


def test_exige_definicoes(defs):
    for ruim in (None, {}, {**defs, "tipo_pd": "X"}):
        with pytest.raises(ValueError):
            interno.Internos(ruim)


def test_curva_na_idade():
    c = pd.DataFrame({"modalidade": ["todos", "todos", "x"], "mes_em_default": [0, 12, 0], "lgd": [0.4, 0.6, 0.9]})
    v = interno.curva_na_idade(c, np.array(["y", "y", "x"], dtype=object), np.array([6.0, 40.0, 40.0]))
    assert v.tolist() == pytest.approx([0.5, 0.6, 0.9]) and np.isnan(interno.curva_na_idade(c[c.modalidade == "x"], np.array(["y"], dtype=object), np.array([1.0]))).all()


def linhas(base, estagio, n=40):
    return base[base.estagio_4966 == estagio].head(n).reset_index(drop=True)


def test_estagio_3_com_curva(base, ambiente, defs):
    """Fora do sorteio: perda = EAD x LGD da curva na idade + horizonte, nunca menor no cenário."""
    b = pd.concat([linhas(base[base.modalidade_bcb == "PF - Habitacional"], 3).assign(meses_em_default=6.0, tipo_garantia="SEM_GARANTIA", valor_garantia=0.0,
                                                                                   lgd_default_atual=np.nan), linhas(base, 1, 5)], ignore_index=True)
    cart = preparar(b, ambiente, interno.Internos(defs, CURVA), anos=2)
    e3 = cart.ops.estagio.to_numpy() == 3
    assert cart.lgd3[e3, 0] == pytest.approx(np.interp(18, CURVA.mes_em_default, CURVA.lgd)) and cart.lgd3[e3, 1] == pytest.approx(np.interp(30, CURVA.mes_em_default, CURVA.lgd))
    r = rodar(cart, ambiente, anos=2)
    saldo = cart.ops.saldo[e3].sum()
    for h in range(2):
        x = r.saida[:, h, POS["estoque_economica"]] / saldo
        base_h = np.interp(6 + 12 * (h + 1), CURVA.mes_em_default, CURVA.lgd)
        assert x.min() >= base_h - 1e-9 and x.max() > base_h + 0.01 and x.max() <= 1 + 1e-9        # Frye-Jacobs nos cenários ruins
    garantida = b.assign(tipo_garantia=np.where(b.estagio_4966 == 3, "IMOVEL", b.tipo_garantia), valor_garantia=b.saldo_devedor)
    g = rodar(preparar(garantida, ambiente, interno.Internos(defs, CURVA)), ambiente)
    assert (g.saida[:, 0, POS["estoque_economica"]] / saldo >= np.interp(18, CURVA.mes_em_default, CURVA.lgd) - 1e-9).all()


def test_estagio_3_ancorado_no_banco(base, ambiente, defs):
    """O nível é o lgd_default_atual; a curva só dá a variação entre a idade de hoje e a do horizonte."""
    b = pd.concat([linhas(base, 3, 3).assign(meses_em_default=6.0, lgd_default_atual=[0.3, 0.05, 0.95]), linhas(base, 1, 5)], ignore_index=True)
    var = lambda h: np.interp(6 + 12 * h, CURVA.mes_em_default, CURVA.lgd) - np.interp(6, CURVA.mes_em_default, CURVA.lgd)  # noqa: E731
    cart = preparar(b, ambiente, interno.Internos(defs, CURVA), anos=2)
    e3 = cart.ops.estagio.to_numpy() == 3
    for h in (1, 2):
        assert cart.lgd3[e3, h - 1] == pytest.approx(np.clip(np.array([0.3, 0.05, 0.95]) + var(h), 0, 1))
    assert (cart.ops.e3_piso[e3] == 0).all()
    caindo = CURVA.assign(lgd=[0.9, 0.6, 0.4])
    assert preparar(b, ambiente, interno.Internos(defs, caindo)).lgd3[e3, 0][1] == 0.0         # não passa de zero


def test_reposicao_usa_a_pd_de_concessao(base, ambiente, defs):
    """PD de 12 meses quase nula e lifetime alta: no 2º ano a carteira envelhecida quebra muito, mas as concessões novas não."""
    b = linhas(base, 1, 200).assign(pd_12m=1e-5, pd_lifetime=0.8, maturidade_meses=36.0, limite_disponivel=0.0)
    cart = preparar(b, ambiente, interno.Internos(defs), anos=2)
    conj = ambiente[0]
    mc = MotorConfig(cenarios=200, cenarios_piloto=200, leituras=["condicional"], inclinacao=False, fracao_sorteada=0.0, ligar_grupos=False)  # só esperanças
    cen = simulacao.gerar_cenarios(conj, mc, 2, 42)
    com, sem = (simulacao.simular(cart, cen, conj, mc, k, 42).saida[:, 1, POS["ead_default"]].mean() for k in (True, False))
    assert sem > 0.05 * cart.ops.saldo.sum() and com == pytest.approx(sem, rel=0.01)
    assert len(cart.ops[["pool", "pool_repo"]].drop_duplicates()) == cart.ops.pool.nunique() == cart.ops.pool_repo.nunique()   # uma PD de concessão por pool: os da v1


def test_tabela_ttc_pit(base, ambiente, defs):
    assert preparar(base, ambiente, interno.Internos(defs)).ttc_pit is None
    cart = preparar(base, ambiente, interno.Internos(defs | {"tipo_pd": "TTC"}))
    t = cart.ttc_pit
    assert t.operacoes.sum() == (cart.ops.estagio < 3).sum()
    assert t.deslocamento_logit.to_numpy() == pytest.approx(interno.desvio_partida(ambiente[0])[t.celula].to_numpy())
    assert t.deslocamento_logit.to_numpy() == pytest.approx(logit(t.pd_partida_pct / 100) - logit(t.pd_longo_prazo_pct / 100))
    assert ((t.pd_convertida_pit_pct > t.pd_informada_ttc_pct) == (t.deslocamento_logit > 0)).all()


def test_estagio_3_sem_curva(base, ambiente, defs):
    b = pd.concat([linhas(base, 3).assign(lgd_default_atual=0.3, tipo_garantia="SEM_GARANTIA", valor_garantia=0.0), linhas(base, 1, 5)], ignore_index=True)
    cart = preparar(b, ambiente, interno.Internos(defs))
    e3 = cart.ops.estagio.to_numpy() == 3
    assert (cart.lgd3[e3] == 0.3).all() and (cart.ops.e3_piso[e3] == 1).all()
    r = rodar(cart, ambiente)
    saldo = cart.ops.saldo[e3].sum()
    assert (r.saida[:, 0, POS["estoque_economica"]] / saldo >= 0.3 - 1e-9).all()
    # o complemento contábil leva o piso por idade: é pelo menos o que a LGD sozinha daria
    so_lgd = np.maximum(0.3 * cart.ops.saldo[e3] - cart.ops.provisao[e3], 0).sum()
    assert (r.saida[:, 0, POS["estoque_contabil"]] >= so_lgd - 1e-6).all()


def test_lgd_downturn_e_longo_prazo(base, ambiente, defs):
    b = linhas(base, 1, 200).assign(lgd=0.45, tipo_garantia="SEM_GARANTIA", valor_garantia=0.0, limite_disponivel=0.0)
    ex = {}
    for tipo in ("downturn", "longo_prazo"):
        cart = preparar(b.assign(tipo_lgd=tipo), ambiente, interno.Internos(defs))
        assert (cart.ops.lgd_int == 0.45).all() and (cart.ops.lgd_fj == int(tipo == "longo_prazo")).all()
        conj = ambiente[0]
        neutro = inclinacao.escolher(cart, conj, MotorConfig(cenarios_piloto=200), True, 42, "condicional", 1)
        r = rodar(cart, ambiente, inc=neutro, modo="exato")
        perda = r.saida[:, 0, POS["default_media"]]
        ex[tipo] = perda, r.saida[:, 0, POS["ead_default"]], r.saida[:, 0, POS["min_perda"]], cart.ops.saldo.min()
    perda, ead, *_ = ex["downturn"]
    assert perda.max() > 0 and (perda <= 0.45 * ead + 1e-6).all() and (perda >= 0.35 * ead).all()     # fixa: 45% da EAD, descontada
    assert (ex["longo_prazo"][0] >= perda - 1e-6).all() and ex["longo_prazo"][0].sum() > 1.01 * perda.sum()


def test_ccf_interno(base, ambiente, defs):
    b = base.copy()
    i = (b.limite_disponivel > 0) & (b.estagio_4966 == 2)
    j = (b.limite_disponivel > 0) & (b.estagio_4966 == 1)
    b.loc[i | j, "ccf"] = 0.3
    o = preparar(b, ambiente, interno.Internos(defs)).ops
    assert (o.ccf_ancora[(i | j).to_numpy()] == 0.3).all() and (o.ccf_w2[i.to_numpy()] == 0).all() and (o.ccf_w2[j.to_numpy()] == 1).all()


def test_maturidade_entra_no_cronograma(base, ambiente, defs):
    o = preparar(base, ambiente, interno.Internos(defs)).ops
    assert (o.meses == np.clip(np.ceil(pd.to_numeric(base.maturidade_meses)), 1, preparacao.MESES_MAX)).all()


def test_regra_sicr_do_banco(base, ambiente, defs):
    """Limiar alto: ninguém migra; limiar 1: qualquer piora leva ao estágio 2."""
    out = {}
    for lim in (1.0000001, 1e9):
        cart = preparar(base, ambiente, interno.Internos(defs | {"regra_sicr": {"texto": "x", "limiar": lim}}))
        r = rodar(cart, ambiente)
        out[lim] = r.saida[:, 0, POS["saldo_estagio2"]], r.saida[:, 0, POS["saldo_vivo"]], cart
    s2, vivo, cart = out[1e9]
    partida = cart.ops.saldo[cart.ops.estagio == 2].sum() / cart.ops.saldo[cart.ops.estagio < 3].sum()
    assert np.median(s2 / vivo) == pytest.approx(partida, rel=0.25) and (out[1.0000001][0] > s2).mean() > 0.5


# ------------------------------------------------------------------ consistência com o modo mercado
def implicita(base, ambiente, com_lgd: bool):
    """Parâmetros internos iguais aos do modo mercado com o fator desligado."""
    amb = sem_fator(ambiente)
    cart = preparar(base, amb)
    o = cart.ops
    viva = (o.estagio < 3).to_numpy()
    M = o.meses.to_numpy()
    p = o.pd_inicial.to_numpy()
    q = ambiente[0].config["ccf"]
    cc = np.where(o.estagio == 2, o.ccf_ancora + np.maximum(q["maximo"][0] - o.ccf_ancora, 0) * q["peso_estagio2"][0], o.ccf_ancora)
    b = base.assign(pd_interna=np.nan, lgd_interna=np.nan, pd_12m=np.where(viva, p, 1.0), pd_lifetime=np.where(viva, 1 - (1 - p) ** (np.maximum(M, 12) / 12), 1.0),
                    maturidade_meses=M.astype(float), ccf=np.where(viva & (o.limite > 0), cc, np.nan), lgd=np.nan, tipo_lgd=None, lgd_default_atual=np.nan,
                    meses_em_default=np.nan)
    if com_lgd:
        conj = ambiente[0]
        l0 = simulacao.ModeloLgd(conj, cart.combos, MotorConfig()).lgd_base(o, cart.saldo, 12)[:, 0]
        b = b.assign(lgd=np.where(viva, l0, np.nan), tipo_lgd="longo_prazo")
    return cart, b, amb


def capital(r, saldo):
    d = perdas.distribuicao(r)
    out = {}
    for p in ("economica", "contabil"):
        x = d[p].to_numpy() / saldo
        out[p] = perdas.medidas(x, 0.999, d.peso.to_numpy()) | perdas.erros(x, 0.999, d.peso.to_numpy(), d.estrato.to_numpy().astype(int))
    return out


@pytest.mark.lento
def test_consistencia_sem_lgd_e_identica(base, ambiente, defs):
    """PD, estrutura a termo, maturidade e CCF implícitos: o modo interno reproduz o mercado sem fator, a menos do arredondamento."""
    cart, b, amb = implicita(base, ambiente, False)
    ent = preparar(b, ambiente, interno.Internos(defs))
    conj = amb[0]
    inc = inclinacao.escolher(cart, conj, MotorConfig(cenarios=400, cenarios_piloto=200), True, 42, "condicional", 1)
    a, c = rodar(cart, amb, inc=inc), rodar(ent, ambiente, inc=inc)
    for k in ("economica_media", "contabil_media", "default_media", "provisao", "saldo_estagio2", "ead_default", "estoque_economica"):
        assert c.saida[:, 0, POS[k]] == pytest.approx(a.saida[:, 0, POS[k]], rel=1e-6, abs=1.0), k
    assert float(c.provisao_inicial) == pytest.approx(float(a.provisao_inicial), rel=1e-6)


@pytest.mark.lento
def test_consistencia_com_lgd_no_intervalo_de_monte_carlo(base, ambiente, defs):
    """Com a LGD implícita (a do cenário base, com Frye-Jacobs no lugar da garantia), o capital interno fica no intervalo de Monte Carlo do mercado."""
    cart, b, amb = implicita(base, ambiente, True)
    ent = preparar(b, ambiente, interno.Internos(defs))
    saldo = float(base.saldo_devedor.sum())
    a, c = capital(rodar(cart, amb, cenarios=2000), saldo), capital(rodar(ent, ambiente, cenarios=2000), saldo)
    for p in ("economica", "contabil"):
        folga = 1.96 * np.hypot(a[p]["ep_capital"], c[p]["ep_capital"])
        print(p, "mercado", a[p]["capital"], "interno", c[p]["capital"], "folga", folga)
        assert abs(a[p]["capital"] - c[p]["capital"]) <= folga, p
