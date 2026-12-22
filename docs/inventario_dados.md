# Inventário de dados das pastas irmãs

Gerado por `python -m prismo.coleta inventario`. Uma linha por arquivo em `inventario_dados.csv`; aqui, por família (arquivos que só mudam de data ou entidade). Só nomes de colunas, nunca valores. Regras em `prismo/coleta/inventario.yaml`.

## Resumo por repositório

| repo | arquivos | familias | mb | alta | media | usados |
| --- | --- | --- | --- | --- | --- | --- |
| ALM | 424 | 424 | 30.426 | 0 | 0 | 0 |
| BankSimulator | 5 | 5 | 2.177 | 0 | 0 | 0 |
| BooX | 51 | 51 | 0.982 | 0 | 0 | 0 |
| ChassiRO-completo | 19 | 19 | 0.650 | 0 | 0 | 0 |
| ClimaCred | 5 | 5 | 7.017 | 2 | 0 | 0 |
| ControlesInternos | 4 | 4 | 20.316 | 0 | 0 | 0 |
| CredPipe | 21 | 21 | 0.666 | 0 | 0 | 0 |
| CreditLens | 6 | 6 | 0.024 | 0 | 0 | 0 |
| DadosBancoSafra | 1346 | 100 | 3867.172 | 32 | 0 | 0 |
| DadosMercadoEstr | 96 | 94 | 2.016 | 4 | 8 | 10 |
| Dados_Bacen | 2 | 2 | 0.006 | 0 | 0 | 0 |
| FidcPDD | 5 | 5 | 5.290 | 0 | 0 | 0 |
| IVA | 201 | 149 | 5.499 | 0 | 0 | 0 |
| KMV | 2048 | 219 | 1264.200 | 64 | 70 | 49 |
| MoveAPPBanco | 202 | 124 | 54.065 | 0 | 0 | 0 |
| MoveAPPBanco_v2 | 202 | 124 | 54.065 | 0 | 0 | 0 |
| ORSA | 18 | 18 | 10.436 | 0 | 0 | 0 |
| Osint | 9 | 9 | 5.607 | 0 | 0 | 0 |
| PoliticaMonetariaALR | 69 | 69 | 55.328 | 0 | 0 | 0 |
| PricingMarkov | 37 | 37 | 0.197 | 0 | 0 | 0 |
| ReclamaçõesBacen | 35 | 35 | 0.797 | 0 | 0 | 0 |
| RelatEstabFinanceira | 1 | 1 | 1.317 | 0 | 0 | 0 |
| RiscosClimaticos | 9 | 9 | 120.252 | 1 | 0 | 1 |
| gestorasim | 95 | 95 | 9.740 | 0 | 0 | 0 |
| oprisk_internal_model | 7 | 7 | 3.903 | 0 | 0 | 0 |

## Por que cada prioridade alta

- **ClimaCred** — B5: cópia idêntica da base NGFS (1 arquivos): cópia da base NGFS; alternativa se RiscosClimaticos não existir.
- **ClimaCred** — B5: de-para CNAE -> setor CLIMACRED -> seção (1 arquivos): necessário para levar o choque do setor CLIMACRED à seção CNAE.
- **DadosBancoSafra** — B2: capital (PR, Nível 1, CP, RWA, Basileia); a lógica vai para o PRISMO e a coleta é na fonte (32 arquivos): sem o capital não se expressa VaR e ES em % do capital do banco.
- **DadosMercadoEstr** — B4: trajetórias determinísticas mensais base e estresse nas variáveis do simulador (4 arquivos): cenário ICAAP pronto, na linguagem macro do banco, para o estresse do motor.
- **KMV** — B1: curva de spread por nível PRISMO; spread de mercado por emissor para conferência (12 arquivos): única fonte local de spread de crédito por emissor e prazo, com o prêmio de risco e a parcela não creditícia já estimados; base da perda econômica do motor.
- **KMV** — B1: matriz de migração, escala mestra, parâmetros P->Q do spread e LGD por espécie (10 arquivos): sem a matriz e os parâmetros P->Q não há estrutura a termo de spread consistente com a PD de cada nível.
- **KMV** — B6: eventos de RJ/falência (já usados na 2d) e sinais de default sem fato relevante (7 arquivos): eventos que ancoram a validação fora da amostra da 3b.
- **KMV** — B6: sinais de alerta e Z-score antes do evento, na base de eventos (14 arquivos): acrescentam à base de eventos da 2d o balanço (Z-score) e o preço de mercado do crédito, que ela não tem.
- **KMV** — EDF, DD e sigma do ativo (já usados) (16 arquivos): base da PD de mercado já usada na calibragem.
- **KMV** — curva prefixada e IPCA e CNPJ dos emissores (já acumulados pelo PRISMO) (3 arquivos): insumo do spread observado; o histórico público da ANBIMA é curto.
- **KMV** — mapa DD->EDF (calibragem) e C2 (data de estimação do mapa) (2 arquivos): define quais eventos entraram na estimação do mapa.
- **RiscosClimaticos** — B5: choque de PD por seção CNAE, cenário e ano (1 arquivos): único choque climático setorial com série para o Brasil.

## ALM


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| não usar (balanços hipotéticos) | 424 | 424 | 30.426 |

## BankSimulator


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| não usar (simulador de banco) | 5 | 5 | 2.177 |

## BooX


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| não usar (banco modelo fictício) | 51 | 51 | 0.982 |

## ChassiRO-completo


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| não usar (demonstração) | 19 | 19 | 0.650 |

## ClimaCred

| arquivo (família) | n | MB | fonte | frequencia | periodo | chave | colunas | usa | uso | prioridade |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| data/cnae20_classes_isic4.csv | 1 | 0.089 | IBGE CONCLA (CNAE 2.0 x ISIC 4) | - | - | setor | classe; classe_fmt; descricao; grupo; divisao; secao; isic; isic_parcial; observacao | não | B5: de-para CNAE -> setor CLIMACRED -> seção | alta |
| data/ngfs/CLIMACRED_IIASA_<data>_07_02.xlsx | 1 | 6.891 | NGFS short-term scenarios v1.1 (CLIMACRED, IIASA) | anual 2022-2030 | 2025-07-02 a 2025-07-02 | cenário | Model; Scenario; Region; Variable; Unit; 2022; 2023; 2024; 2025; 2026; 2027; 2028; 2029; 2030 | não | B5: cópia idêntica da base NGFS | alta |

Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| não usar (carteira e DPD de exemplo) | 3 | 3 | 0.037 |

## ControlesInternos


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| fora do escopo | 4 | 4 | 20.316 |

## CredPipe


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| não usar (base simulada) | 21 | 21 | 0.666 |

## CreditLens


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| não usar (carteiras e templates de teste) | 6 | 6 | 0.024 |

## DadosBancoSafra

