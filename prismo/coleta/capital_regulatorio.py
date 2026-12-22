# Origem: contas do relatório 5 do IF.data como em DadosBancoSafra (src/safra_dados/gold.py), para qualquer CNPJ.
"""B2. Capital do banco por data-base: IF.data, relatório 5 (Informações de Capital), conglomerado prudencial.

Série desde 03/2015 (antes o relatório vem vazio). Valores em R$; índices em fração. O ACP é o adicional de capital
principal em R$ (`acp_pct_rwa` = ACP / RWA). Instituições do regime simplificado (S5) não publicam as parcelas de
capital principal nem de Nível 1: ficam vazias, e o PR vale.
"""
from __future__ import annotations

import pandas as pd

from prismo.coleta import ifdata
from prismo.coleta.comum import Contexto, ErroColeta, SemCache, log, olinda_url

FONTE = "capital"
RELATORIO = "5"
PRIMEIRO = 201503
CONTAS = {
    "79649": "pr", "79647": "nivel_1", "79645": "capital_principal", "79646": "capital_complementar",
    "79648": "nivel_2", "79665": "rwa_total", "138232": "rwa_credito", "79650": "rwa_credito",
    "79651": "rwa_mercado", "79656": "rwa_operacional", "92999": "acp", "79664": "indice_basileia",
    "79660": "indice_nivel_1", "79659": "indice_capital_principal", "79661": "razao_alavancagem",
}
COLUNAS = ["pr", "nivel_1", "capital_principal", "capital_complementar", "nivel_2", "rwa_total", "rwa_credito",
           "rwa_mercado", "rwa_operacional", "acp", "indice_basileia", "indice_nivel_1", "indice_capital_principal",
           "razao_alavancagem"]


def valores(ctx: Contexto, anomes: int) -> pd.DataFrame | None:
    """(cod_inst, conta, valor) do relatório 5 no trimestre, todas as instituições; None se não publicado."""
    nome = f"rel5_{anomes}"
    if not ctx.em_cache(FONTE, nome):
        url = olinda_url(ifdata.BASE, "IfDataValores",
                         {"AnoMes": anomes, "TipoInstituicao": 1, "Relatorio": RELATORIO})
        linhas = ctx.rede(url).json(url)["value"]
        if not linhas:
            return None
        d = pd.DataFrame({"cod_inst": [r["CodInst"] for r in linhas], "conta": [str(r["Conta"]) for r in linhas],
                          "valor": pd.to_numeric(pd.Series([r.get("Saldo") for r in linhas], dtype=object),
                                                 errors="coerce")})
        ctx.salvar(d, FONTE, nome, url, str(anomes), tipo_instituicao=1)
    return ctx.ler(FONTE, nome)


def codigo_prudencial(cad: pd.DataFrame, cnpj: str) -> str:
    """O relatório de capital usa o conglomerado prudencial em todas as datas."""
    linha = cad[cad.cod_inst == cnpj]
    if linha.empty:
        raise ErroColeta(f"CNPJ {cnpj} não consta do cadastro IF.data")
    cod = linha.cod_prudencial.iloc[0]
    return cod if isinstance(cod, str) and cod else cnpj


def linha_de(v: pd.DataFrame, codigo: str) -> dict | None:
    x = v[v.cod_inst == codigo]
    r = {}
    for conta, valor in zip(x.conta, x.valor):
        if conta in CONTAS and pd.notna(valor):
            r[CONTAS[conta]] = float(valor)
    if "pr" not in r:
        return None
    out = {c: r.get(c, float("nan")) for c in COLUNAS}
    if out["razao_alavancagem"] == 0:  # publicada como zero quando não informada
        out["razao_alavancagem"] = float("nan")
    out["acp_pct_rwa"] = out["acp"] / out["rwa_total"] if out["rwa_total"] > 0 else float("nan")
    return out


def pct_capital(valor: float, capital: pd.Series) -> dict[str, float]:
    """`valor` (VaR ou ES, em R$) em % do PR, do Nível 1 e do capital principal."""
    return {k: 100.0 * valor / capital[k] if capital.get(k, 0) > 0 else float("nan")
            for k in ("pr", "nivel_1", "capital_principal")}


def serie(ctx: Contexto, cnpj: str, ate: int) -> pd.DataFrame:
    """Uma linha por data-base publicada até `ate`."""
    linhas, falhas = [], 0
    for anomes in ifdata.trimestres(PRIMEIRO, ate):
        try:
            v = valores(ctx, anomes)
            if v is None:
                continue
            r = linha_de(v, codigo_prudencial(ifdata.cadastro(ctx, anomes), cnpj))
        except (SemCache, ErroColeta) as exc:
            falhas += 1
            log.debug("capital %s %s: %s", cnpj, anomes, exc)
            continue
        if r:
            linhas.append({"data_base": ifdata.fim_trimestre(anomes).isoformat(), **r})
    if not linhas:
        raise ErroColeta(f"sem capital publicado para o CNPJ {cnpj} ({falhas} trimestres com falha)")
    return pd.DataFrame(linhas)


def coletar(ctx: Contexto, cnpj: str, ate: int) -> pd.DataFrame:
    d = serie(ctx, cnpj, ate)
    ctx.salvar(d, FONTE, cnpj, ifdata.BASE, d.data_base.iloc[-1], cnpj=cnpj)
    return d
