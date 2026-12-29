"""Gera o template Excel e docs/layout.md a partir do layout.yaml."""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from prismo.base import internos, layout

RAIZ = Path(__file__).resolve().parents[2]
CAMINHO_TEMPLATE = layout.DIR_BASE / "templates" / "layout_base.xlsx"
CAMINHO_DOCS = RAIZ / "docs" / "layout.md"

_TIPOS = {"str": "texto", "int": "inteiro", "float": "decimal", "date": "data (AAAA-MM-DD)"}


def gerar_template(caminho: Path = CAMINHO_TEMPLATE) -> Path:
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    cab = PatternFill("solid", fgColor="1F3864")
    fonte = Font(bold=True, color="FFFFFF")

    dic = wb.active
    dic.title = "Dicionario"
    dic.append(["Campo", "Tipo", "Obrigatório", "Domínio / Regra", "Descrição"])
    for c in layout.todos_campos():
        dic.append([c["nome"], _TIPOS[c["tipo"]], layout.texto_obrigatorio(c),
                    layout.descricao_dominio(c), c["descricao"]])
    for cel in dic[1]:
        cel.fill, cel.font = cab, fonte
    for col, larg in zip("ABCDE", (26, 18, 22, 70, 60)):
        dic.column_dimensions[col].width = larg
    for linha in dic.iter_rows(min_row=2):
        for cel in linha:
            cel.alignment = Alignment(wrap_text=True, vertical="top")
    dic.freeze_panes = "A2"

    base = wb.create_sheet("Base")
    base.append(layout.nomes() + layout.nomes_internos())
    for i, cel in enumerate(base[1], start=1):
        cel.fill, cel.font = cab, fonte
        base.column_dimensions[get_column_letter(i)].width = max(16, len(cel.value) + 4)
    base.freeze_panes = "A2"
    # listas suspensas para domínios curtos
    for i, c in enumerate(layout.todos_campos(), start=1):
        if "dominio" in c:
            lista = ",".join(str(x) for x in c["dominio"])
            if len(lista) <= 250:
                dv = DataValidation(type="list", formula1=f'"{lista}"', allow_blank=True)
                base.add_data_validation(dv)
                dv.add(f"{get_column_letter(i)}2:{get_column_letter(i)}100000")
    for nome, arq in layout.arquivos_opcionais().items():
        aba = wb.create_sheet(nome.capitalize())
        aba.append([c["nome"] for c in arq["campos"]])
        for i, cel in enumerate(aba[1], start=1):
            cel.fill, cel.font = cab, fonte
            aba.column_dimensions[get_column_letter(i)].width = 22
        aba.freeze_panes = "A2"
    wb.save(caminho)
    return caminho


def gerar_docs(caminho: Path = CAMINHO_DOCS) -> Path:
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    linhas = [
        "# Layout da base interna PRISMO",
        "",
        "Gerado automaticamente a partir de `prismo/base/layout.yaml` (não editar à mão; rode `python -m prismo.base template`).",
        "",
        "Convenções: valores monetários em BRL; taxas e probabilidades em decimal (0.250 = 25%); datas em AAAA-MM-DD; vazio = ausente.",
        "",
        "| Campo | Tipo | Obrigatório | Domínio / Regra | Descrição |",
        "|---|---|---|---|---|",
    ]
    for c in layout.campos():
        d = layout.descricao_dominio(c).replace("|", "\\|")
        linhas.append(f"| `{c['nome']}` | {_TIPOS[c['tipo']]} | {layout.texto_obrigatorio(c)} | {d} | {c['descricao']} |")
    linhas += ["", "## Campos internos (v2, opcionais)", "", "Validados e conciliados com a provisão; entram no cálculo só no modo interno (`modo: interno`), e o modo mercado não os usa. "
               "Com qualquer parâmetro interno, o arquivo de definições (YAML) é obrigatório.", "", "| Campo | Tipo | Parâmetro interno | Domínio / Regra | Descrição |", "|---|---|---|---|---|"]
    for c in layout.campos_internos():
        d = layout.descricao_dominio(c).replace("|", "\\|")
        linhas.append(f"| `{c['nome']}` | {_TIPOS[c['tipo']]} | {'Sim' if c.get('parametro') else 'Não'} | {d} | {c['descricao']} |")
    linhas += ["", "## Nomes aceitos (CreditLens)", "", "| Nome aceito | Campo do PRISMO |", "|---|---|"]
    linhas += [f"| `{a}` | `{b}` |" for a, b in layout.sinonimos().items()]
    linhas += ["", "`prazo_anos` é convertido para meses. `garantia_tipo`: `financeira` vira `APLICACAO_FINANCEIRA`, `fidejussoria` vira `AVAL`, vazio vira `SEM_GARANTIA`. "
               "Sem `id_operacao` nem `id_contrato`, `id_contraparte` identifica também a operação. `pd_interna` e `lgd_interna` estão descontinuados (use `pd_12m` e `lgd`): seguem aceitos, preenchem o campo novo vazio no modo interno e na conciliação, e não contam como "
               "parâmetro interno da v2.", "", "## Arquivo de definições", "", "```yaml", internos.MODELO_DEFINICOES.rstrip(), "```"]
    for nome, arq in layout.arquivos_opcionais().items():
        linhas += ["", f"## Arquivo opcional `{nome}`", "", f"{arq['descricao']}. {arq['regra']}. CSV próprio ou aba "
                   f"`{nome.capitalize()}` do XLSX.", "", "| Campo | Tipo | Regra | Descrição |", "|---|---|---|---|"]
        linhas += [f"| `{c['nome']}` | {_TIPOS[c['tipo']]} | {c['regra']} | {c['descricao']} |" for c in arq["campos"]]
    linhas += [
        "",
        "## Domínios em arquivo",
        "",
        "- `prismo/base/dominios/modalidades.csv`: domínio oficial de modalidades (os 16 valores do SCR.data/BCB, "
        "usados como código), com `tipo_pessoa` permitido e o grupo correspondente no IF.data.",
        "- Estágios (`estagio_4966`): Res. CMN 4.966. O IF.data não publica a carteira por estágio; o perfil público "
        "traz uma aproximação, substituída pelo bloco `estagios` do config quando houver.",
        "- `prismo/base/dominios/carteiras_352.csv`, `pisos_perda_incorrida_352.csv` e "
        "`provisao_adicional_simplificada_352.csv`: carteiras C1–C5 e pisos de provisão da Res. BCB 352/2023, com "
        "artigo e anexo por linha.",
        "- `prismo/base/dominios/escala_prismo.csv`: escala de rating do PRISMO (20 níveis e o default), usada nas "
        "bases hipotéticas. `aah_para_prismo.csv` serve só para ler o AA–H histórico do IF.data (até 12/2024).",
        "- `prismo/base/dominios/garantias.csv`: tipos de garantia (inclui `SEM_GARANTIA`).",
        "- `prismo/base/dominios/cnae_secoes.csv`: mapeamento divisão CNAE → seção (usado nos perfis).",
        "",
    ]
    caminho.write_text("\n".join(linhas), encoding="utf-8")
    return caminho
