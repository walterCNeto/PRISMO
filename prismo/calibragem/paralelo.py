"""Execução em processos das partes independentes da calibragem. O resultado não depende do número de processos."""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from typing import Callable, Iterable

MAX_PROCESSOS = 4
UMA_THREAD = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")


def mapear(f: Callable, tarefas: Iterable[tuple], processos: int | None = None) -> list:
    """[f(*t) for t in tarefas], na mesma ordem. `f` precisa ser função de módulo."""
    tarefas = list(tarefas)
    n = min(processos or MAX_PROCESSOS, max((os.cpu_count() or 2) - 1, 1), len(tarefas))
    if n <= 1:
        return [f(*t) for t in tarefas]
    antes = {v: os.environ.get(v) for v in UMA_THREAD}
    os.environ.update(dict.fromkeys(UMA_THREAD, "1"))  # herdado pelos filhos: sem disputa de threads da álgebra linear
    try:
        with ProcessPoolExecutor(n) as ex:
            return list(ex.map(f, *zip(*tarefas), chunksize=max(len(tarefas) // (4 * n), 1)))
    finally:
        for v, x in antes.items():
            os.environ.pop(v) if x is None else os.environ.update({v: x})
