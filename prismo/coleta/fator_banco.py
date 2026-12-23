"""B3. Fator específico do banco por modalidade: atraso do banco (IF.data) sobre o do sistema (SCR.data).

Medida: vencido a partir de 15 dias / carteira da modalidade. É a única de atraso que o IF.data publica por
modalidade (relatórios 11 e 13); o SCR.data tem a mesma no fechamento do mesmo trimestre. A inadimplência acima de 90
dias não existe por modalidade no IF.data. IF.data: conglomerado financeiro até 12/2024 e prudencial depois.

Estimação (Bayes empírico em log, por modalidade, trimestres desde 03/2014):
  y_bt = ln(taxa do banco / taxa do sistema), com a taxa do banco não abaixo de PISO;
  m_b = média de y_bt com peso 2^(-idade/MEIA_VIDA), idade em trimestres até a data (padrão); a média simples desde
  2014 é a sensibilidade (`fator_media`);
  s_b² = variância no tempo; n_ef = (Σpesos)²/Σpesos²·(1 - ρ)/(1 + ρ), mínimo 1, ρ = autocorrelação de 1ª ordem (0 a 0,9);
  variância de m_b: v_b = max(s_b², s²(saldo)) / n_ef, em que s²(saldo) é a volatilidade típica das carteiras do mesmo
  tamanho (regressão de ln s² em ln saldo entre os bancos): carteira pequena tem mais ruído;
  τ² (dispersão verdadeira entre bancos) = variância ponderada de m_b menos a média de v_b (momentos);
  peso w = τ²/(τ² + v_b);  fator = exp(w·m_b);  IC 95% = exp(w·m_b ± 1,96·√(w·v_b)).
Fator > 1: o banco atrasa mais que o sistema na modalidade.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from prismo.base import layout
from prismo.coleta import ifdata, scrdata
from prismo.coleta.comum import Contexto, ErroColeta, SemCache, log

FONTE = "fator_banco"
DESDE = 201403
VENCIDO = "vencido a partir de 15 dias"
PISO = 1e-4            # taxa mínima do banco (0,01%) antes do log
MIN_TRIMESTRES = 8
MEIA_VIDA = 4.0        # trimestres
MIN_SALDO = 50e6       # R$: carteiras menores não entram na estimação de τ²
CHAVE_PERFIL = "fator_especifico"


def _modalidades() -> pd.DataFrame:
    return layout.tabela_dominio("dominios/modalidades.csv")[["codigo", "tipo_pessoa", "grupo_ifdata"]]


def atraso_bancos(valores: pd.DataFrame, cad: pd.DataFrame, anomes: int) -> pd.DataFrame:
    """(entidade = CNPJ da líder, modalidade, saldo, vencido) do trimestre."""
    tab = _modalidades()
    mapa = {(ifdata.REL_PF if r.tipo_pessoa == "PF" else ifdata.REL_PJ, r.grupo_ifdata): r.codigo
            for r in tab.itertuples()}
    d = valores[valores.relatorio.isin([ifdata.REL_PF, ifdata.REL_PJ]) & valores.grupo.ne("")]
    coluna = d.coluna.str.lower()
    d = d.assign(campo=np.where(coluna.eq("total"), "saldo", np.where(coluna.eq(VENCIDO), "vencido", None)))
    d = d.dropna(subset=["campo"])
    d["modalidade"] = [mapa.get((r, g)) for r, g in zip(d.relatorio, d.grupo)]
    d = d.dropna(subset=["modalidade"])
    col = "cod_prudencial" if ifdata.tipo_instituicao(anomes) == 1 else "cod_financeiro"
    cong = cad[cad[col].notna() & (cad[col] != "")].drop_duplicates(col)
    lider = dict(zip(cong[col], cong.cnpj_lider))
    d["entidade"] = d.cod_inst.map(lider).fillna(d.cod_inst)
    t = d.pivot_table(index=["entidade", "modalidade"], columns="campo", values="saldo", aggfunc="sum")
    t = t.reindex(columns=["saldo", "vencido"]).dropna(subset=["saldo"]).reset_index()
    t["vencido"] = t.vencido.fillna(0.0)
    return t[t.saldo > 0]


def atraso_sistema(scr: pd.DataFrame) -> pd.Series:
    """(data_base YYYYMM, modalidade) -> taxa do sistema."""
    d = scr.assign(anomes=scr.data_base.astype(str).str[:7].str.replace("-", "").astype(int))
    g = d.groupby(["anomes", "modalidade"])[["vencido_acima_15d", "carteira_ativa"]].sum()
    return (g.vencido_acima_15d / g.carteira_ativa).where(g.carteira_ativa > 0)


def painel(ctx: Contexto, ate: int) -> tuple[pd.DataFrame, dict]:
    """Painel banco x modalidade x trimestre e a conferência IF.data agregado / SCR.data."""
    anos = sorted({a // 100 for a in ifdata.trimestres(DESDE, ate)})
    partes = []
    for ano in anos:
        try:
            partes.append(ctx.ler(scrdata.FONTE, f"modalidade_{ano}")[
                ["data_base", "modalidade", "carteira_ativa", "vencido_acima_15d"]])
        except SemCache:
            log.warning("fator do banco: SCR.data %s fora do cache", ano)
    if not partes:
        raise ErroColeta("sem SCR.data no cache: rode `python -m prismo.coleta bcb`")
    sistema = atraso_sistema(pd.concat(partes, ignore_index=True))
    linhas, confere = [], []
    for anomes in ifdata.trimestres(DESDE, ate):
        try:
            v, cad = ifdata.valores(ctx, anomes), ifdata.cadastro(ctx, anomes)
        except SemCache:
            continue
        if v is None or anomes not in sistema.index.get_level_values(0):
            continue
        t = atraso_bancos(v, cad, anomes).assign(anomes=anomes)
        t["taxa_sistema"] = t.modalidade.map(sistema.loc[anomes])
        agg = t.groupby("modalidade")[["vencido", "saldo"]].sum()
        confere.append((agg.vencido / agg.saldo / sistema.loc[anomes]).dropna())
        linhas.append(t.dropna(subset=["taxa_sistema"]))
    if not linhas:
        raise ErroColeta("sem IF.data no cache para o fator do banco")
    p = pd.concat(linhas, ignore_index=True)
    p["razao"] = p.vencido / p.saldo / p.taxa_sistema
    p["y"] = np.log(np.maximum(p.vencido / p.saldo, PISO) / p.taxa_sistema)
    c = pd.concat(confere)
    return p, {"mediana_ifdata_sobre_scr": c.groupby(level=0).median().round(3).to_dict()}


def _estatisticas(p: pd.DataFrame, meia_vida: float | None) -> pd.DataFrame:
    linhas = []
    datas = np.sort(p.anomes.unique())
    idade = dict(zip(datas, len(datas) - 1 - np.arange(len(datas))))
    for (ent, mod), g in p.sort_values("anomes").groupby(["entidade", "modalidade"]):
        y = g.y.to_numpy()
        n = len(y)
        s2 = float(y.var(ddof=1)) if n > 1 else np.nan
        rho = 0.0
        if n > 3 and s2 > 0:
            rho = float(np.clip(np.corrcoef(y[:-1], y[1:])[0, 1], 0.0, 0.9))
        w = np.ones(n) if meia_vida is None else 0.5 ** (g.anomes.map(idade).to_numpy(float) / meia_vida)
        linhas.append({"entidade": ent, "modalidade": mod, "n": n, "m": float(np.average(y, weights=w)), "s2": s2, "rho": rho,
                       "n_ef": max(w.sum() ** 2 / (w ** 2).sum() * (1 - rho) / (1 + rho), 1.0), "saldo_medio": float(g.saldo.mean()),
                       "saldo": float(g.saldo.iloc[-1]), "razao_ultima": float(g.razao.iloc[-1]),
                       "razao_media": float(g.razao.mean()), "desvio_razao": float(g.razao.std(ddof=1)) if n > 1
                       else np.nan, "desde": int(g.anomes.min()), "ate": int(g.anomes.max())})
    return pd.DataFrame(linhas)


def fatores(p: pd.DataFrame, entidade: str, meia_vida: float | None = MEIA_VIDA, estatisticas: pd.DataFrame | None = None) -> pd.DataFrame:
    """Uma linha por modalidade do banco, com o fator encolhido e o intervalo. `meia_vida=None`: média simples.
    `estatisticas` reaproveita as de todos os bancos, já calculadas com o mesmo painel."""
    e = _estatisticas(p, meia_vida) if estatisticas is None else estatisticas
    out = []
    for mod, g in e.groupby("modalidade"):
        if entidade not in set(g.entidade):
            continue
        ref = g[(g.n >= MIN_TRIMESTRES) & (g.saldo_medio >= MIN_SALDO) & g.s2.gt(0)]
        eu = g[g.entidade == entidade].iloc[0]
        if len(ref) < 5:
            out.append({**eu.to_dict(), "peso": 0.0, "fator": 1.0, "ic_inf": 1.0, "ic_sup": 1.0, "tau2": 0.0,
                        "bancos_referencia": len(ref)})
            continue
        b, a = np.polyfit(np.log(ref.saldo_medio), np.log(ref.s2), 1)
        if b >= 0:  # sem relação decrescente com o tamanho: volatilidade típica constante
            b, a = 0.0, float(np.log(ref.s2).mean())

        def tipico(saldo, a=a, b=b):
            return np.exp(a + b * np.log(saldo))

        v_ref = np.maximum(ref.s2, tipico(ref.saldo_medio)) / ref.n_ef
        peso_ref = 1.0 / (v_ref + ref.m.var(ddof=1))
        media = float(np.average(ref.m, weights=peso_ref))
        tau2 = max(float(np.average((ref.m - media) ** 2, weights=peso_ref) - np.average(v_ref, weights=peso_ref)),
                   0.0)
        s2 = eu.s2 if np.isfinite(eu.s2) else 0.0
        v = max(s2, float(tipico(eu.saldo_medio))) / eu.n_ef
        w = tau2 / (tau2 + v) if tau2 + v > 0 else 0.0
        centro, meia = w * eu.m, 1.96 * np.sqrt(w * v)
        out.append({**eu.to_dict(), "peso": w, "fator": float(np.exp(centro)), "ic_inf": float(np.exp(centro - meia)),
                    "ic_sup": float(np.exp(centro + meia)), "tau2": tau2, "bancos_referencia": len(ref)})
    return pd.DataFrame(out)


def coletar(ctx: Contexto, cnpj: str, ate: int, dados: tuple[pd.DataFrame, dict] | None = None) -> pd.DataFrame:
    """Fator na data `ate` (YYYYMM), só com trimestres até ela; `dados` reaproveita um painel já montado."""
    p, confere = dados or painel(ctx, ate)
    p = p[p.anomes <= ate]
    f = fatores(p, cnpj)
    if f.empty:
        raise ErroColeta(f"CNPJ {cnpj} sem carteira por modalidade no IF.data")
    media = fatores(p, cnpj, None).set_index("modalidade")[["fator", "ic_inf", "ic_sup", "peso"]].add_suffix("_media")
    f = f.join(media, on="modalidade").assign(meia_vida=MEIA_VIDA)
    f = f.drop(columns="entidade").sort_values("saldo", ascending=False).reset_index(drop=True)
    ctx.salvar(f, FONTE, f"{cnpj}_{ate}", ifdata.BASE, str(ate), cnpj=cnpj, medida=VENCIDO, conferencia=confere)
    return f


def bloco_perfil(f: pd.DataFrame, atual: int) -> dict:
    """O que vai para o perfil: só modalidades com carteira no último trimestre."""
    return {
        "medida": "vencido a partir de 15 dias sobre a carteira: banco (IF.data) / sistema (SCR.data)",
        "desde": int(f.desde.min()), "ate": int(atual), "ic": 0.95, "meia_vida_trimestres": MEIA_VIDA,
        "modalidades": {x.modalidade: {"fator": round(x.fator, 6), "ic_inf": round(x.ic_inf, 6),
                                       "ic_sup": round(x.ic_sup, 6), "peso_dados": round(x.peso, 6),
                                       "trimestres": int(x.n), "saldo": float(x.saldo),
                                       **({"fator_media_desde_2014": round(x.fator_media, 6)} if "fator_media" in f else {})}
                        for x in f[f.ate == atual].itertuples()},
    }


def anexar_ao_perfil(ctx: Contexto, arquivo: Path) -> bool:
    """Grava no JSON {cnpj}_{data}.json o fator da mesma data, se calculado. O PerfilBanco ignora a chave."""
    arquivo = Path(arquivo)
    cnpj, data = arquivo.stem.split("_", 1)
    nome = f"{cnpj}_{data[:4]}{data[5:7]}"
    if not arquivo.is_file() or not ctx.caminho(FONTE, nome).is_file():
        return False
    f = ctx.ler(FONTE, nome)
    perfil = json.loads(arquivo.read_text(encoding="utf-8"))
    perfil[CHAVE_PERFIL] = bloco_perfil(f, int(f.ate.max()))
    arquivo.write_text(json.dumps(perfil, indent=2, ensure_ascii=False), encoding="utf-8")
    return True
