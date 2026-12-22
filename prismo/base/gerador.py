"""Gerador de base hipotética que reproduz as marginais de um PerfilBanco.

Método: (1) sorteia clientes e operações com atributos coerentes entre si;
(2) ajusta o saldo de cada operação por raking (IPF) até que todas as aberturas
do perfil sejam reproduzidas; (3) calibra a dispersão do porte dos clientes PJ
para que o top-20 fique entre 5% e 15% do saldo PJ; (4) deriva atraso, estágio e
provisão a partir do rating, calibrando a provisão total ao valor do perfil.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from prismo.base import layout
from prismo.base import _tabelas_gerador as tb
from prismo.base.perfil import FAIXAS_PRAZO, RATINGS, PerfilBanco
from prismo.config import RodadaConfig

TICKET_PORTE = {"MEI": 1.0, "ME": 3.0, "EPP": 8.0, "MEDIA": 25.0, "GRANDE": 60.0}
RAZAO_TICKET_PJ_PF = 6.0
ELAPSED_MAX = {"ate_90d": 180, "91d_1a": 700, "1a_3a": 1400, "3a_5a": 1800, "acima_5a": 3000}
TOP20_ALVO, TOP20_MIN, TOP20_MAX = 0.09, 0.05, 0.15


def _positivas(shares: dict[str, float]) -> tuple[list[str], np.ndarray]:
    cats = [c for c, v in shares.items() if v > 0]
    p = np.array([shares[c] for c in cats], dtype=float)
    return cats, p / p.sum()


def _amostrar(rng, shares: dict[str, float], n: int, minimo: int = 3, mistura: float = 0.15) -> np.ndarray:
    """Sorteia n rótulos; mistura com uniforme e garante presença mínima de cada categoria."""
    cats, p = _positivas(shares)
    p = (1 - mistura) * p + mistura / len(cats)
    idx = rng.choice(len(cats), size=n, p=p)
    cnt = np.bincount(idx, minlength=len(cats))
    for k in range(len(cats)):
        falta = min(minimo, n) - cnt[k]
        if falta > 0:
            doador = int(np.argmax(cnt))
            escolhidos = rng.choice(np.flatnonzero(idx == doador), size=falta, replace=False)
            idx[escolhidos] = k
            cnt = np.bincount(idx, minlength=len(cats))
    return np.array(cats, dtype=object)[idx]


def _restringir(probs: dict[str, float], permitidos: set[str]) -> tuple[list[str], np.ndarray]:
    cats = [c for c in probs if c in permitidos]
    if not cats:
        cats = sorted(permitidos)
        return cats, np.full(len(cats), 1 / len(cats))
    p = np.array([probs[c] for c in cats], dtype=float)
    return cats, p / p.sum()


def _rake(w0: np.ndarray, dims: list[tuple[np.ndarray, np.ndarray]], max_iter: int = 600, tol: float = 2e-5):
    """IPF sobre pesos de operação. dims: (códigos por operação [-1 = n/a], alvo por categoria)."""
    w = w0.copy()
    prep = []
    for codes, alvo in dims:
        sel = np.flatnonzero(codes >= 0)
        prep.append((sel, codes[sel], alvo))
    for _ in range(max_iter):
        erro = 0.0
        for sel, c, alvo in prep:
            cur = np.bincount(c, weights=w[sel], minlength=len(alvo))
            ok = alvo > 0
            erro = max(erro, float(np.max(np.abs(cur[ok] - alvo[ok]) / alvo[ok])))
            f = np.where((cur > 0) & ok, alvo / np.where(cur > 0, cur, 1.0), 1.0)
            w[sel] *= f[c]
        if erro < tol:
            break
    return w


def _provisionar(saldo, piso, base, alvo: float) -> tuple[np.ndarray, str | None]:
    def pct(k):
        return np.minimum(np.maximum(piso, k * base), 1.0)

    if (saldo * pct(0.0)).sum() >= alvo:
        return pct(0.0), "provisao_total do perfil abaixo do piso por rating: usado o piso"
    lo, hi = 0.0, 1e4
    for _ in range(80):
        k = (lo + hi) / 2
        if (saldo * pct(k)).sum() < alvo:
            lo = k
        else:
            hi = k
    return pct((lo + hi) / 2), None


def gerar_base(perfil: PerfilBanco, config: RodadaConfig) -> pd.DataFrame:
    rng = np.random.default_rng(config.semente)
    N = config.n_operacoes_hipoteticas
    db = pd.Timestamp(config.data_base)
    avisos: list[str] = []

    s_pf = perfil.tipo_pessoa.get("PF", 0.0)
    s_pj = perfil.tipo_pessoa.get("PJ", 0.0)
    cnt_pf = s_pf / (s_pf + s_pj / RAZAO_TICKET_PJ_PF)
    n_pf = int(round(N * cnt_pf))
    if s_pf > 0:
        n_pf = max(n_pf, min(50, N))
    if s_pj > 0:
        n_pf = min(n_pf, N - min(50, N))
    n_pj = N - n_pf

    # ---- clientes -----------------------------------------------------------
    def clientes(n_ops, ops_por_cli):
        if n_ops == 0:
            return 0, np.zeros(0), np.zeros(0, dtype=int)
        n_cli = min(max(1, int(round(n_ops / ops_por_cli))), n_ops)
        z = rng.standard_normal(n_cli)
        p = np.exp(0.5 * z)
        extra = rng.choice(n_cli, size=n_ops - n_cli, p=p / p.sum())
        return n_cli, z, np.concatenate([np.arange(n_cli), extra])

    ncf, z_pf, oc_pf = clientes(n_pf, 1.3)
    ncj, z_pj, oc_pj = clientes(n_pj, 2.2)
    n_cli = ncf + ncj
    z_cli = np.concatenate([z_pf, z_pj])
    op_cli = np.concatenate([oc_pf, oc_pj + ncf])
    eh_pj_cli = np.arange(n_cli) >= ncf

    rating = _amostrar(rng, perfil.rating, n_cli)
    uf = _amostrar(rng, perfil.uf, n_cli)
    porte = np.full(n_cli, "PF", dtype=object)
    cnae = np.full(n_cli, "", dtype=object)
    if ncj:
        sh = {k: v for k, v in perfil.porte.items() if k != "PF" and v > 0}
        ordem = [k for k in TICKET_PORTE if k in sh]
        cont = np.array([sh[k] / TICKET_PORTE[k] for k in ordem])
        cont = np.maximum(np.round(cont / cont.sum() * ncj).astype(int), min(int(0.10 * ncj), ncj // max(len(ordem), 1)))
        cont[np.argmax(cont)] += ncj - cont.sum()
        rotulos = np.repeat(np.array(ordem, dtype=object), cont)
        rank = np.argsort(z_pj + 0.7 * rng.standard_normal(ncj), kind="stable")
        porte_pj = np.empty(ncj, dtype=object)
        porte_pj[rank] = rotulos
        porte[ncf:] = porte_pj
        secoes = _amostrar(rng, perfil.cnae_secao, ncj)
        tab = layout.tabela_dominio("dominios/cnae_secoes.csv")
        divs = {s: [d for a, b in zip(g.divisao_ini.astype(int), g.divisao_fim.astype(int)) for d in range(a, b + 1)]
                for s, g in tab.groupby("secao")}
        div_sorteada = np.array([divs[s][rng.integers(len(divs[s]))] for s in secoes])
        cnae[ncf:] = [f"{d:02d}{rng.integers(0, 100000):05d}" for d in div_sorteada]
    pessoa_cli = np.where(eh_pj_cli, "PJ", "PF")

    # ---- operações ----------------------------------------------------------
    pessoa_op = pessoa_cli[op_cli]
    mod_info = layout.tabela_dominio("dominios/modalidades.csv").set_index("codigo")
    modalidade = np.empty(N, dtype=object)
    for pes in ("PF", "PJ"):
        m = pessoa_op == pes
        if m.any():
            sh = {k: v for k, v in perfil.modalidade.items() if mod_info.loc[k, "tipo_pessoa"] == pes}
            modalidade[m] = _amostrar(rng, sh, int(m.sum()))
    garantia = np.empty(N, dtype=object)
    faixa = np.empty(N, dtype=object)
    amort = np.empty(N, dtype=object)
    indexador = np.empty(N, dtype=object)
    taxa_u = rng.random(N)
    perm_g = {c for c, v in perfil.tipo_garantia.items() if v > 0}
    perm_p = {c for c, v in perfil.faixa_prazo.items() if v > 0}
    for cod, par in tb.MODALIDADES.items():
        m = np.flatnonzero(modalidade == cod)
        if not len(m):
            continue
        for destino, chave, perm in ((garantia, "garantia", perm_g), (faixa, "prazo", perm_p),
                                     (amort, "amort", None), (indexador, "indexador", None)):
            cats, p = _restringir(par[chave], perm) if perm is not None else (list(par[chave]), np.array(list(par[chave].values())))
            destino[m] = rng.choice(np.array(cats, dtype=object), size=len(m), p=p / p.sum())
    dias_res = np.array([rng.integers(FAIXAS_PRAZO[f][0], FAIXAS_PRAZO[f][1] + 1) for f in faixa])

    ruido_op = np.exp(0.5 * rng.standard_normal(N))

    # ---- raking + calibração da concentração -------------------------------------------
    alvos = perfil.alvos_saldo()
    atrib = {"tipo_pessoa": pessoa_op, "modalidade": modalidade, "rating": rating[op_cli], "porte": porte[op_cli],
             "uf": uf[op_cli], "faixa_prazo": faixa, "tipo_garantia": garantia}
    dims = []
    for dim, valores in atrib.items():
        cats = list(alvos[dim])
        mapa = {c: i for i, c in enumerate(cats)}
        dims.append((np.array([mapa.get(v, -1) for v in valores]), np.array([alvos[dim][c] for c in cats])))
    cats = list(alvos["cnae_secao"])
    mapa = {c: i for i, c in enumerate(cats)}
    from prismo.base.perfil import secao_cnae
    sec_cli = secao_cnae(pd.Series(cnae)).where(eh_pj_cli).values
    dims.append((np.array([mapa.get(v, -1) if eh_pj_cli[c] else -1 for v, c in zip(sec_cli[op_cli], op_cli)]),
                 np.array([alvos["cnae_secao"][c] for c in cats])))
    for (codes, alvo), nome in zip(dims, list(atrib) + ["cnae_secao"]):
        vazias = [i for i, a in enumerate(alvo) if a > 0 and not (codes == i).any()]
        if vazias:
            avisos.append(f"{nome}: categorias sem operações para o alvo (índices {vazias})")

    op_pj = np.flatnonzero(pessoa_op == "PJ")

    def montar(sigma):
        z_op = np.where(pessoa_op == "PJ", sigma, 0.9) * z_cli[op_cli]
        w = _rake(np.exp(z_op) * ruido_op, dims)
        if len(op_pj) == 0:
            return w, TOP20_ALVO
        s = np.bincount(op_cli[op_pj], weights=w[op_pj], minlength=n_cli)
        return w, float(np.sort(s)[-20:].sum() / s.sum())

    alvo_top = TOP20_ALVO + rng.uniform(-0.02, 0.02)
    lo, hi = 0.0, 4.0
    melhor = None
    for _ in range(14):
        sig = (lo + hi) / 2
        w, top = montar(sig)
        if melhor is None or abs(top - alvo_top) < abs(melhor[2] - alvo_top):
            melhor = (sig, w, top)
        if abs(top - alvo_top) < 0.002:
            break
        lo, hi = (sig, hi) if top < alvo_top else (lo, sig)
    _, w, top = melhor
    if not (TOP20_MIN <= top <= TOP20_MAX):
        avisos.append(f"top-20 PJ fora de [5%, 15%]: {top:.3f}")
    saldo = np.maximum(np.round(w, 2), 1.0)

    # ---- atraso, estágio, provisão -----------------------------------------------------
    rt = rating[op_cli]
    p_at = np.array([tb.P_ATRASO[r] for r in rt])
    p_90 = np.array([tb.P_ATRASO_90[r] for r in rt])
    u1, u2, u3 = rng.random(N), rng.random(N), rng.random(N)
    atraso = np.zeros(N, dtype=int)
    em_atraso = u1 < p_at
    longo = em_atraso & (u2 < p_90)
    atraso[em_atraso] = rng.integers(1, 91, size=int(em_atraso.sum()))
    atraso[longo] = rng.integers(91, 721, size=int(longo.sum()))
    estagio = np.ones(N, dtype=int)
    estagio[(atraso > 30) | np.isin(rt, ["E", "F", "G"]) | ((rt == "D") & (u3 < 0.5)) | ((rt == "C") & (u3 < 0.1))] = 2
    estagio[(atraso > 90) | (rt == "H")] = 3
    piso = np.array([tb.PISO_PROVISAO[r] for r in rt])
    base = np.array([tb.BASE_ESTAGIO[e] for e in estagio])
    pct, aviso = _provisionar(saldo, piso, base, perfil.provisao_total)
    if aviso:
        avisos.append(aviso)
    provisao = np.minimum(np.round(saldo * pct, 2), saldo)

    # ---- demais campos ------------------------------------------------------------------
    info = tb.MODALIDADES
    prod = mod_info["descricao"]
    lim_min = np.array([info[m]["taxa"][0] for m in modalidade])
    lim_max = np.array([info[m]["taxa"][1] for m in modalidade])
    idx_rt = np.array([RATINGS.index(r) for r in rt])
    taxa = (lim_min + taxa_u * (lim_max - lim_min)) * (1 + 0.04 * idx_rt)
    rotativo = np.array([info[m]["rotativo"] for m in modalidade])
    limite = np.where(rotativo, np.round(saldo * rng.uniform(0.2, 1.0, N), 2), 0.0)
    elapsed = np.array([rng.integers(10, ELAPSED_MAX[f] + 1) for f in faixa])
    com_g = garantia != "SEM_GARANTIA"
    mult = np.array([rng.uniform(*tb.VALOR_GARANTIA[g]) if g in tb.VALOR_GARANTIA else 0.0 for g in garantia])
    pd_int = np.minimum(np.array([tb.PD_RATING[r] for r in rt]) * np.exp(0.3 * rng.standard_normal(N)), 1.0)
    lgd = np.clip(np.array([tb.LGD_GARANTIA[g] for g in garantia]) + rng.uniform(-0.1, 0.1, N), 0.05, 0.95)
    tem_pd, tem_lgd = rng.random(N) < 0.7, rng.random(N) < 0.7

    # grupos econômicos (~10% dos clientes PJ, grupos de 2 a 8)
    grupo = np.array([f"CLI{i + 1:07d}" for i in range(n_cli)], dtype=object)
    pj_idx = rng.permutation(np.flatnonzero(eh_pj_cli))
    alvo_grp, usados, g = int(round(0.10 * ncj)), 0, 0
    while usados + 2 <= alvo_grp:
        tam = int(min(rng.integers(2, 9), alvo_grp - usados)) if alvo_grp - usados >= 2 else 0
        if tam < 2:
            break
        g += 1
        grupo[pj_idx[usados:usados + tam]] = f"GE{g:05d}"
        usados += tam

    cnpj = np.full(n_cli, "", dtype=object)
    ticker = np.full(n_cli, "", dtype=object)
    if ncj:
        cnpj[ncf:] = [f"{x:08d}" for x in rng.choice(90_000_000, size=ncj, replace=False) + 10_000_000]
        c = 0
        for i in range(ncf, n_cli):
            if rng.random() < {"GRANDE": 0.15, "MEDIA": 0.03}.get(porte[i], 0.0):
                a, b, d = c // 676, (c // 26) % 26, c % 26
                ticker[i] = "Z" + "".join(chr(65 + x) for x in (a, b, d)) + "3"
                c += 1

    def dt(delta):
        return db + pd.to_timedelta(delta, unit="D")

    df = pd.DataFrame({
        "id_operacao": "", "id_cliente": [f"CLI{i + 1:07d}" for i in op_cli],
        "id_grupo_economico": grupo[op_cli], "tipo_pessoa": pessoa_op,
        "cnpj_raiz": np.where(eh_pj_cli[op_cli], cnpj[op_cli], None),
        "ticker": np.where(ticker[op_cli] != "", ticker[op_cli], None),
        "cnae": np.where(eh_pj_cli[op_cli], cnae[op_cli], None), "porte": porte[op_cli], "uf": uf[op_cli],
        "modalidade_bcb": modalidade, "produto": prod.reindex(modalidade).values,
        "data_concessao": dt(-elapsed), "data_vencimento": dt(dias_res),
        "saldo_devedor": saldo, "limite_disponivel": limite, "taxa_aa": np.round(taxa, 6),
        "indexador": indexador, "tipo_amortizacao": amort, "rating_interno": rt,
        "pd_interna": np.where(tem_pd, np.round(pd_int, 6), np.nan), "dias_atraso": atraso,
        "estagio_4966": estagio, "provisao": provisao, "tipo_garantia": garantia,
        "valor_garantia": np.where(com_g, np.round(saldo * mult, 2), 0.0),
        "data_avaliacao_garantia": dt(-rng.integers(0, 701, N)).where(com_g, pd.NaT),
        "lgd_interna": np.where(tem_lgd, np.round(lgd, 4), np.nan),
        "moeda": [info[m].get("moeda", "BRL") for m in modalidade],
    })
    df = df.iloc[rng.permutation(N)].reset_index(drop=True)
    df["id_operacao"] = [f"OP{i + 1:08d}" for i in range(N)]
    df = df[layout.nomes()]
    df.attrs["avisos"] = avisos
    df.attrs["top20_pj"] = top
    return df
