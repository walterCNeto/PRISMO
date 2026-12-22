"""Perfil agregado real de um banco a partir do IF.data, com conciliação explícita.

O perímetro do perfil é a carteira DOMÉSTICA: o exterior é excluído do saldo (não é redistribuído).
Os relatórios do IF.data não somam entre si ("não informado", perímetros). Cada abertura é reescalada
ao saldo doméstico e a diferença original contra ele fica registrada. Abertura que o banco
não tem é preenchida com a composição agregada (ponderada por saldo) do mesmo segmento.

O IF.data não traz tudo o que o PerfilBanco pede:
- UF: o IF.data informa região; a divisão por UF usa o SCR.data do mesmo segmento e mês;
- CNAE: "Outros" e "SIUP" são grupos; a divisão em seções usa o SCR.data do mesmo segmento e mês;
- MEI: não há abertura; "Micro" vai inteiro para ME;
- garantia: não existe no IF.data; é derivada das modalidades pelas premissas do gerador;
- estágio (Res. CMN 4.966): não é publicado; é APROXIMADO (ver FORMULA_ESTAGIO_2 e _3). O rating AA–H vai
  até 12/2024.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from prismo.base import _tabelas_gerador as tb
from prismo.base import layout
from prismo.base.perfil import RATINGS, PerfilBanco
from prismo.coleta import ifdata, scrdata
from prismo.coleta.comum import Contexto, ErroColeta, log

FONTE = "perfis"
LIMIAR_ALERTA = 5.0  # % de diferença original que dispara alerta
FORMULA_ESTAGIO_3 = ("Estágio 3 (aproximação) = 'Ativos problemáticos' do relatório 16 do IF.data / carteira doméstica "
                     "(Total Geral - Total Exterior) do banco.")
FORMULA_ESTAGIO_2 = ("Estágio 2 (aproximação) = [max(vencido acima de 15 dias - inadimplida arrastada, 0), somado linha "
                     "a linha + (ativo problemático - inadimplida arrastada)] / carteira ativa, do SCR.data por "
                     "segmento e tipo de cliente, ponderado por PF/PJ do banco. O SCR.data não separa o atraso de "
                     "15-90 dias: o primeiro termo é um piso.")
RESSALVA_ESTAGIO = ("Atenção: o termo (ativo problemático - inadimplida arrastada) do estágio 2 também está contido "
                    "nos ativos problemáticos do estágio 3 (sobreposição da fórmula adotada).")

PF_TOTAL = (ifdata.REL_PF, "", "Total da Carteira de Pessoa Física")
PJ_TOTAL = (ifdata.REL_PJ, "", "Total da Carteira de Pessoa Jurídica")
GERAL = (ifdata.REL_REGIAO, "", "Total Geral")

PORTES = {"Micro": "ME", "Pequena": "EPP", "Média": "MEDIA", "Grande": "GRANDE"}
CNAE_GRUPOS = {
    "Agricultura, Pecuária, Produção Florestal, Pesca e Aquicultura": "A",
    "Industrias Extrativas": "B",
    "Indústrias de Transformação": "C",
    "Serviços Industriais de Utilidade Pública": "DE",
    "Construção": "F",
    "Comércio, Reparação de Veículos Automotores e Motocicletas": "G",
    "Transporte, Armazenagem e Correio": "H",
    "Administração Pública, Defesa e Seguridade Social": "O",
    "Outros": "IJKLMNPQRSTU",
}
REGIOES = {
    "Norte": "AC AM AP PA RO RR TO", "Nordeste": "AL BA CE MA PB PE PI RN SE", "Sudeste": "ES MG RJ SP",
    "Sul": "PR RS SC", "Centro-oeste": "DF GO MS MT",
}
PRAZOS = {  # coluna do IF.data (minúsculas) -> faixa do PRISMO
    "vencido a partir de 15 dias": "ate_90d", "a vencer em até 90 dias": "ate_90d",
    "a vencer entre 91 a 360 dias": "91d_1a", "a vencer entre 361 a 1080 dias": "1a_3a",
    "a vencer entre 1081 a 1800 dias": "3a_5a", "a vencer entre 1801 a 5400 dias": "acima_5a",
    "a vencer acima de 5400 dias": "acima_5a",
}
INDEXADORES = {
    "Prefixado": "PRE", "TCR pré": "PRE", "TRFC pré": "PRE", "Carteira ativa com indexador CDI": "CDI",
    "IPCA": "IPCA", "TR / TBF": "TR", "TCR pós": "OUTRO", "TRFC pós": "OUTRO", "TJLP": "OUTRO", "TLP": "OUTRO",
    "SELIC": "OUTRO", "Libor": "OUTRO", "IGPM": "OUTRO", "IPCC": "OUTRO", "Outras Taxas Pós-Fixadas": "OUTRO",
    "Outras Taxas Flutuantes": "OUTRO", "Outros Índices de Preço": "OUTRO", "Outros Indexadores": "OUTRO",
}
# Carteira de crédito no relatório Ativo (2025+). "Outras operações com características de concessão de
# crédito" ficam fora: sem elas a base bate com a carteira dos relatórios de risco (mediana de 0,996 e
# 81% das instituições dentro de 2% em 09/2026, contra 63% quando entram).
OPERACOES_CREDITO = ["Operações de Crédito", "Operações de Arrendamento Financeiro",
                     "Valores a Receber de Transações de Pagamentos - Usuários Finais (Pós-pago)"]


@dataclass
class Resultado:
    perfil: PerfilBanco
    conciliacao: pd.DataFrame
    banco: ifdata.Banco
    data_base: date
    arquivo: Path

    @property
    def n_imputadas(self) -> int:
        return int((self.conciliacao["situacao"] == "imputada pelo segmento").sum())

    @property
    def maior_desvio(self) -> pd.Series:
        """Linha com a maior diferença original (só aberturas com dado do próprio banco)."""
        proprios = self.conciliacao[self.conciliacao["situacao"] == "própria"]
        return proprios.loc[proprios["diferenca_pct"].abs().idxmax()]


def _serie(vals: pd.DataFrame, codigos) -> pd.Series:
    """(relatorio, grupo, coluna) -> saldo somado das instituições em `codigos`."""
    d = vals[vals["cod_inst"].isin(codigos)]
    return d.groupby(["relatorio", "grupo", "coluna"])["saldo"].sum()


def _v(s: pd.Series, chave) -> float:
    return float(s.get(chave, 0.0))


def _pos(d: dict) -> dict:
    return {k: max(float(v), 0.0) for k, v in d.items()}


# ----------------------------------------------- extratores: (série) -> (categorias, total de referência)

def _domestico(s, rel: int, total: str, exterior: str) -> float:
    """Total do relatório menos a parcela no exterior."""
    return _v(s, (rel, "", total)) - _v(s, (rel, "", exterior))


def _geral(s, rel: int = ifdata.REL_REGIAO) -> float:
    return _domestico(s, rel, "Total Geral", "Total Exterior")


def _pf(s, rel: int = ifdata.REL_PF) -> float:
    return _domestico(s, rel, "Total da Carteira de Pessoa Física", "Total Exterior Pessoa Física")


def _pj(s, rel: int = ifdata.REL_PJ) -> float:
    return _domestico(s, rel, "Total da Carteira de Pessoa Jurídica", "Total Exterior Pessoa Jurídica")


def _tipo_pessoa(s):
    return _pos({"PF": _pf(s), "PJ": _pj(s)}), _geral(s)


def _modalidade(pessoa):
    def f(s):
        rel, total = (ifdata.REL_PF, _pf) if pessoa == "PF" else (ifdata.REL_PJ, _pj)
        tab = layout.tabela_dominio("dominios/modalidades.csv")
        tab = tab[tab["tipo_pessoa"] == pessoa]
        return _pos({r.codigo: _v(s, (rel, r.grupo_ifdata, "Total")) for r in tab.itertuples()}), total(s)
    return f


def _rating(s):
    return _pos({r: _v(s, (ifdata.REL_RISCO, "", r)) for r in RATINGS}), _geral(s, ifdata.REL_RISCO)


def _porte(s):
    total = _pj(s, ifdata.REL_PORTE)
    return _pos({k: _v(s, (ifdata.REL_PORTE, "", col)) for col, k in PORTES.items()}), total


def _cnae(s):
    total = _pj(s, ifdata.REL_CNAE)
    return _pos({k: _v(s, (ifdata.REL_CNAE, g, "Total")) for g, k in CNAE_GRUPOS.items()}), total


def _regiao(s):
    return _pos({r: _v(s, (ifdata.REL_REGIAO, "", r)) for r in REGIOES}), _geral(s)


def _prazo(s):
    out = dict.fromkeys(dict.fromkeys(PRAZOS.values()), 0.0)
    for (rel, grupo, coluna), v in s.items():
        faixa = PRAZOS.get(coluna.lower())
        if rel in (ifdata.REL_PF, ifdata.REL_PJ) and grupo and faixa:
            out[faixa] += v
    return _pos(out), _geral(s)


def _indexador(s):
    out: dict[str, float] = {}
    for col, k in INDEXADORES.items():
        out[k] = out.get(k, 0.0) + _v(s, (ifdata.REL_INDEXADOR, "", col))
    return _pos(out), _geral(s, ifdata.REL_INDEXADOR)


def _provisao(s, anomes) -> tuple[float, float]:
    """(provisão, base bruta) do relatório Ativo."""
    if ifdata.tipo_instituicao(anomes) == 1:
        base = sum(_v(s, (ifdata.REL_ATIVO, g, "Valor Contábil Bruto")) for g in OPERACOES_CREDITO)
        prov = sum(_v(s, (ifdata.REL_ATIVO, g, "Perda Esperada")) for g in OPERACOES_CREDITO)
    else:
        base = _v(s, (ifdata.REL_ATIVO, "Operações de Crédito", "Operações de Crédito"))
        prov = _v(s, (ifdata.REL_ATIVO, "Operações de Crédito", "Provisão sobre Operações de Crédito"))
    return abs(prov), base


# ----------------------------------------------- desagregações com o SCR.data

def _scr(ctx, corte, anomes, segmento) -> tuple[pd.DataFrame, str]:
    d = scrdata.ler_corte(ctx, corte, anomes)
    mes = str(d["data_base"].iloc[0])[:7]
    seg = d[d["segmento"] == segmento]
    if len(seg):
        return seg, f"SCR.data {mes}, segmento {segmento}"
    return d, f"SCR.data {mes}, todo o mercado"


def _repartir(valor: float, membros: list[str], pesos: pd.Series) -> dict[str, float]:
    p = pesos.reindex(membros).fillna(0.0).clip(lower=0)
    if p.sum() <= 0:
        p[:] = 1.0
    return dict(zip(membros, valor * p / p.sum()))


def _normalizar(d: dict) -> dict:
    total = sum(d.values())
    return {k: v / total for k, v in d.items() if v > 0}


def _estagios(ctx, anomes, segmento, pessoa: dict, do_banco, do_segmento) -> tuple[dict, str, list[str]]:
    """(distribuição 1/2/3, origem, premissas); distribuição vazia quando não há como aproximar."""
    rel, coluna = ifdata.REL_CARTEIRAS, "Ativos problemáticos"
    s, quem = do_banco, "do banco"
    if _v(s, (rel, "", coluna)) <= 0:
        s, quem = do_segmento, f"imputado pelo segmento {segmento}"
    base = _geral(s, rel)
    if _v(s, (rel, "", coluna)) <= 0 or base <= 0:
        return {}, "", [f"Estágios: sem relatório 16 em {anomes}; o gerador deriva do rating e do atraso."]
    s3 = min(_v(s, (rel, "", coluna)) / base, 1.0)
    scr, desc = _scr(ctx, "modalidade", anomes, segmento)
    if "vencido_15_90_piso" not in scr or scr["vencido_15_90_piso"].isna().all():
        return {}, "", ["Estágios: o cache do SCR.data não tem as colunas de atraso; rode a coleta 'bcb' de novo."]
    g = scr.groupby("tipo_pessoa")[["carteira_ativa", "carteira_inadimplida", "ativo_problematico",
                                    "vencido_15_90_piso"]].sum()
    s2, partes = 0.0, []
    for tp, peso in pessoa.items():
        if peso <= 0:
            continue
        x = g.loc[tp]
        atraso = x.vencido_15_90_piso / x.carteira_ativa
        problematico = max(x.ativo_problematico - x.carteira_inadimplida, 0.0) / x.carteira_ativa
        s2 += peso * (atraso + problematico)
        partes.append(f"{tp}: atraso {100 * atraso:.3f}% + problemático não inadimplido {100 * problematico:.3f}%")
    s2 = min(s2, 1.0 - s3)
    premissas = [FORMULA_ESTAGIO_3, FORMULA_ESTAGIO_2, RESSALVA_ESTAGIO,
                 f"Estágio 3 {quem}; estágio 2 pelo {desc} ({'; '.join(partes)})."]
    return {"1": 1.0 - s2 - s3, "2": s2, "3": s3}, "aproximação", premissas


# ----------------------------------------------- construção

def construir(cnpj: str, data_base: date, ctx: Contexto | None = None) -> Resultado:
    ctx = ctx or Contexto()
    anomes = ifdata.ultimo_disponivel(ctx, ifdata.anomes_de(data_base))
    cad = ifdata.cadastro(ctx, anomes)
    banco = ifdata.resolver(cad, cnpj, anomes)
    if not banco.segmento:
        raise ErroColeta(f"{banco.nome}: sem segmento prudencial no cadastro IF.data {anomes}")
    seg = banco.segmento
    vals = ifdata.valores(ctx, anomes)
    segs = ifdata.segmentos(cad, anomes)
    do_banco, do_segmento = _serie(vals, [banco.codigo]), _serie(vals, segs[segs == seg].index)
    saldo_total = _geral(do_banco)
    exterior = max(_v(do_banco, (ifdata.REL_REGIAO, "", "Total Exterior")), 0.0)
    if saldo_total <= 0:
        raise ErroColeta(f"{banco.nome} ({cnpj}): sem carteira de crédito doméstica no IF.data {anomes}")
    dt = ifdata.fim_trimestre(anomes)
    fonte = f"IF.data {dt.isoformat()}"

    # nível de risco: último trimestre com AA–H (relatório 8), no perímetro daquele trimestre
    anomes_r = min(anomes, 202412)
    cad_r = ifdata.cadastro(ctx, anomes_r) if anomes_r != anomes else cad
    vals_r = ifdata.valores(ctx, anomes_r) if anomes_r != anomes else vals
    if vals_r is None:
        raise ErroColeta(f"IF.data {anomes_r} (níveis de risco) indisponível")
    segs_r = ifdata.segmentos(cad_r, anomes_r)
    try:
        cod_r = ifdata.resolver(cad_r, cnpj, anomes_r).codigo
    except ErroColeta:
        cod_r = None
    banco_r = _serie(vals_r, [cod_r] if cod_r else [])
    segmento_r = _serie(vals_r, segs_r[segs_r == seg].index)

    linhas, procedencia = [], {}

    def abertura(nome, extrator, s_banco=do_banco, s_seg=do_segmento, anomes_ab=anomes, aplica=True):
        cats, total = extrator(s_banco)
        situacao = "própria"
        if sum(cats.values()) <= 0 or total <= 0:
            cats, total = extrator(s_seg)
            situacao = "imputada pelo segmento" if aplica else "não se aplica"
            if sum(cats.values()) <= 0:
                raise ErroColeta(f"abertura {nome} ausente também no segmento {seg} ({anomes_ab})")
        soma = sum(cats.values())
        dif = soma - total
        pct = 100.0 * dif / total if total else 0.0
        linhas.append({"abertura": nome, "data_base": ifdata.fim_trimestre(anomes_ab).isoformat(),
                       "situacao": situacao, "soma_original": soma, "total_referencia": total,
                       "diferenca_valor": dif, "diferenca_pct": pct, "alerta": abs(pct) > LIMIAR_ALERTA})
        origem = f"IF.data {ifdata.fim_trimestre(anomes_ab).isoformat()}"
        if situacao != "própria":
            origem = f"{situacao} (segmento {seg}, {origem})"
        procedencia[nome] = origem
        return _normalizar(cats)

    tipo = abertura("tipo_pessoa", _tipo_pessoa)
    pf, pj = tipo.get("PF", 0.0), tipo.get("PJ", 0.0)
    modalidade = {}
    for pessoa, peso in (("PF", pf), ("PJ", pj)):
        if peso > 0:
            dist = abertura(f"modalidade_{pessoa}", _modalidade(pessoa))
            modalidade.update({k: v * peso for k, v in dist.items()})
    rating = abertura("rating", _rating, banco_r, segmento_r, anomes_r)
    if anomes_r != anomes:
        procedencia["rating"] += " — último AA–H publicado (Res. CMN 4.966)"
    porte_pj = abertura("porte", _porte, aplica=pj > 0)
    porte = {"PF": pf, **{k: v * pj for k, v in porte_pj.items()}}

    cnae_grupos = abertura("cnae_secao", _cnae, aplica=pj > 0)
    scr_pj, desc_pj = _scr(ctx, "pj_cnae", anomes, seg)
    pesos = scr_pj.groupby("cnae_secao")["carteira_ativa"].sum()
    cnae = {}
    for grupo, v in cnae_grupos.items():
        cnae.update(_repartir(v, list(grupo), pesos) if len(grupo) > 1 else {grupo: v})
    procedencia["cnae_secao"] += f"; seções D/E e 'Outros' repartidas pelo {desc_pj}"

    regiao = abertura("regiao_uf", _regiao)
    scr_uf, desc_uf = _scr(ctx, "modalidade", anomes, seg)
    pesos = scr_uf.groupby("uf")["carteira_ativa"].sum()
    uf = {}
    for r, v in regiao.items():
        uf.update(_repartir(v, REGIOES[r].split(), pesos))
    procedencia["uf"] = procedencia.pop("regiao_uf") + f"; região repartida em UF pelo {desc_uf}"

    prazo = abertura("faixa_prazo", _prazo)
    indexador = abertura("indexador", _indexador)

    prov, base = _provisao(do_banco, anomes)
    situacao = "própria"
    if base <= 0 or prov <= 0:
        prov, base = _provisao(do_segmento, anomes)
        situacao = "imputada pelo segmento"
        if base <= 0:
            raise ErroColeta(f"provisão ausente também no segmento {seg}")
    ref = saldo_total if situacao == "própria" else _geral(do_segmento)
    linhas.append({"abertura": "provisao", "data_base": dt.isoformat(), "situacao": situacao, "soma_original": base,
                   "total_referencia": ref, "diferenca_valor": base - ref,
                   "diferenca_pct": 100.0 * (base - ref) / ref, "alerta": abs(base - ref) / ref > LIMIAR_ALERTA / 100})
    fracao_domestica = saldo_total / (saldo_total + exterior)
    if exterior > 0 and situacao == "própria":
        # o relatório Ativo inclui o exterior: fica só a fração doméstica da provisão
        provisao_total = min(prov * fracao_domestica, saldo_total)
        procedencia["provisao_total"] = (f"provisão do relatório Ativo x fração doméstica da carteira "
                                         f"({fracao_domestica:.6f})")
    else:
        provisao_total = min(prov / base, 1.0) * saldo_total
        procedencia["provisao_total"] = (
            f"taxa de provisão do relatório Ativo ({min(prov / base, 1.0):.3%} da base bruta) aplicada ao saldo total"
            + ("" if situacao == "própria" else f"; {situacao} {seg}"))

    garantia: dict[str, float] = {}
    for cod, v in modalidade.items():
        for g, p in tb.MODALIDADES[cod]["garantia"].items():
            garantia[g] = garantia.get(g, 0.0) + v * p
    procedencia["tipo_garantia"] = "premissa do gerador por modalidade (o IF.data não informa garantia)"
    procedencia["porte"] += "; 'Micro' atribuído a ME (o IF.data não separa MEI)"

    pct_exterior = 100.0 * exterior / (saldo_total + exterior)
    data_rating = ifdata.fim_trimestre(anomes_r)
    estagio, estagio_origem, premissas_estagio = _estagios(
        ctx, anomes, seg, {"PF": pf, "PJ": pj}, do_banco, do_segmento)
    if estagio:
        procedencia["estagio"] = "aproximação (relatório 16 do IF.data e SCR.data; ver premissas)"
    premissas = [
        f"Perímetro doméstico: carteira no exterior excluída do saldo ({pct_exterior:.3f}% do total).",
        "Estágios da Res. CMN 4.966 não são publicados pelo IF.data; rating é a distribuição AA–H.",
        *premissas_estagio,
        "'Micro' do porte PJ atribuído a ME (o IF.data não separa MEI).",
        "Garantia derivada das modalidades por premissas do gerador.",
        "Concentração: o IF.data não informa; vale o default do segmento ou o override do config.",
    ]
    if situacao == "imputada pelo segmento":
        premissas.append(f"Provisão: banco sem dado próprio; taxa do segmento {seg}.")
    elif exterior > 0:
        premissas.append(
            f"Provisão: o relatório Ativo não separa o exterior; a provisão informada foi multiplicada pela fração "
            f"doméstica da carteira ({fracao_domestica:.6f}), supondo exterior com a mesma cobertura.")
    if ifdata.tipo_instituicao(anomes) == 1:
        premissas.append(
            "Provisão: perda esperada de operações de crédito, arrendamento e pós-pago (sem 'outras operações "
            "com características de concessão de crédito').")
    else:
        premissas.append("Provisão: provisão sobre operações de crédito do relatório Ativo.")
    premissas.append(
        f"Provisão: o perímetro do relatório Ativo não coincide exatamente com o dos relatórios de risco "
        f"(base bruta = {base / ref:.3f} x saldo doméstico).")

    perfil = PerfilBanco(
        nome=banco.nome, origem=fonte, segmento=seg, saldo_total=saldo_total,
        provisao_total=provisao_total, tipo_pessoa={"PF": pf, "PJ": pj},
        modalidade=modalidade, rating=rating, porte=porte, cnae_secao=_normalizar(cnae), uf=_normalizar(uf),
        faixa_prazo=prazo, tipo_garantia=_normalizar(garantia), indexador_ifdata=indexador,
        procedencia=procedencia, saldo_exterior_excluido=exterior, pct_exterior_excluido=pct_exterior,
        estagio=estagio, estagio_origem=estagio_origem or None,
        data_base_rating=data_rating.isoformat(), rating_defasado=data_rating < dt, premissas=premissas)
    conc = pd.DataFrame(linhas)
    for r in conc[conc["alerta"]].itertuples():
        log.warning("%s: conciliação de %s com diferença original de %.3f%% (%.3f)", banco.nome, r.abertura,
                    r.diferenca_pct, r.diferenca_valor)

    pasta = Path(ctx.dir) / FONTE
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / f"{cnpj}_{dt.isoformat()}.json"
    perfil.salvar(arquivo)
    conc.to_csv(pasta / f"{cnpj}_{dt.isoformat()}_conciliacao.csv", index=False, encoding="utf-8-sig",
                float_format="%.3f")
    return Resultado(perfil, conc, banco, dt, arquivo)


def construir_perfil(cnpj: str, data_base: date, ctx: Contexto | None = None) -> PerfilBanco:
    return construir(cnpj, data_base, ctx).perfil
