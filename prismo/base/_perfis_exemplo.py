"""Constrói os perfis FICTÍCIOS de exemplo (prismo/base/perfis_exemplo/*.json).

Aberturas derivadas (tipo_pessoa, prazo, garantia) saem das mesmas tabelas do gerador,
para que os perfis sejam internamente consistentes. A coleta (IF.data) substituirá estes arquivos.
"""
from __future__ import annotations

from pathlib import Path

from prismo.base import _tabelas_gerador as tb
from prismo.base import layout
from prismo.base.perfil import FAIXAS_PRAZO, RATINGS, PerfilBanco

DIR = Path(__file__).parent / "perfis_exemplo"
UFS = layout.dominio("uf")
SECOES = list(dict.fromkeys(layout.tabela_dominio("dominios/cnae_secoes.csv")["secao"]))


def _norm(d):
    s = sum(d.values())
    return {k: round(v / s, 6) for k, v in d.items() if v > 0}


def _construir(nome, seg, saldo, fator_prov, modalidade, rating, porte_pj, cnae, uf_pesos):
    modalidade = _norm(modalidade)
    mod = layout.tabela_dominio("dominios/modalidades.csv").set_index("codigo")["tipo_pessoa"]
    pf = sum(v for k, v in modalidade.items() if mod[k] == "PF")
    garantia, prazo = {}, {}
    for cod, v in modalidade.items():
        for g, p in tb.MODALIDADES[cod]["garantia"].items():
            garantia[g] = garantia.get(g, 0) + v * p
        for f, p in tb.MODALIDADES[cod]["prazo"].items():
            prazo[f] = prazo.get(f, 0) + v * p
    rating = _norm(rating)
    piso = sum(rating[r] * tb.PISO_PROVISAO[r] for r in RATINGS if r in rating)
    porte = {"PF": pf, **{k: v * (1 - pf) for k, v in _norm(porte_pj).items()}}
    uf = {u: uf_pesos.get(u, 0.004) for u in UFS}
    return PerfilBanco(
        nome=nome, origem="FICTICIO — gerado por prismo.base._perfis_exemplo; não representa nenhum banco real",
        segmento=seg, saldo_total=saldo, provisao_total=round(saldo * piso * fator_prov, 2),
        tipo_pessoa={"PF": pf, "PJ": 1 - pf}, modalidade=modalidade, rating=rating,
        porte=_norm(porte), cnae_secao=_norm({s: cnae.get(s, 0.01) for s in SECOES}), uf=_norm(uf),
        faixa_prazo=_norm(prazo), tipo_garantia=_norm(garantia))


def construir() -> dict[str, PerfilBanco]:
    s1 = _construir(
        "Banco S1 Fictício", "S1", 1.2e12, 1.30,
        {tb.PF_CARTAO: .035, tb.PF_OUTROS: .005, tb.PF_PESSOAL: .030, tb.PF_CONSIGNADO: .050, tb.PF_HABITACIONAL: .150, tb.PF_VEICULOS: .060, tb.PF_RURAL: .020, tb.PJ_GIRO: .240, tb.PJ_CONTA_GARANTIDA: .040, tb.PJ_RECEBIVEIS: .060, tb.PJ_INVESTIMENTO: .130, tb.PJ_HABITACIONAL: .040, tb.PJ_INFRA: .030, tb.PJ_COMEX: .070, tb.PJ_OUTROS: .020, tb.PJ_RURAL: .020},
        {"AA": .32, "A": .27, "B": .17, "C": .12, "D": .05, "E": .025, "F": .012, "G": .008, "H": .025},
        {"MEI": .005, "ME": .03, "EPP": .07, "MEDIA": .25, "GRANDE": .645},
        {"A": .07, "B": .04, "C": .25, "D": .06, "E": .01, "F": .06, "G": .15, "H": .09, "I": .01, "J": .04,
         "K": .05, "L": .05, "M": .03, "N": .03, "P": .01, "Q": .02, "R": .01, "S": .02},
        {"SP": .30, "RJ": .12, "MG": .09, "PR": .06, "RS": .06, "SC": .05, "DF": .06, "BA": .04, "GO": .03})
    s3 = _construir(
        "Banco S3 Fictício", "S3", 4.5e10, 1.35,
        {tb.PF_CARTAO: .03, tb.PF_OUTROS: .01, tb.PF_PESSOAL: .06, tb.PF_CONSIGNADO: .08, tb.PF_HABITACIONAL: .06, tb.PF_VEICULOS: .08, tb.PF_RURAL: .02, tb.PJ_GIRO: .33, tb.PJ_CONTA_GARANTIDA: .05, tb.PJ_RECEBIVEIS: .09, tb.PJ_INVESTIMENTO: .08, tb.PJ_HABITACIONAL: .02, tb.PJ_INFRA: .04, tb.PJ_COMEX: .03, tb.PJ_OUTROS: .01, tb.PJ_RURAL: .01},
        {"AA": .12, "A": .22, "B": .25, "C": .20, "D": .09, "E": .04, "F": .02, "G": .015, "H": .045},
        {"MEI": .02, "ME": .10, "EPP": .22, "MEDIA": .40, "GRANDE": .26},
        {"A": .12, "B": .01, "C": .18, "D": .02, "E": .01, "F": .07, "G": .20, "H": .10, "I": .02, "J": .03,
         "K": .03, "L": .03, "M": .05, "N": .05, "P": .02, "Q": .03, "R": .01, "S": .03},
        {"MG": .30, "SP": .15, "RJ": .06, "ES": .08, "GO": .07, "BA": .05, "DF": .04, "PR": .05, "RS": .04})
    s5 = _construir(
        "Banco S5 Fictício", "S5", 8.0e8, 1.45,
        {tb.PF_CARTAO: .02, tb.PF_OUTROS: .01, tb.PF_PESSOAL: .12, tb.PF_CONSIGNADO: .30, tb.PF_HABITACIONAL: .02, tb.PF_VEICULOS: .10, tb.PF_RURAL: .03, tb.PJ_GIRO: .24, tb.PJ_CONTA_GARANTIDA: .03, tb.PJ_RECEBIVEIS: .08, tb.PJ_INVESTIMENTO: .03, tb.PJ_INFRA: .02, tb.PJ_OUTROS: .01, tb.PJ_RURAL: .01},
        {"AA": .02, "A": .08, "B": .22, "C": .28, "D": .17, "E": .08, "F": .04, "G": .03, "H": .08},
        {"MEI": .12, "ME": .30, "EPP": .33, "MEDIA": .22, "GRANDE": .03},
        {"A": .15, "C": .12, "F": .06, "G": .25, "H": .06, "I": .05, "J": .02, "K": .02, "L": .02, "M": .06,
         "N": .06, "P": .04, "Q": .06, "S": .05},
        {"RS": .35, "SC": .25, "PR": .20, "SP": .08, "MG": .04})
    return {"banco_s1_ficticio": s1, "banco_s3_ficticio": s3, "banco_s5_ficticio": s5}


def escrever() -> None:
    DIR.mkdir(exist_ok=True)
    for nome, perfil in construir().items():
        perfil.salvar(DIR / f"{nome}.json")


if __name__ == "__main__":
    escrever()
