"""Portal de dados abertos da CVM: cadastro de companhias abertas (inclusive canceladas), FCA, ITR/DFP e FRE.

Como no COTAHIST, o bruto não é guardado: cada arquivo é baixado, recortado e apagado. O cache fica em
<cache>/cvm/, um parquet por tabela e ano, com manifesto.

| Tabela | Origem | Anos |
| --- | --- | --- |
| cadastro | CAD/cad_cia_aberta.csv | foto atual, inclusive canceladas |
| fca_valores_<ano>, fca_geral_<ano> | DOC/FCA | 2010+ (código de negociação só de 2018 em diante) |
| capital_dfp_<ano>, capital_itr_<ano> | DOC/DFP e DOC/ITR, composição do capital | a CVM só publica a partir de 2020 |
| fre_capital_<ano> | DOC/FRE, capital social | 2010+; complemento de ITR/DFP e conferência de escala |
"""
from __future__ import annotations

import csv
import io
import os
import zipfile
from datetime import date, datetime, timezone
from importlib.resources import files
from pathlib import Path

import pandas as pd

from prismo.coleta.comum import Contexto, ErroColeta, log

FONTE = "cvm"
BASE = "https://dados.cvm.gov.br/dados/CIA_ABERTA"
URL_CADASTRO = f"{BASE}/CAD/DADOS/cad_cia_aberta.csv"
PRIMEIRO_ANO = 2010
PRIMEIRO_ANO_ITR = 2011
IDADE_MAXIMA_DIAS = 25       # arquivos ainda abertos (ano corrente e anterior) são rebaixados depois disso

CADASTRO = {
    "CNPJ_CIA": "cnpj", "DENOM_SOCIAL": "denom_social", "DENOM_COMERC": "denom_comercial", "CD_CVM": "cd_cvm",
    "SETOR_ATIV": "setor_cvm", "SIT": "situacao_registro", "DT_INI_SIT": "data_situacao_registro",
    "DT_REG": "data_registro", "DT_CANCEL": "data_cancelamento", "MOTIVO_CANCEL": "motivo_cancelamento",
    "SIT_EMISSOR": "situacao_emissor", "DT_INI_SIT_EMISSOR": "data_situacao_emissor",
}
FCA_VALORES = {
    "CNPJ_Companhia": "cnpj", "Data_Referencia": "data_referencia", "Versao": "versao",
    "Nome_Empresarial": "nome", "Valor_Mobiliario": "valor_mobiliario", "Codigo_Negociacao": "codneg",
    "Composicao_BDR_Unit": "composicao_unit", "Mercado": "mercado",
}
FCA_GERAL = {
    "CNPJ_Companhia": "cnpj", "Data_Referencia": "data_referencia", "Versao": "versao",
    "Nome_Empresarial": "nome", "Nome_Empresarial_Anterior": "nome_anterior", "Setor_Atividade": "setor_cvm",
    "Situacao_Emissor": "situacao_emissor", "Data_Situacao_Emissor": "data_situacao_emissor",
}
CAPITAL = {
    "CNPJ_CIA": "cnpj", "DT_REFER": "data", "VERSAO": "versao", "DENOM_CIA": "nome",
    "QT_ACAO_ORDIN_CAP_INTEGR": "on_integralizado", "QT_ACAO_PREF_CAP_INTEGR": "pn_integralizado",
    "QT_ACAO_TOTAL_CAP_INTEGR": "total_integralizado", "QT_ACAO_ORDIN_TESOURO": "on_tesouraria",
    "QT_ACAO_PREF_TESOURO": "pn_tesouraria", "QT_ACAO_TOTAL_TESOURO": "total_tesouraria",
}
FRE_CAPITAL = {
    "CNPJ_Companhia": "cnpj", "Data_Referencia": "data_referencia", "Versao": "versao",
    "Tipo_Capital": "tipo_capital", "Data_Autorizacao_Aprovacao": "data", "Quantidade_Acoes_Ordinarias": "on",
    "Quantidade_Acoes_Preferenciais": "pn", "Quantidade_Total_Acoes": "total",
}


