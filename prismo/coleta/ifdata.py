# Origem: adaptado de DadosBancoSafra (src/safra_dados/connectors/bcb_ifdata.py), generalizado para qualquer CNPJ.
"""IF.data (API Olinda IFDATA v1): cadastro, resolução do conglomerado e aberturas da carteira.

Armadilhas do serviço (verificadas na API):
- os relatórios de carteira só existem no tipo 2 (conglomerado financeiro) até 12/2024 e só no
  tipo 1 (conglomerado prudencial) a partir de 03/2025;
- o relatório 8 (nível de risco AA–H) acaba em 12/2024 (Res. CMN 4.966); a partir de 2025 há o
  relatório 16 (carteiras C1–C5, inadimplência e ativos problemáticos);
- trimestre não publicado responde HTTP 200 com lista vazia;
- em 09/2025 a API devolve cada linha três vezes: a leitura do cache descarta as repetidas.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

from prismo.coleta.comum import Contexto, ErroColeta, SemCache, log, olinda_url

BASE = "https://olinda.bcb.gov.br/olinda/servico/IFDATA/versao/v1/odata"
FONTE = "ifdata"
PRIMEIRO_TRIMESTRE = 201203

REL_ATIVO, REL_INDEXADOR, REL_RISCO, REL_REGIAO, REL_PF, REL_CNAE, REL_PJ, REL_PORTE, REL_CARTEIRAS = \
    2, 7, 8, 9, 11, 12, 13, 14, 16


def tipo_instituicao(anomes: int) -> int:
    return 2 if anomes <= 202412 else 1


def relatorios(anomes: int) -> list[int]:
    comuns = [REL_ATIVO, REL_INDEXADOR, REL_REGIAO, REL_PF, REL_CNAE, REL_PJ, REL_PORTE]
    return comuns + ([REL_RISCO] if anomes <= 202412 else [REL_CARTEIRAS])


def anomes_de(d: date) -> int:
    """Último trimestre fechado em ou antes de `d`."""
    mes = d.month // 3 * 3
    if d.month % 3 == 0 and (d.month, d.day) not in ((3, 31), (6, 30), (9, 30), (12, 31)):
        mes -= 3
    return d.year * 100 + mes if mes > 0 else (d.year - 1) * 100 + 12


def anterior(anomes: int) -> int:
    return anomes - 3 if anomes % 100 > 3 else (anomes // 100 - 1) * 100 + 12


def fim_trimestre(anomes: int) -> date:
    mes = anomes % 100
    return date(anomes // 100, mes, {3: 31, 6: 30, 9: 30, 12: 31}[mes])


def trimestres(desde: int, ate: int) -> list[int]:
    out, a = [], ate
    while a >= desde:
        out.append(a)
        a = anterior(a)
    return out[::-1]


def url_cadastro(anomes: int) -> str:
    return olinda_url(BASE, "IfDataCadastro", {"AnoMes": anomes})


def url_valores(anomes: int, relatorio: int) -> str:
    return olinda_url(BASE, "IfDataValores", {
        "AnoMes": anomes, "TipoInstituicao": tipo_instituicao(anomes), "Relatorio": str(relatorio)})


def _linhas(ctx: Contexto, url: str) -> list[dict]:
    corpo = ctx.rede(url).json(url)
    if "@odata.nextLink" in corpo:
        raise ErroColeta(f"resposta paginada inesperada em {url}")
    return corpo["value"]


def cadastro(ctx: Contexto, anomes: int) -> pd.DataFrame:
    nome = f"cadastro_{anomes}"
    if not ctx.em_cache(FONTE, nome):
        url = url_cadastro(anomes)
        linhas = _linhas(ctx, url)
        if not linhas:
            raise ErroColeta(f"cadastro IF.data {anomes} vazio")
        df = pd.DataFrame(linhas)[["CodInst", "NomeInstituicao", "Sr", "Situacao", "Uf", "Tcb",
                                   "CodConglomeradoPrudencial", "CodConglomeradoFinanceiro", "CnpjInstituicaoLider"]]
        df.columns = ["cod_inst", "nome", "sr", "situacao", "uf", "tcb", "cod_prudencial", "cod_financeiro",
                      "cnpj_lider"]
        ctx.salvar(df, FONTE, nome, url, str(anomes))
    return ctx.ler(FONTE, nome)


def normalizar_valores(linhas: list[dict], relatorio: int) -> pd.DataFrame:
    """Colunas enxutas; o nome da coluna perde o sufixo em nova linha ("Perda Esperada \\n(e2)")."""
    return pd.DataFrame({
        "cod_inst": [r["CodInst"] for r in linhas],
        "relatorio": relatorio,
        "grupo": [r.get("Grupo") or "" for r in linhas],
        "coluna": [r["NomeColuna"].split("\n")[0].strip() for r in linhas],
        "saldo": pd.to_numeric(pd.Series([r.get("Saldo") for r in linhas], dtype=object), errors="coerce"),
    })


def valores(ctx: Contexto, anomes: int) -> pd.DataFrame | None:
    """Todas as aberturas de todas as instituições no trimestre; None se não publicado."""
    nome = f"valores_{anomes}"
    if not ctx.em_cache(FONTE, nome):
        partes, urls = [], []
        # a região (relatório pequeno) vem primeiro: serve de sonda de publicação
        for rel in sorted(relatorios(anomes), key=lambda r: r != REL_REGIAO):
            url = url_valores(anomes, rel)
            linhas = _linhas(ctx, url)
            if not linhas:
                if rel == REL_REGIAO:
                    return None
                log.warning("IF.data %s: relatório %s vazio", anomes, rel)
                continue
            urls.append(url)
            partes.append(normalizar_valores(linhas, rel))
        ctx.salvar(pd.concat(partes, ignore_index=True), FONTE, nome, urls, str(anomes),
                   tipo_instituicao=tipo_instituicao(anomes))
    # a API devolve linhas repetidas em alguns trimestres (09/2025: cada linha três vezes)
    return ctx.ler(FONTE, nome).drop_duplicates(["cod_inst", "relatorio", "grupo", "coluna"], ignore_index=True)


def ultimo_disponivel(ctx: Contexto, ate: int, max_recuo: int = 6) -> int:
    a = ate
    for _ in range(max_recuo):
        try:
            if valores(ctx, a) is not None:
                return a
        except SemCache:
            pass
        a = anterior(a)
    raise ErroColeta(f"nenhuma data-base do IF.data disponível entre {a} e {ate}")


def coletar_historico(ctx: Contexto, ate: int, desde: int = PRIMEIRO_TRIMESTRE) -> list[int]:
    """Série trimestral completa (para backtest); devolve os trimestres com dados."""
    ok = []
    for a in trimestres(desde, ate):
        if valores(ctx, a) is not None:
            cadastro(ctx, a)
            ok.append(a)
            log.info("IF.data %s ok", a)
    return ok


# ---------------------------------------------------------------- resolução do banco

@dataclass
class Banco:
    cnpj: str
    nome: str
    codigo: str  # CodInst usado nos valores (conglomerado ou a própria instituição)
    segmento: str | None


def segmentos(cad: pd.DataFrame, anomes: int) -> pd.Series:
    """Código usado nos valores -> segmento (S1..S5) da instituição líder."""
    col = "cod_prudencial" if tipo_instituicao(anomes) == 1 else "cod_financeiro"
    individual = cad.set_index("cod_inst")["sr"]
    cong = cad[cad[col].notna() & (cad[col] != "")].copy()
    cong["lider"] = cong["cod_inst"] == cong["cnpj_lider"]
    cong = cong.sort_values(["lider", "sr"], ascending=[False, True], na_position="last").drop_duplicates(col)
    s = pd.concat([individual, cong.set_index(col)["sr"]])
    return s[s.notna() & (s != "")]


def resolver(cad: pd.DataFrame, cnpj: str, anomes: int) -> Banco:
    """Raiz do CNPJ -> conglomerado (prudencial desde 2025; financeiro antes) e segmento."""
    linha = cad[cad["cod_inst"] == cnpj]
    if linha.empty:
        raise ErroColeta(f"CNPJ {cnpj} não consta do cadastro IF.data {anomes}")
    linha = linha.iloc[0]
    col = "cod_prudencial" if tipo_instituicao(anomes) == 1 else "cod_financeiro"
    codigo = linha[col] if isinstance(linha[col], str) and linha[col] else cnpj
    lider = cad[(cad[col] == codigo) & (cad["cod_inst"] == cad["cnpj_lider"])]
    ref = lider.iloc[0] if len(lider) else linha
    seg = ref["sr"] if isinstance(ref["sr"], str) and ref["sr"] else linha["sr"]
    return Banco(cnpj, ref["nome"], codigo, seg if isinstance(seg, str) and seg else None)