| arquivo (família) | n | MB | fonte | frequencia | periodo | chave | colunas | usa | uso | prioridade |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| data/exports/capital.xlsx | 1 | 0.011 | BCB IF.data (relatório 5, capital) | trimestral | - | CNPJ, data, grau | data_base; grupo; entidade; cod_inst; instituicao; patrimonio_referencia; capital_nivel_1; capital_principal; capital_complementar; capital_nivel_2; rwa_total; rwa_credito; rwa_mercado; rwa_operacional; ... | não | B2: capital (PR, Nível 1, CP, RWA, Basileia); a lógica vai para o PRISMO e a coleta é na fonte | alta |
| data/silver/bcb_cosif/<data>.parquet | 91 | 18.359 | BCB e CVM | mensal/trimestral | 2019-03 a 2026-09-01 | CNPJ, data | data_base; cnpj; nome; atributo; documento; conta; nome_conta; saldo; agencia; cod_conglomerado; nome_conglomerado; segmento; grupo; is_safra | não | balancetes, taxas e demonstrações para benchmarks futuros (PRISMO coleta IF.data e SGS na fonte) | baixa |
| data/silver/bcb_ifdata/<data>.parquet | 31 | 26.241 | BCB IF.data (relatório 5, capital) | trimestral | 2019-03 a 2026-09-01 | CNPJ, data | data_base; cod_inst; tipo_inst; relatorio; nome_relatorio; grupo_conta; conta; nome_coluna; descricao_coluna; valor; nome_instituicao; cod_conglomerado_prudencial; cod_conglomerado_financeiro; cnpj_instituicao_lider; ... | não | B2: capital (PR, Nível 1, CP, RWA, Basileia); a lógica vai para o PRISMO e a coleta é na fonte | alta |
| data/silver/bcb_ifdata_cadastro/<data>.parquet | 31 | 3.309 | BCB e CVM | mensal/trimestral | 2019-03 a 2026-09-01 | CNPJ, data | data_base; cod_inst; nome_instituicao; tcb; segmento_tb; sr; uf; situacao; cod_conglomerado_prudencial; cod_conglomerado_financeiro; cnpj_instituicao_lider | não | balancetes, taxas e demonstrações para benchmarks futuros (PRISMO coleta IF.data e SGS na fonte) | baixa |
| data/silver/bcb_reclamacoes/<data>.parquet | 4 | 0.053 | BCB e CVM | mensal/trimestral | 2025-12 a 2026-09-01 | CNPJ, data | ano; periodo; categoria; tipo_instituicao; cnpj_if; instituicao; indice; qtd_reclamacoes_respondidas; qtd_procedentes; qtd_procedentes_extrapoladas; qtd_analisadas; qtd_clientes_total; qtd_clientes_ccs; qtd_clientes_scr; ... | não | balancetes, taxas e demonstrações para benchmarks futuros (PRISMO coleta IF.data e SGS na fonte) | baixa |
| data/silver/bcb_sgs/<data>.parquet | 13 | 0.030 | BCB e CVM | mensal/trimestral | 2025-12 a 2026-12-22 | data | data_base; serie; nome_serie; data; valor | não | balancetes, taxas e demonstrações para benchmarks futuros (PRISMO coleta IF.data e SGS na fonte) | baixa |
| data/silver/bcb_taxas_juros/<data>.parquet | 12 | 0.193 | BCB e CVM | mensal/trimestral | 2025-12 a 2026-11-01 | CNPJ, data, modalidade | data_base; periodicidade; inicio_periodo; fim_periodo; segmento; modalidade; posicao; instituicao_financeira; cnpj8; taxa_ao_mes; taxa_ao_ano; grupo; is_safra | não | balancetes, taxas e demonstrações para benchmarks futuros (PRISMO coleta IF.data e SGS na fonte) | baixa |
| data/silver/cvm_dfp/composicao_capital/<data>.parquet | 2 | 0.007 | BCB e CVM | mensal/trimestral | 2025 a 2026 | CNPJ, data | cnpj_cia; dt_refer; versao; denom_cia; qt_acao_ordin_cap_integr; qt_acao_pref_cap_integr; qt_acao_total_cap_integr; qt_acao_ordin_tesouro; qt_acao_pref_tesouro; qt_acao_total_tesouro; grupo; is_safra | não | balancetes, taxas e demonstrações para benchmarks futuros (PRISMO coleta IF.data e SGS na fonte) | baixa |
| data/silver/cvm_dfp/demonstracoes/<data>.parquet | 2 | 0.075 | BCB e CVM | mensal/trimestral | 2025 a 2026 | CNPJ, data | cnpj_cia; dt_refer; versao; denom_cia; cd_cvm; grupo_dfp; moeda; escala_moeda; ordem_exerc; dt_fim_exerc; cd_conta; ds_conta; vl_conta; st_conta_fixa; ... | não | balancetes, taxas e demonstrações para benchmarks futuros (PRISMO coleta IF.data e SGS na fonte) | baixa |
| data/silver/cvm_dfp/documentos/<data>.parquet | 2 | 0.006 | BCB e CVM | mensal/trimestral | 2025 a 2026 | CNPJ, data | cnpj_cia; dt_refer; versao; denom_cia; cd_cvm; categ_doc; id_doc; dt_receb; link_doc; grupo; is_safra | não | balancetes, taxas e demonstrações para benchmarks futuros (PRISMO coleta IF.data e SGS na fonte) | baixa |
| data/silver/cvm_fre/documentos/<data>.parquet | 1 | 0.006 | BCB e CVM | mensal/trimestral | 2026 a 2026-12-31 | CNPJ, data | cnpj_cia; dt_refer; versao; denom_cia; cd_cvm; categ_doc; id_doc; dt_receb; link_doc; grupo; is_safra | não | balancetes, taxas e demonstrações para benchmarks futuros (PRISMO coleta IF.data e SGS na fonte) | baixa |
| data/silver/cvm_itr/composicao_capital/<data>.parquet | 1 | 0.005 | BCB e CVM | mensal/trimestral | 2026 a 2026-09-30 | CNPJ, data | cnpj_cia; dt_refer; versao; denom_cia; qt_acao_ordin_cap_integr; qt_acao_pref_cap_integr; qt_acao_total_cap_integr; qt_acao_ordin_tesouro; qt_acao_pref_tesouro; qt_acao_total_tesouro; grupo; is_safra | não | balancetes, taxas e demonstrações para benchmarks futuros (PRISMO coleta IF.data e SGS na fonte) | baixa |
| data/silver/cvm_itr/demonstracoes/<data>.parquet | 1 | 0.176 | BCB e CVM | mensal/trimestral | 2025-01-01 a 2026-09-30 | CNPJ, data | cnpj_cia; dt_refer; versao; denom_cia; cd_cvm; grupo_dfp; moeda; escala_moeda; ordem_exerc; dt_fim_exerc; cd_conta; ds_conta; vl_conta; st_conta_fixa; ... | não | balancetes, taxas e demonstrações para benchmarks futuros (PRISMO coleta IF.data e SGS na fonte) | baixa |
| data/silver/cvm_itr/documentos/<data>.parquet | 1 | 0.005 | BCB e CVM | mensal/trimestral | 2026 a 2026-11-13 | CNPJ, data | cnpj_cia; dt_refer; versao; denom_cia; cd_cvm; categ_doc; id_doc; dt_receb; link_doc; grupo; is_safra | não | balancetes, taxas e demonstrações para benchmarks futuros (PRISMO coleta IF.data e SGS na fonte) | baixa |

Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| fora do escopo do risco de crédito do PRISMO | 28 | 139 | 801.762 |
| nenhum (usar a fonte original) | 57 | 970 | 3016.490 |
| sem uso identificado | 1 | 44 | 0.442 |

## DadosMercadoEstr

