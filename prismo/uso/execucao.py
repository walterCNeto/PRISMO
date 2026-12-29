"""Leitura e validação da base enviada e execução reduzida do motor. Nada é gravado em disco nem em log."""
from __future__ import annotations

import io
import json
import time
import warnings
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from prismo.base import layout
from prismo.base.perfil import secao_cnae
from prismo.base.validador import Achado, RelatorioValidacao, _converter, validar
from prismo.calibragem import conjunto
from prismo.calibragem.taxas_default import id_pf
from prismo.coleta.comum import RAIZ
from prismo.motor import cauda, inclinacao, interno, perdas, preparacao, simulacao
from prismo.motor.config import MotorConfig

PACOTE = RAIZ / "app" / "dados_publicacao"
BASES = PACOTE / "bases_exemplo"
MAX_LINHAS, MAX_BYTES = 5000, 10 * 1024 ** 2
CENARIOS, ANOS, SEMENTE, NIVEL = 2000, 1, 42, 0.999      # com 1.000, o capital de 99,9% variava mais de 20% entre sementes
PERDAS = ("economica", "contabil")


def data_base() -> str:
    return json.loads((PACOTE / "uso" / "conjunto.json").read_text(encoding="utf-8"))["data_base"]


def carregar_parametros() -> tuple[conjunto.ConjuntoParametros, np.ndarray]:
    """(conjunto de parâmetros do pacote, fatores de desconto). O identificador da instituição é o segmento."""
    pasta = PACOTE / "uso"
    m = json.loads((pasta / "conjunto.json").read_text(encoding="utf-8"))
    c = conjunto.ConjuntoParametros(date.fromisoformat(m["data_base"]), m["semente"], m["config"])
    c.tabelas = {a.stem: pd.read_parquet(a) for a in pasta.glob("*.parquet")}
    c.tabelas["fator_banco"] = pd.read_csv(PACOTE / "calibragem" / "fator_banco.csv", dtype={"cnpj": str})
    return c, c.tabelas.pop("desconto").to_numpy()


def base_exemplo(segmento: str, com_internos: bool = False) -> bytes:
    return (BASES / f"base_exemplo_{segmento.lower()}{'_internos' if com_internos else ''}.csv").read_bytes()


# ------------------------------------------------------------------ leitura e validação
def ler_arquivo(conteudo: bytes, nome: str) -> pd.DataFrame:
    """A base: CSV (vírgula ou ponto e vírgula, este com vírgula decimal) ou XLSX, como texto, com os nomes sinônimos já trocados.
    ValueError com mensagem para a tela."""
    floats = [c["nome"] for c in layout.todos_campos() if c["tipo"] == "float"]
    return _ler(conteudo, nome, "Base", layout.aplicar_sinonimos, floats)


def ler_curva(conteudo: bytes, nome: str) -> pd.DataFrame:
    """A tabela anexa curva_lgd (CSV ou XLSX com a aba Curva_lgd), aceitando os nomes da curva do CreditLens."""
    def renomear(df):
        df = df.rename(columns=lambda c: str(c).lower())
        return df.rename(columns={a: b for a, b in layout.sinonimos_curva().items() if a in df and b not in df})
    return _ler(conteudo, nome, "Curva_lgd", renomear, ["mes_em_default", "lgd"])


def _ler(conteudo: bytes, nome: str, aba: str, renomear, floats: list[str]) -> pd.DataFrame:
    if len(conteudo) > MAX_BYTES:
        raise ValueError(f"Arquivo acima de {MAX_BYTES // 1024 ** 2} MB.")
    ext = Path(nome).suffix.lower()
    try:
        if ext == ".csv":
            try:
                texto = conteudo.decode("utf-8-sig")
            except UnicodeDecodeError:
                texto = conteudo.decode("latin-1")
            sep = ";" if texto.split("\n", 1)[0].count(";") > texto.split("\n", 1)[0].count(",") else ","
            df = pd.read_csv(io.StringIO(texto), sep=sep, dtype=str, keep_default_na=False, na_values=[""], nrows=MAX_LINHAS + 1)
            df.columns = [str(c).strip() for c in df.columns]
            if sep == ";":
                # antes dos sinônimos, para converter a vírgula decimal também das colunas renomeadas
                nomes = {str(a).lower(): b for a, b in {**layout.sinonimos(), **layout.sinonimos_curva()}.items()}
                for c in [c for c in df.columns if c in floats or nomes.get(c.lower()) in floats]:
                    if c in df:
                        v = df[c].astype("string")
                        df[c] = v.where(~v.str.contains(",", na=False), v.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)).astype(object)
        elif ext == ".xlsx":
            xl = pd.ExcelFile(io.BytesIO(conteudo), engine="openpyxl")
            df = xl.parse(aba if aba in xl.sheet_names else xl.sheet_names[0], dtype=str, nrows=MAX_LINHAS + 1)
        else:
            raise ValueError("Formato não suportado: envie .csv ou .xlsx.")
    except ValueError as e:
        if str(e).startswith("Formato"):
            raise
        raise ValueError("Não foi possível ler o arquivo: confira o formato e o separador.") from None
    except Exception:
        raise ValueError("Não foi possível ler o arquivo: confira o formato e o separador.") from None
    if not len(df):
        raise ValueError("O arquivo não tem linhas de dados.")
    if len(df) > MAX_LINHAS:
        raise ValueError(f"O arquivo passa de {MAX_LINHAS:,} linhas.".replace(",", "."))
    df.columns = [str(c).strip() for c in df.columns]
    return renomear(df.reset_index(drop=True))


