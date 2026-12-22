"""Inventário dos arquivos de dados das pastas irmãs do PRISMO (somente leitura, fora da janela 20h-22h).

Repositórios de risco e dados (inventario.yaml): uma linha por arquivo csv, parquet, json ou xlsx.
Arquivos que só mudam de data ou de entidade formam uma família; colunas, chave e nº de linhas são lidos do
arquivo mais recente da família, o período sai das datas nos nomes e nas colunas de data desse arquivo (família de
um só arquivo: o período é o do conteúdo). Só nomes de colunas são gravados, nunca valores. As demais pastas irmãs
entram só na contagem, e as de `nao_abrir` nem têm os arquivos abertos.
"""
from __future__ import annotations

import json
import os
import re
from fnmatch import fnmatch
from importlib.resources import files
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import yaml

from prismo.coleta import snapshot
from prismo.coleta.comum import RAIZ, log

EXTENSOES = {".csv", ".parquet", ".json", ".xlsx"}
IGNORAR = {".git", "node_modules", ".venv", "venv", "__pycache__", "site-packages", ".pytest_cache", ".pytest_tmp",
           ".pytest-tmp", "target", "build", "dist", ".devcontainer"}
LIMITE_LEITURA = 80 * 1024 * 1024
COLUNAS = ["repo", "arquivo", "familia", "formato", "bytes", "classe", "fonte", "frequencia", "periodo_inicio",
           "periodo_fim", "chave", "colunas", "linhas", "prismo_usa", "uso_proposto", "prioridade", "justificativa"]
CHAVES = [("CNPJ", r"cnpj|cod_inst"), ("ticker", r"ticker|codneg|papel"), ("data", r"^(data|date|dt_|mes$|anomes|ano$)|data"),
          ("setor", r"setor|secao|cnae|sector"), ("modalidade", r"modalidade"), ("cenário", r"scenario|cenario|indicador"),
          ("grau", r"^grau$|rating|nivel")]
DATA_NO_NOME = re.compile(r"(?<!\d)(20[0-4]\d)(?:[-_]?(0[1-9]|1[0-2])(?:[-_]?(0[1-9]|[12]\d|3[01]))?)?(?!\d)")
ENTIDADE_NO_NOME = re.compile(r"(?<![A-Za-z0-9])(\d{14}|\d{8}|[A-Z]{4}\d{1,2})(?![A-Za-z0-9])")


def regras() -> dict:
    return yaml.safe_load(files("prismo.coleta").joinpath("inventario.yaml").read_text(encoding="utf-8"))


def familia(rel: str) -> str:
    """Caminho com datas, CNPJs e tickers trocados por marcas."""
    s = ENTIDADE_NO_NOME.sub("<id>", rel)
    s = re.sub(r"20\d\d-\d\d-\d\d|20\d{6}(?:_\d{6})?|(?<!\d)20\d{4}(?!\d)|(?<!\d)20[0-4]\d(?!\d)", "<data>", s)
    s = re.sub(r"(tipo|rel)\d+", r"\1<n>", s)
    return re.sub(r"^(.*/series/)[^/]+(\.parquet)$", r"\1<id>\2", s)


def datas_do_nome(rel: str) -> list[str]:
    return ["-".join(x for x in m if x) for m in DATA_NO_NOME.findall(rel)]


def _periodo_colunas(d: pd.DataFrame) -> list[str]:
    out = []
    for c in d.columns:
        if not re.match(r"(?i)^(data|date|dt_|mes$|anomes|data_base|AnoMes)", str(c)):
            continue
        s = d[c].dropna().astype(str).str.strip()
        if s.empty:
            continue
        x = s.str.extract(r"^(20\d\d|19\d\d)-?(\d\d)?-?(\d\d)?").astype("string")
        br = s.str.extract(r"^(\d\d)/(\d\d)/((?:19|20)\d\d)").astype("string")
        iso = x[0] + "-" + x[1].fillna("01") + "-" + x[2].fillna("01")
        iso = iso.fillna(br[2] + "-" + br[1] + "-" + br[0]).dropna()
        iso = iso[(iso >= "1990") & (iso < "2036")].astype(str)
        if len(iso):
            out += [iso.min(), iso.max()]
    return out


