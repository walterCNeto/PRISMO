# PRISMO — Public-data Risk Integrated Scenario MOdel

Motor de VaR de crédito (PF e PJ, horizonte de 1 a 5 anos) calibrado apenas com dados públicos de mercado, aplicável a bancos dos segmentos S1–S5. O banco fornece uma base interna em layout fixo e o PRISMO gera um relatório em PDF.

**Estado atual (S2b):** configuração, layout, validador, gerador de base hipotética, coleta das fontes do BCB e de mercado e perfil real do banco. Calibragem e motor ainda não existem.

> **Aviso:** dados internos reais **nunca** entram no repositório (`dados/internos/` é ignorada pelo git). Bases geradas pelo PRISMO são **hipotéticas** e não representam nenhum banco real; os perfis em `prismo/base/perfis_exemplo/` são fictícios.

## Estrutura

```
prismo/{config,base,coleta,calibragem,motor,benchmarks,relatorio}/   pacote Python
prismo/base/layout.yaml      fonte única do layout da base interna
config/                      YAMLs de rodada (exemplo.yaml)
docs/layout.md               dicionário do layout (gerado)
dados/{publicos,internos,hipoteticos}/   dados (internos e hipotéticos fora do git)
saida/                       resultados de rodada (fora do git)
tests/                       testes pytest
```

## Uso

```bash
pip install -e .

# gerar base hipotética a partir de um perfil de banco
python -m prismo.base gerar --config config/exemplo.yaml \
    --perfil prismo/base/perfis_exemplo/banco_s3_ficticio.json --saida dados/hipoteticos/

# validar uma base (csv ou xlsx); relatórios CSV/XLSX em saida/
python -m prismo.base validar --config config/exemplo.yaml --arquivo dados/hipoteticos/<arquivo>.csv

# regenerar template Excel (prismo/base/templates/layout_base.xlsx) e docs/layout.md
python -m prismo.base template

pytest
```

## Coleta (dados públicos do BCB)

```bash
python -m prismo.coleta bcb    --config config/exemplo.yaml   # IF.data + SCR.data + SGS + Focus
python -m prismo.coleta perfil --config config/exemplo.yaml   # perfil real (--cnpj substitui o do config)
python -m prismo.coleta status                                # cache e datas-base
python scripts/prova_real.py 60872504 62232889 37395399       # perfil -> base -> validação
pytest -m rede                                                # teste de fumaça com rede
```

O cache fica em `dados/publicos/` (fora do git), em parquet com manifesto JSON; `--offline` lê só dele. A primeira coleta baixa vários GB e leva mais de uma hora; as seguintes reaproveitam o cache.

O perímetro do perfil é a carteira **doméstica** (o exterior é excluído e informado em
`saldo_exterior_excluido`). Limitações, registradas em `premissas`, `procedencia` e no
`*_conciliacao.csv` de cada perfil:

- o IF.data **não publica estágios da Res. CMN 4.966**; o nível de risco AA–H só existe até 12/2024 e vem
  com `data_base_rating` e `rating_defasado`. O relatório 16 traz ativos problemáticos, inadimplência e
  carteiras C1–C5, que não substituem o AA–H;
- UF e parte das seções CNAE são repartidas com o SCR.data do segmento; "Micro" vai para ME;
- garantia não existe no IF.data: vem das premissas do gerador;
- a taxa de provisão exclui "outras operações com características de concessão de crédito", mas o
  relatório Ativo não separa o exterior.

Para uma rodada nova, copie `config/modelo.yaml` e preencha o CNPJ.

## Coleta de mercado

```bash
python -m prismo.coleta mercado --config config/exemplo.yaml
```

| Saída em `dados/publicos/` | Conteúdo | Origem |
| --- | --- | --- |
| `kmv/` | EDF, DD, σ do ativo e marcas de qualidade por companhia e data; cadastro com CNPJ raiz, setor B3 e seção CNAE | repositório KMV |
| `retornos/` | retornos mensais por companhia e índices por seção CNAE | COTAHIST guardado pelo KMV |
| `anbima/` | ETTJ prefixada e IPCA, taxas e spreads de debêntures, CNPJ do emissor | ANBIMA e SND (públicos), mais o acumulado do KMV |
| `macro_ext/` | séries externas que não estão no SGS | repositório DadosMercadoEstr |

Os dois repositórios são lidos **somente como arquivos de saída**, copiados para `snapshot_*/` com manifesto.
Ficam por padrão ao lado da pasta do PRISMO (`--kmv`, `--dados-mercado` ou as variáveis `PRISMO_KMV_DIR` e
`PRISMO_DADOS_MERCADO_DIR`). A leitura é recusada entre 20h e 22h e quando algum arquivo parece estar sendo
escrito; `--offline` usa o último snapshot.

Limitações:

- EDF só existe nas rodadas diárias do KMV (poucas datas); o painel trimestral desde 2010 traz DD e σ, sem EDF;
- o setor B3 vem da classificação lida do Fundamentus pelo KMV: companhia sem página lá fica sem seção CNAE e sem
  valor de mercado; o de-para está em `prismo/coleta/dominios/setor_b3_cnae.csv` (casos ambíguos marcados);
- os índices são de retorno de preço (sem proventos), com histórico desde 2025 e peso pelo valor de mercado atual
  levado para trás pelo preço;
- os arquivos públicos da ANBIMA cobrem poucos dias: o histórico se acumula a cada coleta (a série longa exige
  cadastro no ANBIMA Data e não é usada);
- o DadosMercadoEstr não tem séries de atividade ou juros de China e Europa nem commodities fora do SGS.

A validação separa **erros** (bloqueiam) de **alertas** (não bloqueiam); cada achado traz campo, regra, nº de linhas e exemplos de `id_operacao`.