def validar_base(df: pd.DataFrame, conj: conjunto.ConjuntoParametros, definicoes: dict | None = None, curva: pd.DataFrame | None = None) -> RelatorioValidacao:
    """O validador do layout mais o que o motor exige: número finito, modalidade do tipo de pessoa, CNAE com fator setorial e alguma operação adimplente."""
    df = layout.aplicar_sinonimos(df)
    rel = validar(df, SimpleNamespace(data_base=conj.data_base), definicoes=definicoes, curva=curva)
    ids = df["id_operacao"].astype(str) if "id_operacao" in df else pd.Series([f"linha {i + 2}" for i in range(len(df))])

    def erro(campo: str, regra: str, mask) -> None:
        mask = np.asarray(pd.Series(mask, index=df.index).fillna(False), dtype=bool)
        if mask.any():
            rel.erros.append(Achado("erro", campo, regra, int(mask.sum()), list(ids[mask].head(5)), list(ids[mask])))

    if len({*df.columns}) != len(df.columns):
        rel.erros.append(Achado("erro", "cabeçalho", "coluna repetida", len(df)))
        return rel
    for c in layout.todos_campos():
        if c["tipo"] in ("int", "float") and c["nome"] in df:
            v, _ = _converter(df[c["nome"]], c["tipo"])
            erro(c["nome"], "valor infinito ou grande demais", v.abs() > 1e15)
    pj = df.get("tipo_pessoa", pd.Series("", index=df.index)) == "PJ"
    if "modalidade_bcb" in df and "tipo_pessoa" in df:
        mod = layout.tabela_dominio("dominios/modalidades.csv").set_index("codigo").tipo_pessoa
        m = df.modalidade_bcb.map(mod)
        erro("modalidade_bcb", "modalidade incompatível com tipo_pessoa (o motor não roda)", m.notna() & df.tipo_pessoa.isin(["PF", "PJ"]) & (m != df.tipo_pessoa))
        celulas = set(conj.tabelas["pd_celula"].celula)
        erro("modalidade_bcb", "modalidade PF sem PD calibrada", (df.tipo_pessoa == "PF") & (m == "PF") & ~df.modalidade_bcb.map(id_pf, na_action="ignore").isin(celulas))
    if "cnae" in df:
        secoes = set(conj.tabelas["agrupamentos"].cnae_secao)
        cnae = df.cnae.astype("string").str.strip()
        erro("cnae", "divisão CNAE sem seção calibrada", pj & cnae.str.fullmatch(r"\d{7}").fillna(False) & ~secao_cnae(cnae.fillna("")).isin(secoes))
    if rel.ok and {"estagio_4966", "dias_atraso"} <= set(df):
        e, a = pd.to_numeric(df.estagio_4966), pd.to_numeric(df.dias_atraso)
        if not ((e < 3) & (a <= 90)).any():
            rel.erros.append(Achado("erro", "estagio_4966", "nenhuma operação adimplente: não há perda a simular", len(df)))
    return rel


def tipar(df: pd.DataFrame, com_internos: bool = False) -> pd.DataFrame:
    """Base aprovada com os tipos que o motor espera; campo opcional ausente fica vazio. `com_internos`: também os campos do modo interno."""
    out = {}
    for c in layout.todos_campos() if com_internos else layout.campos():
        s = df[c["nome"]] if c["nome"] in df else pd.Series(None, index=df.index, dtype=object)
        out[c["nome"]] = _converter(s, c["tipo"])[0]
    out = pd.DataFrame(out)
    for c in ("dias_atraso", "estagio_4966"):
        out[c] = out[c].astype(int)
    return out


