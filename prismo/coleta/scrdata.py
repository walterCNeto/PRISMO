"""SCR.data (dados abertos do BCB), versão 2: arquivos anuais com um CSV por mês.

Os brutos não são guardados: cada ano é baixado, agregado nos cortes do PRISMO e apagado.
"""
from __future__ import annotations

import os
import unicodedata
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import pyarrow as pa
from pyarrow import csv as pacsv

from prismo.base import layout
from prismo.coleta.comum import Contexto, ErroColeta, log

FONTE = "scrdata"
PRIMEIRO_ANO = 2012
URL = "https://www.bcb.gov.br/pda/desig/planilha_{ano}.zip"

VALORES = {"carteira_ativa": "carteira_ativa", "carteira_inadimplida_arrastada": "carteira_inadimplida",
           "ativo_problematico": "ativo_problematico", "vencido_acima_de_15_dias": "vencido_acima_15d"}
# Calculada linha a linha antes de agregar. O SCR.data não separa o atraso de 15-90 dias do maior que 90:
# max(vencido - inadimplida arrastada, 0) é um piso para o atraso de 15 a 90 dias.
DERIVADAS = ["vencido_15_90_piso", "n_operacoes"]
OPERACOES = "numero_de_operacoes"
OPERACOES_CENSURADAS = 8.0  # o SCR.data publica "<= 15" nas linhas pequenas: usa-se o ponto médio de 1 a 15
TEXTOS = ["data_base", "uf", "sr", "cliente", "ocupacao", "cnae_secao", "porte", "modalidade"]
CORTES = {
    "modalidade": (None, ["data_base", "segmento", "tipo_pessoa", "uf", "modalidade"]),
    "pj_cnae": ("PJ", ["data_base", "segmento", "cnae_secao", "porte", "modalidade"]),
    "pf_renda": ("PF", ["data_base", "segmento", "modalidade", "porte", "ocupacao"]),
}

_SECOES = {
    "A": "agricultura", "B": "industrias extrativas", "C": "industrias de transformacao", "D": "eletricidade e gas",
    "E": "agua, esgoto", "F": "construcao", "G": "comercio", "H": "transporte", "I": "alojamento",
    "J": "informacao e comunicacao", "K": "atividades financeiras", "L": "atividades imobiliarias",
    "M": "atividades profissionais", "N": "atividades administrativas", "O": "administracao publica",
    "P": "educacao", "Q": "saude", "R": "artes, cultura", "S": "outras atividades de servicos",
    "T": "servicos domesticos", "U": "organismos internacionais",
}


def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))


def secao_por_nome(nome: str) -> str:
    """'PJ - Construção' -> 'F'; '-' ou não reconhecido -> ''."""
    n = _sem_acento(nome.split(" - ", 1)[-1].strip())
    for letra, prefixo in _SECOES.items():
        if n.startswith(prefixo):
            return letra
    return ""


def ler_mes(arquivo) -> pd.DataFrame:
    """CSV mensal (';', decimal ',') -> DataFrame com os nomes do PRISMO."""
    tipos = {**{c: pa.string() for c in [*TEXTOS, OPERACOES]}, **{c: pa.float64() for c in VALORES}}
    tab = pacsv.read_csv(
        arquivo, parse_options=pacsv.ParseOptions(delimiter=";"),
        convert_options=pacsv.ConvertOptions(decimal_point=",", column_types=tipos,
                                             include_columns=[*TEXTOS, OPERACOES, *VALORES]))
    df = tab.to_pandas().rename(columns={**VALORES, "sr": "segmento", "cliente": "tipo_pessoa"})
    faixas = {v: OPERACOES_CENSURADAS if str(v).strip().startswith("<") else float(v or 0) for v in df[OPERACOES].unique()}
    df["n_operacoes"] = df.pop(OPERACOES).map(faixas).astype(float)
    for col in ("porte", "ocupacao", "modalidade", "segmento", "cnae_secao"):
        unicos = {v: (v or "").strip() for v in df[col].unique()}
        df[col] = df[col].map(unicos)
    for col in ("porte", "ocupacao"):
        df[col] = df[col].map({v: v.split(" - ", 1)[-1] for v in df[col].unique()}).replace("-", "")
    secoes = {v: secao_por_nome(v) for v in df["cnae_secao"].unique()}
    desconhecidas = [v for v, letra in secoes.items() if not letra and v not in ("", "-", "0")  # "0": não informada
                     and "indispon" not in _sem_acento(v) and "nao informad" not in _sem_acento(v)]
    if desconhecidas:
        log.warning("SCR.data: seções CNAE não reconhecidas: %s", desconhecidas)
    df["cnae_secao"] = df["cnae_secao"].map(secoes)
    return df


