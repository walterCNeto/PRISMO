# Layout da base interna PRISMO

Gerado automaticamente a partir de `prismo/base/layout.yaml` (não editar à mão; rode `python -m prismo.base template`).

Convenções: valores monetários em BRL; taxas e probabilidades em decimal (0.250 = 25%); datas em AAAA-MM-DD; vazio = ausente.

| Campo | Tipo | Obrigatório | Domínio / Regra | Descrição |
|---|---|---|---|---|
| `id_operacao` | texto | Sim | Único na base | Identificador da operação de crédito |
| `id_cliente` | texto | Sim |  | Identificador do cliente (devedor) |
| `id_grupo_economico` | texto | Sim | Igual a id_cliente quando o cliente não pertence a grupo | Identificador do grupo econômico do cliente |
| `tipo_pessoa` | texto | Sim | {PF, PJ} | Tipo de pessoa do devedor |
| `cnpj_raiz` | texto | Não | padrão ^[0-9A-Z]{8}$; Somente PJ; 8 caracteres (numérico ou alfanumérico) | Raiz do CNPJ do devedor (permite cruzamento com dados públicos) |
| `ticker` | texto | Não | padrão ^[A-Z]{4}\d{1,2}$; Somente PJ listada | Ticker do devedor ou controlador, se listado em bolsa |
| `cnae` | texto | Condicional (PJ) | padrão ^\d{7}$; Obrigatório para PJ; 7 dígitos | Código CNAE da atividade principal |
| `porte` | texto | Sim | {PF, MEI, ME, EPP, MEDIA, GRANDE}; PF exige porte = PF; PJ exige porte diferente de PF | Porte do devedor |
| `uf` | texto | Sim | {AC, AL, AM, AP, BA, CE, DF, ES, GO, MA, MG, MS, MT, PA, PB, PE, PI, PR, RJ, RN, RO, RR, RS, SC, SE, SP, TO} | UF do devedor |
| `modalidade_bcb` | texto | Sim | códigos em dominios/modalidades.csv; Código de modalidade (lista em dominios/modalidades.csv) | Modalidade de crédito conforme SCR/BCB |
| `produto` | texto | Sim |  | Nome do produto na instituição |
| `data_concessao` | data (AAAA-MM-DD) | Sim | <= data_base | Data de concessão/contratação |
| `data_vencimento` | data (AAAA-MM-DD) | Sim | > data_base (salvo atraso) e > data_concessao | Data de vencimento final |
| `saldo_devedor` | decimal | Sim | > 0 | Saldo devedor na data-base (exposição contábil) |
| `limite_disponivel` | decimal | Não | faixa [0, +∞]; >= 0; vazio equivale a 0 | Limite contratado ainda não utilizado (rotativos) |
| `taxa_aa` | decimal | Sim | faixa [0, +∞]; >= 0, decimal ao ano | Taxa efetiva anual da operação |
| `indexador` | texto | Sim | {PRE, CDI, IPCA, TR, USD, OUTRO} | Indexador da operação |
| `tipo_amortizacao` | texto | Sim | {PRICE, SAC, BULLET, ROTATIVO} | Sistema de amortização |
| `rating_interno` | texto | Não | Texto livre: escala própria do banco; se houver escala_rating, deve constar nela | Rating interno do cliente/operação |
| `pd_interna` | decimal | Não | faixa [0, 1]; Entre 0 e 1 | Descontinuado em favor de pd_12m (no modo interno, preenche o pd_12m vazio) |
| `dias_atraso` | inteiro | Sim | faixa [0, +∞]; >= 0; > 90 implica estagio_4966 = 3; > 30 com estágio 1 gera alerta | Dias de atraso na data-base |
| `estagio_4966` | inteiro | Sim | {1, 2, 3} | Estágio de risco conforme Res. CMN 4.966 |
| `provisao` | decimal | Sim | faixa [0, +∞]; Entre 0 e saldo_devedor | Provisão (perda esperada) constituída |
| `tipo_garantia` | texto | Sim | códigos em dominios/garantias.csv; SEM_GARANTIA quando não houver | Tipo da principal garantia |
| `valor_garantia` | decimal | Sim | faixa [0, +∞]; > 0 se tipo_garantia diferente de SEM_GARANTIA; 0 caso contrário | Valor da garantia (avaliação mais recente) |
| `data_avaliacao_garantia` | data (AAAA-MM-DD) | Condicional (garantia real) | Alerta se > 24 meses antes da data-base | Data da última avaliação da garantia |
| `lgd_interna` | decimal | Não | faixa [0, 1]; Entre 0 e 1 | Descontinuado em favor de lgd (no modo interno, preenche o lgd vazio) |
| `moeda` | texto | Sim | {BRL, USD, EUR}; Moeda de denominação; valores sempre em BRL equivalente | Moeda de denominação da operação |

## Campos internos (v2, opcionais)

Validados e conciliados com a provisão; entram no cálculo só no modo interno (`modo: interno`), e o modo mercado não os usa. Com qualquer parâmetro interno, o arquivo de definições (YAML) é obrigatório.

