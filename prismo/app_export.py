"""Exporta para app/dados_publicacao/ o que o app lê no modo de publicação: python -m prismo.app_export

Todo valor em reais sai como índice com a carteira doméstica = 100 (% da exposição), sem PR, e a instituição vira "Banco S1", "Banco S3" e
"Banco S5". Só entram os arquivos e as colunas que o app usa. Nada é lido de dados/internos/.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from prismo.coleta.comum import RAIZ
from prismo.relatorio import dados

DESTINO = RAIZ / "app" / "dados_publicacao"
SEGMENTOS = ("S1", "S3", "S5")
CASAS = 6

CALIBRAGEM = ["validacao_calibragem", "validacao_discriminacao", "teste_condicional_resumo", "correlacao_implicita_resumo", "escala", "indice_estresse",
              "regimes_crises", "regimes_medias_credito", "regimes_transicao", "lgd", "ccf", "satelites_diagnosticos"]
FATOR_BANCO = ["modalidade", "fator", "ic_inf", "ic_sup", "fator_media", "saldo", "cnpj"]

# arquivo -> (colunas que o app lê, colunas em reais)
_CENARIOS = ["perda_esperada", "var_99", "var_999", "ep_var_999", "es_999", "capital_999"]
_MEDIDAS = ["perda_esperada", "var", "es", "capital", "ep_perda_esperada", "ep_var", "ep_es", "ep_capital"]
_CAUDA = ["horizonte_anos", "cenario", "peso_pct", "prob_excedencia_pct", "ano", "regime", "meses_em_crise", "atividade", "desemprego", "selic_real", "ipca",
          "cambio", "icbr", "imoveis", "spread", "fator_PF", "fator_PJ", "tipo"]
MOTOR = {
    "asrf": (["tipo_pessoa", "motor_pct", "motor_pct_incondicional", "vasicek_filme_pct", "asrf_pct"], []),
    "cenarios": (["cenario", "horizonte_anos", "perda", "razao_var_999", "razao_capital_999", "percentil_da_esperada", *_CENARIOS], _CENARIOS),
    "cauda_estocastico_constante_mercado": ([*_CAUDA, "perda"], ["perda"]),
    "euler_1a": (["recorte", "categoria", "operacoes", "perda", "pct_saldo", "pct_es", "pct_capital", "saldo", "perda_esperada", "contribuicao_es", "capital_alocado"],
                 ["saldo", "perda_esperada", "contribuicao_es", "capital_alocado"]),
    "fontes_1a": (["perda", "fonte", "pct_capital", "capital_sem", "efeito", "ep_efeito"], ["capital_sem", "efeito", "ep_efeito"]),
    "tornado": (["perda", "premissa", "valor", "dif_capital_pct", "capital", "capital_padrao", "dif_capital", "ep_dif_capital"],
                ["capital", "capital_padrao", "dif_capital", "ep_dif_capital"]),
    "precisao_cauda_1a": (["leitura", "perda", "caso", "cenarios", "razao_ep", "ep_var", "desvio_var_entre_sementes"], ["ep_var", "desvio_var_entre_sementes"]),
    "backtest_dre": (["data_base", "motor_pct", "dre_seguintes_pct", "dre_anteriores_pct", "saldo", "p05", "p95"], []),
    "backtest_dre_resumo": (["comparacao", "periodo", "datas", "motor_pct", "dre_pct", "erro_medio", "erro_absoluto", "erro_medio_anterior", "razao", "correlacao"], []),
}
MEDIDAS = (["horizonte_anos", "perda", "nivel", *_MEDIDAS], _MEDIDAS)
CREDITLENS = ["carteira", "modo_prismo", "medida", "diferenca"]
DISTRIBUICAO = ["horizonte_anos", "default", "economica", "contabil", "peso"]
CARTEIRA = ["tipo_pessoa", "modalidade", "setor", "estagio", "tipo_garantia", "saldo", "provisao", "grupo_economico"]


def _csv(t: pd.DataFrame, caminho: Path) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    t.to_csv(caminho, index=False, encoding="utf-8", lineterminator="\n")


def _json(obj, caminho: Path) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def _parquet(t: pd.DataFrame, caminho: Path) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    t.to_parquet(caminho, index=False, compression="zstd")


def _normalizar(t: pd.DataFrame, colunas: list[str], saldo: float) -> pd.DataFrame:
    t = t.copy()
    t[colunas] = (100 * t[colunas] / saldo).round(CASAS)
    return t


def exportar_banco(b: dados.Banco, rotulo: str, destino: Path) -> None:
    saldo, pasta = b.saldo, destino / "motor" / rotulo

    for rod in dados.RODADAS.values():
        info = b.json(f"rodada_{rod}")
        _json({**{k: info[k] for k in ("rodada", "segmento", "data_base", "leitura", "evolucao", "horizonte_anos", "operacoes")},
               "banco": f"Banco {rotulo}", "resumo_carteira": {"saldo": 100.0}, "capital": {}}, pasta / f"rodada_{rod}.json")
        colunas, reais = MEDIDAS
        _csv(_normalizar(b.csv(f"medidas_{rod}")[colunas], reais, saldo), pasta / f"medidas_{rod}.csv")
        d = b.distribuicao(rod)[DISTRIBUICAO]
        d = _normalizar(d, ["default", "economica", "contabil"], saldo).round(4)
        _parquet(d.astype({c: "float32" for c in DISTRIBUICAO[1:]}), pasta / f"distribuicao_{rod}.parquet")

    for nome, (colunas, reais) in MOTOR.items():
        t = b.csv(nome)
        if nome == "backtest_dre":  # o app só usa p05 e p95 como fração do saldo de cada data
            t = t.assign(p05=(100 * t.p05 / t.saldo).round(CASAS), p95=(100 * t.p95 / t.saldo).round(CASAS), saldo=100.0)
        _csv(_normalizar(t[colunas], reais, saldo), pasta / f"{nome}.csv")
    for nome in ("creditlens_base", "creditlens_sintetica"):
        if b.tem(f"{nome}.csv"):
            t = b.csv(nome)[CREDITLENS]
            if nome == "creditlens_base":  # o rótulo gravado traz o nome do banco
                t = t.assign(carteira="base hipotética")
            _csv(t, pasta / f"{nome}.csv")

    o = _normalizar(b.carteira[CARTEIRA], ["saldo", "provisao"], saldo)
    o["grupo_economico"] = pd.factorize(o.grupo_economico)[0]
    _parquet(o, pasta / "carteira_mercado.parquet")

    _json({"modalidade": b.perfil["modalidade"]}, destino / "perfis" / f"{rotulo}.json")
    c = b.conciliacao[["abertura", "data_base", "soma_original", "total_referencia", "diferenca_pct"]]
    _csv(_normalizar(c, ["soma_original", "total_referencia"], saldo), destino / "perfis" / f"{rotulo}_conciliacao.csv")

    insumos = destino / "insumos" / rotulo
    d = pd.read_parquet(b.insumos / "distribuicao_icaap_estresse.parquet")[DISTRIBUICAO]
    d = _normalizar(d, ["default", "economica", "contabil"], saldo).round(4)
    _parquet(d.astype({c: "float32" for c in DISTRIBUICAO[1:]}), insumos / "distribuicao_icaap_estresse.parquet")
    _csv(dados.csv(b.insumos / "leque.csv"), insumos / "leque.csv")
    _csv(dados.csv(b.insumos / "cauda_mensal.csv")[["horizonte_anos", "variavel", "cenario", "valor"]].round({"valor": 4}), insumos / "cauda_mensal.csv")
    _json(dados.ler_json(b.insumos / "cauda_crise.json"), insumos / "cauda_crise.json")
    if (b.insumos / "cauda_crise.csv").exists():
        t = dados.csv(b.insumos / "cauda_crise.csv")
        _csv(_normalizar(t, ["perda"], saldo), insumos / "cauda_crise.csv")


def exportar(destino: Path = DESTINO) -> Path:
    datas = [p.name.split("_")[1] for p in (RAIZ / "saida" / "motor").glob("*_*") if (p / "rodada_estocastico_constante_mercado.json").exists()]
    data_base = max(datas)
    bancos = dados.bancos(data_base, anonimo=True)
    if sorted(b.segmento for b in bancos) != list(SEGMENTOS):
        raise SystemExit(f"Esperava uma instituição em cada um de {SEGMENTOS}; há {[b.segmento for b in bancos]}.")

    for p in [p for p in destino.rglob("*") if p.is_file() and p.relative_to(destino).parts[0] not in ("uso", "bases_exemplo", "docs")]:  # as de prismo.uso.pacote e a de prismo.nota
        # só os arquivos: no Windows uma pasta aberta em outro programa não se apaga
        p.unlink()
    fatores = []
    cal = dados.Calibragem(data_base)
    for b in bancos:
        exportar_banco(b, b.segmento, destino)
        fb = dados.fator_banco(cal, b.cnpj)[FATOR_BANCO]
        fatores.append(fb.assign(saldo=(100 * fb.saldo / fb.saldo.sum()).round(CASAS), cnpj=b.segmento))  # o saldo só ordena as linhas
    _csv(pd.concat(fatores), destino / "calibragem" / "fator_banco.csv")
    for nome in CALIBRAGEM:
        _csv(cal[nome], destino / "calibragem" / f"{nome}.csv")
    _json({"data_base": data_base, "instituicoes": list(SEGMENTOS)}, destino / "manifesto.json")
    return destino


def main() -> None:
    destino = exportar()
    arquivos = sorted(p for p in destino.rglob("*") if p.is_file())
    for p in arquivos:
        print(f"{p.stat().st_size / 1024:10.1f} KB  {p.relative_to(destino).as_posix()}")
    print(f"{len(arquivos)} arquivos, {sum(p.stat().st_size for p in arquivos) / 1024 ** 2:.2f} MB em {destino}")


if __name__ == "__main__":
    main()