def agregar(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    df = df.assign(vencido_15_90_piso=(df["vencido_acima_15d"] - df["carteira_inadimplida"]).clip(lower=0))
    out = {}
    for nome, (pessoa, chaves) in CORTES.items():
        d = df if pessoa is None else df[df["tipo_pessoa"] == pessoa]
        out[nome] = d.groupby(chaves, as_index=False)[[*VALORES.values(), *DERIVADAS]].sum()
    return out


def agregar_zip(caminho: Path) -> dict[str, pd.DataFrame]:
    partes: dict[str, list] = {n: [] for n in CORTES}
    with zipfile.ZipFile(caminho) as z:
        meses = sorted(n for n in z.namelist() if n.lower().endswith(".csv"))
        for membro in meses:
            with z.open(membro) as f:
                for nome, d in agregar(ler_mes(f)).items():
                    partes[nome].append(d)
    if not meses:
        raise ErroColeta(f"{caminho.name}: zip sem CSV")
    out = {n: pd.concat(p, ignore_index=True) for n, p in partes.items()}
    dominio = set(layout.dominio("modalidade_bcb"))
    novas = sorted(set(out["modalidade"]["modalidade"]) - dominio)
    if novas:
        raise ErroColeta(f"SCR.data traz modalidades fora do domínio oficial do PRISMO: {novas}")
    return out


def _desatualizado(ctx: Contexto, ano: int) -> bool:
    """Anos fechados não mudam na prática; o ano corrente é rebaixado após 25 dias."""
    if ano < date.today().year - 1 or ctx.offline:
        return False
    m = ctx.manifesto(FONTE, f"modalidade_{ano}")
    idade = datetime.now(timezone.utc) - datetime.fromisoformat(m["coletado_em"])
    return not m["data_base"].endswith("12") and idade.days > 25


def _sem_atraso(ctx: Contexto, ano: int) -> bool:
    """Cache anterior às colunas de atraso ou de nº de operações: precisa ser refeito."""
    m = ctx.manifesto(FONTE, f"modalidade_{ano}")
    return not ctx.offline and not {"colunas_atraso", "colunas_operacoes"} <= set(m)


def coletar(ctx: Contexto, anos: list[int] | None = None) -> list[str]:
    """Coleta o histórico inteiro; devolve a lista de falhas."""
    anos = anos or list(range(PRIMEIRO_ANO, date.today().year + 1))
    falhas = []
    for ano in anos:
        if (all(ctx.em_cache(FONTE, f"{c}_{ano}") for c in CORTES) and not _sem_atraso(ctx, ano)
                and not _desatualizado(ctx, ano)):
            continue
        url = URL.format(ano=ano)
        tmp = Path(ctx.dir) / FONTE / "_tmp" / f"planilha_{ano}_{os.getpid()}.zip"  # nome por processo: coletas simultâneas
        try:
            sha = ctx.rede(url).baixar(url, tmp)
            cortes = agregar_zip(tmp)
            ultimo = str(cortes["modalidade"]["data_base"].max())[:7].replace("-", "")
            for nome, df in cortes.items():
                ctx.salvar(df, FONTE, f"{nome}_{ano}", url, ultimo, sha256_bruto=sha, colunas_atraso=True,
                           colunas_operacoes=True)
            log.info("SCR.data %s ok (até %s)", ano, ultimo)
        except (ErroColeta, OSError, zipfile.BadZipFile, pa.ArrowException, KeyError) as exc:
            falhas.append(f"SCR.data {ano}: {exc}")
            log.error(falhas[-1])
        finally:
            tmp.unlink(missing_ok=True)
    return falhas


def ler_corte(ctx: Contexto, corte: str, anomes: int) -> pd.DataFrame:
    """Corte do mês `anomes` (ou o último anterior disponível no cache)."""
    for ano in (anomes // 100, anomes // 100 - 1):
        if not ctx.caminho(FONTE, f"{corte}_{ano}").is_file():
            continue
        df = ctx.ler(FONTE, f"{corte}_{ano}")
        chave = df["data_base"].astype(str).str[:7].str.replace("-", "").astype(int)
        if (chave <= anomes).any():
            return df[chave == chave[chave <= anomes].max()]
    raise ErroColeta(f"SCR.data sem dados até {anomes} no cache")
