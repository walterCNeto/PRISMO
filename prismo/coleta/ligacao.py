"""Ligação histórica de cada papel de ações e units do COTAHIST (2004+) ao CNPJ.

Um papel é o par (código de negociação, código do emissor no ISIN = posições 3-6 do CODISI): o mesmo código
reaproveitado por outro emissor é outro papel. Regras, na ordem (a coluna `regra` guarda a usada):

1. `fca`: o código de negociação consta nos valores mobiliários do FCA de alguma companhia (o FCA só traz códigos
   de 2018 em diante) e o papel negociou desde então. Mais de um CNPJ com o código: vence o de nome mais parecido com
   o nome de pregão e, no empate, o que o informou em mais anos.
2. `fca_raiz`: o FCA informa só as 4 letras do código (sem a classe) e elas são as do papel.
3. `kmv`: o cadastro atual do KMV atribui o código a um CNPJ (cobre o FCA preenchido com zeros), papel de 2025 em diante.
4. `isin`: outro papel do mesmo emissor ISIN já foi ligado, e todos para o mesmo CNPJ (cobre o período anterior ao
   FCA, as outras classes e os códigos antigos).
5. `nome_exato`: o nome de pregão (NOMRES), normalizado, é igual a um único nome de companhia (cadastro, FCA ou
   ITR/DFP, inclusive nomes anteriores) cujo registro estava vigente enquanto o papel negociava (folga de um ano).
6. `nome_aproximado`: semelhança igual ou acima do limite e um único CNPJ no topo. Todos os casos por semelhança,
   aceitos ou não, vão para a lista de revisão (CSV).

Acima de todas, `manual`: as linhas de dominios/correcoes_manuais/ligacao_ticker_cnpj.csv.

Semelhança: 1,00 = nomes iguais; 0,97 = iguais sem as palavras genéricas (participações, holding, banco, "de");
0,96 = mesmas palavras em outra ordem; 0,95 = cada palavra do nome de pregão abrevia a correspondente do nome
("TELEMAR N L" x "TELEMAR NORTE LESTE"); 0,93 = o nome começa pelo nome de pregão (6 letras ou mais,
cobrindo ao menos a primeira palavra inteira); 0,92 = o nome
de pregão são as primeiras palavras inteiras do nome; nos demais casos, a razão do difflib entre os dois.

Empate no topo: saem os CNPJs já ligados a outro emissor ISIN que negociava no mesmo período; depois, vence o nome
que concorda em ser ou não "participações"
com o nome de pregão e tem menos palavras sobrando. Se ainda empatar, o papel fica sem ligação ("ambíguo").
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

import pandas as pd

from prismo.coleta import correcoes, cotahist_hist, cvm
from prismo.coleta.comum import Contexto, ErroColeta, log

FONTE = "ligacao"
SEMELHANCA_MINIMA = 0.92
INICIO_FCA = pd.Timestamp(2018, 1, 1)
FOLGA = pd.Timedelta(days=365)
TICKER_ACAO = r"[A-Z0-9]{4}(3|4|5|6|7|8|11)"
ESPECI_ACAO = r"(ON|PN|UNT)"
SUFIXOS_NOME = {"SA", "S", "A", "CIA", "COMPANHIA", "COMP", "LTDA"}
GENERICAS = {"PARTICIPACOES", "PARTICIPACAO", "PARTICIP", "PART", "HOLDING", "HOLDINGS", "BANCO", "BCO", "EM", "DE", "DA",
             "DO", "DAS", "DOS", "E"}
SITUACAO_NO_NOME = re.compile(r"\b(EM (RECUPERACAO|LIQUIDACAO)( (EXTRA)?JUDICIAL)?|FALID[AO]|MASSA FALIDA)\b.*$")


def universo(precos: pd.DataFrame) -> pd.DataFrame:
    """Só ações e units (fora BDR, fundos e recibos), com a coluna `emissor`."""
    m = precos.ticker.str.fullmatch(TICKER_ACAO) & precos.especi.str.match(ESPECI_ACAO)
    d = precos[m]
    return d.assign(emissor=d.codisi.fillna("").str[2:6])


def papeis(u: pd.DataFrame) -> pd.DataFrame:
    g = u.groupby(["ticker", "emissor"])
    d = g.agg(primeiro=("date", "min"), ultimo=("date", "max"), voltot=("voltot", "sum"), pregoes=("date", "size"))
    if "nomres" in u:
        d["nomres"] = g.nomres.agg(lambda s: s.value_counts().index[0])
        d["nomres_todos"] = g.nomres.agg(lambda s: list(s.value_counts().index[:5]))
    return d.reset_index()


def normalizar(nome) -> list[str]:
    """Palavras do nome: sem acento, pontuação, forma societária e situação ("em recuperação judicial")."""
    s = unicodedata.normalize("NFKD", str(nome)).encode("ascii", "ignore").decode().upper()
    s = re.sub(r"\bS\s*[./]\s*A\b\.?", " SA ", s)
    s = re.sub(r"[^A-Z0-9]+", " ", s).strip()
    s = SITUACAO_NO_NOME.sub("", s)
    t = s.split()
    while t and t[-1] in SUFIXOS_NOME:
        t = t[:-1]
    while t and t[0] in ("CIA", "COMPANHIA"):
        t = t[1:]
    return t


def _nucleo(palavras: list[str]) -> list[str]:
    """Sem as palavras genéricas; se não sobrar nada, o nome inteiro."""
    return [x for x in palavras if x not in GENERICAS] or palavras


def _abrevia(curto: list[str], nome: list[str]) -> bool:
    if not curto or len(curto) > len(nome) or sum(map(len, curto)) < 5:
        return False
    return all(n.startswith(c) for c, n in zip(curto, nome))


def _holding(palavras: list[str]) -> bool:
    return any(x.startswith("PART") for x in palavras)


def semelhanca(nomres: list[str], nome: list[str]) -> float:
    a, b = "".join(nomres), "".join(nome)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    na, nb = _nucleo(nomres), _nucleo(nome)
    if "".join(na) == "".join(nb):
        return 0.97
    if len(na) > 1 and sorted(na) == sorted(nb):
        return 0.96
    if (len(na) > 1 and _abrevia(na, nb)) or (len(nomres) > 1 and _abrevia(nomres, nome)):
        return 0.95
    if len(a) >= 6 and b.startswith(a) and len(a) >= len(nome[0]):  # cobre a 1ª palavra inteira
        return 0.93
    if len("".join(na)) >= 3 and nb[:len(na)] == na:
        return 0.92
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def nomes_cvm(cadastro: pd.DataFrame, *tabelas: pd.DataFrame) -> pd.DataFrame:
    """(cnpj_raiz, nome original) de todas as fontes da CVM."""
    partes = [cadastro[["cnpj_raiz", c]].set_axis(["cnpj_raiz", "nome"], axis=1)
              for c in ("denom_social", "denom_comercial")]
    for t in tabelas:
        if t.empty:
            continue
        for c in ("nome", "nome_anterior"):
            if c in t:
                partes.append(t.assign(cnpj_raiz=cvm.raiz(t.cnpj))[["cnpj_raiz", c]].set_axis(
                    ["cnpj_raiz", "nome"], axis=1))
    return pd.concat(partes, ignore_index=True).dropna().drop_duplicates()


def vigencia(cadastro: pd.DataFrame) -> dict[str, tuple[pd.Timestamp, pd.Timestamp]]:
    """Por CNPJ, do primeiro registro ao último cancelamento (aberto se algum registro segue vivo)."""
    d = cadastro.assign(ini=pd.to_datetime(cadastro.data_registro, errors="coerce"),
                        fim=pd.to_datetime(cadastro.data_cancelamento, errors="coerce"))
    out = {}
    for raiz, g in d.groupby("cnpj_raiz"):
        fim = pd.Timestamp.max if g.fim.isna().any() else g.fim.max()
        out[raiz] = (g.ini.min() if g.ini.notna().any() else pd.Timestamp.min, fim)
    return out


def _vigente(v: tuple, primeiro: pd.Timestamp, ultimo: pd.Timestamp) -> bool:
    ini, fim = v
    comeca = ini == pd.Timestamp.min or ini - FOLGA <= primeiro
    termina = fim == pd.Timestamp.max or fim + FOLGA >= ultimo
    return comeca and termina


def mapa_fca(fca: pd.DataFrame) -> dict[str, dict[str, int]]:
    """ticker -> {cnpj_raiz: nº de anos em que o informou}."""
    if fca.empty:
        return {}
    d = fca.assign(t=fca.codneg.fillna("").str.strip().str.upper(), cnpj_raiz=cvm.raiz(fca.cnpj))
    d = d[d.t.str.fullmatch(TICKER_ACAO) & d.cnpj_raiz.notna()]
    n = d.groupby(["t", "cnpj_raiz"]).ano.nunique()
    out: dict[str, dict[str, int]] = {}
    for (t, raiz), k in n.items():
        out.setdefault(t, {})[raiz] = int(k)
    return out


class _Nomes:
    """Índice de nomes normalizados, com bloqueio pela primeira letra das duas primeiras palavras."""

    def __init__(self, nomes: pd.DataFrame):
        self.por_cnpj: dict[str, list[tuple[list[str], str]]] = {}
        self.exato: dict[str, set[str]] = {}
        self.letra: dict[str, list[tuple[str, list[str], str]]] = {}
        for raiz, nome in zip(nomes.cnpj_raiz, nomes.nome):
            t = normalizar(nome)
            if not t:
                continue
            self.por_cnpj.setdefault(raiz, []).append((t, nome))
            self.exato.setdefault("".join(t), set()).add(raiz)
            for letra in {x[0] for x in _nucleo(t)[:2]}:
                self.letra.setdefault(letra, []).append((raiz, t, nome))

    def melhor(self, nomres: list[str], raiz: str) -> float:
        return max((semelhanca(nomres, t) for t, _ in self.por_cnpj.get(raiz, [])), default=0.0)

    def candidatos(self, variantes: list[list[str]], vale) -> list[tuple[float, tuple, str, str]]:
        """(semelhança, desempate, cnpj, nome) do melhor nome de cada CNPJ vigente, do melhor ao pior."""
        melhores: dict[str, tuple[float, tuple, str]] = {}
        for nomres in variantes:
            if not nomres:
                continue
            a = "".join(_nucleo(nomres))
            letras = {x[0] for x in _nucleo(nomres)[:2]}
            for raiz, t, nome in (item for letra in letras for item in self.letra.get(letra, [])):
                b = "".join(_nucleo(t))
                if not (b.startswith(a[:3]) or a.startswith(b[:3])
                        or SequenceMatcher(None, a, b, autojunk=False).quick_ratio() >= 0.75):
                    continue
                if not vale(raiz):
                    continue
                sobra = max(len(_nucleo(t)) - len(_nucleo(nomres)), 0)
                s = (semelhanca(nomres, t), (_holding(nomres) == _holding(t), -sobra))
                if s > melhores.get(raiz, (0.0, (False, -99), ""))[:2]:
                    melhores[raiz] = (*s, nome)
        return sorted(((s, sobra, r, n) for r, (s, sobra, n) in melhores.items()), reverse=True)


def mapa_fca_raiz(fca: pd.DataFrame) -> dict[str, set[str]]:
    """4 letras -> CNPJs que informaram o código sem a classe."""
    if fca.empty:
        return {}
    d = fca.assign(t=fca.codneg.fillna("").str.strip().str.upper(), cnpj_raiz=cvm.raiz(fca.cnpj))
    d = d[d.t.str.fullmatch(r"[A-Z]{4}") & d.cnpj_raiz.notna()]
    return d.groupby("t").cnpj_raiz.agg(set).to_dict()


def ligar(p: pd.DataFrame, fca: pd.DataFrame, cadastro: pd.DataFrame, nomes: pd.DataFrame,
          minimo: float = SEMELHANCA_MINIMA, kmv: dict[str, str] | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(papéis com `cnpj_raiz`, `regra` e `semelhanca`; lista de revisão dos casos por semelhança)."""
    p = p.reset_index(drop=True).copy()
    idx, vig, fmap = _Nomes(nomes), vigencia(cadastro), mapa_fca(fca)
    p["cnpj_raiz"], p["regra"], p["semelhanca"] = None, None, float("nan")
    variantes = [[normalizar(n) for n in todos] for todos in p.nomres_todos]

    def gravar(i, raiz, regra, s=float("nan")):
        p.loc[i, ["cnpj_raiz", "regra"]] = [raiz, regra]
        p.loc[i, "semelhanca"] = s

    for i, x in enumerate(p.itertuples()):
        cands = fmap.get(x.ticker)
        if not cands or x.ultimo < INICIO_FCA:
            continue
        raiz = max(cands, key=lambda r: (max(idx.melhor(v, r) for v in variantes[i]), cands[r], r))
        gravar(i, raiz, "fca")

    raizes = mapa_fca_raiz(fca)
    for i, x in enumerate(p.itertuples()):
        if pd.notna(p.at[i, "cnpj_raiz"]) or x.ultimo < INICIO_FCA:
            continue
        cands = raizes.get(x.ticker[:4])
        if cands and len(cands) == 1:
            gravar(i, next(iter(cands)), "fca_raiz")
        elif kmv and x.ticker in kmv and x.ultimo >= pd.Timestamp(cotahist_hist.ANO_KMV, 1, 1):
            gravar(i, kmv[x.ticker], "kmv")

    def propagar():
        lig = p[p.cnpj_raiz.notna() & p.emissor.ne("")]
        unicos = lig.groupby("emissor").cnpj_raiz.agg(lambda s: s.iloc[0] if s.nunique() == 1 else None).dropna()
        for i, x in enumerate(p.itertuples()):
            raiz = unicos.get(x.emissor)
            if pd.isna(p.at[i, "cnpj_raiz"]) and raiz is not None:
                ini = vig.get(raiz, (pd.Timestamp.min, None))[0]
                if ini == pd.Timestamp.min or ini - FOLGA <= x.ultimo:  # não liga antes de a companhia existir
                    gravar(i, raiz, "isin")

    propagar()
    for i, x in enumerate(p.itertuples()):
        if pd.notna(p.at[i, "cnpj_raiz"]):
            continue
        achados = set()
        for v in variantes[i]:
            achados |= {r for r in idx.exato.get("".join(v), ()) if r in vig and _vigente(vig[r], x.primeiro, x.ultimo)}
        if len(achados) == 1:
            gravar(i, achados.pop(), "nome_exato", 1.0)
    propagar()

    def outro_emissor(raiz, x) -> bool:
        o = p[p.cnpj_raiz.eq(raiz) & p.emissor.ne(x.emissor)]
        return bool(((o.primeiro <= x.ultimo) & (o.ultimo >= x.primeiro)).any())

    revisao = []
    for i, x in enumerate(p.itertuples()):
        if pd.notna(p.at[i, "cnpj_raiz"]):
            continue
        cands = idx.candidatos(variantes[i], lambda r: r in vig and _vigente(vig[r], x.primeiro, x.ultimo))
        if not cands:
            decisao, cands = "sem candidato", [(0.0, (), None, None)]
        else:
            empate = [c for c in cands if c[0] >= cands[0][0] - 0.005]
            if len(empate) > 1:
                empate = [c for c in empate if not outro_emissor(c[2], x)] or empate
                empate = [c for c in empate if c[1] == max(e[1] for e in empate)]
                cands = empate + [c for c in cands if c not in empate]
            if cands[0][0] < minimo:
                decisao = "abaixo do limite"
            elif len(empate) > 1:
                decisao = "ambíguo"
            else:
                decisao = "aceito"
                gravar(i, cands[0][2], "nome_aproximado", cands[0][0])
        s, _, raiz, nome = cands[0]
        revisao.append({"ticker": x.ticker, "emissor": x.emissor, "nomres": x.nomres, "primeiro": x.primeiro,
                        "ultimo": x.ultimo, "voltot": x.voltot, "cnpj_raiz": raiz, "nome_candidato": nome,
                        "semelhanca": round(s, 4), "decisao": decisao,
                        "outros": "; ".join(f"{c[2]} {c[3]} ({c[0]:.3f})" for c in cands[1:4])})
    propagar()
    rev = pd.DataFrame(revisao)
    if len(rev):
        rev = rev.sort_values("voltot", ascending=False).reset_index(drop=True)
    return p.drop(columns="nomres_todos"), rev


