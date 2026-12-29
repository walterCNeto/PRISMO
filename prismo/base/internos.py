"""Parâmetros internos da v2: arquivo de definições, curva_lgd, validações e conciliação da provisão. O uso no cálculo está em prismo.motor.interno."""
from __future__ import annotations

import re

import numpy as np
import pandas as pd
import yaml

from prismo.base import layout

MAX_DEFINICOES = 64 * 1024
OPCOES = {"tipo_pd": ("TTC", "PIT"), "definicao_default": ("90_dias", "estagio_3_4966"), "tipo_lgd_padrao": ("longo_prazo", "downturn")}
CHAVES = ("tipo_pd", "definicao_default", "horizonte_pd_meses", "tipo_lgd_padrao", "regra_sicr")
MODELO_DEFINICOES = """# Definições dos parâmetros internos do banco (obrigatório quando a base traz parâmetro interno)
tipo_pd: PIT                    # TTC ou PIT
definicao_default: 90_dias      # 90_dias ou estagio_3_4966
horizonte_pd_meses: 12          # horizonte de pd_12m
tipo_lgd_padrao: longo_prazo    # longo_prazo ou downturn (vale para tipo_lgd vazio)
regra_sicr:
  texto: "Atraso acima de 30 dias ou PD lifetime três vezes a da concessão"
  limiar: 3.0                   # opcional
"""
COLUNAS_CONCILIACAO = ["modalidade", "estagio", "operacoes", "conciliadas", "cobertura_pct", "provisao_informada_pct",
                       "provisao_parametros_pct", "diferenca_pp"]


def ler_definicoes(conteudo: bytes) -> dict:
    """YAML do banco; ValueError com mensagem para a tela (sem repetir o conteúdo)."""
    if len(conteudo) > MAX_DEFINICOES:
        raise ValueError(f"Arquivo de definições acima de {MAX_DEFINICOES // 1024} KB.")
    try:
        d = yaml.safe_load(conteudo.decode("utf-8-sig"))
    except Exception:
        raise ValueError("Não foi possível ler o arquivo de definições: confira o formato YAML e a codificação UTF-8.") from None
    if not isinstance(d, dict):
        raise ValueError("O arquivo de definições deve ter pares chave: valor.")
    return d


def problemas_definicoes(d: dict) -> list[tuple[str, str]]:
    """(chave, problema)."""
    out = [(k, "chave ausente") for k in CHAVES if d.get(k) is None]
    out += [(str(k), "chave desconhecida") for k in d if k not in CHAVES]
    for k, opcoes in OPCOES.items():
        if d.get(k) is not None and d[k] not in opcoes:
            out.append((k, f"deve ser {' ou '.join(opcoes)}"))
    h = d.get("horizonte_pd_meses")
    if h is not None and (not isinstance(h, int) or isinstance(h, bool) or h <= 0):
        out.append(("horizonte_pd_meses", "deve ser um inteiro positivo"))
    r = d.get("regra_sicr")
    if r is not None:
        if not isinstance(r, dict) or not isinstance(r.get("texto"), str) or not r["texto"].strip():
            out.append(("regra_sicr", "exige o campo texto (e, se quiser, limiar)"))
        else:
            lim = r.get("limiar")
            if lim is not None and (not isinstance(lim, (int, float)) or isinstance(lim, bool) or not np.isfinite(lim)):
                out.append(("regra_sicr", "limiar deve ser numérico"))
            if set(r) - {"texto", "limiar"}:
                out.append(("regra_sicr", "chave desconhecida"))
    return out


def cnpj_com_dv(base12: str) -> str:
    """Acrescenta os dois dígitos verificadores (módulo 11). Vale para o CNPJ numérico e para o alfanumérico (vigente desde julho de 2026): cada
    caractere entra pelo código ASCII menos 48, que nos dígitos é o próprio valor."""
    for _ in range(2):
        pesos = [2 + i % 8 for i in range(len(base12))][::-1]
        resto = sum((ord(a) - 48) * p for a, p in zip(base12, pesos)) % 11
        base12 += str(0 if resto < 2 else 11 - resto)
    return base12


