"""Gerador de base hipotética que reproduz as marginais de um PerfilBanco.

Método: (1) sorteia clientes e operações com atributos coerentes entre si;
(2) ajusta o saldo de cada operação por raking (IPF) até que todas as aberturas
do perfil sejam reproduzidas; (3) a concentração entra no próprio raking: cada um dos 100 maiores
tomadores (PJ) tem participação-alvo, tirada de uma curva que passa por top-10/20/50/100;
(4) deriva atraso e estágio do nível de risco histórico do perfil (o estágio segue a distribuição do config ou do
perfil, quando houver) e a provisão, calibrada ao total do perfil e respeitando os pisos da Res. BCB 352;
(5) o rating_interno sai na escala do PRISMO; o AA–H do perfil é só leitura histórica e não vai para a base.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from prismo.base import escala_rating, layout, provisao_regulatoria
from prismo.base import _tabelas_gerador as tb
from prismo.base.perfil import (CAMPOS_CONCENTRACAO, FAIXAS_PRAZO, RATINGS, PerfilBanco,
                                 concentracao_segmento, secao_cnae)
from prismo.config import RodadaConfig

TICKET_PORTE = {"MEI": 1.0, "ME": 3.0, "EPP": 8.0, "MEDIA": 25.0, "GRANDE": 60.0}
RAZAO_TICKET_PJ_PF = 6.0
ELAPSED_MAX = {"ate_90d": 180, "91d_1a": 700, "1a_3a": 1400, "3a_5a": 1800, "acima_5a": 3000}
N_MAIORES = 100
TOL_CONCENTRACAO = 2.0     # pontos percentuais
TOL_ESTAGIO = 0.01         # fração do saldo total
TOL_TOP10 = 1.0            # pontos percentuais: fora disso, o saldo é redistribuído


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
        return pct(0.0), "provisao_total do perfil abaixo do piso da Res. BCB 352: usado o piso"
    lo, hi = 0.0, 1e4
    for _ in range(80):
        k = (lo + hi) / 2
        if (saldo * pct(k)).sum() < alvo:
            lo = k
        else:
            hi = k
    return pct((lo + hi) / 2), None


def alvos_concentracao(perfil: PerfilBanco, config: RodadaConfig) -> tuple[dict[str, float], dict[str, str]]:
    """Por campo: config > perfil > default do segmento. Devolve (valores em %, origem)."""
    padrao = concentracao_segmento(perfil.segmento)
    valores, origem = {}, {}
    for c in CAMPOS_CONCENTRACAO:
        for nome, v in (("config", getattr(config.concentracao, c)), ("perfil", getattr(perfil, c)),
                        ("default do segmento", padrao[c])):
            if v is not None:
                valores[c], origem[c] = float(v), nome
                break
    return valores, origem


def _curva_maiores(conc: dict[str, float], s_pj: float) -> tuple[np.ndarray, list[str]]:
    """Participação (fração da carteira total) dos 100 maiores tomadores, em ordem decrescente.
    Os tomadores do topo são PJ; o top-20 PJ é convertido para fração do total."""
    avisos = []
    p10, p50, p100 = (conc[c] / 100 for c in ("pct_top10", "pct_top50", "pct_top100"))
    pedido = conc["pct_top20_pj"] / 100 * s_pj
    if not p10 <= p50 <= p100:
        avisos.append("concentração: exige top10 <= top50 <= top100; valores ajustados")
        p50 = max(p50, p10)
        p100 = max(p100, p50)
    # participação média por posição não pode crescer: 1-10 >= 11-20 >= 21-50
    lo, hi = p10 + (p50 - p10) / 4, min(2 * p10, p50 - 0.6 * (p100 - p50))
    p20 = float(np.clip(pedido, lo, max(lo, hi)))
    if s_pj > 0 and abs(p20 - pedido) / s_pj * 100 > TOL_CONCENTRACAO:
        avisos.append(f"concentração: top-20 PJ pedido ({conc['pct_top20_pj']:.3f}%) é incompatível com o top-10 e o "
                      f"top-50 totais dada a fração PJ de {s_pj:.3f}; alvo ajustado para {p20 / s_pj * 100:.3f}%")
    pos = np.array([0, 10, 20, 50, 100])
    acum = np.array([0.0, p10, p20, p50, p100])
    largura, media = np.diff(pos), np.diff(acum) / np.diff(pos)
    media = np.minimum.accumulate(media)
    fatias = []
    for i, (n, m) in enumerate(zip(largura, media)):
        # rampa linear dentro do bloco, sem ultrapassar o bloco anterior (preserva o total do bloco)
        ant = media[i - 1] if i else m * 1.6
        seg = media[i + 1] if i + 1 < len(media) else m * 0.6
        amp = max(min(ant - m, m - seg), 0.0) / 2
        fatias.append(m + amp * np.linspace(1, -1, n))
    return np.concatenate(fatias), avisos


def _por_saldo(shares: dict[str, float], pesos: np.ndarray) -> np.ndarray:
    """Um rótulo por item, de modo que o saldo (pesos, em ordem decrescente) de cada categoria fique proporcional à
    sua participação: cada item vai para a categoria com mais orçamento sobrando."""
    cats, p = _positivas(shares)
    resta = p * pesos.sum()
    out = []
    for w in pesos:
        k = int(np.argmax(resta))
        resta[k] -= w
        out.append(cats[k])
    return np.array(out, dtype=object)


def _top(saldo_cliente: np.ndarray, n: int) -> float:
    return float(np.sort(saldo_cliente)[::-1][:n].sum())


def _fixar_top10(w: np.ndarray, op_cli: np.ndarray, grupo_cli: np.ndarray, eh_pj_cli: np.ndarray, modalidade: np.ndarray,
                 alvo: float) -> np.ndarray:
    """Redistribui o saldo para que os 10 maiores grupos somem `alvo` (fração do total), sem mudar o total de cada modalidade. O topo
    são clientes PJ sem grupo, para que a medida por cliente e por grupo coincidam; os demais grupos ficam abaixo do 10º maior."""
    _, g = np.unique(grupo_cli[op_cli], return_inverse=True)
    mod = np.unique(modalidade.astype(str), return_inverse=True)[1]
    total_mod = np.bincount(mod, weights=w)
    tamanho = np.bincount(np.unique(grupo_cli, return_inverse=True)[1])
    so = eh_pj_cli & (tamanho[np.unique(grupo_cli, return_inverse=True)[1]] == 1)
    x = np.bincount(g, weights=w)
    candidatos = np.unique(g[so[op_cli]])
    if len(candidatos) < 10:
        return w
    topo = candidatos[np.argsort(-x[candidatos], kind="stable")[:10]]
    metas = alvo * w.sum() * np.linspace(1.2, 0.8, 10) / 10
    teto = 0.98 * metas[-1]
    resto = np.ones(len(x), dtype=bool)
    resto[topo] = False
    w = w.copy()
    for _ in range(1000):
        x = np.bincount(g, weights=w, minlength=len(resto))
        if x[resto].max() <= 1.001 * teto and np.allclose(x[topo], metas, rtol=1e-4):
            break
        f = np.where(resto, teto / np.maximum(x, teto), 1.0)
        f[topo] = metas / x[topo]
        w *= f[g]
        w *= (total_mod / np.bincount(mod, weights=w))[mod]
    return w


def _aplicar_piso(w: np.ndarray, piso: np.ndarray, modalidade: np.ndarray, grupo_op: np.ndarray) -> np.ndarray:
    """Leva ao piso as operações abaixo dele e tira a diferença das demais da mesma modalidade, na proporção da folga sobre o piso; o
    total de cada modalidade não muda. Os 10 maiores grupos só cedem saldo se as outras operações não bastarem."""
    topo = np.zeros(len(w), dtype=bool)
    g = np.unique(grupo_op, return_inverse=True)[1]
    topo[np.isin(g, np.argsort(-np.bincount(g, weights=w), kind="stable")[:10])] = True
    out = np.maximum(w, piso)
    for cod in np.unique(modalidade.astype(str)):
        m = modalidade == cod
        falta = out[m].sum() - w[m].sum()
        if falta <= 0:
            continue
        folga = np.where(m & ~topo, out - piso, 0.0)
        if folga.sum() < falta:
            folga = np.where(m, out - piso, 0.0)
        if folga.sum() < falta:
            raise ValueError(f"saldo da modalidade {cod} não comporta o piso por operação")
        out -= falta * folga / folga.sum()
    return out


def _atribuir_estagio(saldo, atraso, risco, alvo: dict[str, float], rng) -> tuple[np.ndarray, np.ndarray]:
    """Estágio pela ordem de risco até completar o saldo-alvo de cada um. Atraso > 90 obriga estágio 3; se isso
    passar do alvo, o atraso das operações menos arriscadas é trazido para 61-90 dias. O que fica no estágio 1 tem
    atraso de até 30 dias (Res. CMN 4.966, art. 38, § 7º)."""
    total = saldo.sum()
    folga = 0.2 * TOL_ESTAGIO * total
    estagio, atraso = np.ones(len(saldo), dtype=int), atraso.copy()
    ordem = np.argsort(-risco, kind="stable")
    usado = 0.0
    for i in ordem[atraso[ordem] > 90]:
        if usado + saldo[i] <= alvo["3"] * total + folga:
            estagio[i] = 3
            usado += saldo[i]
        else:
            atraso[i] = rng.integers(61, 91)
    for nivel in (3, 2):
        usado = saldo[estagio == nivel].sum()
        teto = alvo[str(nivel)] * total + folga
        for i in ordem:
            if usado >= alvo[str(nivel)] * total:
                break
            if estagio[i] == 1 and usado + saldo[i] <= teto:
                estagio[i] = nivel
                usado += saldo[i]
    longo = (estagio == 1) & (atraso > 30)
    atraso[longo] = rng.integers(1, 31, size=int(longo.sum()))
    return estagio, atraso


def gerar_base(perfil: PerfilBanco, config: RodadaConfig, piso_saldo: bool = False) -> pd.DataFrame:
    perfil = perfil.com_estagios_do_config(config)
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
    mod_info = layout.tabela_dominio("dominios/modalidades.csv").set_index("codigo")

    # ---- maiores tomadores: clientes PJ com atributos em proporção ao perfil ------------
    conc, origem_conc = alvos_concentracao(perfil, config)
    curva, av = _curva_maiores(conc, s_pj)
    avisos += av
    maiores = np.zeros(0, dtype=int)
    if ncj >= 2 * N_MAIORES:
        # em ordem de posição; cada abertura recebe saldo do topo na proporção do perfil
        maiores = ncf + rng.choice(ncj, size=N_MAIORES, replace=False)
        porte[maiores] = _por_saldo({k: v for k, v in perfil.porte.items() if k != "PF"}, curva)
        uf[maiores] = _por_saldo(perfil.uf, curva)
        rating[maiores] = _por_saldo(perfil.rating, curva)
        secoes_top = _por_saldo(perfil.cnae_secao, curva)
        cnae[maiores] = [f"{divs[s][rng.integers(len(divs[s]))]:02d}{rng.integers(0, 100000):05d}" for s in secoes_top]
    else:
        avisos.append(f"concentração não aplicada: só {ncj} clientes PJ (mínimo {2 * N_MAIORES})")
    pessoa_cli = np.where(eh_pj_cli, "PJ", "PF")

    # ---- operações ----------------------------------------------------------
    pessoa_op = pessoa_cli[op_cli]
    modalidade = np.empty(N, dtype=object)
    for pes in ("PF", "PJ"):
        m = pessoa_op == pes
        if m.any():
            sh = {k: v for k, v in perfil.modalidade.items() if mod_info.loc[k, "tipo_pessoa"] == pes}
            modalidade[m] = _amostrar(rng, sh, int(m.sum()))
    if len(maiores):
        sh = {k: v for k, v in perfil.modalidade.items() if mod_info.loc[k, "tipo_pessoa"] == "PJ"}
        for cliente, mod in zip(maiores, _por_saldo(sh, curva)):
            modalidade[op_cli == cliente] = mod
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

    # ---- raking (aberturas + concentração) ------------------------------------------------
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
    sec_cli = secao_cnae(pd.Series(cnae)).where(eh_pj_cli).values
    dims.append((np.array([mapa.get(v, -1) if eh_pj_cli[c] else -1 for v, c in zip(sec_cli[op_cli], op_cli)]),
                 np.array([alvos["cnae_secao"][c] for c in cats])))
    for (codes, alvo), nome in zip(dims, list(atrib) + ["cnae_secao"]):
        vazias = [i for i, a in enumerate(alvo) if a > 0 and not (codes == i).any()]
        if vazias:
            avisos.append(f"{nome}: categorias sem operações para o alvo (índices {vazias})")

    z_op = np.where(pessoa_op == "PJ", 1.0, 0.9) * z_cli[op_cli]
    w0 = np.exp(z_op) * ruido_op
    piso_mod = {}
    if piso_saldo:
        # p5 do saldo de cada modalidade na base sem o ajuste de concentração (só as aberturas do perfil), em centavos
        piso_mod = (np.ceil(pd.Series(_rake(w0, dims)).groupby(modalidade).quantile(0.05) * 100) / 100).to_dict()
    posicao = np.full(n_cli, -1)
    if len(maiores):
        posicao[maiores] = np.arange(N_MAIORES)
        no_topo = posicao[op_cli] >= 0
        codigos = np.where(no_topo, posicao[op_cli], N_MAIORES)
        total = perfil.saldo_total
        dims.append((codigos, np.append(curva * total, (1 - curva.sum()) * total)))
        w0 = np.where(no_topo, ruido_op, w0)
    w = _rake(w0, dims)
    if len(maiores):
        # ninguém fora do topo pode passar do 100º maior
        teto = 0.9 * curva[-1] * perfil.saldo_total
        for _ in range(8):
            por_cli = np.bincount(op_cli, weights=w, minlength=n_cli)
            excede = (posicao < 0) & (por_cli > teto)
            if not excede.any():
                break
            corte = np.where(excede, teto / np.maximum(por_cli, 1e-9), 1.0)
            w0 = w * corte[op_cli]
            w = _rake(w0, dims)

    # grupos econômicos (~10% dos clientes PJ, grupos de 2 a 8)
    rng_grupos = np.random.default_rng([config.semente, 1])
    grupo = np.array([f"CLI{i + 1:07d}" for i in range(n_cli)], dtype=object)
    pj_idx = rng_grupos.permutation(np.flatnonzero(eh_pj_cli))
    alvo_grp, usados, g = int(round(0.10 * ncj)), 0, 0
    while usados + 2 <= alvo_grp:
        tam = int(min(rng_grupos.integers(2, 9), alvo_grp - usados)) if alvo_grp - usados >= 2 else 0
        if tam < 2:
            break
        g += 1
        grupo[pj_idx[usados:usados + tam]] = f"GE{g:05d}"
        usados += tam

    # com poucos clientes PJ o raking não chega à concentração-alvo: redistribui o saldo entre operações
    alvo10 = conc["pct_top10"]
    medidos = [100 * _top(np.bincount(chave, weights=w), 10) / w.sum() for chave in (op_cli, np.unique(grupo[op_cli].astype(str), return_inverse=True)[1])]
    if any(abs(m - alvo10) > TOL_TOP10 for m in medidos):
        w = _fixar_top10(w, op_cli, grupo, eh_pj_cli, modalidade, alvo10 / 100)
    if piso_saldo:
        piso_op = pd.Series(modalidade).map(piso_mod).to_numpy(float)
        w = _aplicar_piso(w, piso_op, modalidade, grupo[op_cli].astype(str))
    saldo = np.maximum(np.round(w, 2), 1.0)
    if piso_saldo:
        saldo = np.maximum(saldo, piso_op)          # o arredondamento não fura o piso

    por_cli = np.bincount(op_cli, weights=saldo, minlength=n_cli)
    pj_saldo = por_cli[eh_pj_cli]
    medido = {"pct_top10": 100 * _top(por_cli, 10) / saldo.sum(), "pct_top50": 100 * _top(por_cli, 50) / saldo.sum(),
              "pct_top100": 100 * _top(por_cli, 100) / saldo.sum(),
              "pct_top20_pj": 100 * _top(pj_saldo, 20) / pj_saldo.sum() if ncj else 0.0}
    if len(maiores):
        for c in CAMPOS_CONCENTRACAO:
            if abs(medido[c] - conc[c]) > TOL_CONCENTRACAO:
                avisos.append(f"concentração {c}: {medido[c]:.3f}% contra alvo {conc[c]:.3f}% ({origem_conc[c]})")

    # ---- atraso, estágio, provisão -----------------------------------------------------
    rt = rating[op_cli]
    aah = escala_rating.aah_para_prismo()
    em_default = np.isin(rt, aah.index[aah.nivel == escala_rating.DEFAULT])  # E a H: atraso acima de 90 dias na 2.682
    p_at = np.array([tb.P_ATRASO[r] for r in rt])
    p_90 = np.array([tb.P_ATRASO_90[r] for r in rt])
    u1, u2, u3 = rng.random(N), rng.random(N), rng.random(N)
    atraso = np.zeros(N, dtype=int)
    em_atraso = u1 < p_at
    longo = em_atraso & (u2 < p_90)
    atraso[em_atraso] = rng.integers(1, 91, size=int(em_atraso.sum()))
    atraso[longo] = rng.integers(91, 721, size=int(longo.sum()))
    if perfil.estagio:
        risco = np.array([RATINGS.index(r) for r in rt]) + np.minimum(atraso, 360) / 30 + 3 * u3 + 100 * em_default
        estagio, atraso = _atribuir_estagio(saldo, atraso, risco, perfil.estagio, rng)
        for k, v in perfil.estagio.items():
            obtido = saldo[estagio == int(k)].sum() / saldo.sum()
            if abs(obtido - v) > TOL_ESTAGIO:
                avisos.append(f"estágio {k}: {obtido:.3f} do saldo contra alvo {v:.3f}")
    else:
        estagio = np.ones(N, dtype=int)
        estagio[(atraso > 30) | ((rt == "D") & (u3 < 0.5)) | ((rt == "C") & (u3 < 0.1))] = 2
        estagio[(atraso > 90) | em_default] = 3
    carteira = provisao_regulatoria.classificar_carteira(modalidade, garantia, db)
    piso = provisao_regulatoria.piso_provisao(carteira, atraso, estagio, modalidade, perfil.segmento)
    base = np.array([tb.BASE_ESTAGIO[e] for e in estagio])
    pct, aviso = _provisionar(saldo, piso, base, perfil.provisao_total)
    if aviso:
        avisos.append(aviso)
    provisao = np.minimum(np.ceil(np.round(saldo * pct * 100, 6)) / 100, saldo)  # arredonda para cima: nunca abaixo do piso

    # rating na escala do PRISMO: PD implícita do nível AA–H do cliente, com dispersão; estágio 3 = default. O estágio do
    # perfil é mais recente que o AA–H: cliente E–H que não cabe no estágio 3 fica no pior nível de adimplente
    pd_cli = aah.pd_implicita.reindex(rating).to_numpy() * np.exp(0.3 * rng.standard_normal(n_cli))
    nivel = np.where(estagio == 3, escala_rating.DEFAULT, escala_rating.nivel_da_pd(np.minimum(pd_cli, 1.0))[op_cli])
    pd_nivel = escala_rating.escala_prismo().set_index("nivel").pd_12m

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
    pd_int = pd_nivel.reindex(nivel).to_numpy()
    lgd = np.clip(np.array([tb.LGD_GARANTIA[g] for g in garantia]) + rng.uniform(-0.1, 0.1, N), 0.05, 0.95)
    tem_pd, tem_lgd = rng.random(N) < 0.7, rng.random(N) < 0.7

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
        "indexador": indexador, "tipo_amortizacao": amort, "rating_interno": nivel,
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
    df.attrs["saldo_aah"] = pd.Series(saldo).groupby(rt).sum().to_dict()
    df.attrs["segmento"] = perfil.segmento
    df.attrs["top20_pj"] = medido["pct_top20_pj"] / 100
    df.attrs["piso_saldo"] = piso_mod
    df.attrs["concentracao"] = medido
    df.attrs["concentracao_alvo"] = conc
    df.attrs["concentracao_origem"] = origem_conc
    return df


def gravar_base(df: pd.DataFrame, destino: str | Path) -> tuple[Path, Path]:
    """Grava a base e, ao lado, a escala_rating correspondente (escala do PRISMO)."""
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(destino, index=False, encoding="utf-8")
    escala = destino.with_name(f"{destino.stem}_escala_rating.csv")
    escala_rating.tabela_escala_prismo().to_csv(escala, index=False, encoding="utf-8", float_format="%.6f")
    return destino, escala
