"""Núcleo numérico (numba): perdas de um bloco de cenários, no modo condicional e no exato. Convenções:

- mês d = 0..H-1; o default do mês d usa o saldo do fim do mês anterior e o macro do mês d + 1 do cenário;
- LGD em reais: min(EAD, max(A·max(EAD - V·a, 0) + c·EAD, piso_FJ·EAD)); A, a e c por combinação de garantia e segmento, cenário e mês;
- os dois modos usam as mesmas PDs, hazards, LGDs, estágios e pisos; só muda a soma: esperança e variância, ou sorteio. No condicional,
  a perda granular fica em média + desvio x choque, com o choque da soma de perdas independentes no ponto de sela (Lugannani-Rice) ou da normal, e
  as maiores exposições e as operações de grupos com mais de uma operação (ix[:, 10] = 1) também são sorteadas: a aproximação só vale para a parte granular da carteira.
Saídas por cenário e horizonte: ver SAIDAS.
"""
from __future__ import annotations

import math

import numba as nb
import numpy as np

SAIDAS = ["default_media", "default_var", "economica_media", "economica_var", "contabil_media", "contabil_var", "migracao_media", "provisao", "baixas",
          "ead_default", "estoque_economica", "estoque_contabil", "min_perda", "min_folga_piso", "saldo_vivo", "saldo_estagio2", "estoque_baixas", "choque"]
N_S = len(SAIDAS)
OPC = dict(fastmath=True, cache=True, error_model="numpy")
RAIZ2 = math.sqrt(2.0)


@nb.njit(inline="always", **OPC)
def cdf(x):
    return 0.5 * math.erfc(-x / RAIZ2)


@nb.njit(inline="always", **OPC)
def ppf(p):
    """Inversa da normal (Acklam), erro relativo de 1e-9."""
    if p < 0.02425 or p > 0.97575:
        q = math.sqrt(-2 * math.log(p if p < 0.5 else 1 - p))
        x = ((((((-7.784894002430293e-03 * q - 3.223964580411365e-01) * q - 2.400758277161838e+00) * q - 2.549732539343734e+00) * q
              + 4.374664141464968e+00) * q + 2.938163982698783e+00)
             / ((((7.784695709041462e-03 * q + 3.224671290700398e-01) * q + 2.445134137142996e+00) * q + 3.754408661907416e+00) * q + 1.0))
        return x if p < 0.5 else -x
    q = p - 0.5
    r = q * q
    return ((((((-3.969683028665376e+01 * r + 2.209460984245205e+02) * r - 2.759285104469687e+02) * r + 1.383577518672690e+02) * r
              - 3.066479806614716e+01) * r + 2.506628277459239e+00) * q
            / (((((-5.447609879822406e+01 * r + 1.615858368580409e+02) * r - 1.556989798598866e+02) * r + 6.680131188771972e+01) * r
                - 1.328068155288572e+01) * r + 1.0))


@nb.njit(**OPC)
def _cumulantes(p, x, n, t):
    """(K, K', K'') em t da soma de n Bernoulli independentes de probabilidade p e tamanho x."""
    k = k1 = k2 = 0.0
    for i in range(n):
        u = math.exp(t * x[i]) - 1
        a = p[i] * (1 + u) / (1 + p[i] * u)
        k += math.log(1 + p[i] * u)
        k1 += a * x[i]
        k2 += a * (1 - a) * x[i] * x[i]
    return k, k1, k2


@nb.njit(**OPC)
def normal_da_sela(t, m, k, k1, k2):
    """Φ⁻¹(P(L <= K'(t))) pela fórmula de Lugannani-Rice; m = K'(0). Calculada na cauda mais curta, para não perder precisão."""
    r = math.copysign(math.sqrt(max(2 * (t * k1 - k), 0.0)), t)
    v = t * math.sqrt(k2)
    cauda = cdf(-abs(r)) + math.exp(-0.5 * r * r) / math.sqrt(2 * math.pi) * (1 / v - 1 / r) * (1 if t > 0 else -1)
    cauda = min(max(cauda, 1e-300), 1 - 1e-16)
    return -ppf(cauda) if t > 0 else ppf(cauda)