# ------------------------------------------------------------------ execução
@dataclass
class Resultados:
    segmento: str
    operacoes: int
    saldo: float                    # soma da base, para normalizar; nenhum valor sai em reais
    medidas: pd.DataFrame           # perda x (perda_esperada, var, es, var_ic_inf, var_ic_sup: leitura das demais páginas, líquida do estágio 3 na
                                    # econômica; as mesmas com _bruta e com _total, líquida de toda a provisão; capital), em % da exposição
    distribuicao: pd.DataFrame      # cenários: economica, contabil e default na leitura das demais páginas (% da exposição) e peso
    provisao: float                 # provisão constituída (todos os estágios), % da exposição
    euler: pd.DataFrame             # recorte x categoria x perda
    fontes: pd.DataFrame            # fonte x perda
    top10: float                    # % do saldo nos 10 maiores grupos econômicos
    segundos: float
    modo: str = "mercado"
    premissas: tuple[str, ...] = ()
    ttc_pit: pd.DataFrame | None = None     # modo interno com PD TTC: deslocamento por célula


def executar(base: pd.DataFrame, segmento: str, cenarios: int = CENARIOS, avancar=lambda fracao, texto: None,
             internos: interno.Internos | None = None) -> Resultados:
    """`base`: saída de `tipar` (com os campos internos no modo interno). Um ano, carteira constante, leitura condicional; sem `internos`, modo mercado."""
    t0 = time.perf_counter()
    conj, desconto = carregar_parametros()
    mc = MotorConfig(cenarios=cenarios, cenarios_piloto=max(min(cenarios, 1000), 200), leituras=["condicional"])
    cfg = SimpleNamespace(motor=mc, evolucao_carteira="constante", semente=SEMENTE, cnpj_banco=segmento, segmento=segmento, data_base=conj.data_base)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")          # aviso numérico não vai para o log do servidor
        avancar(0.05, "Preparando a carteira")
        cart = preparacao.preparar(base, conj, segmento, segmento, conj.data_base, ANOS, mc, "mercado", None, desconto, internos=internos)
        avancar(0.15, "Calibrando a amostragem na cauda")
        inc = inclinacao.escolher(cart, conj, mc, True, SEMENTE, "condicional", ANOS)
        avancar(0.35, f"Simulando {cenarios:,} cenários".replace(",", "."))
        t, R = cauda.recortes(cart.ops)
        r = simulacao.simular(cart, simulacao.gerar_cenarios(conj, mc, ANOS, SEMENTE, inclinacao=inc), conj, mc, True, SEMENTE, R)
        d = perdas.distribuicao(r)
        eu = cauda.euler(r, d, t)
        constituida = r.provisao_banco + r.provisao_estoque
        # a perda do motor (`d`) é a das demais páginas; bruta = sem abater provisão alguma; a default já é bruta
        sem_provisao = {"economica": r.provisao_estoque, "contabil": float(r.provisao_inicial) + r.provisao_estoque, "default": 0.0}
        del r
        premissas, modo, ttc_pit = tuple(cart.premissas), "mercado" if internos is None else "interno", cart.ttc_pit
        avancar(0.55, "Decompondo o capital por fonte de risco")
        fo = cauda.fontes(cfg, base, None, conj, ANOS, reamostragens=200, dist=d, inc=inc, curvas=(desconto, None), internos=internos)
    saldo = float(base.saldo_devedor.sum())
    fator = 100 / saldo
    linhas, estrato = [], d.estrato.to_numpy().astype(int)
    for p in perdas.MEDIDAS:
        m = perdas.medidas(d[p].to_numpy(), NIVEL, d.peso.to_numpy())
        ic = perdas.erros(d[p].to_numpy(), NIVEL, d.peso.to_numpy(), estrato)
        m |= {k: ic[k] for k in ("var_ic_inf", "var_ic_sup")}
        linha = {"perda": p, "capital": m["capital"] * fator}
        for k in ("perda_esperada", "var", "es", "var_ic_inf", "var_ic_sup"):
            linha[k] = m[k] * fator
            linha[f"{k}_bruta"] = (m[k] + sem_provisao[p]) * fator
            linha[f"{k}_total"] = (m[k] + sem_provisao[p] - (0.0 if p == "default" else constituida)) * fator
        linhas.append(linha)
    medidas = pd.DataFrame(linhas)
    dist = pd.DataFrame({p: d[p] * fator for p in perdas.MEDIDAS})
    dist["peso"] = d.peso
    eu = eu[["perda", "recorte", "categoria", "operacoes", "pct_saldo", "pct_es", "capital_alocado", "pct_capital"]].copy()
    eu["capital_alocado"] *= fator
    fo = fo[["perda", "fonte", "capital_sem", "efeito", "ep_efeito", "pct_capital"]].copy()
    fo[["capital_sem", "efeito", "ep_efeito"]] *= fator
    avancar(1.0, "Pronto")
    top10 = float(base.groupby("id_grupo_economico").saldo_devedor.sum().nlargest(10).sum()) * fator
    return Resultados(segmento, len(base), saldo, medidas, dist, constituida * fator, eu.reset_index(drop=True), fo, top10, time.perf_counter() - t0, modo, premissas, ttc_pit)