def cobertura(u: pd.DataFrame, lig: pd.DataFrame) -> pd.DataFrame:
    """Por ano: % dos papéis (ações e units) ligados a CNPJ e % do volume financeiro."""
    d = u.assign(ano=u.date.dt.year).groupby(["ano", "ticker", "emissor"], as_index=False).voltot.sum()
    d = d.merge(lig[["ticker", "emissor", "cnpj_raiz"]], on=["ticker", "emissor"], how="left")
    d["ligado"] = d.cnpj_raiz.notna()
    g = d.assign(vl=d.voltot.where(d.ligado, 0.0)).groupby("ano")
    r = g.agg(papeis=("ligado", "size"), ligados=("ligado", "sum"), voltot=("voltot", "sum"), vl=("vl", "sum"))
    r["pct_papeis"] = 100 * r.ligados / r.papeis
    r["pct_volume"] = 100 * r.vl / r.voltot
    return r[["papeis", "ligados", "pct_papeis", "pct_volume"]].reset_index()


def tickers_kmv(ctx: Contexto) -> dict[str, str]:
    """ticker -> CNPJ raiz do cadastro atual do KMV (sem os códigos de mais de uma companhia)."""
    try:
        cad = ctx.ler("kmv", "cadastro")
    except ErroColeta:
        return {}
    pares = cad.assign(t=cad.tickers.str.split(",")).explode("t")[["t", "cnpj_raiz"]].drop_duplicates()
    pares = pares[~pares.t.duplicated(keep=False) & pares.t.ne("")]
    return dict(zip(pares.t, pares.cnpj_raiz))