@nb.njit(**OPC)
def choque_sela(p, x, n, e):
    """Desvio padronizado (L - média)/desvio da soma de n perdas independentes no quantil Φ(e). Resolve a fórmula de Lugannani-Rice em t por Newton; perto da média, onde
    ela é uma razão 0/0, usa a expansão de Cornish-Fisher. A perda não passa de zero para baixo: com menos de um default esperado, o quantil baixo é a perda
    nula, em que a fórmula não tem solução. Altera x, que passa a unidades de desvio-padrão."""
    v = 0.0
    for i in range(n):
        v += p[i] * (1 - p[i]) * x[i] * x[i]
    if v <= 0:
        return e
    s, m, c3, xm = 1 / math.sqrt(v), 0.0, 0.0, 0.0
    for i in range(n):
        x[i] *= s
        m += p[i] * x[i]
        xm = max(xm, x[i])
        c3 += p[i] * (1 - p[i]) * (1 - 2 * p[i]) * x[i] ** 3
    y = e + (e * e - 1) * c3 / 6                              # Cornish-Fisher
    if y * (e - c3 / 6) <= 0:                                 # e = c3/6 na média: com assimetria forte a expansão não é monótona e troca o lado da raiz
        y = e - c3 / 6
    if abs(y) < 0.05:
        return y
    lim = 500 / xm                                            # exp(t·x) sem estouro
    t = y / (1 + max(c3 * y, -0.5) / 2)
    for _ in range(12):
        t = min(max(t, -lim), lim)
        k, k1, k2 = _cumulantes(p, x, n, t)
        if k2 < 1e-10:
            return max(k1 - m, -m)
        z = normal_da_sela(t, m, k, k1, k2)
        d = e - z
        if abs(d) < 3e-3:
            return max(k1 - m + d * math.sqrt(k2), -m)
        novo = t + min(max(d / math.sqrt(k2), -1.0), 1.0)
        t = novo if novo * y > 0 else t / 2                    # a raiz fica do lado de y
    return max(y, -m)


@nb.njit(**OPC)
def matrizes(C, m, z, Q):
    """Q[g]: matriz de migração do ano dado que não houve default. C: limiares 20 x 19; m[g]: variação macro do probit; z[g] = (√ρ·Z, 1/√(1-ρ))."""
    K = C.shape[0]
    for g in range(len(m)):
        for k in range(K):
            ant = 1.0
            for j in range(K - 1):
                x = cdf((C[k, j] + m[g] - z[g, 0]) * z[g, 1])
                x = min(x, ant)
                Q[g, k, j] = ant - x
                ant = x
            Q[g, k, K - 1] = ant


@nb.njit(**OPC)
def _sortear_nivel(L, u):
    ac = 0.0
    for j in range(len(L)):
        ac += L[j]
        if u < ac:
            return j
    return len(L) - 1


@nb.njit(**OPC)
def _defaults_dos_grupos(ordem, ini, ent, pcond, viva, B, d0, gama, preserva, mes):
    """Mês do default no ano (-1 = sem default) das operações de grupos com mais de uma operação. `ordem`: operações por grupo e, dentro dele, por entidade de
    arrasto `ent`. Com `preserva`, a entidade tem uma latente e a PD média das suas operações (peso: saldo); sem, cada operação tem a sua e o primeiro default
    leva a entidade inteira."""
    ra, rb = math.sqrt(gama), math.sqrt(1 - gama)
    for r in range(len(ini) - 1):
        G = np.random.standard_normal()
        i0, fim = ini[r], ini[r + 1]
        while i0 < fim:
            i1 = i0
            sw = sp = 0.0
            while i1 < fim and ent[ordem[i1]] == ent[ordem[i0]]:
                i = ordem[i1]
                mes[i] = -1
                if viva[i] > 0 and B[i, d0] > 0:
                    sw += B[i, d0]
                    sp += B[i, d0] * pcond[i]
                i1 += 1
            if sw > 0:
                primeiro = 99
                if preserva:
                    v, p = cdf(ra * G + rb * np.random.standard_normal()), sp / sw
                    if v < p:
                        primeiro = min(int(12 * math.log(1 - v) / math.log(1 - p)), 11)
                else:
                    for k in range(i0, i1):
                        i = ordem[k]
                        if viva[i] > 0 and B[i, d0] > 0:
                            v, p = cdf(ra * G + rb * np.random.standard_normal()), pcond[i]
                            if v < p:
                                primeiro = min(primeiro, int(12 * math.log(1 - v) / math.log(1 - p)), 11)
                if primeiro < 99:
                    for k in range(i0, i1):
                        i = ordem[k]
                        if viva[i] > 0 and B[i, d0] > 0:
                            mes[i] = primeiro
            i0 = i1


