"""Despesa de provisão para perdas de crédito: IF.data, relatório 4 (Demonstração de Resultado), conglomerado prudencial, para qualquer CNPJ.

- A DRE acumula no semestre: março = 1º trimestre, junho = 1º semestre, setembro = 3º trimestre, dezembro = 2º semestre. Aqui, junho e dezembro
  viram o fluxo do trimestre pela diferença para março e setembro.
- Até 12/2024 há uma conta só, "Resultado de Provisão para Créditos de Difícil Liquidação". De 03/2025 em diante (Res. CMN 4.966) a perda esperada é
  aberta por ativo; `despesa` soma operações de crédito, arrendamento e transações de pagamento, o perímetro da carteira do perfil, e `despesa_ampla`
  acrescenta as outras operações com características de concessão de crédito.
- A API repete linhas em 09/2025 (três vezes cada): a leitura descarta as repetidas.
- Sinal: despesa positiva. É líquida de reversões; a recuperação de créditos baixados fica em rendas de crédito.
- As baixas a prejuízo não são publicadas no IF.data. Não fazem falta na comparação com o motor: a despesa de provisão do banco já é a variação da provisão mais as
  baixas, isto é, a perda contábil do motor.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from prismo.coleta import ifdata
from prismo.coleta.capital_regulatorio import codigo_prudencial
from prismo.coleta.comum import Contexto, ErroColeta, SemCache, log, olinda_url

FONTE, RELATORIO, PRIMEIRO = "dre", "4", 201403
CONTAS = {
    "Resultado de Provisão para Créditos de Difícil Liquidação": "pdd_2682",
    "Resultado com Perda Esperada de Operações de Crédito": "credito",
    "Resultado com Perda Esperada de Arrendamento": "arrendamento",
    "Resultados de Perda Esperada com Transações de Pagamento": "pagamentos",
    "Resultado com Perda Esperada de Outras Operações com Características de Concessão de Crédito": "outras_concessao",
}
RESTRITA = ["pdd_2682", "credito", "arrendamento", "pagamentos"]


def conta(coluna: str) -> str | None:
    return CONTAS.get(" ".join(coluna.split("\n")[0].split()))


def valores(ctx: Contexto, anomes: int) -> pd.DataFrame | None:
    """(cod_inst, conta, valor) acumulado no semestre, todas as instituições; None se não publicado."""
    nome = f"rel4_{anomes}"
    if not ctx.em_cache(FONTE, nome):
        url = olinda_url(ifdata.BASE, "IfDataValores", {"AnoMes": anomes, "TipoInstituicao": 1, "Relatorio": RELATORIO})
        linhas = ctx.rede(url).json(url)["value"]
        if not linhas:
            return None
        d = pd.DataFrame([{"cod_inst": r["CodInst"], "conta": c, "valor": r.get("Saldo")} for r in linhas if (c := conta(r["NomeColuna"]))])
        if d.empty:
            raise ErroColeta(f"DRE {anomes}: nenhuma conta de provisão reconhecida (o relatório mudou?)")
        ctx.salvar(d.assign(valor=pd.to_numeric(d.valor, errors="coerce")), FONTE, nome, url, str(anomes))
    return ctx.ler(FONTE, nome).drop_duplicates(["cod_inst", "conta"], ignore_index=True)


def por_trimestre(acumulado: pd.DataFrame) -> pd.DataFrame:
    """Fluxos trimestrais a partir do acumulado no semestre (índice AAAAMM). Junho e dezembro sem o trimestre anterior ficam vazios."""
    d = acumulado.sort_index()
    ant = d.reindex([ifdata.anterior(a) for a in d.index]).set_axis(d.index)
    meio = pd.Series(d.index % 100, index=d.index).isin([6, 12])
    # conta ausente no trimestre anterior publicado vale zero; trimestre não publicado, vazio
    publicado = pd.Series([ifdata.anterior(a) in d.index for a in d.index], index=d.index)
    dif = d.fillna(0) - ant.fillna(0)
    return d.where(~meio, dif.where(publicado, float("nan"), axis=0), axis=0)


def carteira(ctx: Contexto, cnpj: str, anomes: int) -> tuple[float, float]:
    """(carteira doméstica, carteira com o exterior), R$."""
    cad, v = ifdata.cadastro(ctx, anomes), ifdata.valores(ctx, anomes)
    if v is None:
        raise SemCache(f"IF.data {anomes} sem relatórios de carteira")
    s = v[(v.cod_inst == ifdata.resolver(cad, cnpj, anomes).codigo) & (v.relatorio == ifdata.REL_REGIAO)].groupby("coluna").saldo.sum()
    return float(s.get("Total Geral", 0) - s.get("Total Exterior", 0)), float(s.get("Total Geral", 0))


def corrigir_salto(d: pd.DataFrame, limite: float = 0.15) -> pd.DataFrame:
    """Carteira mais de `limite` acima dos dois trimestres vizinhos (12/2024 no IF.data, com saldo sem identificação) vira a média deles; `carteira_ajustada` marca a data."""
    antes, depois = d.carteira_total.shift(1), d.carteira_total.shift(-1)
    i = d.carteira_total > (1 + limite) * np.maximum(antes, depois)
    out = d.assign(carteira_ajustada=i.fillna(False).astype(bool))
    for c in ("carteira_domestica", "carteira_total"):
        out[c] = d[c].where(~i, (d[c].shift(1) + d[c].shift(-1)) / 2)
    return out


def serie(ctx: Contexto, cnpj: str, ate: int, desde: int = PRIMEIRO) -> pd.DataFrame:
    """Uma linha por trimestre: despesa do trimestre por conta, `despesa`, `despesa_ampla` e a carteira no fim do trimestre."""
    linhas, falhas = {}, []
    for am in ifdata.trimestres(desde, ate):
        try:
            v = valores(ctx, am)
            if v is None:
                continue
            x = v[v.cod_inst == codigo_prudencial(ifdata.cadastro(ctx, am), cnpj)]
            if len(x):
                linhas[am] = -x.groupby("conta").valor.sum(min_count=1)
        except (SemCache, ErroColeta) as exc:
            falhas.append(am)
            log.debug("DRE %s %s: %s", cnpj, am, exc)
    if not linhas:
        raise ErroColeta(f"sem DRE publicada para o CNPJ {cnpj} ({len(falhas)} trimestres com falha)")
    d = por_trimestre(pd.DataFrame(linhas).T.reindex(columns=list(CONTAS.values())))
    d["despesa"] = d[RESTRITA].sum(axis=1, min_count=1)
    d["despesa_ampla"] = d[[*RESTRITA, "outras_concessao"]].sum(axis=1, min_count=1)
    cart = []
    for am in d.index:
        try:
            cart.append(carteira(ctx, cnpj, am))
        except (SemCache, ErroColeta):
            cart.append((float("nan"), float("nan")))
    d[["carteira_domestica", "carteira_total"]] = cart
    return corrigir_salto(d).rename_axis("anomes").reset_index().assign(data_base=lambda x: [ifdata.fim_trimestre(a).isoformat() for a in x.anomes])


def coletar(ctx: Contexto, cnpjs: list[str], ate: int, desde: int = PRIMEIRO) -> dict[str, pd.DataFrame]:
    """Baixa todos os trimestres e grava a série de cada CNPJ em dados/publicos/dre/<cnpj>.parquet."""
    out = {}
    for c in cnpjs:
        out[c] = serie(ctx, c, ate, desde)
        ctx.salvar(out[c], FONTE, c, ifdata.BASE, out[c].data_base.iloc[-1], cnpj=c)
    return out


def quatro_trimestres(d: pd.DataFrame, anomes: int, seguintes: bool = False, coluna: str = "despesa") -> float:
    """Soma dos 4 trimestres até `anomes` (inclusive) ou dos 4 seguintes; vazio se faltar algum."""
    s, a = d.set_index("anomes")[coluna], anomes
    if seguintes:
        for _ in range(4):
            a = a + 3 if a % 100 < 12 else (a // 100 + 1) * 100 + 3
    q = []
    for _ in range(4):
        q.append(a)
        a = ifdata.anterior(a)
    return float(s.reindex(q).sum(min_count=4))