| Campo | Tipo | Parâmetro interno | Domínio / Regra | Descrição |
|---|---|---|---|---|
| `cnpj_tomador` | texto | Não | Somente PJ; 14 caracteres (numérico ou alfanumérico) com dígito verificador válido | CNPJ do tomador (padrão do KMV) |
| `pd_12m` | decimal | Sim | faixa [0, 1]; 0 <= pd_12m <= pd_lifetime <= 1; estágio 3 = 1; estágios 1 e 2 < 1 | PD interna de 12 meses |
| `pd_lifetime` | decimal | Sim | faixa [0, 1]; pd_12m <= pd_lifetime; estágio 3 = 1; estágios 1 e 2 < 1; exige maturidade_meses | PD interna da vida da operação |
| `maturidade_meses` | decimal | Sim | > 0; obrigatória com pd_lifetime | Maturidade residual em meses |
| `lgd` | decimal | Sim | faixa [0, 1]; Entre 0 e 1; exige tipo_lgd (na linha ou o padrão das definições) | LGD interna (estágios 1 e 2) |
| `tipo_lgd` | texto | Não | {longo_prazo, downturn}; Vazio assume tipo_lgd_padrao das definições, com alerta | Tipo da LGD informada |
| `meses_em_default` | decimal | Não | faixa [0, +∞]; >= 0; obrigatório no estágio 3 quando houver parâmetro interno | Meses desde o default |
| `lgd_default_atual` | decimal | Sim | faixa [0, 1]; Entre 0 e 1; estágio 3 | LGD em default atual (BEEL) |
| `ccf` | decimal | Sim | faixa [0, 1]; Entre 0 e 1 | Fator de conversão do limite não utilizado |

## Nomes aceitos (CreditLens)

| Nome aceito | Campo do PRISMO |
|---|---|
| `id_contrato` | `id_operacao` |
| `id_contraparte` | `id_cliente` |
| `exposicao` | `saldo_devedor` |
| `limite` | `limite_disponivel` |
| `modalidade` | `modalidade_bcb` |
| `segmento` | `tipo_pessoa` |
| `estagio` | `estagio_4966` |
| `garantia_tipo` | `tipo_garantia` |
| `garantia_valor` | `valor_garantia` |
| `rating` | `rating_interno` |
| `pd` | `pd_12m` |
| `prazo_anos` | `maturidade_meses` |

`prazo_anos` é convertido para meses. `garantia_tipo`: `financeira` vira `APLICACAO_FINANCEIRA`, `fidejussoria` vira `AVAL`, vazio vira `SEM_GARANTIA`. Sem `id_operacao` nem `id_contrato`, `id_contraparte` identifica também a operação. `pd_interna` e `lgd_interna` estão descontinuados (use `pd_12m` e `lgd`): seguem aceitos, preenchem o campo novo vazio no modo interno e na conciliação, e não contam como parâmetro interno da v2.

## Arquivo de definições

```yaml
# Definições dos parâmetros internos do banco (obrigatório quando a base traz parâmetro interno)
tipo_pd: PIT                    # TTC ou PIT
definicao_default: 90_dias      # 90_dias ou estagio_3_4966
horizonte_pd_meses: 12          # horizonte de pd_12m
tipo_lgd_padrao: longo_prazo    # longo_prazo ou downturn (vale para tipo_lgd vazio)
regra_sicr:
  texto: "Atraso acima de 30 dias ou PD lifetime três vezes a da concessão"
  limiar: 3.0                   # opcional
```

## Arquivo opcional `escala_rating`

Escala de rating do banco: PD de 12 meses de cada rating_interno (visão interna). Uma linha por rating, em ordem de risco; pd_12m em (0, 1] e monotônica na ordem informada. CSV próprio ou aba `Escala_rating` do XLSX.

| Campo | Tipo | Regra | Descrição |
|---|---|---|---|
| `rating_interno` | texto | Único; cobre todos os ratings da base | Rating na escala do banco |
| `pd_12m` | decimal | Em (0, 1] | Probabilidade de default em 12 meses (decimal) |

## Arquivo opcional `curva_lgd`

Curva interna de LGD por tempo em default (estágio 3). lgd monótona não decrescente em mes_em_default dentro de cada modalidade (fora disso, alerta); modalidade 'todos' vale para as sem curva própria. CSV próprio ou aba `Curva_lgd` do XLSX.

| Campo | Tipo | Regra | Descrição |
|---|---|---|---|
| `modalidade` | texto | Código de modalidade_bcb ou todos | Modalidade |
| `mes_em_default` | decimal | >= 0; único por modalidade | Meses desde o default |
| `lgd` | decimal | Entre 0 e 1 | LGD em default nesse mês |

## Domínios em arquivo

- `prismo/base/dominios/modalidades.csv`: domínio oficial de modalidades (os 16 valores do SCR.data/BCB, usados como código), com `tipo_pessoa` permitido e o grupo correspondente no IF.data.
- Estágios (`estagio_4966`): Res. CMN 4.966. O IF.data não publica a carteira por estágio; o perfil público traz uma aproximação, substituída pelo bloco `estagios` do config quando houver.
- `prismo/base/dominios/carteiras_352.csv`, `pisos_perda_incorrida_352.csv` e `provisao_adicional_simplificada_352.csv`: carteiras C1–C5 e pisos de provisão da Res. BCB 352/2023, com artigo e anexo por linha.
- `prismo/base/dominios/escala_prismo.csv`: escala de rating do PRISMO (20 níveis e o default), usada nas bases hipotéticas. `aah_para_prismo.csv` serve só para ler o AA–H histórico do IF.data (até 12/2024).
- `prismo/base/dominios/garantias.csv`: tipos de garantia (inclui `SEM_GARANTIA`).
- `prismo/base/dominios/cnae_secoes.csv`: mapeamento divisão CNAE → seção (usado nos perfis).