| arquivo (família) | n | MB | fonte | frequencia | periodo | chave | colunas | usa | uso | prioridade |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cenarios/output/cenarios_<id>.csv | 2 | 0.016 | cenários ICAAP (Focus + satélites + episódio) | por rodada (anual 2027-2029) | 2026-12-18 a 2026-12-21 | cenário | indicador; nome; unidade; agregacao; adverso; 2027_base; 2027_estresse; 2028_base; 2028_estresse; 2029_base; 2029_estresse; choque; tipo_choque; origem_base; ... | sim | B4: trajetórias determinísticas mensais base e estresse nas variáveis do simulador | alta |
| cenarios/output/cenarios_<id>.xlsx | 2 | 0.034 | cenários ICAAP (Focus + satélites + episódio) | por rodada (anual 2027-2029) | 2026-12-18 a 2026-12-21 | cenário | indicador; nome; unidade; agregacao; adverso; 2027_base; 2027_estresse; 2028_base; 2028_estresse; 2029_base; 2029_estresse; choque; tipo_choque; origem_base; ... | não | B4: trajetórias determinísticas mensais base e estresse nas variáveis do simulador | alta |
| cenarios/output/satelites.csv | 1 | 0.003 | satélites dos cenários ICAAP | - | - | cenário | indicador; dependente; frequencia; sinais_esperados; constante; constante_ep; constante_p; regressor1; coef1; coef1_ep; coef1_p; regressor2; coef2; coef2_ep; ... | não | documentação das equações dos cenários | baixa |
| data/export/balanca_comercial.parquet | 1 | 0.004 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-01 a 2026-11-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/cds_5a.parquet | 1 | 0.006 | FRED e outras (externas, fora do SGS) | diária/mensal | 2023-12-19 a 2026-12-17 | data | date; value; vintage_ts; source | sim | macro externo (já usado) | media |
| data/export/confianca_consumidor.parquet | 1 | 0.004 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-01 a 2026-12-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/confianca_empresarial.parquet | 1 | 0.002 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2010-01-01 a 2026-11-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/crb.parquet | 1 | 0.004 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-01 a 2026-11-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/credito_pf_pib.parquet | 1 | 0.003 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2007-03-01 a 2026-10-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/credito_pj_pib.parquet | 1 | 0.003 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2007-03-01 a 2026-10-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/credito_total.parquet | 1 | 0.004 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-01 a 2026-10-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/credito_total_pib.parquet | 1 | 0.004 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-01 a 2026-10-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/dbgg_pib.parquet | 1 | 0.003 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2006-12-01 a 2026-10-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/desemprego.parquet | 1 | 0.002 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2012-03-01 a 2026-10-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/embi_br.parquet | 1 | 0.050 | FRED e outras (externas, fora do SGS) | diária/mensal | 1994-04-29 a 2024-07-30 | data | date; value; vintage_ts; source | sim | macro externo (já usado) | media |
| data/export/endividamento_pf_renda.parquet | 1 | 0.003 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2005-01-01 a 2026-09-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/eurusd.parquet | 1 | 0.055 | FRED e outras (externas, fora do SGS) | diária/mensal | 2000-01-03 a 2026-12-11 | data | date; value; vintage_ts; source | sim | macro externo (já usado) | media |
| data/export/fed_funds.parquet | 1 | 0.051 | FRED e outras (externas, fora do SGS) | diária/mensal | 2000-01-01 a 2026-12-17 | data | date; value; vintage_ts; source | sim | macro externo (já usado) | media |
| data/export/focus_balanca_a0.parquet | 1 | 0.043 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-03 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_balanca_a1.parquet | 1 | 0.041 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-03 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_balanca_a2.parquet | 1 | 0.038 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-08-07 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_balanca_a3.parquet | 1 | 0.037 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-08-07 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_cambio_a0.parquet | 1 | 0.036 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-03 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_cambio_a1.parquet | 1 | 0.035 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-13 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_cambio_a2.parquet | 1 | 0.034 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-08-07 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_cambio_a3.parquet | 1 | 0.033 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2001-11-06 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_dbgg_a0.parquet | 1 | 0.014 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2018-01-22 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_dbgg_a1.parquet | 1 | 0.014 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2018-01-22 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_dbgg_a2.parquet | 1 | 0.014 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2018-01-22 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_dbgg_a3.parquet | 1 | 0.014 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2018-01-22 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_ipca_a0.parquet | 1 | 0.045 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-03 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_ipca_a1.parquet | 1 | 0.040 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-13 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_ipca_a2.parquet | 1 | 0.030 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-08-07 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_ipca_a3.parquet | 1 | 0.029 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-08-07 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_pib_a0.parquet | 1 | 0.042 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-03 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_pib_a1.parquet | 1 | 0.037 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-02-01 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_pib_a2.parquet | 1 | 0.030 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-11-30 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_pib_a3.parquet | 1 | 0.029 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-11-30 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_primario_a0.parquet | 1 | 0.034 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-03 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_primario_a1.parquet | 1 | 0.033 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-02-09 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_primario_a2.parquet | 1 | 0.032 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-08-07 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_primario_a3.parquet | 1 | 0.030 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2001-11-06 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_selic_a0.parquet | 1 | 0.029 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-03 a 2026-12-09 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_selic_a1.parquet | 1 | 0.032 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-20 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_selic_a2.parquet | 1 | 0.030 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-08-07 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_selic_a3.parquet | 1 | 0.029 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-08-07 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_top5_cambio_a0.parquet | 1 | 0.029 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2003-01-16 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_top5_cambio_a1.parquet | 1 | 0.029 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2003-01-16 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_top5_cambio_a2.parquet | 1 | 0.028 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2003-01-16 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_top5_cambio_a3.parquet | 1 | 0.028 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2003-01-16 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_top5_ipca_a0.parquet | 1 | 0.036 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2002-01-21 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_top5_ipca_a1.parquet | 1 | 0.031 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2002-01-21 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_top5_ipca_a2.parquet | 1 | 0.027 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2002-01-21 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_top5_ipca_a3.parquet | 1 | 0.027 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2002-01-21 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_top5_pib_a0.parquet | 1 | 0.006 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2023-03-31 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_top5_pib_a1.parquet | 1 | 0.006 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2023-03-31 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_top5_pib_a2.parquet | 1 | 0.005 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2023-03-31 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_top5_pib_a3.parquet | 1 | 0.005 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2023-03-31 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_top5_selic_a0.parquet | 1 | 0.026 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2003-01-16 a 2026-12-09 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_top5_selic_a1.parquet | 1 | 0.028 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2003-01-16 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_top5_selic_a2.parquet | 1 | 0.027 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2003-01-16 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/focus_top5_selic_a3.parquet | 1 | 0.026 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2003-01-16 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/ibovespa.parquet | 1 | 0.059 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-03 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/icbr_usd.parquet | 1 | 0.005 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-01 a 2026-11-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/igpm.parquet | 1 | 0.003 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-01 a 2026-11-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/inad_pf_livres.parquet | 1 | 0.002 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2011-03-01 a 2026-10-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/inad_pj_livres.parquet | 1 | 0.002 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2011-03-01 a 2026-10-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/inad_total_livres.parquet | 1 | 0.002 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2011-03-01 a 2026-10-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/ipca.parquet | 1 | 0.003 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-01 a 2026-11-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/ipca_livres.parquet | 1 | 0.003 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-01 a 2026-11-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/pib_eua.parquet | 1 | 0.002 | FRED e outras (externas, fora do SGS) | diária/mensal | 2000-01-01 a 2026-07-01 | data | date; value; vintage_ts; source | sim | macro externo (já usado) | media |
| data/export/pib_nominal_12m.parquet | 1 | 0.004 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-01 a 2026-11-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/pib_real_aa.parquet | 1 | 0.002 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-01 a 2026-07-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/pib_real_tri.parquet | 1 | 0.002 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-01 a 2026-07-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/pim.parquet | 1 | 0.004 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2002-01-01 a 2026-10-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/pmc_ampliado.parquet | 1 | 0.004 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2003-01-01 a 2026-10-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/pms.parquet | 1 | 0.003 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2011-01-01 a 2026-10-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/primario_pib.parquet | 1 | 0.003 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2002-11-01 a 2026-10-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/primario_pib_sup.parquet | 1 | 0.003 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2002-11-01 a 2026-10-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/primario_rs.parquet | 1 | 0.004 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2001-12-01 a 2026-10-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/primario_rs_sup.parquet | 1 | 0.004 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2001-12-01 a 2026-10-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/ptax.parquet | 1 | 0.063 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-03 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/ptax_media_mensal.parquet | 1 | 0.005 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-01 a 2026-11-01 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/quality_latest.parquet | 1 | 0.014 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 1991-11-15 a 2026-12-09 | data | indicator_id; status; check; date; value; detail | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/run_log_latest.parquet | 1 | 0.005 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | - |  | run_ts; indicator_id; status; n_novas; erro; duracao_s | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/selic_diaria.parquet | 1 | 0.035 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-03 a 2026-12-18 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/selic_meta.parquet | 1 | 0.041 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | 2000-01-01 a 2026-12-21 | data | date; value; vintage_ts; source | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/sp500.parquet | 1 | 0.081 | FRED e outras (externas, fora do SGS) | diária/mensal | 1990-01-02 a 2026-12-18 | data | date; value; vintage_ts; source | sim | macro externo (já usado) | media |
| data/export/ust10.parquet | 1 | 0.040 | FRED e outras (externas, fora do SGS) | diária/mensal | 2000-01-03 a 2026-12-17 | data | date; value; vintage_ts; source | sim | macro externo (já usado) | media |
| data/export/vix.parquet | 1 | 0.055 | FRED e outras (externas, fora do SGS) | diária/mensal | 2000-01-03 a 2026-12-18 | data | date; value; vintage_ts; source | sim | macro externo (já usado) | media |
| data/export/cenarios/cenarios_latest.parquet | 1 | 0.015 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | - | cenário | indicador; nome; unidade; agregacao; adverso; 2027_base; 2027_estresse; 2028_base; 2028_estresse; 2029_base; 2029_estresse; choque; tipo_choque; origem_base; ... | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/cenarios/episodios_latest.parquet | 1 | 0.007 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | - |  | episodio; nome; janela; escolhido; pib_acum_3a; ipca_2029; selic_2029; cambio_2029; inad_pf_2029; inad_pj_2029; desemprego_2029 | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |
| data/export/cenarios/metadados_latest.json | 1 | 0.012 | SGS, Focus, IBGE (catálogo do repo) | diária/mensal/trimestral | - | data | gerado_em; anos; episodio; severidade; trava; data_focus; vintage; spread_divida; justificativa; por_replay; campos; satelites | não | nenhum novo (o PRISMO coleta do SGS e do Focus na fonte) | baixa |

Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| nenhum | 1 | 1 | 0.031 |

## Dados_Bacen

| arquivo (família) | n | MB | fonte | frequencia | periodo | chave | colunas | usa | uso | prioridade |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ICC.csv | 1 | 0.004 | BCB (ICC e concessões) | mensal | - | data | Data; 20631 - Concessões de crédito - Total - R$ (milhões); 27443 - Spread do ICC - Total - p.p. | não | nenhum novo (disponível no SGS) | baixa |
| concessoes_totais.csv | 1 | 0.003 | BCB (ICC e concessões) | mensal | - | data | Data; 20631 - Concessões de crédito - Total - R$ (milhões) | não | nenhum novo (disponível no SGS) | baixa |

## FidcPDD


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| não usar (exemplos) | 5 | 5 | 5.290 |

## IVA

| arquivo (família) | n | MB | fonte | frequencia | periodo | chave | colunas | usa | uso | prioridade |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dados/cosif/<data>.csv | 8 | 0.153 | BCB IF.data e COSIF | trimestral | 2024-09 a 2026-06-01 | data | anomes; cod_congl; conta; nome_conta; saldo | não | nenhum novo (o PRISMO coleta IF.data na fonte) | baixa |
| dados/ifdata/<data>/cadastro.json | 9 | 0.037 | BCB IF.data e COSIF | trimestral | 2024-06 a 2026-06 | CNPJ, data | CodInst; Data; NomeInstituicao; DataInicioAtividade; Tcb; Td; Tc; SegmentoTb; Atividade; Uf; Municipio; Sr; CodConglomeradoFinanceiro; CodConglomeradoPrudencial; ... | não | nenhum novo (o PRISMO coleta IF.data na fonte) | baixa |
| dados/ifdata/<data>/rel<n>.json | 27 | 2.927 | BCB IF.data e COSIF | trimestral | 2024-06 a 2026-06 | data | TipoInstituicao; CodInst; AnoMes; NomeRelatorio; NumeroRelatorio; Grupo; Conta; NomeColuna; DescricaoColuna; Saldo | não | nenhum novo (o PRISMO coleta IF.data na fonte) | baixa |

Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| fora do escopo | 17 | 17 | 0.922 |
| não usar (dependências, testes e cenários hipotéticos) | 129 | 140 | 1.459 |

## KMV