def ler_amostra(arquivo: Path) -> tuple[list[str], int | None, list[str]]:
    """(colunas, nº de linhas, datas vistas nas colunas de data). Falha de leitura vira colunas vazias."""
    ext, grande = arquivo.suffix.lower(), arquivo.stat().st_size > LIMITE_LEITURA
    try:
        if ext == ".parquet":
            f = pq.ParquetFile(arquivo)
            nomes = f.schema_arrow.names
            datas = [c for c in nomes if re.match(r"(?i)^(data|date|dt_|mes$|anomes|data_base|AnoMes)", c)]
            d = f.read(columns=datas[:3]).to_pandas() if datas and not grande else pd.DataFrame()
            return nomes, f.metadata.num_rows, _periodo_colunas(d)
        if ext == ".csv":
            bruto = arquivo.open("rb").read(65536)
            enc = "utf-8-sig"
            try:
                bruto.decode("utf-8")
            except UnicodeDecodeError as exc:
                if exc.start < len(bruto) - 4:
                    enc = "latin-1"
            linha = bruto.decode(enc, errors="replace").splitlines()[0] if bruto else ""
            sep = max(",;\t|", key=linha.count)
            if grande:
                return [c.strip('"') for c in linha.split(sep)], None, []
            d = pd.read_csv(arquivo, sep=sep, encoding=enc, dtype=str, on_bad_lines="skip")
            return list(map(str, d.columns)), len(d), _periodo_colunas(d)
        if ext == ".json":
            if grande:
                return [], None, []
            j = json.loads(arquivo.read_text(encoding="utf-8-sig", errors="replace"))
            if isinstance(j, dict) and isinstance(j.get("value"), list):
                j = j["value"]
            if isinstance(j, list):
                return (list(j[0]) if j and isinstance(j[0], dict) else []), len(j), []
            return list(map(str, j))[:40], None, []
        if ext == ".xlsx":
            import openpyxl

            wb = openpyxl.load_workbook(arquivo, read_only=True, data_only=True)
            ws = wb.worksheets[0]
            linha = next(ws.iter_rows(values_only=True), ())
            cols = [str(c) for c in linha if c is not None]
            extra = [f"aba:{n}" for n in wb.sheetnames] if len(wb.sheetnames) > 1 else []
            wb.close()
            return cols + extra, None, []
    except Exception as exc:  # arquivo corrompido ou em formato inesperado não derruba o inventário
        log.warning("inventário: %s ilegível (%s)", arquivo, type(exc).__name__)
    return [], None, []


def chave_de(colunas: list[str]) -> str:
    nomes = [c.lower() for c in colunas]
    return ", ".join(k for k, p in CHAVES if any(re.search(p, c) for c in nomes))


def padroes_usados() -> dict[str, list[str]]:
    """O que o PRISMO lê hoje de cada repositório (padrões relativos à raiz do repo)."""
    from prismo.coleta import eventos, kmv

    catalogo = yaml.safe_load(files("prismo.coleta").joinpath("catalogo_macro_ext.yaml").read_text(encoding="utf-8"))
    texto = json.dumps(catalogo, ensure_ascii=False, default=str)
    dme = sorted({f"data/export/{x}" for x in re.findall(r"[\w-]+\.parquet", texto)})
    ids = [s.get("id") for s in (catalogo.get("series", []) if isinstance(catalogo, dict) else catalogo)
           if isinstance(s, dict)]
    dme += [f"data/export/{i}.parquet" for i in ids if i]
    usados = {"KMV": [*kmv.PADROES, *eventos.ARQUIVOS_KMV, "src/edf_calibragem.json"], "DadosMercadoEstr": dme}
    for repo, p in snapshot.PADROES_REAPROVEITAMENTO.items():
        usados.setdefault(repo, []).extend(p)
    return usados


def _casa(rel: str, padroes: list[str]) -> bool:
    return any(fnmatch(rel, p) and rel.count("/") == p.count("/") for p in padroes)


