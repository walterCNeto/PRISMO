"""Itens B1–B6: o que o PRISMO aproveita dos projetos irmãos (somente leitura, via snapshot) e das fontes deles.

Cada item é independente: a falha de um não impede os outros. Ver docs/reaproveitamento.md.
"""
from __future__ import annotations

from pathlib import Path

from prismo.coleta import (capital_regulatorio, cenarios_icaap, climatico, cvm, eventos, fator_banco, ifdata,
                           sinais, snapshot, spreads)
from prismo.coleta.comum import Contexto, ErroColeta, SemCache, log

BANCOS_PROVA_REAL = ["60872504", "62232889", "37395399"]  # os de scripts/prova_real.py


def _snap(ctx: Contexto, fonte: str, repo: str) -> Path:
    origem = {"KMV": snapshot.DIR_KMV, "DadosMercadoEstr": snapshot.DIR_DADOS_MERCADO,
              "RiscosClimaticos": snapshot.DIR_RISCOS_CLIMATICOS}[repo]
    return snapshot.copiar(ctx, fonte, origem, snapshot.PADROES_REAPROVEITAMENTO[repo])


def _spreads(ctx, cnpjs, ate):
    o = spreads.coletar(ctx, _snap(ctx, "reuso_kmv", "KMV"))
    c = o["curva"]
    return f"{c.data.nunique()} datas, {c.data.min()} a {c.data.max()}, {c.nivel.nunique()} níveis"


def _capital(ctx, cnpjs, ate):
    feitos = []
    for cnpj in cnpjs:
        d = capital_regulatorio.coletar(ctx, cnpj, ate)
        feitos.append(f"{cnpj}: {len(d)} datas, {d.data_base.iloc[0]} a {d.data_base.iloc[-1]}, "
                      f"Basileia {d.indice_basileia.iloc[-1]:.3f}")
    return "; ".join(feitos)


def _fator(ctx, cnpjs, ate):
    dados = fator_banco.painel(ctx, ate)
    perfis, anexados = Path(ctx.dir) / "perfis", 0
    for cnpj in cnpjs:
        try:
            fator_banco.coletar(ctx, cnpj, ate, dados)
        except ErroColeta as exc:
            log.warning("fator do banco: %s", exc)
            continue
        for arq in sorted(perfis.glob(f"{cnpj}_????-??-??.json")):
            anomes = int(arq.stem[-10:-6] + arq.stem[-5:-3])
            if anomes <= ate:
                if anomes != ate:
                    fator_banco.coletar(ctx, cnpj, anomes, dados)
                anexados += fator_banco.anexar_ao_perfil(ctx, arq)
    p = dados[0]
    return f"{p.anomes.nunique()} trimestres, {p.anomes.min()} a {p.anomes.max()}; {anexados} perfis atualizados"


def _cenarios(ctx, cnpjs, ate):
    d = cenarios_icaap.coletar(ctx, _snap(ctx, "reuso_dme", "DadosMercadoEstr"))
    return f"{d.cenario.nunique()} cenários, {d.mes.min()} a {d.mes.max()}"


def _climatico(ctx, cnpjs, ate):
    d = climatico.coletar(ctx, _snap(ctx, "reuso_ngfs", "RiscosClimaticos"))
    return f"{d.cenario.nunique()} cenários, {d.secao.nunique()} seções CNAE, {d.ano.min()} a {d.ano.max()}"


def _sinais(ctx, cnpjs, ate):
    snap = _snap(ctx, "reuso_kmv", "KMV")
    d = sinais.enriquecer(ctx.ler(eventos.FONTE, "default"), snap)
    ctx.salvar(d, eventos.FONTE, "default", cvm.BASE, f"{d.data.max():%Y-%m-%d}")
    d.to_csv(ctx.caminho(eventos.FONTE, "default").with_suffix(".csv"), index=False, encoding="utf-8-sig",
             float_format="%.6f")
    t = sinais.tabela_sinais(d, snap)
    ctx.salvar(t, eventos.FONTE, "sinais", snap.as_posix(), f"{d.data.max():%Y-%m-%d}")
    t.to_csv(ctx.caminho(eventos.FONTE, "sinais").with_suffix(".csv"), index=False, encoding="utf-8-sig",
             float_format="%.6f")
    z = d.z_altman_em.notna().sum() if "z_altman_em" in d else 0
    s = d.sinal_residuo_bps.notna().sum() if "sinal_residuo_bps" in d else 0
    return f"{len(d)} eventos (nenhum novo), {z} com Z-score, {s} com sinal de mercado; {len(t)} sinais à parte"


ITENS = {"B1 spreads": _spreads, "B2 capital": _capital, "B3 fator do banco": _fator,
         "B4 cenários ICAAP": _cenarios, "B5 NGFS": _climatico, "B6 eventos e sinais": _sinais}


def executar(ctx: Contexto, cnpj: str, ate: int | None = None) -> tuple[dict[str, str], list[str]]:
    """(resumo por item, erros). `ate`: último trimestre (YYYYMM) de capital e fator."""
    ate = ate or ultimo_trimestre(ctx)
    cnpjs = list(dict.fromkeys([cnpj, *BANCOS_PROVA_REAL]))
    feitos, erros = {}, []
    for nome, item in ITENS.items():
        try:
            feitos[nome] = item(ctx, cnpjs, ate)
        except (ErroColeta, SemCache, OSError) as exc:
            erros.append(f"{nome}: {exc}")
    return feitos, erros


def ultimo_trimestre(ctx: Contexto) -> int:
    """Último trimestre com IF.data em cache."""
    achados = sorted(int(p.stem.rsplit("_", 1)[1]) for p in (Path(ctx.dir) / ifdata.FONTE).glob("valores_*.parquet"))
    if not achados:
        raise ErroColeta("sem IF.data no cache: rode `python -m prismo.coleta perfil`")
    return achados[-1]