def ler_csv(bruto, colunas: dict[str, str]) -> pd.DataFrame:
    """CSV da CVM (";", latin-1, sem aspas de campo): só as colunas pedidas, renomeadas."""
    d = pd.read_csv(bruto, sep=";", encoding="latin-1", dtype=str, quoting=csv.QUOTE_NONE, on_bad_lines="skip")
    faltam = [c for c in colunas if c not in d.columns]
    if faltam:
        raise ErroColeta(f"colunas ausentes no arquivo da CVM: {', '.join(faltam)}")
    return d[list(colunas)].rename(columns=colunas)


def raiz(cnpj: pd.Series) -> pd.Series:
    d = cnpj.astype("string").str.replace(r"\D", "", regex=True)
    return d.where(d.str.len() > 0).str.zfill(14).str[:8]


def _membros(tipo: str, ano: int) -> dict[str, tuple[str, dict]]:
    """Tabela do cache -> (arquivo dentro do zip, colunas)."""
    if tipo == "fca":
        return {f"fca_valores_{ano}": (f"fca_cia_aberta_valor_mobiliario_{ano}.csv", FCA_VALORES),
                f"fca_geral_{ano}": (f"fca_cia_aberta_geral_{ano}.csv", FCA_GERAL)}
    if tipo == "fre":
        return {f"fre_capital_{ano}": (f"fre_cia_aberta_capital_social_{ano}.csv", FRE_CAPITAL)}
    return {f"capital_{tipo}_{ano}": (f"{tipo}_cia_aberta_composicao_capital_{ano}.csv", CAPITAL)}


def url_zip(tipo: str, ano: int) -> str:
    return f"{BASE}/DOC/{tipo.upper()}/DADOS/{tipo}_cia_aberta_{ano}.zip"


def _vigente(ctx: Contexto, nome: str, ano: int, hoje: date) -> bool:
    if not ctx.em_cache(FONTE, nome):
        return False
    if ctx.offline or ano < hoje.year - 1:
        return True
    idade = datetime.now(timezone.utc) - datetime.fromisoformat(ctx.manifesto(FONTE, nome)["coletado_em"])
    return idade.days <= IDADE_MAXIMA_DIAS


def _mudou(ctx: Contexto, tipo: str, ano: int, url: str, membros, hoje: date) -> bool:
    """C3. ITR/DFP abertos: o arquivo do servidor é mais novo que o do cache (entrega nova antes dos 25 dias)."""
    if ctx.offline or tipo not in ("itr", "dfp") or ano < hoje.year - 1:
        return False
    nome = next((n for n in membros if ctx.em_cache(FONTE, n)), None)
    if nome is None:
        return False
    novo = ctx.rede(url).modificado(url)
    return novo is not None and novo > datetime.fromisoformat(ctx.manifesto(FONTE, nome)["coletado_em"])


def _marcador(ctx: Contexto, tipo: str, ano: int) -> Path:
    """Registra que o zip não traz a tabela (ex.: ITR/DFP sem composição do capital antes de 2020)."""
    return Path(ctx.dir) / FONTE / f"_sem_{tipo}_{ano}"


def coletar_zip(ctx: Contexto, tipo: str, ano: int, hoje: date | None = None) -> None:
    hoje = hoje or date.today()
    membros = _membros(tipo, ano)
    marcador = _marcador(ctx, tipo, ano)
    url = url_zip(tipo, ano)
    if (all(_vigente(ctx, n, ano, hoje) for n in membros) and not _mudou(ctx, tipo, ano, url, membros, hoje)) or (
            marcador.is_file() and ano < hoje.year - 1 and not ctx.forcar):
        return
    tmp = Path(ctx.dir) / FONTE / "_tmp" / f"{tipo}_{ano}_{os.getpid()}.zip"
    try:
        sha = ctx.rede(url).baixar(url, tmp)
        with zipfile.ZipFile(tmp) as z:
            for nome, (arq, colunas) in membros.items():
                if arq not in z.namelist():
                    marcador.parent.mkdir(parents=True, exist_ok=True)
                    marcador.write_text(url, encoding="utf-8")
                    continue
                d = ler_csv(io.BytesIO(z.read(arq)), colunas)
                ctx.salvar(d, FONTE, nome, url, f"{ano}", sha256_bruto=sha)
    finally:
        tmp.unlink(missing_ok=True)