| arquivo (família) | n | MB | fonte | frequencia | periodo | chave | colunas | usa | uso | prioridade |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| data/cotahist/eventos.csv | 1 | 0.003 | B3, CVM, Fundamentus | diária | 2025-10-27 a 2026-11-24 | ticker, data | ticker; data; fator; razao_preco; origem; flag | sim | preços e cadastro (já usados) | media |
| data/cotahist/raw/COTAHIST_A<data>.parquet | 2 | 4.272 | B3, CVM, Fundamentus | diária | 2025 a 2026-12-18 | ticker, data | date; codbdi; ticker; especi; preabe; premax; premin; preco_fech; volume; voltot; fatcot; codisi; dismes | sim | preços e cadastro (já usados) | media |
| saida/KMV_B3_<data>.xlsx | 10 | 6.372 | diagnósticos e relatórios do KMV | diária | 2026-12-04 a 2026-12-18 | CNPJ, ticker, data, setor | Empresa; Razão social; CNPJ; Setor (CVM); Ticker (σ_E); Data do preço; Data do balanço; Fonte do balanço; E (R$ mi); σ_E; PC (R$ mi); PNC (R$ mi); DP (R$ mi); V (R$ mi); ... | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/anbima_cri_cra.parquet | 1 | 0.114 | ANBIMA, B3, SND | diária | 2026-12-07 a 2026-12-21 | ticker, data | data; devedor; securitizadora; serie; emissao; papel; vencimento; indice; taxa_indicativa; pu; pct_par; duration_anos; indexador | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/anbima_debentures.parquet | 1 | 0.571 | ANBIMA e SND | diária | 2026-12-04 a 2026-12-21 | ticker, data | data; papel; nome; vencimento; indice; indexador; taxa_indicativa; duration_anos; pu; pct_par | sim | curva prefixada e IPCA e CNPJ dos emissores (já acumulados pelo PRISMO) | alta |
| saida/historico/anbima_ettj.parquet | 1 | 0.006 | ANBIMA e SND | diária | 2026-12-04 a 2026-12-21 | data | data; curva; b1; b2; b3; b4; l1; l2 | sim | curva prefixada e IPCA e CNPJ dos emissores (já acumulados pelo PRISMO) | alta |
| saida/historico/anbima_titulos_publicos.parquet | 1 | 0.015 | ANBIMA, B3, SND | diária | 2026-12-04 a 2026-12-21 | data | data; titulo; selic; emissao; vencimento; taxa; pu | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/anbima_vna.parquet | 1 | 0.003 | ANBIMA, B3, SND | diária | 2026-12-04 a 2026-12-21 | data | data; titulo; vna; indice; ref | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/backtest_<data>.csv | 5 | 0.554 | diagnósticos e relatórios do KMV | diária | 2026-12-11 a 2026-12-18 | CNPJ, ticker, setor, grau | papel; emissor; cnpj_emissor; setor; grau; indexador; duration_anos; papeis_emissor; faixa_papeis; faixa_valor; spread_bps; pred_emissor; pred_comparaveis; pred_modelo; ... | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/backtest_hierarquia_<data>.csv | 5 | 2.774 | diagnósticos e relatórios do KMV | diária | 2026-12-11 a 2026-12-18 | CNPJ, ticker, setor, grau | papel; tipo; emissor; cnpj; raiz; classe; indexador; duration; grau; setor; papeis_emissor; faixa_papeis; faixa_valor; spread_ind; ... | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/backtest_hierarquia_resumo_<data>.csv | 5 | 0.213 | diagnósticos e relatórios do KMV | diária | 2026-12-11 a 2026-12-18 |  | classe; amostra; corte; faixa; metodo; n; mediana_abs_bp; p90_abs_bp | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/backtest_intragrupo_<data>.csv | 5 | 0.024 | diagnósticos e relatórios do KMV | diária | 2026-12-11 a 2026-12-18 |  | alvo; classe; amostra; preco; papeis; n; mediana_abs_bp; p90_abs_bp; vies_mediano_bp | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/backtest_resumo_<data>.csv | 5 | 0.032 | diagnósticos e relatórios do KMV | diária | 2026-12-11 a 2026-12-18 |  | corte; faixa; amostra; metodo; n; cobertura_pct; mediana_abs_bp; p90_abs_bp; vies_mediano_bp | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/cadastro_cri_cra.csv | 1 | 0.163 | ANBIMA, B3, SND | diária | - | ticker, data | papel; indexador; taxa_emissao; vencimento; regra; cvm_texto; cvm_ref; isin; isin_indexador; isin_taxa; isin_pct; isin_data | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/consistencia_debentures_<data>.csv | 5 | 0.858 | diagnósticos e relatórios do KMV | diária | 2026-12-11 a 2026-12-18 | ticker | papel; indexador; incentivada; taxa; duration; dur_anbima; pu_anbima; pu_calculado; erro_bp; erro_par_bp; vna_fonte; evento; causa | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/consistencia_escada_<data>.csv | 5 | 0.034 | diagnósticos e relatórios do KMV | diária | 2026-12-11 a 2026-12-18 |  | passo; indexador; n; mediana_bp; p90_bp; ate_1bp_pct; ate_3bp_pct; ate_10bp_pct; acima_10bp; vna_do_par; semaforo | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/consistencia_resumo_<data>.csv | 5 | 0.003 | diagnósticos e relatórios do KMV | diária | 2026-12-11 a 2026-12-18 |  | indexador; n; mediana_bp; p90_bp; ate_1bp_pct; ate_3bp_pct; ate_10bp_pct; acima_10bp; vna_do_par; semaforo | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/consistencia_semaforo_<data>.csv | 5 | 0.002 | diagnósticos e relatórios do KMV | diária | 2026-12-11 a 2026-12-18 |  | meta; valor; semaforo | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/consistencia_titulos_<data>.csv | 5 | 0.258 | diagnósticos e relatórios do KMV | diária | 2026-12-04 a 2026-12-21 | data | data; titulo; vencimento; du; taxa; pu_anbima; pu_calculado; erro_pu; erro_bp; pu_ettj; taxa_ettj; erro_ettj_bp | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/curvas_comparacao_<data>.csv | 6 | 0.013 | diagnósticos e relatórios do KMV | diária | 2026-12-10 a 2026-12-18 | grau | grau; T; n; hibrida; migracao; merton | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/curvas_credito_<data>.parquet | 6 | 1.711 | modelo KMV sobre ANBIMA/SND/CVM/B3 | diária (rodadas) | 2026-12-10 a 2026-12-18 | CNPJ, ticker, data, setor, grau | data; cnpj; empresa; ticker; setor; grau; T; fator; cpd_p_hibrida; cpd_p_efetiva; cpd_p_migracao; cpd_p_merton; cpd_merton_bruta; cpd_q; ... | sim | B1: curva de spread por nível PRISMO; spread de mercado por emissor para conferência | alta |
| saida/historico/debentures_spread_<data>.csv | 6 | 2.760 | modelo KMV sobre ANBIMA/SND/CVM/B3 | diária (rodadas) | 2026-12-10 a 2026-12-18 | CNPJ, ticker, data, setor, grau | data; papel; emissor; cnpj_emissor; cnpj_kmv; ticker; empresa; setor; grau; em_default; suporte; ticker_ctl; especie; incentivada; ... | sim | B1: curva de spread por nível PRISMO; spread de mercado por emissor para conferência | alta |
| saida/historico/default_snd_sem_ipe_<data>.csv | 5 | 0.001 | CVM IPE e SND | diária | 2026-12-11 a 2026-12-18 | ticker | papel; emissor; default_evento; volume_janela | sim | B6: eventos de RJ/falência (já usados na 2d) e sinais de default sem fato relevante | alta |
| saida/historico/defaults.csv | 1 | 0.025 | CVM IPE e SND | diária | 2010-05-05 a 2026-11-04 | CNPJ, data | cnpj; data_evento; tipo; link | sim | B6: eventos de RJ/falência (já usados na 2d) e sinais de default sem fato relevante | alta |
| saida/historico/diagnostico_intra_emissor_<data>.csv | 6 | 0.002 | diagnósticos e relatórios do KMV | diária | 2026-12-10 a 2026-12-18 |  | variavel; coef; erro_padrao; t | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/divergencias_<data>.csv | 8 | 0.033 | diagnósticos e relatórios do KMV | diária | 2026-12-08 a 2026-12-18 | CNPJ, ticker, setor | tipo; cnpj; ticker; setor; altman_zem; zona_altman_zem; PD_RN; EDF; liquidez; vies_escore | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/edf_calibragem.json | 1 | 0.005 | estimação KMV | reestimação eventual | - | data | data_estimacao; periodo; n; defaults; companhias; companhias_default; janela_meses; edf_piso; dd_winsor; dd_observado; dd_p1_p99; modelos; fora_do_tempo | não | mapa DD->EDF (calibragem) e C2 (data de estimação do mapa) | alta |
| saida/historico/edf_calibragem_curva.csv | 1 | 0.001 | diagnósticos e relatórios do KMV | diária | - |  | faixa_DD; DD_medio; n; defaults; taxa_observada; wilson_inf; wilson_sup; EDF_modelo_A; isotonica | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/edf_calibragem_decis_A.csv | 1 | 0.001 | diagnósticos e relatórios do KMV | diária | - |  | decil; n; defaults; EDF_media; taxa_observada; wilson_inf; wilson_sup | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/edf_calibragem_decis_B.csv | 1 | 0.001 | diagnósticos e relatórios do KMV | diária | - |  | decil; n; defaults; EDF_media; taxa_observada; wilson_inf; wilson_sup | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/edf_calibragem_isotonica.csv | 1 | 0.323 | diagnósticos e relatórios do KMV | diária | - |  | DD; taxa_isotonica | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/escores_<data>.csv | 8 | 5.408 | KMV (escores contábeis ITR/DFP; resíduo de spread) | diária (rodadas); painel trimestral | 2010-12-31 a 2026-12-18 | CNPJ, ticker, data, setor, grau | cnpj; ticker; setor; financeira; doc; tipo; plano; data_balanco; dt_receb; AT; PL; E_mercado; altman_z; zona_altman_z; ... | não | B6: sinais de alerta e Z-score antes do evento, na base de eventos | alta |
| saida/historico/escores_painel.parquet | 1 | 3.003 | KMV (escores contábeis ITR/DFP; resíduo de spread) | diária (rodadas); painel trimestral | 2010-12-31 a 2026-12-17 | CNPJ, ticker, data, setor, grau | cnpj; ticker; setor; financeira; doc; tipo; plano; data_balanco; dt_receb; AT; PL; E_mercado; altman_z; zona_altman_z; ... | sim | B6: sinais de alerta e Z-score antes do evento, na base de eventos | alta |
| saida/historico/estabilidade_fora_amostra.csv | 1 | 0.005 | diagnósticos e relatórios do KMV | diária | - |  | calibrado; medido; h; n; rmse_log; rmse_bps; rmse_log_dentro; rmse_bps_dentro | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/estabilidade_spread.csv | 1 | 0.003 | diagnósticos e relatórios do KMV | diária | 2026-12-04 a 2026-12-21 | data | data; n_papeis; alpha; beta; erro_log; l_DI_todas; l_DI_< 1; l_DI_1-3; l_DI_3-5; l_DI_> 5; l_IPCA_todas; l_IPCA_1-3; l_IPCA_3-5; l_IPCA_> 5 | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/eventos_credito.csv | 1 | 0.281 | CVM IPE e SND | diária | 2010-01-04 a 2026-12-18 | CNPJ, data | cnpj; nome; data_entrega; categorias; assunto; link; terceiro; situacao; revisao | sim | B6: eventos de RJ/falência (já usados na 2d) e sinais de default sem fato relevante | alta |
| saida/historico/fluxos_instrumentos_<data>.parquet | 5 | 3.610 | ANBIMA, B3, SND | diária | 2026-12-11 a 2035-12-15 | data | data; t; saldo_antes; juros; amortizacao; total; df_modelo; vp_modelo; df_livre_risco; id | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/fontes_<data>.csv | 5 | 0.005 | diagnósticos e relatórios do KMV | diária | 2026-11-01 a 2026-12-21 | data | fonte; status; data_dado; defasagem; unidade; tolerancia; criticidade; mensagem; registrado_em | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/grupos_<data>.csv | 5 | 0.079 | diagnósticos e relatórios do KMV | diária | 2026-12-11 a 2026-12-18 | CNPJ, ticker | cnpj_emissor; cnpj_controlador; suporte; fonte; emissor; controlador; ticker_emissor | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/instrumentos_<data>.parquet | 5 | 1.512 | ANBIMA, B3, SND | diária | 2026-12-11 a 2026-12-18 | CNPJ, ticker, data, grau | data; id; tipo; livro; emissor; cnpj; ticker; grau; suporte; em_default; indexador; incentivada; especie; vencimento; ... | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/ipca_sgs433.csv | 1 | 0.005 | diagnósticos e relatórios do KMV | diária | 2000-01-01 a 2026-11-01 | data | data; valor | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/kmv_mensal.parquet | 1 | 0.017 | Merton/KMV (ITR/DFP e B3) | trimestral e diária | 2026-07-18 a 2026-11-18 | CNPJ, data | cnpj; data; DD | não | EDF, DD e sigma do ativo (já usados) | alta |
| saida/historico/kmv_painel.parquet | 1 | 1.469 | Merton/KMV (ITR/DFP e B3) | trimestral e diária | 2010-03-31 a 2026-09-30 | CNPJ, ticker, data | cnpj; data; motivo; status; dt_refer; dt_receb; ticker; pct_pregoes; E; sigma_E; DP; qtd; n_removidos; n_eventos; ... | sim | EDF, DD e sigma do ativo (já usados) | alta |
| saida/historico/kmv_painel_auc.csv | 1 | 0.001 | Merton/KMV (ITR/DFP e B3) | trimestral e diária | - |  | medida; n; defaults; auc_propria; n_inter; defaults_inter; auc_inter | não | EDF, DD e sigma do ativo (já usados) | alta |
| saida/historico/kmv_painel_cobertura.csv | 1 | 0.003 | Merton/KMV (ITR/DFP e B3) | trimestral e diária | 2010-03-31 a 2026-09-30 | data | data; companhias; com_kmv; defaults_12m; rotuladas; pct_kmv | não | EDF, DD e sigma do ativo (já usados) | alta |
| saida/historico/kmv_painel_faixas.csv | 1 | 0.001 | Merton/KMV (ITR/DFP e B3) | trimestral e diária | - |  | faixa; n; defaults; taxa_P; wilson_inf; wilson_sup; PD_RN_media_Q; razao_Q_sobre_P; aviso | não | EDF, DD e sigma do ativo (já usados) | alta |
| saida/historico/kmv_painel_trajetoria.csv | 1 | 0.003 | Merton/KMV (ITR/DFP e B3) | trimestral e diária | 2021-03-31 a 2023-12-31 | data | data; caso; DD; PD_RN; status; motivo | não | EDF, DD e sigma do ativo (já usados) | alta |
| saida/historico/liquidez_<data>.csv | 5 | 0.010 | ANBIMA, B3, SND | diária | 2026-12-04 a 2026-12-21 | data | data; fator; coef; t; n; r2 | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/marcacao_<data>.csv | 5 | 9.225 | ANBIMA, B3, SND | diária | 2026-12-11 a 2026-12-18 | CNPJ, ticker, data, setor, grau | data; papel; tipo; emissor; cnpj; indexador; classe; vencimento; duration; grau; setor; degrau; nivel_cpc46; nivel_cpc46_com_intragrupo; ... | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/marcacao_curva_<data>.parquet | 5 | 0.255 | ANBIMA, B3, SND | diária | 2026-12-11 a 2026-12-18 | ticker, setor, grau | papel; raiz; grupo; classe; grau; setor; duration; faixa_duration; spread_bps | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/marcacao_distribuicao_<data>.csv | 5 | 0.003 | ANBIMA, B3, SND | diária | 2026-12-11 a 2026-12-18 |  | degrau; nível 1; nível 2; nível 3; sem nível; total | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/marcacao_distribuicao_b3_sem_cadastro_<data>.csv | 5 | 0.000 | ANBIMA, B3, SND | diária | 2026-12-11 a 2026-12-18 |  | tipo; papéis | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/marcacao_fluxos_<data>.parquet | 5 | 3.528 | ANBIMA, B3, SND | diária | 2026-12-11 a 2035-12-27 | ticker, data | data; t; saldo_antes; juros; amortizacao; total; papel | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/marcacao_insumos_<data>.parquet | 5 | 1.314 | ANBIMA, B3, SND | diária | 2026-12-11 a 2026-12-18 | CNPJ, ticker, setor, grau | papel; tipo; emissor; cnpj; indexador; incentivada; especie; lgd; vencimento; taxa_indicativa; pu_anbima; duration; pu_par; evento; ... | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/marcacao_negocios_<data>.parquet | 5 | 10.556 | ANBIMA, B3, SND | diária | 2026-11-23 a 2026-12-18 | ticker, data | data; liquidacao; papel; tipo; quantidade; pu_min; pu_medio; pu_max; n_negocios; volume; classe; spread_bps | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/marcacao_parametros_<data>.json | 4 | 0.001 | ANBIMA, B3, SND | diária | 2026-12-15 a 2026-12-18 | data | data; tratamento_default; ordem_fontes; modo_qp; alpha_qp; beta_qp; calibragem_qp | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/matrizes_<data>.csv | 8 | 0.335 | diagnósticos e relatórios do KMV | diária | 2026-12-08 a 2026-12-18 |  | escore; tipo_matriz; linha; coluna; metrica; valor; n_obs; aviso | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/migracao_edf_antes_depois.csv | 1 | 0.014 | estimação KMV (painel 2010+) | reestimação eventual | - | grau | versao; estimador; grau; etapa; diagonal; pd_default | não | B1: matriz de migração, escala mestra, parâmetros P->Q do spread e LGD por espécie | alta |
| saida/historico/migracao_edf_cohort.csv | 1 | 0.001 | estimação KMV (painel 2010+) | reestimação eventual | - | grau | grau; G1; G2; G3; G4; G5; G6; G7; D | não | B1: matriz de migração, escala mestra, parâmetros P->Q do spread e LGD por espécie | alta |
| saida/historico/migracao_edf_comparacao.csv | 1 | 0.004 | estimação KMV (painel 2010+) | reestimação eventual | - | grau | versao; grau; n_obs; defaults_12m; edf_media; taxa_observada; pd_grau; pd_grau_inf; pd_grau_sup; pd_metodo; pd_ref; pd_cohort_1a; pd_hazard_1a; diag_cohort; ... | não | B1: matriz de migração, escala mestra, parâmetros P->Q do spread e LGD por espécie | alta |
| saida/historico/migracao_edf_hazard.csv | 1 | 0.001 | estimação KMV (painel 2010+) | reestimação eventual | - | grau | grau; G1; G2; G3; G4; G5; G6; G7; D | não | B1: matriz de migração, escala mestra, parâmetros P->Q do spread e LGD por espécie | alta |
| saida/historico/migracao_edf_suav_cohort.csv | 1 | 0.001 | estimação KMV (painel 2010+) | reestimação eventual | - | grau | grau; G1; G2; G3; G4; G5; G6; G7; D | não | B1: matriz de migração, escala mestra, parâmetros P->Q do spread e LGD por espécie | alta |
| saida/historico/migracao_edf_suav_hazard.csv | 1 | 0.001 | estimação KMV (painel 2010+) | reestimação eventual | - | grau | grau; G1; G2; G3; G4; G5; G6; G7; D | não | B1: matriz de migração, escala mestra, parâmetros P->Q do spread e LGD por espécie | alta |
| saida/historico/negocios_b3.parquet | 1 | 5.290 | ANBIMA, B3, SND | diária | 2026-10-19 a 2026-12-18 | ticker, data | data; liquidacao; papel; tipo; quantidade; pu_min; pu_medio; pu_max; n_negocios; volume; classe | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/negocios_b3_coleta.csv | 1 | 0.003 | ANBIMA, B3, SND | diária | 2026-10-19 a 2026-12-18 | data | data; paginas_lidas; paginas_api; linhas; papeis_deb; papeis_cri; papeis_cra; papeis_apos_parada; status; papeis_coletados; papeis_gravados_antes; coletado_em | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/params_<data>.json | 10 | 0.009 | diagnósticos e relatórios do KMV | diária | 2026-12-04 a 2026-12-18 | ticker, data | data; cdi_pct; data_cdi; r_continuo; premio; tickers_falha_download; tickers_recuperados_historico; lista_falha_download; lista_recuperados_historico | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/pd_acumulada_migracao.csv | 1 | 0.014 | diagnósticos e relatórios do KMV | diária | - | grau | versao; grau; horizonte; pd_cohort; pd_hazard; pd_cohort_matriz; pd_hazard_matriz | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/pla_<data>.csv | 5 | 14.701 | diagnósticos e relatórios do KMV | diária | 2026-12-07 a 2026-12-21 | ticker, data | data; papel; indexador; pu0; delta_pu; carry; evento; empate; dv01; cs01; delta_curva_bp; delta_spread_bp; fonte_spread; explicado_completo; ... | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/pla_resumo_<data>.csv | 5 | 0.046 | diagnósticos e relatórios do KMV | diária | 2026-12-11 a 2026-12-18 | grau | nivel; corte; grupo; metodo; amostra; empates_pct; n; spearman; ks; zona; mediana_abs_residuo_bp | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/precos_<data>.parquet | 10 | 9.203 | diagnósticos e relatórios do KMV | diária | 2025-10-17 a 2026-12-18 | ticker, data | ticker; date; close; adjclose; volume | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/premio_isencao_<data>.csv | 5 | 0.005 | diagnósticos e relatórios do KMV | diária | 2026-12-11 a 2026-12-18 | setor, grau | grupo; setor; faixa_duration; nivel; n_isento; n_tributado; premio_bruto_bps; premio_bps; bruto_positivo; valido | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/premio_isencao_mudancas_<data>.csv | 5 | 0.003 | diagnósticos e relatórios do KMV | diária | 2026-12-11 a 2026-12-18 | ticker | papel; degrau; pct_par_antes; spread_bps_antes; pct_par_depois; spread_bps_depois; premio_isencao_bps; dif_pct_par | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/ref_0467f3b_resultado_<data>.csv | 1 | 0.165 | diagnósticos e relatórios do KMV | diária | 2025-12-31 a 2026-12-04 | CNPJ, ticker, data, setor | empresa; razao_social; cnpj; setor; tickers_fca; situacao_cvm; situacao_emissor; data_balanco; fonte_balanco; status; motivo_exclusao; flags; ticker; classe_sigma; ... | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/resultado_<data>.csv | 10 | 2.256 | Merton/KMV (ITR/DFP e B3) | trimestral e diária | 2025-12-02 a 2026-12-18 | CNPJ, ticker, data, setor | empresa; razao_social; cnpj; setor; tickers_fca; situacao_cvm; situacao_emissor; data_balanco; fonte_balanco; data_ultimo_negocio; status; motivo_exclusao; preco_defasado; flags; ... | sim | EDF, DD e sigma do ativo (já usados) | alta |
| saida/historico/series_<data>.parquet | 10 | 8.979 | diagnósticos e relatórios do KMV | diária | 2025-12-02 a 2026-12-18 | CNPJ, data | cnpj; date; E_t; V_t | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/sinal_emissor_<data>.csv | 5 | 0.075 | KMV (escores contábeis ITR/DFP; resíduo de spread) | diária (rodadas); painel trimestral | 2026-12-11 a 2026-12-18 | CNPJ, ticker, grau | cnpj_kmv; papeis; residuo_medio_bps; ticker; empresa; grau; pd1_p_pct; pd1_implicita_pct; gap_pd_pp | sim | B6: sinais de alerta e Z-score antes do evento, na base de eventos | alta |
| saida/historico/snd_cadastro.parquet | 1 | 0.569 | ANBIMA e SND | diária | 1990-01-01 a 2035-12-30 | CNPJ, ticker, data | papel; emissor; cnpj_emissor; situacao; especie; incentivada; spread_emissao; amortizacao; resgate_antecipado; premio_resgate; vne; vna; data_vna; inicio_rentabilidade; ... | sim | curva prefixada e IPCA e CNPJ dos emissores (já acumulados pelo PRISMO) | alta |
| saida/historico/snd_eventos.parquet | 1 | 0.218 | ANBIMA, B3, SND | diária | 2025-11-10 a 2026-12-21 | ticker, data | data; papel; evento; valor; liquidado; data_coleta | não | spread de CRI/CRA e negócios, para uma curva mais ampla; marcação de referência | media |
| saida/historico/tratamento_<data>.csv | 10 | 0.460 | diagnósticos e relatórios do KMV | diária | 2025-12-31 a 2026-12-18 | CNPJ, ticker, data | cnpj; empresa; ticker; sigma_E_bruta; sigma_E; janela_iter; tipo; datas; delta_qtd; truncou_janela | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/historico/laudos/laudo_<data>.xlsx | 4 | 4.718 | diagnósticos e relatórios do KMV | diária | 2026-12-15 a 2026-12-18 | ticker, data, grau | papel; tipo; emissor; indexador; vencimento; duration; criterio; nivel_cpc46; fonte; dados_usados; comparaveis; pu; pct_par; taxa_pct; ... | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/recalibragem/<data>/edf_calibragem.json | 1 | 0.005 | diagnósticos e relatórios do KMV | diária | 2026-12-16 a 2026-12-16 | data | data_estimacao; periodo; n; defaults; companhias; companhias_default; janela_meses; edf_piso; dd_winsor; dd_observado; dd_p1_p99; modelos; fora_do_tempo | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/recalibragem/<data>/edf_calibragem_curva.csv | 1 | 0.001 | diagnósticos e relatórios do KMV | diária | 2026-12-16 a 2026-12-16 |  | faixa_DD; DD_medio; n; defaults; taxa_observada; wilson_inf; wilson_sup; EDF_modelo_A; isotonica | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/recalibragem/<data>/edf_calibragem_decis_A.csv | 1 | 0.001 | diagnósticos e relatórios do KMV | diária | 2026-12-16 a 2026-12-16 |  | decil; n; defaults; EDF_media; taxa_observada; wilson_inf; wilson_sup | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/recalibragem/<data>/edf_calibragem_decis_B.csv | 1 | 0.001 | diagnósticos e relatórios do KMV | diária | 2026-12-16 a 2026-12-16 |  | decil; n; defaults; EDF_media; taxa_observada; wilson_inf; wilson_sup | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/recalibragem/<data>/edf_calibragem_isotonica.csv | 1 | 0.323 | diagnósticos e relatórios do KMV | diária | 2026-12-16 a 2026-12-16 |  | DD; taxa_isotonica | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/recalibragem/<data>/escala_mestra.csv | 1 | 0.001 | diagnósticos e relatórios do KMV | diária | 2026-12-16 a 2026-12-16 | grau | grau; edf_min; edf_max; pd_ref; pd_grau; pd_grau_inf; pd_grau_sup; pd_metodo; pd_grau_suav; pd_grau_inf_suav; pd_grau_sup_suav; pd_metodo_suav | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/recalibragem/<data>/kmv_painel.parquet | 1 | 1.470 | diagnósticos e relatórios do KMV | diária | 2010-03-31 a 2026-12-16 | CNPJ, ticker, data | cnpj; data; motivo; status; dt_refer; dt_receb; ticker; pct_pregoes; E; sigma_E; DP; qtd; n_removidos; n_eventos; ... | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/recalibragem/<data>/migracao_edf_cohort.csv | 1 | 0.001 | diagnósticos e relatórios do KMV | diária | 2026-12-16 a 2026-12-16 | grau | grau; G1; G2; G3; G4; G5; G6; G7; D | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/recalibragem/<data>/migracao_edf_comparacao.csv | 1 | 0.004 | diagnósticos e relatórios do KMV | diária | 2026-12-16 a 2026-12-16 | grau | versao; grau; n_obs; defaults_12m; edf_media; taxa_observada; pd_grau; pd_grau_inf; pd_grau_sup; pd_metodo; pd_ref; pd_cohort_1a; pd_hazard_1a; diag_cohort; ... | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/recalibragem/<data>/migracao_edf_hazard.csv | 1 | 0.001 | diagnósticos e relatórios do KMV | diária | 2026-12-16 a 2026-12-16 | grau | grau; G1; G2; G3; G4; G5; G6; G7; D | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/recalibragem/<data>/migracao_edf_suav_cohort.csv | 1 | 0.001 | diagnósticos e relatórios do KMV | diária | 2026-12-16 a 2026-12-16 | grau | grau; G1; G2; G3; G4; G5; G6; G7; D | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/recalibragem/<data>/migracao_edf_suav_hazard.csv | 1 | 0.001 | diagnósticos e relatórios do KMV | diária | 2026-12-16 a 2026-12-16 | grau | grau; G1; G2; G3; G4; G5; G6; G7; D | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/recalibragem/<data>/pd_acumulada_migracao.csv | 1 | 0.014 | diagnósticos e relatórios do KMV | diária | 2026-12-16 a 2026-12-16 | grau | versao; grau; horizonte; pd_cohort; pd_hazard; pd_cohort_matriz; pd_hazard_matriz | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/recalibragem/<data>/relatorio.json | 1 | 0.015 | diagnósticos e relatórios do KMV | diária | 2026-12-16 a 2026-12-16 | data | data_candidata; data_base_eventos; recomendacao; componentes; politica; blocos | não | conferência (backtest, consistência, diagnósticos) | baixa |
| saida/recalibragem/<data>/relatorio.xlsx | 1 | 0.012 | diagnósticos e relatórios do KMV | diária | 2026-12-16 a 2026-12-16 | data, grau | item; valor; aba:Recomendacao; aba:Vigente_x_candidata; aba:Criterios; aba:PD_por_rating; aba:Decis; aba:Migracao_rating; aba:Binomial; aba:Politica | não | conferência (backtest, consistência, diagnósticos) | baixa |
| src/edf_calibragem.json | 1 | 0.005 | estimação KMV | reestimação eventual | - | data | data_estimacao; periodo; n; defaults; companhias; companhias_default; janela_meses; edf_piso; dd_winsor; dd_observado; dd_p1_p99; modelos; fora_do_tempo | sim | mapa DD->EDF (calibragem) e C2 (data de estimação do mapa) | alta |
| src/escala_mestra.csv | 1 | 0.001 | estimação KMV (painel 2010+) | reestimação eventual | - | grau | grau; edf_min; edf_max; pd_ref; pd_grau; pd_grau_inf; pd_grau_sup; pd_metodo; pd_grau_suav; pd_grau_inf_suav; pd_grau_sup_suav; pd_metodo_suav | sim | B1: matriz de migração, escala mestra, parâmetros P->Q do spread e LGD por espécie | alta |
| src/aplicacoes/calibragem_spread.json | 1 | 0.003 | estimação KMV (painel 2010+) | reestimação eventual | - | data | data; fonte_curva; flag_curva; fonte_debentures; forma; n_papeis; n_emissores; alpha; beta; kappa; erro_log; l; l_incentivada; no_limite; ... | não | B1: matriz de migração, escala mestra, parâmetros P->Q do spread e LGD por espécie | alta |
| src/aplicacoes/emissores_override.csv | 1 | 0.000 | B3, CVM, Fundamentus | diária | - | CNPJ, ticker | papel; cnpj; motivo | sim | preços e cadastro (já usados) | media |
| src/aplicacoes/lgd.csv | 1 | 0.001 | estimação KMV (painel 2010+) | reestimação eventual | - |  | especie; lgd; fonte | não | B1: matriz de migração, escala mestra, parâmetros P->Q do spread e LGD por espécie | alta |
| src/aplicacoes/recuperacoes_default.csv | 1 | 0.000 | registro do KMV (PU pós-default) | eventual | - | ticker, data | papel; data; pu_recuperado; responsavel; justificativa | não | LGD de mercado (próxima sessão) | media |
| src/aplicacoes/spread_qp_vigente.json | 1 | 0.000 | estimação KMV (painel 2010+) | reestimação eventual | - | data | data_estimacao; periodo; alpha; beta; origem; erro_log; n_papeis; n_emissores | não | B1: matriz de migração, escala mestra, parâmetros P->Q do spread e LGD por espécie | alta |
| src/precos/depara_tickers.csv | 1 | 0.001 | B3, CVM, Fundamentus | diária | 2026-02-05 a 2026-08-31 | ticker, data | ticker_antigo; ticker_novo; data_troca; fonte; fator | sim | preços e cadastro (já usados) | media |
| work/empresas.csv | 1 | 0.083 | B3, CVM, Fundamentus | diária | 2025-12-31 a 2026-09-30 | CNPJ, ticker, data, setor | cnpj; nome_fca; tickers; DENOM_SOCIAL; DENOM_COMERC; SETOR_ATIV; SIT; SIT_EMISSOR; dt_bal; fonte; PC; PNC; PL; qt_on; ... | sim | preços e cadastro (já usados) | media |
| work/fundamentus.csv | 1 | 0.045 | B3, CVM, Fundamentus | diária | 2025-12-02 a 2026-12-15 | ticker, data, setor | ticker; nro_acoes; valor_mercado; data_ult_cot; ult_balanco; div_bruta; div_liquida; patrimonio_liquido; vol_med_2m; setor; subsetor; cache | sim | preços e cadastro (já usados) | media |
| work/tickers.csv | 1 | 0.034 | B3, CVM, Fundamentus | diária | - | CNPJ, ticker | cnpj; Nome_Empresarial; ticker; classe; Segmento; qtd_on_unit; qtd_pn_unit | sim | preços e cadastro (já usados) | media |

Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| nenhum (o PRISMO lê as saídas ou a fonte original) | 85 | 1700 | 1153.478 |
| não usar | 7 | 7 | 0.126 |
| sem uso identificado | 21 | 21 | 0.055 |

