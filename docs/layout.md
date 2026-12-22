# Layout da base interna PRISMO

Gerado automaticamente a partir de `prismo/base/layout.yaml` (não editar à mão; rode `python -m prismo.base template`).

Convenções: valores monetários em BRL; taxas e probabilidades em decimal (0.250 = 25%); datas em AAAA-MM-DD; vazio = ausente.

| Campo | Tipo | Obrigatório | Domínio / Regra | Descrição |
|---|---|---|---|---|
| `id_operacao` | texto | Sim | Único na base | Identificador da operação de crédito |
| `id_cliente` | texto | Sim |  | Identificador do cliente (devedor) |
| `id_grupo_economico` | texto | Sim | Igual a id_cliente quando o cliente não pertence a grupo | Identificador do grupo econômico do cliente |
| `tipo_pessoa` | texto | Sim | {PF, PJ} | Tipo de pessoa do devedor |
| `cnpj_raiz` | texto | Não | padrão ^\d{8}$; Somente PJ; 8 dígitos | Raiz do CNPJ do devedor (permite cruzamento com dados públicos) |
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
| `rating_interno` | texto | Sim | {AA, A, B, C, D, E, F, G, H}; Escala Res. CMN 2.682 (AA..H) | Rating interno do cliente/operação |
| `pd_interna` | decimal | Não | faixa [0, 1]; Entre 0 e 1 | Probabilidade de default anual do modelo interno |
| `dias_atraso` | inteiro | Sim | faixa [0, +∞]; >= 0; > 90 implica estagio_4966 = 3 | Dias de atraso na data-base |
| `estagio_4966` | inteiro | Sim | {1, 2, 3} | Estágio de risco conforme Res. CMN 4.966 |
| `provisao` | decimal | Sim | faixa [0, +∞]; Entre 0 e saldo_devedor | Provisão (perda esperada) constituída |
| `tipo_garantia` | texto | Sim | códigos em dominios/garantias.csv; SEM_GARANTIA quando não houver | Tipo da principal garantia |
| `valor_garantia` | decimal | Sim | faixa [0, +∞]; > 0 se tipo_garantia diferente de SEM_GARANTIA; 0 caso contrário | Valor da garantia (avaliação mais recente) |
| `data_avaliacao_garantia` | data (AAAA-MM-DD) | Condicional (garantia real) | Alerta se > 24 meses antes da data-base | Data da última avaliação da garantia |
| `lgd_interna` | decimal | Não | faixa [0, 1]; Entre 0 e 1 | Perda dado o default do modelo interno |
| `moeda` | texto | Sim | {BRL, USD, EUR}; Moeda de denominação; valores sempre em BRL equivalente | Moeda de denominação da operação |

## Domínios em arquivo

- `prismo/base/dominios/modalidades.csv`: domínio oficial de modalidades (os 16 valores do SCR.data/BCB, usados como código), com `tipo_pessoa` permitido e o grupo correspondente no IF.data.
- Estágios (`estagio_4966`): o IF.data não publica a carteira por estágio; o perfil público usa o nível de risco AA–H (até 12/2024, sinalizado por `rating_defasado`) e o estágio da base hipotética é derivado do rating e do atraso.
- `prismo/base/dominios/garantias.csv`: tipos de garantia (inclui `SEM_GARANTIA`).
- `prismo/base/dominios/cnae_secoes.csv`: mapeamento divisão CNAE → seção (usado nos perfis).