def cnpj_valido(cnpj: str) -> bool:
    """CNPJ sem pontuação: 12 posições alfanuméricas e 2 dígitos verificadores."""
    if not re.fullmatch(r"[0-9A-Z]{12}[0-9]{2}", cnpj) or len(set(cnpj)) == 1:
        return False
    return cnpj == cnpj_com_dv(cnpj[:12])


def _cheio(s: pd.Series) -> pd.Series:
    return s.notna() & (s.astype(str).str.strip() != "")


def tem_parametro_interno(df: pd.DataFrame, curva: pd.DataFrame | None = None) -> bool:
    return curva is not None or any(c in df and _cheio(df[c]).any() for c in layout.parametros_internos())


def tem_campo_interno(df: pd.DataFrame) -> bool:
    return any(c in df and _cheio(df[c]).any() for c in layout.nomes_internos())


def validar(df: pd.DataFrame, t: dict, reg, rel, achado, definicoes: dict | None, curva: pd.DataFrame | None) -> None:
    """Regras da v2. `t`: colunas tipadas; `reg(severidade, campo, regra, máscara)`: registra achado por operação."""
    nan = pd.Series(np.nan, index=df.index)

    def col(c: str) -> pd.Series:
        return t.get(c, nan)

    def informado(c: str) -> pd.Series:
        return _cheio(df[c]) if c in df else pd.Series(False, index=df.index)

    def geral(sev: str, campo: str, regra: str, n: int = 0) -> None:
        (rel.erros if sev == "erro" else rel.alertas).append(achado(sev, campo, regra, n))

    for velho, novo in layout.DESCONTINUADOS.items():
        reg("alerta", velho, f"campo descontinuado: use {novo} (no modo interno, {velho} preenche {novo} vazio)", informado(velho))

    interno = tem_parametro_interno(df, curva)
    if definicoes is not None:
        for chave, problema in problemas_definicoes(definicoes):
            geral("erro", f"definicoes.{chave}", problema)
    elif interno:
        geral("erro", "definicoes", "arquivo de definições obrigatório quando há parâmetro interno", len(df))

    p12, pl, estagio = col("pd_12m"), col("pd_lifetime"), col("estagio_4966")
    reg("erro", "pd_12m", "pd_12m <= pd_lifetime", p12 > pl)
    for nome, pd_ in (("pd_12m", p12), ("pd_lifetime", pl)):
        reg("erro", nome, f"estágio 3 exige {nome} = 1", (estagio == 3) & pd_.notna() & (pd_ != 1))
        reg("erro", nome, f"estágios 1 e 2 exigem {nome} < 1", estagio.isin([1, 2]) & (pd_ == 1))
    if interno:
        reg("erro", "meses_em_default", "estágio 3 exige meses_em_default", (estagio == 3) & ~informado("meses_em_default"))
    reg("erro", "maturidade_meses", "maturidade_meses > 0", col("maturidade_meses") <= 0)
    reg("erro", "maturidade_meses", "pd_lifetime exige maturidade_meses", informado("pd_lifetime") & ~informado("maturidade_meses"))

    sem_tipo = informado("lgd") & ~informado("tipo_lgd")
    padrao = (definicoes or {}).get("tipo_lgd_padrao")
    if padrao in OPCOES["tipo_lgd_padrao"]:
        reg("alerta", "tipo_lgd", f"tipo_lgd vazio: assumido o padrão das definições ({padrao})", sem_tipo)
    else:
        reg("erro", "tipo_lgd", "lgd exige tipo_lgd", sem_tipo)

    if "cnpj_tomador" in t:
        cnpj = layout.normalizar_cnpj(t["cnpj_tomador"]).fillna("")
        reg("erro", "cnpj_tomador", "CNPJ inválido (14 caracteres e dígito verificador)", informado("cnpj_tomador") & ~cnpj.map(cnpj_valido).astype(bool))
        if "tipo_pessoa" in t:
            reg("alerta", "cnpj_tomador", "cnpj_tomador em operação PF", informado("cnpj_tomador") & (t["tipo_pessoa"] == "PF"))

    if curva is not None:
        for sev, regra, n in problemas_curva(curva):
            geral(sev, "curva_lgd", regra, n)