## MoveAPPBanco


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| nenhum (duplicata do KMV) | 118 | 196 | 53.970 |
| não usar | 6 | 6 | 0.096 |

## MoveAPPBanco_v2


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| nenhum (duplicata do KMV) | 118 | 196 | 53.970 |
| não usar | 6 | 6 | 0.096 |

## ORSA


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| não usar (seguradora, dados de exemplo) | 18 | 18 | 10.436 |

## Osint


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| não usar (amostras de PLD) | 9 | 9 | 5.607 |

## PoliticaMonetariaALR


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| nenhum novo (o PRISMO coleta na fonte) | 69 | 69 | 55.328 |

## PricingMarkov


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| não usar (saídas de exemplo) | 37 | 37 | 0.197 |

## ReclamaçõesBacen


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| indicador de conduta, fora do risco de crédito | 35 | 35 | 0.797 |

## RelatEstabFinanceira

| arquivo (família) | n | MB | fonte | frequencia | periodo | chave | colunas | usa | uso | prioridade |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| RELESTAB<data>-refAnexoEstatistico.xlsx | 1 | 1.317 | BCB (Relatório de Estabilidade Financeira) | - | 2025-10 a 2025-10 |  | aba:Capa; aba:Folha de rosto; aba:Índice; aba:Graf 1.1.1; aba:Graf 1.1.2; aba:Graf 1.1.3; aba:Graf 1.1.4; aba:Graf 1.1.5; aba:Graf 1.1.6; aba:Graf 1.1.7; aba:Graf 1.1.8; aba:Graf 1.1.9; aba:Graf 1.1.10; aba:Graf 1.1.11; ... | não | referência de comparação (benchmarks) | baixa |

