"""python -m prismo.calibragem rodar --config config/calibragem.yaml [--publicar]
python -m prismo.calibragem comparar --base <base.csv> --data-base 2026-09-30 [--escala <escala_rating.csv>]"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from prismo.calibragem import (ccf, cenarios, conjunto, correlacao_filme, correlacao_pj, escala, fator_especifico, fator_residual, lgd, macro, pd_mercado, quebra, regimes,
                               relatorio, residual_motor, satelites, sensibilidades, taxas_default, validacao, visao)
from prismo.calibragem.config import CalibragemConfig, carregar
from prismo.coleta import focus, ifdata
from prismo.coleta.comum import RAIZ, Contexto


def _mercado(ctx: Contexto, conj: conjunto.ConjuntoParametros) -> pd.DataFrame:
    """EDF até a data-base, mapeamento e estrutura a termo; registra parâmetros e premissas."""
    mapa = pd_mercado.obter_mapeamento(ctx)
    cov = pd_mercado.covariancia_mapa(pd.read_parquet(Path(ctx.dir) / "snapshot_kmv" / "kmv_painel.parquet"), mapa)
    tudo = pd_mercado.tabela_edf(ctx, mapa)
    corte = pd.Timestamp(conj.data_base)
    edf = tudo[tudo.data <= corte].reset_index(drop=True)
    for nome, v, s in zip(("edf_constante", "edf_dd"), mapa["coef"], mapa["ep"]):
        conj.parametro("pd_mercado", nome, "listadas", v, mapa["n"], "logit do KMV sobre defaults observados em 12 meses, "
                       "agrupado por companhia", erro_padrao=s)
    ult = edf[edf.data == edf.data.max()]
    termo = pd_mercado.estrutura_a_termo(ult, mapa, cov)
    med = termo[termo.usar].groupby("horizonte_anos")[["pd_rn_acumulada", "edf_acumulada", "ic_inf", "ic_sup"]].median().reset_index()
    for r in med.itertuples():
        conj.parametro("pd_mercado", "edf_acumulada_mediana", f"{r.horizonte_anos} anos", r.edf_acumulada, int(ult.usar.sum()),
                       "Merton com horizonte T e mapa DD→EDF anualizado; intervalo pela covariância do logit",
                       ic=(r.ic_inf, r.ic_sup))
    direta = tudo[tudo.tipo_edf == "EDF direta"]
    conf = pd.DataFrame([{"linhas_edf_direta": len(direta), "primeira_data": str(direta.data.min())[:10],
                          "dif_maxima_do_mapeamento": float((direta.edf - direta.edf_conferida).abs().max()),
                          "usadas_ate_a_data_base": int((direta.data <= corte).sum())}])
    conj.tabelas |= {"edf": edf, "estrutura_termo": termo, "estrutura_termo_resumo": med, "edf_conferencia": conf}
    conj.premissa(f"EDF direta só existe a partir de {conf.primeira_data[0]}, depois da data-base: não entra; até a data-base "
                  f"toda EDF é derivada do mesmo mapa DD→EDF (diferença máxima nas {len(direta)} linhas diretas: "
                  f"{conf.dif_maxima_do_mapeamento[0]:.1e}).")
    conj.premissa(f"O mapa DD→EDF foi estimado em {mapa['estimado_em']} com defaults de {mapa['periodo'][0]} a "
                  f"{mapa['periodo'][1]} ({mapa['defaults']} em {mapa['n']} observações).")
    conj.premissa("EDF com preço congelado, σ_E pouco confiável (menos de 60% dos pregões) ou Merton degenerado fica fora de "
                  "medianas, escala e ancoragem.")
    conj.premissa("Estrutura a termo: a DD de horizonte T passa pelo mapa de 12 meses, lido como taxa anualizada do prazo.")
    return edf


SEM_CORRECAO, SALTO_ESTIMADO = "_sem_correcao", "_salto_estimado"


def _taxas_e_satelites(ctx: Contexto, cfg: CalibragemConfig, edf: pd.DataFrame, m: pd.DataFrame,
                       conj: conjunto.ConjuntoParametros) -> pd.DataFrame:
    """Taxas e satélites em três versões: sem correção da quebra de 2025, com o salto estimado e com a correção padrão."""
    bruto = conjunto.ConjuntoParametros(conj.data_base, conj.semente)
    est0 = taxas_default.calibrar(ctx, cfg.taxas, edf, bruto)
    satelites.calibrar(cfg.satelites, est0, m, bruto)
    testes = quebra.testar(est0, m, cfg.quebra, cfg.satelites)
    est = taxas_default.calibrar(ctx, cfg.taxas, edf, conj, (testes, est0, cfg.quebra.mes))
    quebra.registrar(testes, cfg.quebra, conj)
    satelites.calibrar(cfg.satelites, est, m, conj)
    conj.anexar(bruto, SEM_CORRECAO, ["pd_celula", "pd_celula_mensal", "fatores", "satelites_coeficientes", "satelites_diagnosticos"])
    outra = conjunto.ConjuntoParametros(conj.data_base, conj.semente)
    est1 = taxas_default.calibrar(ctx, cfg.taxas, edf, outra, (testes.assign(correcao_logit=testes.delta_logit), est0, cfg.quebra.mes))
    satelites.calibrar(cfg.satelites, est1, m, outra)
    conj.anexar(outra, SALTO_ESTIMADO, ["pd_celula", "pd_celula_mensal", "fatores", "satelites_coeficientes", "satelites_diagnosticos"])
    tc, det = satelites.teste_condicional(cfg.satelites, est, m)
    conj.tabelas |= {"teste_condicional": tc, "teste_condicional_mensal": det,
                     "teste_condicional_resumo": satelites.resumo_condicional(tc)}
    conj.premissa(f"Teste condicional: seleção e estimação refeitas só com o treino, com uma variável a cada "
                  f"{cfg.satelites.meses_por_variavel} meses (o treino até 12/2014 tem {tc.meses_treino.min()} meses); intervalo de 95% com a "
                  "variância do resíduo e a dos coeficientes.")
    return est


def _insumos(ctx: Contexto, conj: conjunto.ConjuntoParametros) -> None:
    pub, db = Path(ctx.dir), conj.data_base.isoformat()
    for corte in ("modalidade", "pj_cnae"):
        for a in range(2012, conj.data_base.year + 1):
            conj.insumo(f"scrdata/{corte}_{a}", pub / "scrdata" / f"{corte}_{a}.parquet", min(f"{a}-12-31", db))
    for nome, arq, ref in (("sgs", "sgs/series.parquet", db), ("focus", "focus/expectativas_anuais.parquet", db),
                           ("macro_ext", "macro_ext/series.parquet", db), ("kmv/edf_historico", "kmv/edf_historico.parquet", db),
                           ("kmv/cadastro", "kmv/cadastro.parquet", "cadastro atual"),
                           ("kmv/painel", "snapshot_kmv/kmv_painel.parquet", db),
                           ("kmv/escores", "snapshot_kmv/escores_painel.parquet", db),
                           ("retornos", "retornos/companhias_mensal.parquet", db),
                           ("kmv/mapa_edf", f"snapshot_kmv/{pd_mercado.ARQ_CALIBRAGEM}", "2025-09-30")):
        conj.insumo(nome, pub / arq, ref)
    for arq in sorted((pub / ifdata.FONTE).glob("valores_*.parquet")):
        am = int(arq.stem.split("_")[1])
        if am <= 202412:
            conj.insumo(f"ifdata/{am}", arq, str(ifdata.fim_trimestre(am)))


def calibrar(cfg: CalibragemConfig, ctx: Contexto | None = None, raiz: Path | None = None):
    """Roda as Partes 2 a 6; devolve (conjunto, macro, resultado dos regimes) sem gravar."""
    ctx = ctx or Contexto()
    conj = conjunto.ConjuntoParametros(cfg.data_base, cfg.semente, cfg.model_dump(mode="json"), raiz)
    edf = _mercado(ctx, conj)
    sgs = ctx.ler("sgs", "series")
    m, emendas = macro.montar(sgs, cfg.data_base)
    est = _taxas_e_satelites(ctx, cfg, edf, m, conj)
    escala.calibrar(ctx, cfg.escala, edf, est, conj, taxas_default.ler_atraso(ctx, cfg.data_base), cfg.taxas.permanencia_meses)
    conj.tabelas["emendas"] = pd.DataFrame(emendas)
    conj.tabelas["macro_mensal"] = m.reset_index().astype({"mes": str})
    ext = ctx.ler("macro_ext", "series")
    x = ext[(ext.id == "cds_5a") & (pd.to_datetime(ext.date) <= pd.Timestamp(cfg.data_base))]
    col = next(c for c in x.columns if c not in ("id", "date") and np.issubdtype(x[c].dtype, np.number))
    apoio = x.groupby(pd.PeriodIndex(pd.to_datetime(x.date), freq="M"))[col].mean()
    foc = focus.vigentes(ctx.ler("focus", "expectativas_anuais"), cfg.data_base.isoformat())
    reg = regimes.calibrar(cfg.regimes, m, conj, foc, macro._mensal(sgs, macro.CAMBIO, pd.Timestamp(cfg.data_base)), apoio)
    correlacao_pj.calibrar(ctx, cfg.correlacao_pj, m, reg, conj)
    correlacao_filme.calibrar(cfg.correlacao_filme, est, m, reg, conj)
    fator_residual.calibrar(cfg.fator_residual, conj)
    satelites.sensibilidade_elasticidade(m, conj)
    cenarios.calibrar(ctx, cfg.regimes, reg, sgs, conj)
    lgd.calibrar(ctx, cfg.lgd, m, reg, sgs, conj)
    ccf.calibrar(cfg.ccf, conj)
    validacao.calibrar(ctx, cfg.validacao, edf, est, conj)
    residual_motor.calibrar(cfg, conj)
    sensibilidades.calibrar(conj)
    fator_especifico.registrar(ctx, conj)
    _insumos(ctx, conj)
    return conj, m, reg


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="prismo.calibragem")
    sub = ap.add_subparsers(dest="acao", required=True)
    r = sub.add_parser("rodar", help="calibra, grava o conjunto versionado e o relatório")
    r.add_argument("--config", default=str(RAIZ / "config" / "calibragem.yaml"))
    r.add_argument("--publicar", action="store_true", help="grava a escala nos domínios usados pelo gerador")
    c = sub.add_parser("comparar", help="PD de mercado x PD interna de uma base")
    c.add_argument("--base", required=True)
    c.add_argument("--escala", help="escala_rating do banco; sem ela, usa o campo pd_interna")
    c.add_argument("--data-base", required=True, type=date.fromisoformat)
    a = ap.parse_args(argv)
    if a.acao == "rodar":
        conj, m, _ = calibrar(carregar(a.config))
        print("conjunto:", conj.salvar(), conj.versao)
        if a.publicar:
            escala.publicar(conj)
        print("relatório:", relatorio.gerar(conj, m))
        return 0
    conj = conjunto.carregar(a.data_base)
    base = pd.read_csv(a.base, dtype=str, encoding="utf-8-sig")
    esc = pd.read_csv(a.escala, dtype=str, encoding="utf-8-sig") if a.escala else None
    t = visao.comparar_visoes(visao.atribuir_pd(base, conj, esc))
    destino = RAIZ / "saida" / "calibragem" / a.data_base.isoformat() / f"visoes_{Path(a.base).stem}.csv"
    destino.parent.mkdir(parents=True, exist_ok=True)
    t.to_csv(destino, index=False, encoding="utf-8-sig")
    print(t.round(5).to_string(index=False))
    print("gravado:", destino)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
