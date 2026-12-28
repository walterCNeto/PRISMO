"""Validação da base interna contra o layout."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from prismo.base import escala_rating, internos, layout
from prismo.config import RodadaConfig

N_EXEMPLOS = 5


@dataclass
class Achado:
    severidade: str  # "erro" | "alerta"
    campo: str
    regra: str
    n_linhas: int
    exemplos: list[str] = field(default_factory=list)
    ids: list[str] = field(default_factory=list)          # todas as operações do achado


@dataclass
class RelatorioValidacao:
    n_linhas: int
    erros: list[Achado] = field(default_factory=list)
    alertas: list[Achado] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.erros

    def to_dataframe(self) -> pd.DataFrame:
        linhas = [
            {"severidade": a.severidade, "campo": a.campo, "regra": a.regra,
             "n_linhas": a.n_linhas,
             "pct_linhas": round(100.0 * a.n_linhas / max(self.n_linhas, 1), 3),
             "exemplos_id_operacao": "; ".join(a.exemplos)}
            for a in self.erros + self.alertas
        ]
        return pd.DataFrame(linhas, columns=["severidade", "campo", "regra", "n_linhas",
                                             "pct_linhas", "exemplos_id_operacao"])

    def por_operacao(self) -> pd.DataFrame:
        """Uma linha por operação e regra; achado sem operação (coluna, arquivo anexo) sai com "(base)"."""
        linhas = [(i, a.severidade, a.campo, a.regra) for a in self.erros + self.alertas for i in (a.ids or ["(base)"])]
        return pd.DataFrame(linhas, columns=["id_operacao", "severidade", "campo", "regra"])

    def resumo(self) -> str:
        status = "APROVADA" if self.ok else "REPROVADA"
        return (f"Validação {status}: {self.n_linhas} linhas, "
                f"{len(self.erros)} regras com erro, {len(self.alertas)} regras com alerta")

    def exportar_csv(self, caminho: str | Path) -> Path:
        caminho = Path(caminho)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        self.to_dataframe().to_csv(caminho, index=False, encoding="utf-8-sig", float_format="%.3f")
        return caminho

    def exportar_xlsx(self, caminho: str | Path) -> Path:
        caminho = Path(caminho)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        resumo = pd.DataFrame({"item": ["linhas", "regras com erro", "regras com alerta", "status"],
                               "valor": [self.n_linhas, len(self.erros), len(self.alertas),
                                         "APROVADA" if self.ok else "REPROVADA"]})
        with pd.ExcelWriter(caminho, engine="openpyxl") as w:
            resumo.to_excel(w, sheet_name="Resumo", index=False)
            self.to_dataframe().to_excel(w, sheet_name="Achados", index=False)
        return caminho


def carregar_base(caminho: str | Path) -> pd.DataFrame:
    """Lê CSV ou XLSX como texto (a tipagem é validada em validar)."""
    caminho = Path(caminho)
    if caminho.suffix.lower() == ".csv":
        return pd.read_csv(caminho, dtype=str, keep_default_na=False, na_values=[""], encoding="utf-8-sig")
    if caminho.suffix.lower() in (".xlsx", ".xlsm"):
        xl = pd.ExcelFile(caminho)
        aba = "Base" if "Base" in xl.sheet_names else xl.sheet_names[0]
        return xl.parse(aba, dtype=str)
    raise ValueError(f"Formato não suportado: {caminho.suffix} (use .csv ou .xlsx)")


def _nulo(s: pd.Series) -> pd.Series:
    return s.isna() | (s.astype(str).str.strip() == "")


def _converter(s: pd.Series, tipo: str) -> tuple[pd.Series, pd.Series]:
    """Retorna (série tipada, máscara de valores presentes porém inválidos)."""
    nulo = _nulo(s)
    if tipo == "str":
        return s.where(~nulo).astype(object).map(lambda x: x.strip() if isinstance(x, str) else x), \
            pd.Series(False, index=s.index)
    if tipo in ("int", "float"):
        v = pd.to_numeric(s.where(~nulo), errors="coerce")
        inval = ~nulo & v.isna()
        if tipo == "int":
            inval |= v.notna() & (v != np.floor(v))
            v = v.where(~inval)
        return v, inval
    try:
        v = pd.to_datetime(s.where(~nulo), errors="coerce", format="ISO8601")
    except (ValueError, TypeError):
        v = pd.to_datetime(s.where(~nulo), errors="coerce")
    return v, ~nulo & v.isna()


def validar(df: pd.DataFrame, config: RodadaConfig, escala: pd.DataFrame | None = None,
            definicoes: dict | None = None, curva: pd.DataFrame | None = None) -> RelatorioValidacao:
    """`escala`: arquivo opcional escala_rating (rating_interno, pd_12m) do banco. `definicoes`: conteúdo do arquivo de
    definições; `curva`: tabela anexa curva_lgd (ambos da v2)."""
    df = layout.aplicar_sinonimos(df.reset_index(drop=True))
    rel = RelatorioValidacao(n_linhas=len(df))
    ids = (df["id_operacao"].astype(str) if "id_operacao" in df
           else pd.Series([f"linha {i + 2}" for i in range(len(df))]))

    def reg(sev: str, campo: str, regra: str, mask) -> None:
        mask = pd.Series(mask, index=df.index).fillna(False).astype(bool)
        n = int(mask.sum())
        if n:
            ach = Achado(sev, campo, regra, n, list(ids[mask].head(N_EXEMPLOS)), list(ids[mask]))
            (rel.erros if sev == "erro" else rel.alertas).append(ach)

    # 1. schema, tipos e domínios -------------------------------------------------
    t: dict[str, pd.Series] = {}
    nomes = layout.nomes() + layout.nomes_internos()
    for extra in [c for c in df.columns if c not in nomes]:
        rel.alertas.append(Achado("alerta", extra, "coluna fora do layout (ignorada)", len(df)))
    for c in layout.todos_campos():
        nome = c["nome"]
        if nome not in df.columns:
            if c.get("obrigatorio"):
                rel.erros.append(Achado("erro", nome, "coluna obrigatória ausente", len(df)))
            continue
        serie, inval = _converter(df[nome], c["tipo"])
        t[nome] = serie
        if c.get("obrigatorio"):
            reg("erro", nome, "valor obrigatório ausente", _nulo(df[nome]))
        reg("erro", nome, f"tipo inválido (esperado {c['tipo']})", inval)
        ok = serie.notna()
        dom = layout.dominio(nome)
        if dom is not None:
            permitido = {float(x) for x in dom} if c["tipo"] in ("int", "float") else set(dom)
            reg("erro", nome, "valor fora do domínio", ok & ~serie.isin(permitido))
        if "min" in c:
            reg("erro", nome, f"valor < {c['min']}", ok & (serie < c["min"]))
        if "max" in c:
            reg("erro", nome, f"valor > {c['max']}", ok & (serie > c["max"]))
        if "padrao" in c:
            reg("erro", nome, f"formato inválido (padrão {c['padrao']})",
                ok & ~serie.astype(str).str.fullmatch(c["padrao"]))

    def tem(*cols: str) -> bool:
        return all(x in t for x in cols)

    db = pd.Timestamp(config.data_base)

    # 2. regras de negócio --------------------------------------------------------
    if "id_operacao" in t:
        reg("erro", "id_operacao", "id_operacao duplicado", t["id_operacao"].notna() & t["id_operacao"].duplicated(keep=False))
    atraso = t.get("dias_atraso", pd.Series(np.nan, index=df.index))
    if tem("data_concessao"):
        reg("erro", "data_concessao", "data_concessao <= data_base", t["data_concessao"] > db)
    if tem("data_vencimento"):
        sem_atraso = ~(atraso > 0)
        reg("erro", "data_vencimento", "data_base < data_vencimento (salvo atraso)",
            (t["data_vencimento"] <= db) & sem_atraso)
    if tem("data_concessao", "data_vencimento"):
        reg("erro", "data_vencimento", "data_vencimento > data_concessao",
            t["data_vencimento"] <= t["data_concessao"])
    if tem("saldo_devedor"):
        reg("erro", "saldo_devedor", "saldo_devedor > 0", t["saldo_devedor"] <= 0)
    if tem("dias_atraso", "estagio_4966"):
        reg("erro", "estagio_4966", "dias_atraso > 90 implica estagio_4966 = 3",
            (atraso > 90) & t["estagio_4966"].notna() & (t["estagio_4966"] != 3))
        # Res. CMN 4.966, art. 38, § 7º: presunção de aumento significativo do risco (o § 8º admite até 60 dias)
        reg("alerta", "estagio_4966", "dias_atraso > 30 com estagio_4966 = 1",
            (atraso > 30) & (t["estagio_4966"] == 1))
    if escala is not None:
        for campo, regra, n in escala_rating.problemas(escala):
            rel.erros.append(Achado("erro", f"escala_rating.{campo}", regra, n))
        if tem("rating_interno") and "rating_interno" in escala:
            conhecidos = set(escala["rating_interno"].dropna().astype(str).str.strip())
            reg("erro", "rating_interno", "rating_interno ausente da escala_rating",
                t["rating_interno"].notna() & ~t["rating_interno"].astype(str).isin(conhecidos))
    if tem("provisao", "saldo_devedor"):
        reg("erro", "provisao", "0 <= provisao <= saldo_devedor",
            (t["provisao"] < 0) | (t["provisao"] > t["saldo_devedor"]))
    if tem("tipo_pessoa"):
        pj, pf = t["tipo_pessoa"] == "PJ", t["tipo_pessoa"] == "PF"
        cnae_nulo = _nulo(df["cnae"]) if "cnae" in df.columns else pd.Series(True, index=df.index)
        reg("erro", "cnae", "PJ exige cnae", pj & cnae_nulo)
        if tem("porte"):
            reg("erro", "porte", "PJ exige porte diferente de PF", pj & (t["porte"] == "PF"))
            reg("erro", "porte", "PF exige porte = PF", pf & t["porte"].notna() & (t["porte"] != "PF"))
        if tem("modalidade_bcb"):
            mod = layout.tabela_dominio("dominios/modalidades.csv").set_index("codigo")["tipo_pessoa"]
            pessoa_mod = t["modalidade_bcb"].map(mod)
            reg("alerta", "modalidade_bcb", "modalidade incompatível com tipo_pessoa",
                pessoa_mod.notna() & t["tipo_pessoa"].notna() & (pessoa_mod != t["tipo_pessoa"]))
    if tem("tipo_garantia", "valor_garantia"):
        com_g = t["tipo_garantia"].notna() & (t["tipo_garantia"] != "SEM_GARANTIA")
        reg("erro", "valor_garantia", "valor_garantia > 0 se tipo_garantia != SEM_GARANTIA",
            com_g & ~(t["valor_garantia"] > 0))
        reg("alerta", "valor_garantia", "valor_garantia > 0 com SEM_GARANTIA",
            (t["tipo_garantia"] == "SEM_GARANTIA") & (t["valor_garantia"] > 0))
        if tem("data_avaliacao_garantia"):
            av = t["data_avaliacao_garantia"]
            reg("alerta", "data_avaliacao_garantia", "garantia avaliada há mais de 24 meses",
                com_g & (av < db - pd.DateOffset(months=24)))
            reg("alerta", "data_avaliacao_garantia", "garantia sem data de avaliação", com_g & av.isna())

    # 3. parâmetros internos (v2) ------------------------------------------------
    internos.validar(df, t, reg, rel, Achado, definicoes, curva)
    return rel
