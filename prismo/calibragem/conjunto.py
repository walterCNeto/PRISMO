"""Conjunto de parâmetros versionado da calibragem.

Fica em dados/publicos/calibragem/<data_base>/: parametros.parquet (um parâmetro por linha, sempre com erro-padrão ou
intervalo), tabelas/*.parquet, premissas.json e manifesto.json. A versão é um hash dos insumos, da configuração e do
código; recalibrar com outro conteúdo move o conjunto anterior para versoes/<versão>/.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import prismo
from prismo.coleta.comum import DIR_PUBLICOS, RAIZ, sha256_arquivo

COLUNAS = ["modulo", "nome", "celula", "estimativa", "erro_padrao", "ic_inf", "ic_sup", "n_obs", "metodo"]
Z95 = 1.959963984540054


class SemIncerteza(ValueError):
    """Parâmetro estimado sem erro-padrão nem intervalo."""


def _hash_codigo() -> str:
    h = hashlib.sha256()
    for arq in sorted(Path(__file__).parent.glob("*.py")):
        h.update(arq.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def versao_codigo() -> dict:
    def git(*a):
        r = subprocess.run(["git", *a], cwd=RAIZ, capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else ""

    return {"pacote": getattr(prismo, "__version__", ""), "commit": git("rev-parse", "HEAD"),
            "arvore_limpa": git("status", "--porcelain") == "", "sha256_calibragem": _hash_codigo()}


class ConjuntoParametros:
    def __init__(self, data_base: date, semente: int, config: dict | None = None, raiz: Path | None = None):
        self.data_base, self.semente, self.config = data_base, semente, config or {}
        self.dir = Path(raiz or DIR_PUBLICOS / "calibragem") / data_base.isoformat()
        self._parametros: list[dict] = []
        self.tabelas: dict[str, pd.DataFrame] = {}
        self.premissas: list[str] = []
        self.insumos: dict[str, dict] = {}
        self.manifesto: dict = {}

    # ------------------------------------------------------------------ escrita
    def parametro(self, modulo: str, nome: str, celula: str, estimativa: float, n_obs: float, metodo: str,
                  erro_padrao: float | None = None, ic: tuple[float, float] | None = None) -> None:
        """Registra um parâmetro; sem `ic`, o intervalo é o normal de 95% a partir do erro-padrão."""
        ep = np.nan if erro_padrao is None else float(erro_padrao)
        if ic is None:
            ic = (estimativa - Z95 * ep, estimativa + Z95 * ep)
        if not (np.isfinite(ep) or np.isfinite(ic).all()):
            raise SemIncerteza(f"{modulo}/{nome}/{celula}: sem erro-padrão nem intervalo")
        if not np.isfinite(estimativa):
            raise ValueError(f"{modulo}/{nome}/{celula}: estimativa não finita")
        self._parametros.append(dict(zip(COLUNAS, (modulo, nome, celula, float(estimativa), ep, float(ic[0]),
                                                   float(ic[1]), float(n_obs), metodo))))

    def anexar(self, outro: "ConjuntoParametros", sufixo: str, tabelas: list[str]) -> None:
        """Guarda uma versão alternativa: parâmetros em <módulo><sufixo> e as tabelas pedidas em <tabela><sufixo>."""
        self._parametros += [{**p, "modulo": p["modulo"] + sufixo} for p in outro._parametros]
        self.tabelas |= {t + sufixo: outro.tabelas[t] for t in tabelas}

    def premissa(self, texto: str) -> None:
        if texto not in self.premissas:
            self.premissas.append(texto)

    def insumo(self, nome: str, caminho: Path, data_base_fonte: str) -> None:
        self.insumos[nome] = {"arquivo": Path(caminho).name, "data_base": data_base_fonte,
                              "sha256": sha256_arquivo(Path(caminho))}

    @property
    def parametros(self) -> pd.DataFrame:
        return pd.DataFrame(self._parametros, columns=COLUNAS)

    def valor(self, nome: str, celula: str) -> float:
        p = self.parametros
        return float(p[(p.nome == nome) & (p.celula == celula)].estimativa.iloc[0])

    @property
    def versao(self) -> str:
        """Hash dos insumos, da configuração, da semente e do código: mesma entrada, mesma versão."""
        base = {"insumos": {k: v["sha256"] for k, v in sorted(self.insumos.items())}, "config": self.config,
                "semente": self.semente, "codigo": _hash_codigo()}
        return hashlib.sha256(json.dumps(base, sort_keys=True, default=str).encode()).hexdigest()[:12]

    def salvar(self) -> Path:
        anterior = self.dir / "manifesto.json"
        if anterior.is_file():
            velha = json.loads(anterior.read_text(encoding="utf-8"))["versao"]
            if velha != self.versao:
                destino = self.dir / "versoes" / velha
                if not destino.exists():
                    destino.mkdir(parents=True)
                    for item in ("parametros.parquet", "tabelas", "premissas.json", "manifesto.json"):
                        if (self.dir / item).exists():
                            shutil.move(str(self.dir / item), str(destino / item))
        (self.dir / "tabelas").mkdir(parents=True, exist_ok=True)
        self.parametros.to_parquet(self.dir / "parametros.parquet", index=False)
        for nome, t in self.tabelas.items():
            t.to_parquet(self.dir / "tabelas" / f"{nome}.parquet", index=False)
        self._json("premissas.json", self.premissas)
        self.manifesto = {
            "versao": self.versao, "data_base": self.data_base.isoformat(), "semente": self.semente,
            "calibrado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"), "codigo": versao_codigo(),
            "config": self.config, "insumos": self.insumos, "n_parametros": len(self._parametros),
            "tabelas": {n: len(t) for n, t in self.tabelas.items()},
            "sha256_parametros": hash_quadro(self.parametros)}
        self._json("manifesto.json", self.manifesto)
        return self.dir

    def _json(self, nome: str, obj) -> None:
        (self.dir / nome).write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def hash_quadro(df: pd.DataFrame) -> str:
    """Hash do conteúdo (12 casas significativas), independente do formato do arquivo."""
    return hashlib.sha256(df.to_csv(index=False, float_format="%.12g").encode()).hexdigest()


def carregar(data_base: date, raiz: Path | None = None) -> ConjuntoParametros:
    pasta = Path(raiz or DIR_PUBLICOS / "calibragem") / data_base.isoformat()
    m = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    c = ConjuntoParametros(data_base, m["semente"], m["config"], raiz)
    c._parametros = pd.read_parquet(pasta / "parametros.parquet").to_dict("records")
    c.tabelas = {a.stem: pd.read_parquet(a) for a in sorted((pasta / "tabelas").glob("*.parquet"))}
    c.premissas = json.loads((pasta / "premissas.json").read_text(encoding="utf-8"))
    c.insumos, c.manifesto = m["insumos"], m
    return c