def _arquivos(pasta: Path):
    for d, subs, nomes in os.walk(pasta):
        subs[:] = sorted(s for s in subs if s not in IGNORAR and not s.endswith(".egg-info"))
        for n in sorted(nomes):
            if Path(n).suffix.lower() in EXTENSOES and not n.endswith(".manifest.json"):
                yield Path(d) / n


def _base_do_repo(pasta: Path) -> Path:
    """Repos clonados dentro de uma pasta de mesmo nome (DadosBancoSafra/DadosBancoSafra)."""
    dentro = pasta / pasta.name
    return dentro if (dentro / "README.md").is_file() else pasta


def inventariar_repo(nome: str, pasta: Path, cfg: dict, usados: list[str]) -> pd.DataFrame:
    base = _base_do_repo(pasta)
    linhas = []
    for a in _arquivos(base):
        rel = a.relative_to(base).as_posix()
        regra = next((r for r in cfg.get("regras", []) if re.search(r["padrao"], rel)), {})
        linhas.append({"repo": nome, "arquivo": rel, "familia": familia(rel), "formato": a.suffix.lower()[1:],
                       "bytes": a.stat().st_size, "caminho": a, "classe": regra.get("classe", cfg["classe"]),
                       "fonte": regra.get("fonte", "não identificada"), "frequencia": regra.get("frequencia", "-"),
                       "prismo_usa": "sim" if _casa(rel, usados) else "não",
                       "uso_proposto": regra.get("uso", "sem uso identificado"),
                       "prioridade": regra.get("prioridade", "nenhuma"), "justificativa": regra.get("porque", "")})
    if not linhas:
        return pd.DataFrame(columns=COLUNAS)
    d = pd.DataFrame(linhas)
    for fam, g in d.groupby("familia", sort=False):
        recente = g.sort_values("arquivo").iloc[-1].caminho
        colunas, n, datas = ler_amostra(recente)
        datas += [x for rel in g.arquivo for x in datas_do_nome(rel)]
        d.loc[g.index, "chave"] = chave_de(colunas)
        d.loc[g.index, "colunas"] = "; ".join(colunas[:14]) + ("; ..." if len(colunas) > 14 else "")
        d.loc[g.index, "linhas"] = "" if n is None else str(n)
        d.loc[g.index, "periodo_inicio"] = min(datas, default="")
        d.loc[g.index, "periodo_fim"] = max(datas, default="")
    return d[COLUNAS]