## RiscosClimaticos

| arquivo (família) | n | MB | fonte | frequencia | periodo | chave | colunas | usa | uso | prioridade |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1751449298008-V1.1_NGFS_Short_Term_Scenarios/CLIMACRED_IIASA_<data>_07_02.xlsx | 1 | 6.891 | NGFS short-term scenarios v1.1 (CLIMACRED, IIASA) | anual 2022-2030 | 2025-07-02 a 2025-07-02 | cenário | Model; Scenario; Region; Variable; Unit; 2022; 2023; 2024; 2025; 2026; 2027; 2028; 2029; 2030 | sim | B5: choque de PD por seção CNAE, cenário e ano | alta |
| 1751449298008-V1.1_NGFS_Short_Term_Scenarios/EIRIN_IIASA_<data>_07_02.xlsx | 1 | 0.067 | NGFS short-term (modelos macro e danos físicos) | - | 2025-07-02 a 2025-07-02 | cenário | Model; Scenario; Region; Variable; Unit; 2018-01-01 00:00:00; 2018-04-01 00:00:00; 2018-07-01 00:00:00; 2018-10-01 00:00:00; 2019-01-01 00:00:00; 2019-04-01 00:00:00; 2019-07-01 00:00:00; 2019-10-01 00:00:00; 2020-01-01 00:00:00; ... | não | macro dos cenários climáticos (fora do escopo atual) | baixa |
| 1751449298008-V1.1_NGFS_Short_Term_Scenarios/<id>_IIASA_<data>_07_02.xlsx | 1 | 41.113 | NGFS short-term (modelos macro e danos físicos) | - | 2025-07-02 a 2025-07-02 | cenário | Model; Scenario; Region; Variable; Unit; 2021; 2022; 2023; 2024; 2025; 2026; 2027; 2028; 2029; ... | não | macro dos cenários climáticos (fora do escopo atual) | baixa |
| 1751449298008-V1.1_NGFS_Short_Term_Scenarios/direct_impacts_daps_IIASA_<data>_07_02.xlsx | 1 | 2.826 | NGFS short-term (modelos macro e danos físicos) | - | 2025-07-02 a 2025-07-02 | cenário | Model; Scenario; Region; Variable; Unit; 2020; 2021; 2022; 2023; 2024; 2025; 2026; 2027; 2028; ... | não | macro dos cenários climáticos (fora do escopo atual) | baixa |
| 1751449298008-V1.1_NGFS_Short_Term_Scenarios/direct_impacts_dire_IIASA_<data>_07_02.xlsx | 1 | 2.595 | NGFS short-term (modelos macro e danos físicos) | - | 2025-07-02 a 2025-07-02 | cenário | Model; Scenario; Region; Variable; Unit; 2020; 2021; 2022; 2023; 2024; 2025; 2026; 2027; 2028; ... | não | macro dos cenários climáticos (fora do escopo atual) | baixa |
| OLD/BD_Atlas_1991_<data>_v1.0_<data>.04.14_Consolidado.xlsx | 1 | 65.630 | Atlas de Desastres (S2ID) | - | 2024 a 2025 | data, setor | Protocolo_S2iD; Nome_Municipio; Sigla_UF; regiao; Data_Registro; Data_Evento; Cod_Cobrade; tipologia; descricao_tipologia; grupo_de_desastre; Cod_IBGE_Mun; Setores Censitários; Status; DH_Descricao; ... | não | risco físico por município (fora do escopo atual) | baixa |
| OLD/modelo_risco_fisico_atlas_por_municipio.xlsx | 1 | 0.600 | Atlas de Desastres (S2ID) | - | - |  | Cod_IBGE_Mun; Nome_Municipio; Sigla_UF; evento_modelo; n_eventos; ano_min; ano_max; anos_evento_observados; anos_janela_global; lambda_anual; prob_5anos; prejuizo_total_rs; prejuizo_medio_rs; perda_anual_esperada_rs; ... | não | risco físico por município (fora do escopo atual) | baixa |

Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| não usar | 2 | 2 | 0.530 |