def coletar(ctx: Contexto, minimo: float = SEMELHANCA_MINIMA) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """(papéis ligados, revisão, cobertura por ano), gravados em <cache>/ligacao/."""
    precos = cotahist_hist.ler(ctx)
    if precos.empty or "nomres" not in precos:
        raise ErroColeta("COTAHIST ausente no cache ou sem NOMRES: rode a coleta com rede")
    u = universo(precos)
    cad = ctx.ler(cvm.FONTE, "cadastro")
    fca = cvm.ler_anos(ctx, "fca_valores")
    nomes = nomes_cvm(cad, fca, cvm.ler_anos(ctx, "fca_geral"), cvm.ler_anos(ctx, "capital_dfp"),
                      cvm.ler_anos(ctx, "capital_itr"))
    lig, rev = ligar(papeis(u), fca, cad, nomes, minimo, tickers_kmv(ctx))
    lig = correcoes.aplicar_ligacao(lig)
    if len(rev):
        manuais = lig[lig.regra == "manual"][["ticker", "emissor"]]
        rev = rev[~rev.set_index(["ticker", "emissor"]).index.isin(manuais.set_index(["ticker", "emissor"]).index)]
    cob = cobertura(u, lig)
    url, data = cvm.BASE, f"{u.date.max():%Y-%m-%d}"
    ctx.salvar(lig, FONTE, "papeis", url, data, semelhanca_minima=minimo,
               correcoes_manuais=correcoes.ativas()["ligacao_ticker_cnpj"])
    ctx.salvar(cob, FONTE, "cobertura", url, data)
    destino = ctx.caminho(FONTE, "papeis").parent / "revisao_nomes.csv"
    rev.to_csv(destino, index=False, encoding="utf-8-sig")
    log.info("ligação: %d de %d papéis; revisão em %s", lig.cnpj_raiz.notna().sum(), len(lig), destino)
    return lig, rev, cob