def coletar_cadastro(ctx: Contexto) -> pd.DataFrame:
    """Cadastro inteiro (uma linha por registro; um CNPJ pode ter mais de um)."""
    if ctx.offline:
        return ctx.ler(FONTE, "cadastro")
    tmp = Path(ctx.dir) / FONTE / "_tmp" / f"cad_{os.getpid()}.csv"
    try:
        sha = ctx.rede(URL_CADASTRO).baixar(URL_CADASTRO, tmp)
        d = ler_csv(tmp, CADASTRO)
    finally:
        tmp.unlink(missing_ok=True)
    d = d.assign(cnpj_raiz=raiz(d.cnpj))
    ctx.salvar(d, FONTE, "cadastro", URL_CADASTRO, f"{date.today():%Y-%m-%d}", sha256_bruto=sha)
    return d


def coletar(ctx: Contexto, hoje: date | None = None) -> list[str]:
    """Cadastro e todos os anos de FCA, DFP, ITR e FRE; devolve as falhas."""
    hoje = hoje or date.today()
    falhas = []
    try:
        coletar_cadastro(ctx)
    except ErroColeta as exc:
        falhas.append(f"cadastro CVM: {exc}")
    if ctx.offline:
        return falhas
    for tipo in ("fca", "dfp", "itr", "fre"):
        for ano in range(PRIMEIRO_ANO_ITR if tipo == "itr" else PRIMEIRO_ANO, hoje.year + 1):
            try:
                coletar_zip(ctx, tipo, ano, hoje)
            except (ErroColeta, OSError, zipfile.BadZipFile, ValueError) as exc:
                falhas.append(f"{tipo.upper()} {ano}: {exc}")
                log.error(falhas[-1])
        log.info("CVM %s ok", tipo.upper())
    return falhas


def ler_anos(ctx: Contexto, prefixo: str) -> pd.DataFrame:
    """Junta <prefixo>_<ano> do cache; a coluna `ano` é o ano do arquivo."""
    partes = []
    for p in sorted((Path(ctx.dir) / FONTE).glob(f"{prefixo}_*.parquet")):
        partes.append(pd.read_parquet(p).assign(ano=int(p.stem.rsplit("_", 1)[1])))
    return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()


def companhias(cadastro: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por CNPJ raiz: o registro ativo ou, na falta, o mais recente."""
    d = cadastro.assign(_ativo=cadastro.situacao_registro.eq("ATIVO"), _reg=cadastro.data_registro.fillna(""))
    d = d.sort_values(["cnpj_raiz", "_ativo", "_reg"]).drop_duplicates("cnpj_raiz", keep="last")
    return d.drop(columns=["_ativo", "_reg"]).dropna(subset=["cnpj_raiz"]).reset_index(drop=True)


def depara_setor_cvm() -> pd.DataFrame:
    with files("prismo.coleta").joinpath("dominios/setor_cvm_cnae.csv").open(encoding="utf-8") as f:
        return pd.read_csv(f, dtype=str, keep_default_na=False)


def resumo_cadastro(cadastro: pd.DataFrame) -> dict:
    c = companhias(cadastro)
    return {"registros": len(cadastro), "companhias": len(c),
            "ativas": int(c.situacao_registro.eq("ATIVO").sum()),
            "canceladas": int(c.situacao_registro.eq("CANCELADA").sum()),
            "suspensas": int(c.situacao_registro.str.startswith("SUSPENSO", na=False).sum())}