def problemas_curva(curva: pd.DataFrame) -> list[tuple[str, str, int]]:
    """(severidade, regra, linhas ou modalidades afetadas)."""
    faltam = [c for c in ("modalidade", "mes_em_default", "lgd") if c not in curva.columns]
    if faltam:
        return [("erro", f"colunas ausentes: {', '.join(faltam)}", 0)]
    if not len(curva):
        return [("erro", "curva vazia", 0)]
    mod = curva.modalidade.astype("string").str.strip().fillna("")
    mes, lgd = (pd.to_numeric(curva[c], errors="coerce") for c in ("mes_em_default", "lgd"))
    out = []

    def reg(sev: str, regra: str, mask) -> None:
        n = int(np.asarray(mask, dtype=bool).sum())
        if n:
            out.append((sev, regra, n))

    reg("erro", "modalidade vazia", mod == "")
    reg("erro", "mes_em_default ausente, não numérico ou negativo", ~(np.isfinite(mes) & (mes >= 0)))
    reg("erro", "lgd ausente ou fora de [0, 1]", ~lgd.between(0, 1))
    reg("erro", "mes_em_default repetido na mesma modalidade", pd.DataFrame({"m": mod, "t": mes}).duplicated())
    reg("alerta", "modalidade fora do domínio", ~mod.isin([*layout.dominio("modalidade_bcb"), "todos", ""]))
    ordem = pd.DataFrame({"m": mod, "t": mes, "l": lgd}).dropna().sort_values(["m", "t"])
    caem = ordem.groupby("m").l.apply(lambda s: bool((s.diff() < -1e-12).any()))
    reg("alerta", "lgd não é monótona não decrescente (contagem de modalidades)", caem)
    return out


def conciliar(df: pd.DataFrame) -> pd.DataFrame:
    """Provisão informada contra PD x LGD x EAD internos (pd_12m no estágio 1, pd_lifetime no 2, lgd_default_atual no 3, com PD = 1).
    EAD = saldo_devedor + ccf x limite_disponivel (sem ccf, só o saldo). Percentuais sobre o saldo_devedor das operações conciliadas de cada linha;
    linha sem todos os parâmetros fica fora e aparece na cobertura."""
    df = layout.unificar_descontinuados(layout.aplicar_sinonimos(df.reset_index(drop=True)))

    def num(c: str) -> pd.Series:
        return pd.to_numeric(df[c], errors="coerce") if c in df else pd.Series(np.nan, index=df.index)

    estagio, saldo = num("estagio_4966"), num("saldo_devedor")
    pd_ = pd.Series(np.select([estagio == 1, estagio == 2, estagio == 3], [num("pd_12m"), num("pd_lifetime"), 1.0], np.nan), index=df.index)
    lgd = num("lgd_default_atual").where(estagio == 3, num("lgd"))
    esperada = pd_ * lgd * (saldo + num("ccf").fillna(0) * num("limite_disponivel").fillna(0))
    ok = esperada.notna()
    q = pd.DataFrame({"modalidade": df["modalidade_bcb"].astype(str).str.strip(), "estagio": estagio.astype("Int64"), "saldo": saldo, "ok": ok,
                      "saldo_ok": saldo.where(ok, 0.0), "informada": num("provisao").where(ok, 0.0), "esperada": esperada.fillna(0.0)})

    def linha(modalidade: str, est: str, g: pd.DataFrame) -> tuple:
        base = g.saldo_ok.sum()
        inf, esp = (100 * g[c].sum() / base if base else np.nan for c in ("informada", "esperada"))
        return modalidade, est, len(g), int(g.ok.sum()), 100 * base / g.saldo.sum(), inf, esp, inf - esp

    linhas = [linha(m, str(e), g) for (m, e), g in q.groupby(["modalidade", "estagio"])]
    linhas += [linha("Total", str(e), g) for e, g in q.groupby("estagio")]
    linhas.append(linha("Total", "todos", q))
    return pd.DataFrame(linhas, columns=COLUNAS_CONCILIACAO)