@nb.njit(inline="always", **OPC)
def _provisao(i, pd_celula, fator, delta, delta2, cap, vida, base, piso, estagio):
    if estagio[i] == 3:
        return 0.0
    p = min(fator[i] * pd_celula, cap)
    q = p / (1 - p) * delta[i]
    lq = math.log(1 - min(q / (1 + q), cap))
    v = max((1 - math.exp(lq * vida[i, 0])) * base[i], piso[i, 0])
    if estagio[i] == 2:
        s = lq * vida[i, 1]                                   # log da sobrevivência na vida
        if delta2[i] != delta[i]:                             # estrutura a termo: outra intensidade depois do 1º ano
            q = p / (1 - p) * delta2[i]
            s = lq * vida[i, 0] + math.log(1 - min(q / (1 + q), cap)) * (vida[i, 1] - vida[i, 0])
        v = max((1 - math.exp(s)) * base[i], piso[i, 1], v)
    return v


@nb.njit(parallel=True, **OPC)
def provisao_partida(pd_ini, g, fator, delta, delta2, cap, vida, base, piso, estagio, out):
    """Provisão do modelo na partida por cenário, estágios 1 e 2. base = LGD x EAD; piso em R$ (estágio 1, estágio 2)."""
    for s in nb.prange(len(pd_ini)):
        t = 0.0
        for i in range(len(g)):
            t += _provisao(i, pd_ini[s, g[i]], fator, delta, delta2, cap, vida, base, piso, estagio)
        out[s] = t


@nb.njit(**OPC)
def provisao_operacao(pd_ini, g, fator, delta, delta2, cap, vida, base, piso, estagio, out):
    """A mesma provisão, por operação, num só cenário (pd_ini: PD anual da célula de cada grupo)."""
    for i in range(len(g)):
        out[i] = _provisao(i, pd_ini[g[i]], fator, delta, delta2, cap, vida, base, piso, estagio)