## gestorasim


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| não usar (dados simulados e de demonstração) | 95 | 95 | 9.740 |

## oprisk_internal_model


Sem uso:

| motivo | familias | arquivos | MB |
| --- | --- | --- | --- |
| não usar (perdas operacionais sintéticas) | 7 | 7 | 3.903 |

## Demais pastas com arquivos de dados (só contagem)

| pasta | arquivos | MB | tratamento |
| --- | --- | --- | --- |
| 02 - Engenharia de Produtos | 4 | 40.641 | curso, estudo ou projeto fora de risco/dados: não usar |
| 04 - Cálculo Estocástico | 3 | 0.151 | curso, estudo ou projeto fora de risco/dados: não usar |
| 05 - Econometria Aplicada | 15 | 140.821 | curso, estudo ou projeto fora de risco/dados: não usar |
| 06 - Apreçamento de Derivativos | 4 | 0.435 | curso, estudo ou projeto fora de risco/dados: não usar |
| 07 - Otimização de Carteiras | 15 | 8.668 | curso, estudo ou projeto fora de risco/dados: não usar |
| 08 - Derivativos de Renda Fixa e Crédito | 8 | 4.635 | curso, estudo ou projeto fora de risco/dados: não usar |
| 09 - Criptofinanças | 8 | 0.336 | curso, estudo ou projeto fora de risco/dados: não usar |
| 10 - Gestão de Riquezas | 27 | 0.980 | curso, estudo ou projeto fora de risco/dados: não usar |
| 11 - Projetos 1 | 8 | 5.278 | curso, estudo ou projeto fora de risco/dados: não usar |
| 12 - Projetos 2 | 3 | 0.220 | curso, estudo ou projeto fora de risco/dados: não usar |
| 99 - CQF | 19 | 4.190 | curso, estudo ou projeto fora de risco/dados: não usar |
| 99 - Histórico de Perdas | 3 | 0.029 | curso, estudo ou projeto fora de risco/dados: não usar |
| 99 - Tatsat - Blue Print | 3180 | 446.233 | curso, estudo ou projeto fora de risco/dados: não usar |
| 99 - Tese Mestrado | 69 | 2868.871 | não aberta (possível dado de cliente ou interno): não usar |
| Adicionais | 635 | 2166.421 | não aberta (possível dado de cliente ou interno): não usar |
| AnaliseIPCA | 3 | 0.019 | curso, estudo ou projeto fora de risco/dados: não usar |
| AppRegLog | 1 | 0.008 | curso, estudo ou projeto fora de risco/dados: não usar |
| Arbitragem | 267 | 10.804 | curso, estudo ou projeto fora de risco/dados: não usar |
| Avaliar Capital Risco Modelo | 3 | 0.054 | curso, estudo ou projeto fora de risco/dados: não usar |
| BetaBancos | 1 | 0.007 | curso, estudo ou projeto fora de risco/dados: não usar |
| CapitalRiscoModelo | 5 | 0.224 | curso, estudo ou projeto fora de risco/dados: não usar |
| ChassiRO-backup-2026-05-04 | 17 | 0.280 | curso, estudo ou projeto fora de risco/dados: não usar |
| Credit Transition Matrix | 1 | 0.094 | curso, estudo ou projeto fora de risco/dados: não usar |
| CreditFlux | 11 | 29.875 | curso, estudo ou projeto fora de risco/dados: não usar |
| Credito_4131 | 1 | 0.010 | curso, estudo ou projeto fora de risco/dados: não usar |
| CreditRiskBolder | 1 | 0.002 | curso, estudo ou projeto fora de risco/dados: não usar |
| CreditScoringExcel | 13 | 0.885 | curso, estudo ou projeto fora de risco/dados: não usar |
| Crusius | 171 | 1.219 | curso, estudo ou projeto fora de risco/dados: não usar |
| Curso Gestão de Riscos em Bancos | 4 | 0.901 | curso, estudo ou projeto fora de risco/dados: não usar |
| DadosAssets | 1 | 0.306 | curso, estudo ou projeto fora de risco/dados: não usar |
| DashSeguros | 17 | 7.563 | curso, estudo ou projeto fora de risco/dados: não usar |
| DeepCreditRiskWithR | 1 | 7.539 | curso, estudo ou projeto fora de risco/dados: não usar |
| DefSelic | 3 | 0.047 | curso, estudo ou projeto fora de risco/dados: não usar |
| derivx | 5 | 0.005 | curso, estudo ou projeto fora de risco/dados: não usar |
| Docs Mestrado | 1 | 0.009 | curso, estudo ou projeto fora de risco/dados: não usar |
| ECLx4966 | 7 | 0.062 | curso, estudo ou projeto fora de risco/dados: não usar |
| EstudarMarkowitz | 1 | 0.121 | curso, estudo ou projeto fora de risco/dados: não usar |
| EstudoSeriesTempoVAR | 3 | 0.020 | curso, estudo ou projeto fora de risco/dados: não usar |
| FRTB | 1 | 0.011 | curso, estudo ou projeto fora de risco/dados: não usar |
| GaussMandelbrot | 6 | 0.225 | curso, estudo ou projeto fora de risco/dados: não usar |
| HaugCorr | 2 | 0.375 | curso, estudo ou projeto fora de risco/dados: não usar |
| Hipótese de Riemann | 46 | 223.264 | curso, estudo ou projeto fora de risco/dados: não usar |
| Ibovespa | 1 | 0.660 | curso, estudo ou projeto fora de risco/dados: não usar |
| IndicadoresMacro | 1 | 0.031 | curso, estudo ou projeto fora de risco/dados: não usar |
| IRRBB | 1 | 0.012 | curso, estudo ou projeto fora de risco/dados: não usar |
| JurosReais | 1 | 0.011 | curso, estudo ou projeto fora de risco/dados: não usar |
| LivroPricingRaroc | 6 | 0.015 | curso, estudo ou projeto fora de risco/dados: não usar |
| M2M RCMN 4966 | 1 | 0.017 | curso, estudo ou projeto fora de risco/dados: não usar |
| Mentoria FGV | 1 | 0.013 | curso, estudo ou projeto fora de risco/dados: não usar |
| ModeloFraude | 2 | 8.798 | curso, estudo ou projeto fora de risco/dados: não usar |
| ModeloSeguros | 25 | 7.954 | curso, estudo ou projeto fora de risco/dados: não usar |
| MultiplMoeda | 6 | 0.001 | curso, estudo ou projeto fora de risco/dados: não usar |
| OLD | 1 | 0.006 | curso, estudo ou projeto fora de risco/dados: não usar |
| PactoBrasil | 3 | 0.226 | curso, estudo ou projeto fora de risco/dados: não usar |
| Pensadores | 1 | 0.035 | curso, estudo ou projeto fora de risco/dados: não usar |
| PerdasBancos | 1 | 0.014 | curso, estudo ou projeto fora de risco/dados: não usar |
| PFE | 2 | 0.002 | curso, estudo ou projeto fora de risco/dados: não usar |
| Posch | 2 | 0.216 | curso, estudo ou projeto fora de risco/dados: não usar |
| PricingLoansIFRS13 | 1 | 0.168 | curso, estudo ou projeto fora de risco/dados: não usar |
| PricingRAROC | 6 | 0.013 | curso, estudo ou projeto fora de risco/dados: não usar |
| ProgramaOtimização | 6 | 1.757 | curso, estudo ou projeto fora de risco/dados: não usar |
| RiscoDeCredito | 13 | 10.550 | curso, estudo ou projeto fora de risco/dados: não usar |
| RiskFrontier | 3 | 2.551 | curso, estudo ou projeto fora de risco/dados: não usar |
| ROE-EVA | 4 | 0.041 | curso, estudo ou projeto fora de risco/dados: não usar |
| RWA | 4 | 0.071 | curso, estudo ou projeto fora de risco/dados: não usar |
| StressTesting | 6 | 14.922 | curso, estudo ou projeto fora de risco/dados: não usar |
| Swaps | 1 | 0.011 | curso, estudo ou projeto fora de risco/dados: não usar |
| TabelaFipe | 1 | 33.568 | curso, estudo ou projeto fora de risco/dados: não usar |
| TabelaPeriodica | 1 | 0.007 | curso, estudo ou projeto fora de risco/dados: não usar |
| Tempo | 1921 | 22.638 | curso, estudo ou projeto fora de risco/dados: não usar |
| Unit3D | 1 | 0.001 | curso, estudo ou projeto fora de risco/dados: não usar |
| volCDI | 2 | 0.067 | curso, estudo ou projeto fora de risco/dados: não usar |
| volDolar | 2 | 0.001 | curso, estudo ou projeto fora de risco/dados: não usar |
| WooldridgeDados | 8 | 5.212 | curso, estudo ou projeto fora de risco/dados: não usar |
| XRiscs | 1 | 0.026 | curso, estudo ou projeto fora de risco/dados: não usar |
| XvA | 1 | 0.026 | curso, estudo ou projeto fora de risco/dados: não usar |
