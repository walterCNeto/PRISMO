# Origem: adaptado de DadosBancoSafra (src/safra_dados/http.py e olinda.py), generalizado para o PRISMO.
"""Infraestrutura comum da coleta: HTTP com retry, cache em parquet, manifesto e modo offline."""
from __future__ import annotations

import hashlib
import json
import logging
import time
from email.utils import parsedate_to_datetime
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import requests

log = logging.getLogger("prismo.coleta")

RAIZ = Path(__file__).resolve().parents[2]
DIR_PUBLICOS = RAIZ / "dados" / "publicos"
_RETENTAVEIS = {429, 500, 502, 503, 504}


class ErroColeta(RuntimeError):
    """Falha ao obter um recurso remoto."""


class SemCache(ErroColeta):
    """Modo offline e o dado não está no cache."""


class Cliente:
    """GET com timeout, retry com backoff exponencial e User-Agent genérico."""

    def __init__(self, timeout: float = 300, tentativas: int = 4, backoff: float = 2.0, sessao=None):
        self.timeout, self.tentativas, self.backoff = timeout, tentativas, backoff
        self.sessao = sessao or requests.Session()
        self.sessao.headers.update({"User-Agent": "prismo-coleta/0.1"})

    def _req(self, metodo: str, url: str, **kw):
        ultimo = None
        for n in range(1, self.tentativas + 1):
            try:
                r = self.sessao.request(metodo, url, timeout=self.timeout, **kw)
                if r.status_code not in _RETENTAVEIS:
                    return r
                ultimo = ErroColeta(f"HTTP {r.status_code} em {url}")
            except requests.RequestException as exc:
                ultimo = ErroColeta(f"{type(exc).__name__} em {url}: {exc}")
            if n < self.tentativas:
                log.warning("tentativa %d/%d falhou: %s", n, self.tentativas, ultimo)
                time.sleep(self.backoff ** n)
        raise ultimo

    def get(self, url: str):
        return self._req("GET", url)

    def post(self, url: str, data: bytes, headers: dict):
        return self._req("POST", url, data=data, headers=headers)

    def json(self, url: str):
        r = self.get(url)
        if r.status_code != 200:
            raise ErroColeta(f"HTTP {r.status_code} em {url}: {r.text[:200]}")
        try:
            return json.loads(r.content.decode("utf-8-sig"))
        except ValueError as exc:
            raise ErroColeta(f"resposta não-JSON em {url}: {r.text[:200]}") from exc

    def modificado(self, url: str) -> datetime | None:
        """Last-Modified do servidor; None se ele não informar ou a consulta falhar."""
        try:
            r = self._req("HEAD", url, allow_redirects=True)
            valor = r.headers.get("Last-Modified") if r.status_code == 200 else None
            return parsedate_to_datetime(valor) if valor else None
        except (ErroColeta, ValueError, TypeError):
            return None

    def baixar(self, url: str, destino: Path) -> str:
        """Baixa em streaming para `destino`; devolve o sha256."""
        destino.parent.mkdir(parents=True, exist_ok=True)
        parcial = destino.with_name(destino.name + ".part")
        for n in range(1, self.tentativas + 1):
            h = hashlib.sha256()
            try:
                with self._req("GET", url, stream=True) as r:
                    if r.status_code != 200:
                        raise ErroColeta(f"HTTP {r.status_code} em {url}")
                    with open(parcial, "wb") as f:
                        for bloco in r.iter_content(1 << 20):
                            f.write(bloco)
                            h.update(bloco)
                parcial.replace(destino)
                return h.hexdigest()
            except (requests.RequestException, ErroColeta) as exc:
                parcial.unlink(missing_ok=True)
                if n == self.tentativas or "HTTP 404" in str(exc):
                    raise ErroColeta(str(exc)) from exc
                time.sleep(self.backoff ** n)


@dataclass
class Contexto:
    """Onde o cache mora, como baixar e se a rede pode ser usada."""

    dir: Path = DIR_PUBLICOS
    offline: bool = False
    forcar: bool = False
    cliente: Cliente = field(default_factory=Cliente)

    def rede(self, o_que: str) -> Cliente:
        if self.offline:
            raise SemCache(f"modo offline: {o_que} não está no cache em {self.dir}")
        return self.cliente

    def caminho(self, fonte: str, nome: str) -> Path:
        return Path(self.dir) / fonte / f"{nome}.parquet"

    def em_cache(self, fonte: str, nome: str) -> bool:
        return self.caminho(fonte, nome).is_file() and (self.offline or not self.forcar)

    def salvar(self, df: pd.DataFrame, fonte: str, nome: str, url, data_base: str, **extra) -> Path:
        """Grava o parquet e, ao lado, o manifesto JSON da coleta."""
        destino = self.caminho(fonte, nome)
        destino.parent.mkdir(parents=True, exist_ok=True)
        tmp = destino.with_name(destino.name + ".tmp")
        df.to_parquet(tmp, index=False)
        tmp.replace(destino)
        manifesto = {
            "fonte": fonte, "url": url, "coletado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "data_base": data_base, "n_linhas": int(len(df)), "sha256": sha256_arquivo(destino), **extra,
        }
        destino.with_suffix(".manifest.json").write_text(
            json.dumps(manifesto, indent=2, ensure_ascii=False), encoding="utf-8")
        return destino

    def ler(self, fonte: str, nome: str) -> pd.DataFrame:
        caminho = self.caminho(fonte, nome)
        if not caminho.is_file():
            raise SemCache(f"{fonte}/{nome} não está no cache em {self.dir}")
        return pd.read_parquet(caminho)

    def manifesto(self, fonte: str, nome: str) -> dict:
        return json.loads(self.caminho(fonte, nome).with_suffix(".manifest.json").read_text(encoding="utf-8"))


def sha256_arquivo(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def olinda_url(base: str, recurso: str, args: dict | None = None, **opcoes) -> str:
    """URL do Olinda/BCB. As chaves "@" e "$" vão literais: codificadas, o serviço responde HTTP 500."""
    def literal(v):
        return str(v) if isinstance(v, int) else "'" + str(v).replace("'", "''") + "'"

    url = f"{base.rstrip('/')}/{recurso}"
    partes = []
    if args:
        url += "(" + ",".join(f"{k}=@{k}" for k in args) + ")"
        partes += [f"@{k}={quote(literal(v), safe=chr(39))}" for k, v in args.items()]
    partes += [f"${k}={quote(str(v), safe=chr(39))}" for k, v in opcoes.items()]
    partes.append("$format=json")
    return url + "?" + "&".join(partes)