@nb.njit(parallel=True, **OPC)
def rodar(op, ix, B, vida, preco, piso_def, pi_g, C, par, constante, exato, semente0, pd_ano, pd_fim, macro_m, sqZ, Z, A, a, an, c, w, piso_fj, lgd0,
          fj_grade, df, saida, pd_pool_saida, ordem, ini_g, ent, gama, preserva, pd_ini, normal, sela, contrib, lgd3):
    """op: n x 20 (float64; 13 = odds do δ depois do 1º ano, 14 = LGD interna ou -1, 15 = Frye-Jacobs nela, 16 = reforço de CCF do estágio 2 na partida,
    17 = piso por idade no estágio 3, 18 = LGD base na data-base, 19 = CCF das reposições); lgd3: n x anos, LGD interna do estágio 3 por horizonte ou -1. op[:13] e ix: n x 13 (int64), montados em simulacao.simular. pd_*: S x G x anos; Z: S x F x anos; A..w: S x K x H; piso_fj: S x anos x 2 x grade; pd_ini: S x G, PD anual da célula na partida;
    normal: S, o choque idiossincrático da parte granular; sela: distribui a perda de default dela pelo ponto de sela, em vez da normal.
    contrib: S x n x 4, ou vazio: perda no horizonte final por operação (econômica e contábil da operação e econômica e contábil das suas reposições). Na parte granular é a
    média condicional mais a parcela do choque proporcional à variância, E[L_i | L, fatores] de primeira ordem; a soma das operações é a perda do cenário."""
    quer = contrib.shape[0] > 0
    n, S, anos, H, G, K = len(op), len(pd_ano), pd_ano.shape[2], df.shape[1], pd_ano.shape[1], C.shape[0]
    cap, razao2, queda, kappa, w2, cmax, meses_baixa, limiar = par
    P = pd_pool_saida.shape[1]
    ng = fj_grade
    R = 1                                                    # pools de reposição: operações com a mesma PD de concessão
    for i in range(n):
        R = max(R, ix[i, 13] + 1)
    peso_pool, peso_repo = np.zeros(P), np.zeros(R)
    for i in range(n):
        if ix[i, 5] < 3:
            peso_pool[ix[i, 4]] += op[i, 0]
            peso_repo[ix[i, 13]] += op[i, 0]
    pos_gran, ng_ = np.full(n, -1), 0
    for i in range(n):
        if not exato and ix[i, 5] < 3 and ix[i, 10] == 0:
            pos_gran[i] = ng_
            ng_ += 1
    for s in nb.prange(S):
        np.random.seed(semente0 + s)
        Q, D, D2 = np.zeros((G, K, K)), np.zeros((G, K, K)), np.zeros((K, K))
        for g in range(G):
            for k in range(K):
                D[g, k, k] = 1.0
        viva, T1, T2 = np.ones(n), np.zeros(n), np.zeros(n)
        C1, C2 = np.zeros((n, anos)), np.zeros((n, anos))
        VT, VC = np.zeros(anos), np.zeros(anos)              # variância das reposições
        tam = ng_ * (anos + 1) if sela else 0                 # parte granular: bloco 0 = originais; bloco y + 1 = reposições do ano y
        ps, ls, pt, xt = np.zeros(tam), np.zeros(tam), np.zeros(tam), np.zeros(tam)
        f2 = np.zeros(n)
        nivel = ix[:, 3].copy()
        mes = np.full(n, -1)
        pcond, pfim, pool, poolf, repo = np.zeros(n), np.zeros(n), np.zeros(P), np.zeros(R), np.zeros(R)
        dg, zg = np.zeros((G, 2)), np.zeros((G, 2))
        f2n, dpi = np.zeros(G), np.zeros((G, K))
        nc = n if quer else 0
        cm, cv = np.zeros((nc, 4)), np.zeros((nc, 4))         # média e variância por operação, na ordem de contrib
        o = saida[s]
        o[:, 12], o[:, 13] = 1e300, 1e300
        for i in range(n):
            f2[i] = 1.0 if ix[i, 5] == 2 else 0.0
        ac_def, ac_ead = 0.0, 0.0
        # estoque em estágio 3: default na data-base
        for i in range(n):
            if ix[i, 5] < 3:
                continue
            kk, E = ix[i, 2], op[i, 0]
            x = min(E, max(A[s, kk, 0] * max(E - op[i, 2] * a[s, kk, 0], 0.0) + c[s, kk, 0] * E, 0.0))
            for h in range(anos):
                id_ = ix[i, 6] + 12 * (h + 1)
                interna = lgd3[i, h] >= 0
                xh = x
                if interna:                                   # curva interna (ou BEEL), piorada pela garantia e por Frye-Jacobs no cenário
                    L, d, pes = lgd3[i, h], 12 * h + 11, ix[i, 8]
                    lh = L
                    if ix[i, 9] == 1 and E > 0:
                        gs = A[s, kk, d] * max(E - op[i, 2] * a[s, kk, d], 0.0) / E + c[s, kk, d]
                        lh = L + max(gs - op[i, 18], 0.0)
                    u = min(L, 1.0) * (ng - 1)
                    b = min(int(u), ng - 2)
                    lh = min(1.0, max(lh, piso_fj[s, h, pes, b] + (u - b) * (piso_fj[s, h, pes, b + 1] - piso_fj[s, h, pes, b])))
                    xh = lh * E
                o[h, 10] += xh
                if interna:
                    y = xh if op[i, 17] == 0 or id_ >= w[s, kk, 0] else max(xh, piso_def[ix[i, 1], min(id_, piso_def.shape[1] - 1)] * E)
                elif ix[i, 12] == 1:                          # problemático não inadimplido: o piso não avança como o do inadimplido
                    y = max(x, op[i, 12] * E)
                else:
                    y = x if id_ >= w[s, kk, 0] else max(x, piso_def[ix[i, 1], min(id_, piso_def.shape[1] - 1)] * E)
                o[h, 11] += max(y - op[i, 3], 0.0)
                if quer and h == anos - 1:
                    cm[i, 0], cm[i, 1] = xh - op[i, 3], max(y - op[i, 3], 0.0)
                if id_ >= w[s, kk, 0] or id_ >= meses_baixa:
                    o[h, 16] += y
        for y in range(anos):
            # PD condicional do ano e PD de 12 meses no fim do ano
            pool[:], poolf[:], repo[:] = 0.0, 0.0, 0.0
            for i in range(n):
                if ix[i, 5] == 3:
                    continue
                g = ix[i, 0]
                p = min(op[i, 4] * pd_ano[s, g, y], cap)
                q = p / (1 - p) * (op[i, 5] if y == 0 else op[i, 13])
                p = min(q / (1 + q), cap)
                pfim[i] = p                                   # guardado para a razão de PD do CCF
                pc = cdf((ppf(max(p, 1e-9)) - op[i, 6] * Z[s, ix[i, 7], y]) * op[i, 7])
                pcond[i] = pc
                j = ix[i, 4]
                pool[j] += op[i, 0] * pc
                if y > 0 and op[i, 13] != op[i, 5]:           # a concessão nova não herda a intensidade da carteira envelhecida
                    q = min(op[i, 4] * pd_ano[s, g, y], cap)
                    q = q / (1 - q) * op[i, 5]
                    pc = cdf((ppf(max(min(q / (1 + q), cap), 1e-9)) - op[i, 6] * Z[s, ix[i, 7], y]) * op[i, 7])
                repo[ix[i, 13]] += op[i, 0] * pc
            for j in range(P):
                if peso_pool[j] > 0:
                    pool[j] /= peso_pool[j]
                pd_pool_saida[s, j, y] = pool[j]
            for j in range(R):
                if peso_repo[j] > 0:
                    repo[j] /= peso_repo[j]
            # migração do ano
            for g in range(G):
                zg[g, 0], zg[g, 1] = sqZ[g, 0] * Z[s, int(sqZ[g, 2]), y], sqZ[g, 1]
            matrizes(C, macro_m[s, :, y], zg, Q)
            for g in range(G):
                if not exato:
                    for k in range(K):
                        for j in range(K):
                            D2[k, j] = 0.0
                        for l in range(K):
                            v = D[g, k, l]
                            if v > 0.0:
                                for j in range(K):
                                    D2[k, j] += v * Q[g, l, j]
                    D[g] = D2
                f2n[g] = 0.0
                for j in range(K):
                    dpi[g, j] = -pi_g[g, j]
                for k in range(K):
                    for j in range(K):
                        v = pi_g[g, k] * Q[g, k, j]
                        dpi[g, j] += v
                        if j - k >= queda:
                            f2n[g] += v
            M = 12 * (y + 1)
            # primeiro a PD de fim de ano das reposições
            for i in range(n):
                if ix[i, 5] == 3:
                    continue
                p = min(op[i, 4] * pd_fim[s, ix[i, 0], y], cap)
                q = p / (1 - p) * op[i, 5]
                poolf[ix[i, 13]] += op[i, 0] * min(q / (1 + q), cap)
            for j in range(R):
                if peso_repo[j] > 0:
                    poolf[j] /= peso_repo[j]
            _defaults_dos_grupos(ordem, ini_g, ent, pcond, viva, B, 12 * y, gama, preserva, mes)
            for i in range(n):
                if ix[i, 5] == 3:
                    continue
                sorteia = exato or ix[i, 10] == 1             # grande exposição: sorteada também no modo condicional
                g, cart, kk, k0, j, pes = ix[i, 0], ix[i, 1], ix[i, 2], ix[i, 3], ix[i, 13], ix[i, 8]
                B0, V, lim = op[i, 0], op[i, 2], op[i, 1]
                pd0 = min(op[i, 4] * pd_ini[s, g], cap)       # PD da operação na partida, referência do estágio 2 e do CCF
                pd0f = pd0 / (1 - pd0) * op[i, 13]             # a mesma, na intensidade do fim do ano (estrutura a termo)
                pd0f = min(pd0f / (1 + pd0f), cap)
                pd0 = pd0 / (1 - pd0) * (op[i, 5] if y == 0 else op[i, 13])
                pd0 = min(pd0 / (1 + pd0), cap)
                li = op[i, 14]
                cc = 0.0
                if lim > 0:
                    r = pfim[i] / pd0
                    r = r ** (-kappa) if r > 1 else 1.0
                    cc = op[i, 9] + max(cmax - op[i, 9], 0.0) * (1 - (1 - w2 * f2[i] * op[i, 16]) * r)
                # piso de Frye-Jacobs do ano: LGD base da operação levada à PD do cenário
                fl = 0.0
                if (li < 0 and ix[i, 9] == 1) or (li >= 0 and op[i, 15] == 1):
                    u = lgd0[i, y] * (ng - 1)
                    b = min(int(u), ng - 2)
                    fl = piso_fj[s, y, pes, b] + (u - b) * (piso_fj[s, y, pes, b + 1] - piso_fj[s, y, pes, b])
                pc, pn = pcond[i], repo[j]
                hz = 1 - (1 - pc) ** (1.0 / 12.0)
                hn = 1 - (1 - pn) ** (1.0 / 12.0)
                Sv, Sn = viva[i], 1.0
                md, mn = -1, -1
                if sorteia:
                    if ix[i, 11] == 1:
                        md = mes[i]                           # sorteado com o grupo econômico
                    elif Sv > 0:
                        u = np.random.random()
                        if u < pc:
                            md = min(int(math.log(1 - u) / math.log(1 - hz)), 11)
                    if constante:
                        u = np.random.random()
                        if u < pn:
                            mn = min(int(math.log(1 - u) / math.log(1 - hn)), 11)
                n1, n2, qs, qr = 0.0, 0.0, 0.0, 0.0
                for m in range(12):
                    d = 12 * y + m
                    bd = B[i, d]
                    q = 0.0
                    if bd > 0:
                        if sorteia:
                            q = 1.0 if (md == m and Sv > 0) else 0.0
                        else:
                            q = Sv * hz
                        if q > 0:
                            E = bd + cc * lim
                            x = min(E, max(A[s, kk, d] * max(E - V * a[s, kk, d], 0.0) + c[s, kk, d] * E, fl * E)) if li < 0 else min(E, max(li, fl) * E)
                            ld = x * df[s, d]
                            o[y, 12] = min(o[y, 12], x)
                            T1[i] += q * ld
                            qs += q
                            T2[i] += q * ld * ld
                            ac_def += q * ld
                            ac_ead += q * E
                            for h in range(y, anos):
                                id_ = 12 * (h + 1) - d - 1
                                z = x
                                if id_ < w[s, kk, d]:
                                    z = max(x, piso_def[cart, id_] * E)
                                C1[i, h] += q * z
                                C2[i, h] += q * z * z
                                if id_ >= w[s, kk, d] or id_ >= meses_baixa:
                                    o[h, 8] += q * z
                    if constante:
                        qn = (1.0 if mn == m else 0.0) if sorteia else Sn * hn
                        Sb = Sv * bd
                        N = B0 - Sb
                        if qn > 0 and N > 0:
                            ex = 1 + op[i, 19] * lim / B0
                            x = min(ex, max(A[s, kk, d] * max(ex - V / B0 * an[s, kk, d], 0.0) + c[s, kk, d] * ex, fl * ex)) if li < 0 else min(ex, max(li, fl) * ex)
                            N2 = B0 * B0 - 2 * B0 * Sb + Sb * bd          # E[N²]
                            ld = x * df[s, d]
                            n1 += qn * N * ld
                            qr += qn
                            n2 += qn * N2 * ld * ld
                            ac_ead += qn * N * ex
                            for h in range(y, anos):
                                id_ = 12 * (h + 1) - d - 1
                                z = x
                                if id_ < w[s, kk, d]:
                                    z = max(x, piso_def[cart, id_] * ex)
                                o[h, 4] += qn * N * z
                                if not sorteia:
                                    VC[h] += qn * N2 * z * z - (qn * N * z) ** 2
                                if quer and h == anos - 1:
                                    cm[i, 3] += qn * N * z
                                    if not sorteia:
                                        cv[i, 3] += qn * N2 * z * z - (qn * N * z) ** 2
                                if id_ >= w[s, kk, d] or id_ >= meses_baixa:
                                    o[h, 8] += qn * N * z
                        Sn -= qn
                    Sv -= q
                viva[i] = Sv
                if sela and pos_gran[i] >= 0:
                    b = pos_gran[i]
                    ps[b] += qs
                    ls[b] = T1[i]
                    b += ng_ * (y + 1)
                    ps[b], ls[b] = qr, n1
                ac_def += n1
                if quer:
                    cm[i, 2] += n1
                    if not sorteia:
                        cv[i, 2] += n2 - n1 * n1
                for h in range(y, anos):
                    if not sorteia:
                        VT[h] += n2 - n1 * n1
                    o[h, 2] += n1
                # fim do ano: estágio, provisão e valor dos sobreviventes
                d, be = M - 1, B[i, M]
                Aa, ca = A[s, kk, d], c[s, kk, d]
                g1 = g2 = p1 = p2 = 0.0
                if sorteia and Sv > 0:
                    nivel[i] = _sortear_nivel(Q[g, nivel[i]], np.random.random())
                p = min(op[i, 4] * pd_fim[s, g, y], cap)
                q = p / (1 - p) * op[i, 13]
                p = min(q / (1 + q), cap)
                if limiar > 0:                                # regra_sicr do banco: PD lifetime remanescente contra a da partida
                    T = vida[i, y + 1, 1]
                    r = (1 - (1 - p) ** T) / (1 - (1 - pd0f) ** T) if T > 0 else p / pd0f
                    f2[i] = 1.0 if ix[i, 5] == 2 or r >= limiar else 0.0
                elif ix[i, 5] == 2 or p >= razao2 * pd0f:
                    f2[i] = 1.0
                elif sorteia:
                    f2[i] = 1.0 if nivel[i] - k0 >= queda else 0.0
                else:
                    v = 0.0
                    for l in range(k0 + queda, K):
                        v += D[g, k0, l]
                    f2[i] = min(v, 1.0)
                if be > 0 and Sv > 0:
                    r = p / pd0f
                    r = r ** (-kappa) if (lim > 0 and r > 1) else 1.0
                    e1 = be + (op[i, 9] + max(cmax - op[i, 9], 0.0) * (1 - r)) * lim
                    e2 = be + (op[i, 9] + max(cmax - op[i, 9], 0.0) * (1 - (1 - w2 * op[i, 16]) * r)) * lim
                    l1 = min(1.0, max(Aa * max(1 - V / e1 * a[s, kk, d], 0.0) + ca, fl))
                    l2 = min(1.0, max(Aa * max(1 - V / e2 * a[s, kk, d], 0.0) + ca, fl))
                    if li >= 0:
                        l1 = l2 = min(1.0, max(li, fl))
                    v1 = max((1 - (1 - p) ** vida[i, y + 1, 0]) * l1 * e1, op[i, 10] * be)
                    v2 = max((1 - (1 - p) ** vida[i, y + 1, 1]) * l2 * e2, op[i, 11] * be, v1)
                    o[y, 13] = min(o[y, 13], v1 - op[i, 10] * be, v2 - op[i, 11] * be)
                    p1 = Sv * ((1 - f2[i]) * v1 + f2[i] * v2)
                    p2 = Sv * ((1 - f2[i]) * v1 * v1 + f2[i] * v2 * v2)
                    o[y, 14] += Sv * be
                    o[y, 15] += Sv * be * f2[i]
                    desc = df[s, d]
                    if sorteia:
                        g1 = (preco[i, y + 1, k0] - preco[i, y + 1, nivel[i]]) * desc
                    else:
                        for l in range(K):
                            x = (preco[i, y + 1, k0] - preco[i, y + 1, l]) * desc
                            g1 += D[g, k0, l] * x
                            g2 += D[g, k0, l] * x * x
                        g1, g2 = Sv * g1, Sv * g2
                o[y, 0] += T1[i]
                o[y, 2] += T1[i] + g1
                o[y, 6] += g1
                o[y, 7] += p1
                o[y, 4] += C1[i, y] + p1
                if not sorteia:
                    o[y, 1] += T2[i] - T1[i] ** 2
                    o[y, 3] += T2[i] + g2 - (T1[i] + g1) ** 2
                    o[y, 5] += C2[i, y] + p2 - (C1[i, y] + p1) ** 2
                if quer and y == anos - 1:
                    cm[i, 0], cm[i, 1] = T1[i] + g1, C1[i, y] + p1
                    if not sorteia:
                        cv[i, 0], cv[i, 1] = T2[i] + g2 - (T1[i] + g1) ** 2, C2[i, y] + p2 - (C1[i, y] + p1) ** 2
                if constante:
                    N = B0 - Sv * be
                    if N > 0:
                        pn, ex = poolf[j], 1 + op[i, 19] * lim / B0
                        l1 = min(1.0, max(Aa * max(1 - V / (B0 * ex) * an[s, kk, d], 0.0) + ca, fl)) if li < 0 else min(1.0, max(li, fl))
                        v1 = max((1 - (1 - pn) ** vida[i, 0, 0]) * l1 * ex, op[i, 10])
                        v2 = max((1 - (1 - pn) ** vida[i, 0, 1]) * l1 * ex, op[i, 11], v1)
                        if sorteia:
                            k = _sortear_nivel(pi_g[g], np.random.random())
                            l = _sortear_nivel(Q[g, k], np.random.random())
                            ft = 1.0 if l - k >= queda else 0.0
                            x = (preco[i, 0, k] - preco[i, 0, l]) / B0
                        else:
                            ft, x = min(f2n[g], 1.0), 0.0
                            for l in range(K):
                                x -= dpi[g, l] * preco[i, 0, l]
                            x /= B0
                        x *= N * df[s, d]
                        v = N * ((1 - ft) * v1 + ft * v2)
                        o[y, 2] += x
                        o[y, 6] += x
                        o[y, 4] += v
                        o[y, 7] += v
                        if quer and y == anos - 1:
                            cm[i, 2] += x
                            cm[i, 3] += v
                        o[y, 14] += N
                        o[y, 15] += N * ft
            o[y, 0] = ac_def                                  # originais e reposições, acumulado
            o[y, 9] = ac_ead
            o[y, 17] = normal[s]
            if sela:
                nt = 0
                for b in range(ng_ * (y + 2)):
                    if ps[b] > 0 and ls[b] > 0:
                        pt[nt], xt[nt] = min(ps[b], 1 - 1e-12), ls[b] / ps[b]
                        nt += 1
                o[y, 17] = choque_sela(pt, xt, nt, normal[s])
            if not exato:
                o[y, 1] += VT[y]
                o[y, 3] += VT[y]
                o[y, 5] += VC[y]
        if quer:
            f = o[anos - 1, 17]
            fe, fc = f / math.sqrt(max(o[anos - 1, 3], 1e-300)), f / math.sqrt(max(o[anos - 1, 5], 1e-300))
            for i in range(n):
                contrib[s, i, 0], contrib[s, i, 1] = cm[i, 0] + fe * cv[i, 0], cm[i, 1] + fc * cv[i, 1]
                contrib[s, i, 2], contrib[s, i, 3] = cm[i, 2] + fe * cv[i, 2], cm[i, 3] + fc * cv[i, 3]