def inventariar(raiz_irmas: Path | None = None, cfg: dict | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(uma linha por arquivo dos repos de dados; contagem das demais pastas irmãs)."""
    snapshot.verificar_janela()
    raiz_irmas, cfg = Path(raiz_irmas or RAIZ.parent), cfg or regras()
    usados = padroes_usados()
    partes, outras = [], []
    for pasta in sorted(p for p in raiz_irmas.iterdir() if p.is_dir() and p.resolve() != RAIZ.resolve()):
        if pasta.name in cfg["repos"]:
            partes.append(inventariar_repo(pasta.name, pasta, cfg["repos"][pasta.name],
                                           usados.get(pasta.name, [])))
            log.info("inventário: %s (%d arquivos)", pasta.name, len(partes[-1]))
            continue
        arquivos = list(_arquivos(pasta))
        if arquivos:
            fechada = pasta.name in cfg.get("nao_abrir", [])
            outras.append({"pasta": pasta.name, "arquivos": len(arquivos),
                           "bytes": sum(a.stat().st_size for a in arquivos),
                           "tratamento": "não aberta (possível dado de cliente ou interno): não usar" if fechada
                           else "curso, estudo ou projeto fora de risco/dados: não usar"})
    d = pd.concat([p for p in partes if len(p)], ignore_index=True) if partes else pd.DataFrame(columns=COLUNAS)
    return d, pd.DataFrame(outras, columns=["pasta", "arquivos", "bytes", "tratamento"])


def resumo_por_repo(d: pd.DataFrame) -> pd.DataFrame:
    r = d.groupby("repo").agg(arquivos=("arquivo", "size"), familias=("familia", "nunique"), mb=("bytes", "sum"),
                              alta=("prioridade", lambda s: int((s == "alta").sum())),
                              media=("prioridade", lambda s: int((s == "media").sum())),
                              usados=("prismo_usa", lambda s: int((s == "sim").sum())))
    r["mb"] = r.mb / 1e6
    return r.reset_index()


def _md(t: pd.DataFrame) -> str:
    def cel(v):
        return (f"{v:.3f}" if isinstance(v, float) else str(v)).replace("|", "/").replace("\n", " ")

    linhas = ["| " + " | ".join(t.columns) + " |", "|" + " --- |" * len(t.columns)]
    return "\n".join(linhas + ["| " + " | ".join(cel(v) for v in x) + " |" for x in t.itertuples(index=False)])


def markdown(d: pd.DataFrame, outras: pd.DataFrame) -> str:
    fam = d.groupby(["repo", "familia"], sort=False).agg(
        n=("arquivo", "size"), mb=("bytes", "sum"), fonte=("fonte", "first"), frequencia=("frequencia", "first"),
        inicio=("periodo_inicio", "first"), fim=("periodo_fim", "first"), chave=("chave", "first"),
        colunas=("colunas", "first"), usa=("prismo_usa", lambda s: "sim" if (s == "sim").any() else "não"),
        uso=("uso_proposto", "first"), prioridade=("prioridade", "first")).reset_index()
    fam["mb"] = fam.mb / 1e6
    out = ["# Inventário de dados das pastas irmãs", "",
           "Gerado por `python -m prismo.coleta inventario`. Uma linha por arquivo em `inventario_dados.csv`; aqui, por "
           "família (arquivos que só mudam de data ou entidade). Só nomes de colunas, nunca valores. Regras em "
           "`prismo/coleta/inventario.yaml`.", "", "## Resumo por repositório", "",
           _md(resumo_por_repo(d)), "", "## Por que cada prioridade alta", ""]
    alta = d[d.prioridade == "alta"].groupby(["repo", "uso_proposto", "justificativa"]).size().reset_index()
    out += [f"- **{x.repo}** — {x.uso_proposto} ({x.n_arq} arquivos): {x.justificativa}."
            for x in alta.rename(columns={0: "n_arq"}).itertuples()]
    for repo, g in fam.groupby("repo"):
        usaveis = g[g.prioridade != "nenhuma"]
        resto = g[g.prioridade == "nenhuma"]
        out += ["", f"## {repo}", ""]
        if len(usaveis):
            t = usaveis.assign(periodo=usaveis.inicio + " a " + usaveis.fim)
            t = t.assign(periodo=t.periodo.where(t.inicio.ne(""), "-"))
            out.append(_md(t[["familia", "n", "mb", "fonte", "frequencia", "periodo", "chave", "colunas", "usa", "uso",
                              "prioridade"]].rename(columns={"familia": "arquivo (família)", "mb": "MB"})))
        if len(resto):
            t = resto.groupby("uso").agg(familias=("familia", "size"), arquivos=("n", "sum"), mb=("mb", "sum"))
            out += ["", "Sem uso:", "", _md(t.reset_index().rename(columns={"uso": "motivo", "mb": "MB"}))]
    if len(outras):
        o = outras.assign(mb=outras.bytes / 1e6)[["pasta", "arquivos", "mb", "tratamento"]]
        out += ["", "## Demais pastas com arquivos de dados (só contagem)", "", _md(o.rename(columns={"mb": "MB"}))]
    return "\n".join(out) + "\n"


def gravar(d: pd.DataFrame, outras: pd.DataFrame, destino: Path | None = None) -> tuple[Path, Path]:
    destino = Path(destino or RAIZ / "docs")
    destino.mkdir(parents=True, exist_ok=True)
    md, csv = destino / "inventario_dados.md", destino / "inventario_dados.csv"
    d.to_csv(csv, index=False, encoding="utf-8-sig", lineterminator="\n")
    md.write_text(markdown(d, outras), encoding="utf-8", newline="\n")
    return md, csv
