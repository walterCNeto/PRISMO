"""C1. Correções manuais versionadas (dominios/correcoes_manuais/): prevalecem sobre as regras automáticas."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from prismo.coleta.comum import ErroColeta

DIR = Path(__file__).parent / "dominios" / "correcoes_manuais"
ARQUIVOS = {"ligacao_ticker_cnpj": ["ticker", "codigo_emissor_isin", "cnpj", "fonte", "observacao"],
            "paridade_on_pn": ["cnpj_raiz", "desde", "on_por_pn", "fonte", "observacao"],
            "eventos": ["cnpj", "data", "tipo", "fonte", "acao"]}
EPISODIO = pd.Timedelta(days=730)


def ler(nome: str, pasta: Path | None = None) -> pd.DataFrame:
    arq = Path(pasta or DIR) / f"{nome}.csv"
    d = pd.read_csv(arq, dtype=str, encoding="utf-8")
    faltam = [c for c in ARQUIVOS[nome] if c not in d]
    if faltam:
        raise ErroColeta(f"{arq.name}: faltam as colunas {faltam}")
    if d.fonte.isna().any():
        raise ErroColeta(f"{arq.name}: toda correção precisa de fonte")
    return d


def raiz_cnpj(cnpj: str) -> str:
    """Raiz de 8 dígitos, do CNPJ completo (14) ou da própria raiz."""
    n = "".join(c for c in str(cnpj) if c.isdigit())
    if len(n) not in (8, 14):
        raise ErroColeta(f"CNPJ inválido numa correção manual: {cnpj!r}")
    return n[:8]


def ativas(pasta: Path | None = None) -> dict[str, list[str]]:
    """Resumo de cada correção, para o manifesto e o status."""
    lig, par, ev = (ler(n, pasta) for n in ARQUIVOS)
    return {
        "ligacao_ticker_cnpj": [f"{x.ticker}/{x.codigo_emissor_isin} -> {raiz_cnpj(x.cnpj)} ({x.fonte})"
                                for x in lig.itertuples()],
        "paridade_on_pn": [f"{x.cnpj_raiz}: {x.on_por_pn} ON por PN desde {x.desde} ({x.fonte})"
                           for x in par.itertuples()],
        "eventos": [f"{x.acao} {raiz_cnpj(x.cnpj)} {x.tipo} {x.data} ({x.fonte})" for x in ev.itertuples()],
    }


def aplicar_ligacao(papeis: pd.DataFrame, correcoes: pd.DataFrame | None = None) -> pd.DataFrame:
    d = papeis.copy()
    for x in (ler("ligacao_ticker_cnpj") if correcoes is None else correcoes).itertuples():
        m = d.ticker.eq(x.ticker) & d.emissor.eq(x.codigo_emissor_isin)
        d.loc[m, ["cnpj_raiz", "regra"]] = [raiz_cnpj(x.cnpj), "manual"]
        d.loc[m, "semelhanca"] = float("nan")
    return d


def aplicar_eventos(eventos: pd.DataFrame, correcoes: pd.DataFrame | None = None) -> pd.DataFrame:
    """Sobre a base consolidada: retira os `excluir` e acrescenta os `incluir`."""
    c = ler("eventos") if correcoes is None else correcoes
    d, novos = eventos, []
    for x in c.itertuples():
        cnpj, data = raiz_cnpj(x.cnpj), pd.Timestamp(x.data)
        if x.acao == "excluir":
            d = d[~(d.cnpj_raiz.eq(cnpj) & d.tipo.eq(x.tipo) & ((d.data - data).abs() <= EPISODIO))]
        elif x.acao == "incluir":
            novos.append({"cnpj_raiz": cnpj, "tipo": x.tipo, "data": data, "fontes": "manual",
                          "conciliacao": "manual", "detalhe": x.fonte})
        else:
            raise ErroColeta(f"ação desconhecida em eventos.csv: {x.acao!r}")
    if novos:
        d = pd.concat([d, pd.DataFrame(novos)], ignore_index=True).sort_values(["data", "cnpj_raiz"])
    return d.reset_index(drop=True)
