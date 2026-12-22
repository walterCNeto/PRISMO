"""Cópia (somente leitura na origem) dos arquivos de saída de outros repositórios para o cache do PRISMO.

Regras: nunca ler entre 20h e 22h (janela das rodadas diárias) e falhar se algum arquivo parecer estar sendo escrito.
"""
from __future__ import annotations

import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from prismo.coleta.comum import RAIZ, Contexto, ErroColeta, SemCache, sha256_arquivo

JANELA_BLOQUEADA = (20, 22)          # hora local: [20h, 22h)
IDADE_MINIMA_S = 120                 # arquivo modificado há menos que isso pode estar sendo escrito
DIR_KMV = Path(os.environ.get("PRISMO_KMV_DIR") or RAIZ.parent / "KMV")
DIR_DADOS_MERCADO = Path(os.environ.get("PRISMO_DADOS_MERCADO_DIR") or RAIZ.parent / "DadosMercadoEstr")

# Arquivos de outros repos lidos pelo reaproveitamento (usado também pelo inventário)
DIR_RISCOS_CLIMATICOS = Path(os.environ.get("PRISMO_CLIMA_DIR") or RAIZ.parent / "RiscosClimaticos")
PADROES_REAPROVEITAMENTO: dict[str, list[str]] = {
    "KMV": ["src/escala_mestra.csv", "saida/historico/curvas_credito_2*.parquet",
            "saida/historico/debentures_spread_2*.csv", "saida/historico/defaults.csv",
            "saida/historico/escores_painel.parquet", "saida/historico/sinal_emissor_2*.csv",
            "saida/historico/default_snd_sem_ipe_2*.csv"],
    "DadosMercadoEstr": ["cenarios/output/cenarios_2*.csv"],
    "RiscosClimaticos": ["*/CLIMACRED_IIASA_*.xlsx"],
}


def verificar_janela(agora: datetime | None = None) -> None:
    agora = agora or datetime.now()
    ini, fim = JANELA_BLOQUEADA
    if ini <= agora.hour < fim:
        raise ErroColeta(f"leitura dos repositórios de origem bloqueada entre {ini}h e {fim}h "
                         f"(agora são {agora:%H:%M}); rode depois das {fim}h ou use --offline")


def _conferir_parado(origem: Path) -> os.stat_result:
    for sufixo in (".tmp", ".part", ".lock"):
        if origem.with_name(origem.name + sufixo).exists():
            raise ErroColeta(f"{origem} está sendo escrito (existe {origem.name}{sufixo}); tente mais tarde")
    st = origem.stat()
    idade = time.time() - st.st_mtime
    if idade < IDADE_MINIMA_S:
        raise ErroColeta(f"{origem} foi modificado há {idade:.0f}s e pode estar sendo escrito; "
                         "tente mais tarde")
    return st


def _copiar(origem: Path, destino: Path) -> None:
    antes = _conferir_parado(origem)
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(f"{destino.name}.{os.getpid()}.part")
    try:
        shutil.copyfile(origem, parcial)
        depois = origem.stat()
        if (antes.st_size, antes.st_mtime_ns) != (depois.st_size, depois.st_mtime_ns):
            raise ErroColeta(f"{origem} mudou durante a cópia; tente mais tarde")
        parcial.replace(destino)
    except PermissionError as exc:
        raise ErroColeta(f"{origem} está bloqueado por outro processo: {exc}") from exc
    finally:
        parcial.unlink(missing_ok=True)


def _contar_linhas(arquivo: Path) -> int:
    try:
        if arquivo.suffix == ".parquet":
            return len(pd.read_parquet(arquivo))
        if arquivo.suffix == ".csv":
            with open(arquivo, "rb") as f:
                return max(sum(1 for _ in f) - 1, 0)
    except Exception as exc:  # arquivo truncado ou corrompido
        raise ErroColeta(f"cópia de {arquivo.name} ilegível: {exc}") from exc
    return 0


def copiar(ctx: Contexto, fonte: str, origem: Path, padroes: list[str], obrigatorios: list[str] = (),
           agora: datetime | None = None) -> Path:
    """Copia para <cache>/snapshot_<fonte>/ (sem subpastas) o que casar com `padroes` (relativos a `origem`),
    com um manifesto por arquivo. Offline: usa o snapshot existente, sem tocar na origem."""
    destino = Path(ctx.dir) / f"snapshot_{fonte}"
    if ctx.offline:
        if not any(destino.glob("*.manifest.json")):
            raise SemCache(f"modo offline: não há snapshot de {fonte} em {destino}")
        return destino
    verificar_janela(agora)
    origem = Path(origem)
    if not origem.is_dir():
        raise ErroColeta(f"pasta de origem não encontrada: {origem}")
    arquivos = sorted({a for p in padroes for a in origem.glob(p) if a.is_file()})
    faltam = [o for o in obrigatorios if not list(origem.glob(o))]
    if faltam:
        raise ErroColeta(f"arquivos esperados ausentes em {origem}: {', '.join(faltam)}")
    for a in arquivos:
        _conferir_parado(a)  # tudo parado antes de copiar o primeiro
    for a in arquivos:
        d = destino / a.name
        _copiar(a, d)
        modificado = datetime.fromtimestamp(a.stat().st_mtime, tz=timezone.utc)
        ctx_manifesto(d, fonte, a, modificado)
    return destino


def ctx_manifesto(copia: Path, fonte: str, origem: Path, modificado: datetime) -> None:
    import json

    m = {"fonte": f"snapshot_{fonte}", "url": origem.as_posix(),
         "coletado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
         "data_base": modificado.date().isoformat(), "n_linhas": _contar_linhas(copia),
         "sha256": sha256_arquivo(copia)}
    copia.with_name(copia.name + ".manifest.json").write_text(
        json.dumps(m, indent=2, ensure_ascii=False), encoding="utf-8")
