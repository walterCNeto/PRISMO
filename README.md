# PRISMO — Public-data Risk Integrated Scenario MOdel

> **Licença proprietária.** Copyright (c) 2026 Walter C. Neto. Todos os direitos reservados. Nenhuma permissão de uso, cópia, modificação ou distribuição é concedida sem autorização prévia e por escrito do autor ([LICENSE](LICENSE)).
>
> *Proprietary software. All rights reserved. No use, copying, modification or distribution without prior written authorization from the author.*

Motor de VaR de crédito (PF e PJ, horizonte de 1 a 5 anos) calibrado apenas com dados públicos de mercado, aplicável a bancos dos segmentos S1–S5. O banco fornece uma base interna em layout fixo e o PRISMO gera um relatório em PDF.

**Estado atual (S4d):** configuração, layout, validador, gerador de base hipotética, coleta (inclusive CVM, companhias canceladas e eventos de default), perfil real do banco e calibragem de PD, escala, satélites macro, regimes, correlações, LGD e CCF, com validação da EDF. Os regimes são orientados a crédito, a PD dos satélites é a média condicional ao macro e a LGD tem versão de recessão. O núcleo do motor simula perdas econômicas e contábeis de 1 a 5 anos, com grupos econômicos e arrasto (seção Motor), com amostragem por importância e ponto de sela na cauda, nas leituras condicional e incondicional. A régua ASRF compara o capital com Basileia e com o Vasicek do filme, e o backtest compara a perda contábil com a despesa de provisão publicada. O núcleo reproduz o CreditLens em modo degenerado, e há decomposição da cauda, cenários ICAAP e NGFS, visão interna de exemplo e bateria de sensibilidades. O relatório final em PDF sai por instituição, com um volume de metodologia (seção Relatório).

> **Aviso:** dados internos reais **nunca** entram no repositório (`dados/internos/` é ignorada pelo git). Bases geradas pelo PRISMO são **hipotéticas** e não representam nenhum banco real; os perfis em `prismo/base/perfis_exemplo/` são fictícios.

## Estrutura

```
prismo/{config,base,coleta,calibragem,motor,benchmarks,relatorio,uso,nota}/   pacote Python
app/                         app Streamlit de visualização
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

## Parâmetros internos (v2, em andamento)

A base aceita os nomes do layout do CreditLens e campos internos opcionais (PD, LGD, CCF, maturidade, CNPJ do tomador, numérico ou alfanumérico). Eles são
validados e a provisão é conciliada contra PD × LGD × EAD. Com qualquer parâmetro interno, o arquivo de definições (YAML) é obrigatório.

Há dois modos de parâmetros. No **mercado** (padrão, o da v1) os campos internos são ignorados. No **interno**, o parâmetro do banco define o nível de cada
operação e o PRISMO define a dinâmica (logit PD no cenário = logit PD interna + Δlogit da célula), com o fator da instituição desligado; no estágio 3, o
`lgd_default_atual` dá o nível e a `curva_lgd` a variação. Com PD TTC, o relatório e o app mostram o deslocamento TTC → PIT por célula. As fórmulas estão em [prismo/motor/interno.py](prismo/motor/interno.py).

```bash
python -m prismo.base validar --config config/exemplo.yaml --arquivo <base>.csv --definicoes <definicoes>.yaml --curva <curva_lgd>.csv
python -m prismo.motor rodar  --config config/exemplo.yaml --base <base>.csv --modo interno --definicoes <definicoes>.yaml --curva-lgd <curva_lgd>.csv
```

No config, o equivalente é `modo: interno`, `arquivo_definicoes` e `arquivo_curva_lgd`. `--modo condicional|exato` continua escolhendo o modo de cálculo.
Campos, sinônimos e modelo de definições em [docs/layout.md](docs/layout.md).

## Coleta (dados públicos do BCB)

```bash
python -m prismo.coleta bcb    --config config/exemplo.yaml   # IF.data + SCR.data + SGS + Focus
python -m prismo.coleta perfil --config config/exemplo.yaml   # perfil real (--cnpj substitui o do config)
python -m prismo.coleta dre    --config config/exemplo.yaml --cnpj <raiz> [<raiz> ...]   # despesa de provisão trimestral, desde 2014
python -m prismo.coleta status                                # cache e datas-base
python scripts/prova_real.py 60872504 62232889 37395399       # perfil -> base -> validação
pytest -m rede                                                # teste de fumaça com rede
```

O cache fica em `dados/publicos/` (fora do git), em parquet com manifesto JSON; `--offline` lê só dele. A primeira coleta baixa vários GB e leva mais de uma hora; as seguintes reaproveitam o cache.

O perímetro do perfil é a carteira **doméstica** (o exterior é excluído e informado em
`saldo_exterior_excluido`). Limitações, registradas em `premissas`, `procedencia` e no
`*_conciliacao.csv` de cada perfil:

- o IF.data **não publica estágios da Res. CMN 4.966**; o nível de risco AA–H só existe até 12/2024 e vem
  com `data_base_rating` e `rating_defasado`;
- o perfil traz uma **aproximação** dos estágios (`estagio_origem`), que o gerador respeita com tolerância de 1%
  do saldo. Estágio 3 = ativos problemáticos (relatório 16) / carteira doméstica. Estágio 2 =
  max(vencido acima de 15 dias − inadimplida arrastada, 0) / carteira ativa, do SCR.data por segmento e tipo de
  cliente: é um **piso por atraso; não inclui SICR**. O bloco `estagios` do config (notas explicativas) prevalece;
- UF e parte das seções CNAE são repartidas com o SCR.data do segmento; "Micro" vai para ME;
- garantia não existe no IF.data: vem das premissas do gerador;
- a provisão é a taxa do relatório Ativo (sem "outras operações com características de concessão de crédito") vezes o
  saldo doméstico; o relatório não separa o exterior, então a taxa é suposta igual nas duas carteiras;
- o IF.data não informa concentração: o gerador usa `pct_top10/50/100` (carteira total) e `pct_top20_pj`
  (carteira PJ) do config (bloco `concentracao`), do perfil ou do default do segmento
  (`prismo/base/dominios/concentracao_segmento.csv`), com tolerância de 2 pontos percentuais. Se o top-10 ficar a mais de 1 ponto do alvo (bases pequenas, com poucos clientes PJ),
  o saldo é redistribuído entre as operações, sem mudar o total de cada modalidade.

Para uma rodada nova, copie `config/modelo.yaml` e preencha o CNPJ.

## Regras da Res. CMN 4.966 e da Res. BCB 352

A Res. CMN 2.682 foi revogada: o AA–H só é usado para ler o histórico do IF.data (até 12/2024). `rating_interno` é texto
livre, na escala do próprio banco; o arquivo opcional `escala_rating` (`rating_interno`, `pd_12m`) dá a PD de cada nível
(`python -m prismo.base validar ... --escala <arquivo>`). As bases hipotéticas usam a escala do PRISMO e vêm com a
`*_escala_rating.csv` correspondente.

O gerador enquadra cada operação nas carteiras C1–C5 (art. 81 da Res. BCB 352) e respeita os pisos de provisão, com
artigo e anexo em cada linha de `prismo/base/dominios/*_352.csv`:

- perda incorrida mínima do ativo inadimplido (> 90 dias), art. 76 e Anexo I: todos os segmentos;
- provisão adicional do art. 78 e Anexo II: S4 e S5 (metodologia simplificada, art. 50 da Res. CMN 4.966).

As premissas de enquadramento estão em `prismo/base/provisao_regulatoria.py` (`PREMISSAS`).

## Calibragem

```bash
python -m prismo.calibragem rodar --config config/calibragem.yaml              # conjunto de parâmetros + relatório (~3 min)
python -m prismo.calibragem rodar --config config/calibragem.yaml --publicar   # e grava a escala usada pelo gerador
python -m prismo.calibragem comparar --base <base>.csv --escala <escala_rating>.csv --data-base 2026-09-30
```

O conjunto versionado fica em `dados/publicos/calibragem/<data_base>/` (parâmetros com erro-padrão ou intervalo, tabelas,
premissas e manifesto com hashes); o relatório, em `saida/calibragem/<data_base>/` (`resumo.md`, `tabelas/`, `figuras/`).
Tudo sai do cache de `prismo.coleta`; as premissas numéricas estão em `config/calibragem.yaml`.

Para o motor: `correlacao_motor` (ρ total, parte macro e ρ condicional por célula), `correlacao_celulas`, `variantes_*` (índice de crédito, padrão, e seis
de sensibilidade, lidos por `regimes.carregar_variante`), `cenarios_icaap`, `lgd.lgd`, `ccf.ccf` e `fator_banco`. A quebra de
2025 é corrigida pelo salto local; as versões `_salto_estimado` e `_sem_correcao` são sensibilidade, assim como `sensibilidade_correlacao_pf`, `*_residual_cobertura`
(correlação residual inflada pela cobertura dos testes condicionais) e `*_elasticidade_encolhida` (satélites menos sensíveis ao macro).

| Módulo | Conteúdo |
| --- | --- |
| `taxas_default.py` | PD por célula (PF x modalidade; PJ x seção CNAE x porte) por residência e por ancoragem na EDF |
| `pd_mercado.py` | EDF direta e derivada das listadas, marcas de qualidade e estrutura a termo de 1 a 5 anos |
| `escala.py`, `visao.py` | escala de 20 níveis + default, leitura do AA–H histórico, PD por estágio, PD de mercado x PD do banco |
| `macro.py`, `satelites.py` | variáveis macro mensais e modelos logit(PD) por célula |
| `indice_credito.py`, `fator_residual.py`, `sensibilidades.py` | índice de estresse de crédito, risco residual e sensibilidades obrigatórias |
| `regimes.py` | índice de estresse, Markov switching, VAR por regime e simulador com âncora no Focus |

Depois de publicar uma escala nova, regenere as bases hipotéticas (`scripts/prova_real.py`).

## Motor

```
python -m prismo.motor rodar --config config/exemplo.yaml --base <arquivo> [--cenario icaap_base|icaap_estresse|ngfs_<nome>] [--modo exato|condicional] [--leitura condicional|incondicional]
python -m prismo.motor.validacao --config config/exemplo.yaml --base <arquivo> --cnpj <raiz>
```

Outras opções de `rodar`: `--cnpj` (troca o banco do config; nome e segmento vêm do perfil), `--visao mercado|interna` (sem ela, as duas quando há `escala_rating`), `--evolucao constante|runoff`, `--horizonte`, `--cenarios` e `--sensibilidade padrao|setores_residual|residual_amostra|residual_cobertura|elasticidade_encolhida|varejo_basileia`. A data-base do config tem de ser a do conjunto de parâmetros. Uma rodada de 5 anos já traz as medidas de 1 a 5 anos.

| Arquivo | Conteúdo |
|---|---|
| `preparacao.py` | célula, PD inicial por visão, deslocamento de logit, cronograma, pisos e preços por nível |
| `simulacao.py` | trajetórias macro (Sobol embaralhado), fatores residuais, PD da célula, LGD do mês |
| `nucleo.py` | perdas por cenário em numba, modos condicional e exato |
| `migracao.py` | matriz de migração em P01–P20 e limiares |
| `perdas.py`, `relatorio.py` | distribuições, VaR, ES, capital e resumo |
| `validacao.py` | testes do núcleo por banco |
| `inclinacao.py` | amostragem por importância: direção, intensidade e pesos |
| `estudos.py` | efeito dos grupos econômicos sobre o VaR (`--sementes`) e erro-padrão com e sem inclinação (`--precisao`) |
| `cauda.py` | contribuições de Euler ao ES por recorte, capital por fonte de risco e trajetória dos piores cenários |
| `comparacoes.py` | ICAAP, NGFS e visão interna de exemplo contra a rodada estocástica |
| `tornado.py` | bateria de sensibilidades, uma premissa por vez |
| `../benchmarks/asrf.py` | capital por Basileia e pelo Vasicek com a correlação do filme, contra o motor |
| `../benchmarks/creditlens.py` | reprodução do CreditLens gaussiano de dois níveis pelo núcleo do PRISMO |
| `../benchmarks/backtest_dre.py` | perda contábil esperada contra a despesa de provisão publicada |

Saída em `saida/motor/<cnpj>_<data_base>/` (fora do repositório): `medidas_*.csv`, `distribuicao_*.parquet` (uma linha por cenário e horizonte), `carteira_*.parquet`, `rodada_*.json`, `premissas.json` e `resumo.md`. As premissas estão em `prismo/motor/relatorio.py` e os parâmetros em `prismo/motor/config.py` (bloco `motor` do config).

O modo exato sorteia cada operação. O condicional soma os valores esperados dados o macro e os fatores e distribui a parte idiossincrática pelo ponto de sela condicional (Lugannani-Rice; `granular: normal` volta à aproximação normal); as 5% maiores operações são sorteadas também nele, porque sem isso o percentil 99,9% de 1 ano ficava até 11,8% abaixo do exato numa base de 5.000 operações. Tolerâncias do teste entre os modos: 2% na mediana, 3% em 90% e 95%, 4% em 99%, 5% em 99,5% e 8% em 99,9% (duas rodadas exatas de 10.000 cenários diferem em até 5% no 99,9%).

**Correlação residual.** Calibrada dentro do motor (`prismo/calibragem/residual_motor.py`): a correlação implícita na taxa de default simulada do 1º ano de cada célula iguala a total do filme, com o piso dos retornos de ativo nas PJ grandes. O fator tem persistência anual AR(1). A versão da 4a é a sensibilidade `residual_amostra`. A correlação entre setores vem das taxas observadas; só com os resíduos, é a sensibilidade `setores_residual`. A calibragem confere que a correlação implícita da taxa agregada acumulada de 1 a 5 anos não passa do limite superior do filme e, se passar, reduz o componente comum do fator (tabelas `correlacao_horizonte` e `fator_comum`).

**Leituras.** `condicional` parte do estado da economia na data-base; `incondicional` sorteia o estado inicial da distribuição estacionária dos regimes e do VAR, remarca a PD e a provisão de partida a ele e usa a correlação residual calibrada com essa variância macro.

**Cauda.** Os choques macro e os fatores setoriais são inclinados na direção da cauda, com a intensidade que leva a perda média ao VaR de 99,9% de um piloto, e 25% dos cenários ficam sem inclinação (`inclinacao`, `parcela_neutra`). As medidas usam os pesos de verossimilhança (coluna `peso` da distribuição), e as tabelas trazem o erro-padrão por bootstrap. O risco de cada nome não é inclinado, então o ganho é menor em carteiras com poucas operações.

**Decomposição da cauda.** `cauda.py` grava `euler_<h>a.csv` (contribuição ao ES de 99,9% e capital alocado por tipo de pessoa, célula, seção, modalidade, estágio, garantia e 20 maiores grupos) e `fontes_<h>a.csv` (capital com uma fonte de risco desligada por vez). As fontes interagem, então a soma dos efeitos não fecha com o capital: a diferença sai numa linha à parte. Cada rodada estocástica grava também `cauda_<rodada>.csv`, com os 10 cenários que mais pesam no ES (`E1` a `E10`), os 10 de maior perda, a média da cauda e a trajetória macro por ano.

**Cenários e visões.** `comparacoes.py` roda ICAAP base e estresse, os quatro NGFS (com os mesmos sorteios da rodada estocástica) e a visão interna ao lado da de mercado. A visão interna usa uma escala de **exemplo**, gravada como `*_EXEMPLO.csv` ao lado da base hipotética: cada operação recebe o rating da sua PD do PRISMO, e a PD do rating é a média do PRISMO com viés de -20%. Não é escala de banco.

**Sensibilidades.** `tornado.py` leva uma premissa por vez aos extremos da faixa registrada (1 ano, constante, condicional) e grava `tornado.csv`, com a variação do capital de 99,9% e o erro-padrão pareado. As correlações residuais não são recalibradas a cada variação.

**Horizonte.** Uma rodada de 5 anos traz as medidas de 1 a 5 anos. Depois do último mês simulado, a taxa real do desconto das recuperações volta à média histórica da série, com a meia-vida da autocorrelação de 12 meses (`taxa_real_apos_horizonte`, `meia_vida_taxa_real`). As medidas saem acumuladas e por ano (acumulada dividida pelo número de anos), e as perdas não abatem margem financeira.

**Backtest contra a DRE.** O padrão `estoque_problematico: piso_atual` mantém no piso de hoje os ativos problemáticos sem atraso acima de 90 dias. A versão anterior, `inadimplido`, leva o piso da Res. BCB 352 adiante com os meses de atraso, deixa o motor acima da despesa publicada de 2025 em diante e ficou como sensibilidade. Limitação: só três datas de 2025 em diante já têm os 4 trimestres seguintes, e até 2024, com o estágio 3 lido dos níveis E a H, a versão atual fica abaixo do publicado na cooperativa e no Daycoval.

**Perda econômica.** Medida contra o valor contábil líquido: o estágio 3 da data-base entra pela perda econômica menos a provisão existente. O estoque inadimplido sai à parte no `resumo.md`, e a perda contábil abre em despesa de provisão e baixas por ano (`contabil_*.csv`). Quando a provisão do estágio 3 passa da perda econômica estimada dele, a perda esperada pode ser negativa; o `resumo.md` traz os valores.

**Grupos econômicos.** Operações do mesmo `id_grupo_economico` têm latentes correlacionadas (0,800, premissa `correlacao_grupo`), e o default de uma operação leva as outras do cliente (`arrasto: nenhum|cliente|grupo`). A PD da calibragem vem da carteira inadimplida arrastada do SCR, então o arrasto não soma defaults (`arrasto_preserva_pd`).

```
python -m prismo.benchmarks.asrf --config config/exemplo.yaml --base <arquivo> --cnpj <raiz>
python -m prismo.motor.estudos --config config/exemplo.yaml --base <arquivo> --cnpj <raiz> [--sementes 42 43 44] [--precisao]
python -m prismo.benchmarks.backtest_dre --config config/exemplo.yaml --base <arquivo> --cnpj <raiz>   # depois da coleta `dre`
```

**Reprodução do CreditLens.** `creditlens.py` lê um clone do repositório `walterCNeto/creditlens` (somente leitura; por padrão `../CreditLens/CreditLens`, ou `--creditlens` / `PRISMO_CREDITLENS_DIR`) e roda a mesma carteira nos dois motores: um período, sem macro nem regimes, LGD e EAD fixas e as correlações de ativo da calibragem do CreditLens. Critério: perda esperada a menos de 0,5% e VaR de 99% e 99,9% dentro do intervalo de 95% do Monte Carlo. As diferenças de definição estão em `DIFERENCAS`; a única com efeito visível é o ES do CreditLens, que não inclui a maior perda da amostra (de 0,3% a 0,7% no ES de 99,9% com 60.000 cenários).

```
python -m prismo.benchmarks.creditlens --config config/exemplo.yaml --base <arquivo> --cnpj <raiz> [--so sintetica|base]
python -m prismo.motor.cauda --config config/exemplo.yaml --base <arquivo> --cnpj <raiz> [--anos 1] [--cenarios 4000]
python -m prismo.motor.comparacoes --config config/exemplo.yaml --base <arquivo> --cnpj <raiz> [--so cenarios|visoes]
python -m prismo.motor.tornado --config config/exemplo.yaml --base <arquivo> --cnpj <raiz>
```

## Relatório

```
python -m prismo.relatorio gerar --config config/exemplo.yaml [--no-anonimizar] [--normalizar] [--cnpj <raiz> ...]
```

Gera em `saida/relatorio/` um PDF por instituição com rodada gravada na data-base e o volume de metodologia (textos em `docs/metodologia/`). Precisa de LaTeX (pdflatex). Só lê as saídas do motor e da calibragem. A distribuição do ICAAP estresse e as trajetórias macro mensais, que o motor não grava, são reconstruídas em `saida/relatorio/insumos/` chamando o motor com a mesma semente, e conferidas contra `cenarios.csv` e `cauda_*.csv` (cerca de 6 minutos por instituição, uma vez).

Com `--normalizar`, os valores em reais viram índice com a carteira doméstica = 100 (% da exposição), sem PR, e saem só os relatórios por instituição (`*_normalizado.pdf`).

A anonimização (padrão) troca o nome pelo segmento. Os valores em reais e em % do patrimônio de referência continuam no PDF e permitem identificar a instituição.

## App

Visualização interativa das saídas já gravadas. O app só lê `saida/motor/`, `saida/calibragem/`, `saida/relatorio/` e os perfis públicos, sem rodar motor nem calibragem.

```bash
pip install -e ".[app]"
streamlit run app/prismo_app.py
```

A barra lateral escolhe a instituição (sempre anônima), carteira, leitura, horizonte, perda e nível. Com **Normalizar** ligado (padrão), os valores aparecem em % da exposição, sem reais e sem PR. A distribuição do ICAAP estresse, o leque das trajetórias e os PDFs vêm do relatório (seção Relatório), que precisa ter sido gerado antes.

## Nota técnica

Nota pública com a metodologia, o guia de uso, a leitura dos resultados e o referencial teórico. A fonte é [docs/nota_tecnica.md](docs/nota_tecnica.md), lida pela página **Nota técnica** do app (nos dois modos) e pelo PDF. Os números vêm de `app/dados_publicacao/`. Depois de mudar a fonte, a calibragem ou o motor:

```
python -m prismo.nota                 # exemplo da base S3, diagrama e PDF em app/dados_publicacao/docs/ (precisa de LaTeX)
python -m prismo.nota --sem-exemplo   # só o diagrama e o PDF
pytest tests/test_nota.py tests/test_publicacao_dados.py
```

## Publicação

Modo para o Streamlit Community Cloud: o app lê só `app/dados_publicacao/`, versionada no repositório. Os valores vêm em % da exposição, sem reais e sem PR, e as instituições aparecem como Banco S1, S3 e S5. A página Documentos fica oculta (os relatórios em PDF não são publicados). A **Nota técnica** e o PDF dela são publicados. A única página que aceita upload e roda o motor é **Use o PRISMO** (abaixo).

Para atualizar os dados depois de uma rodada nova (motor, calibragem e relatório já gerados):

```bash
python -m prismo.app_export
pytest tests/test_publicacao_dados.py tests/test_publicacao_app.py
git add app/dados_publicacao && git commit && git push
```

**Use o PRISMO.** Demonstração sobre base hipotética, nos segmentos S1 a S5: exemplo guiado, validação de base enviada (CSV ou XLSX, até 5.000 linhas e 10 MB) e execução reduzida do motor (2.000 cenários, 1 ano, carteira constante). O VaR aparece com o intervalo de 95% da simulação, em três leituras: bruta, líquida do estágio 3 (a perda econômica das demais páginas) e líquida de toda a provisão. A base fica só na memória da sessão. Não há parâmetros próprios de composição e fator da instituição para S2 e S4, e a página avisa. O que ela lê está em `app/dados_publicacao/uso/` e `bases_exemplo/`, regerados com:

```
python -m prismo.uso.pacote
pytest tests/test_uso.py tests/test_publicacao_dados.py
```

Medido em 4 núcleos: 34 a 38 s com as bases de exemplo (2.000 linhas) e 56 s e 390 MB de pico com 5.000 linhas. Num servidor menor, e na primeira execução, demora mais. `numba`, `statsmodels`, `pydantic`, `pyyaml` e `openpyxl` estão no `requirements.txt` por causa dessa página.

Para conferir o modo localmente: `PRISMO_PUBLICACAO=1 streamlit run app/prismo_app.py` (no PowerShell, `$env:PRISMO_PUBLICACAO=1; streamlit run app/prismo_app.py`).

No [share.streamlit.io](https://share.streamlit.io):

1. Entrar com a conta do GitHub.
2. **Create app** → implantar a partir do GitHub; escolher este repositório e o branch `main`.
3. **Main file path:** `app/prismo_app.py`.
4. Em **Advanced settings**, escolher Python 3.12 e colar em **Secrets**: `PRISMO_PUBLICACAO = "1"`
5. **Deploy.** As dependências vêm de `requirements.txt`.
6. App de repositório público nasce público. Para restringir o acesso, usar **Settings → Sharing**; conferir lá antes de divulgar o endereço.

A anonimização é nominal. A composição por modalidade, o fator da instituição e o backtest contra a despesa de provisão derivam de dados públicos do IF.data, e quem os comparar com essa fonte pode identificar a instituição. Vale considerar isso antes de liberar o acesso ou tornar o app público.

## Coleta de mercado

```bash
python -m prismo.coleta mercado --config config/exemplo.yaml
```

| Saída em `dados/publicos/` | Conteúdo | Origem |
| --- | --- | --- |
| `kmv/` | EDF, DD, σ do ativo e marcas de qualidade por companhia e data; cadastro com CNPJ raiz, setor B3 e seção CNAE | repositório KMV |
| `cotahist_hist/` | preços diários do mercado à vista (lote padrão), um parquet por ano desde 2004 | anuais da B3 (o bruto é apagado) |
| `retornos/` | retornos mensais por companhia, índices por seção CNAE e divergências da emenda | B3 até 2024, COTAHIST do KMV de 2025 em diante |
| `anbima/` | ETTJ prefixada e IPCA, taxas e spreads de debêntures, CNPJ do emissor | ANBIMA e SND (públicos), mais o acumulado do KMV |
| `macro_ext/` | séries externas que não estão no SGS | repositório DadosMercadoEstr |

Os dois repositórios são lidos **somente como arquivos de saída**, copiados para `snapshot_*/` com manifesto.
Ficam por padrão ao lado da pasta do PRISMO (`--kmv`, `--dados-mercado` ou as variáveis `PRISMO_KMV_DIR` e
`PRISMO_DADOS_MERCADO_DIR`). A leitura é recusada entre 20h e 22h e quando algum arquivo parece estar sendo
escrito; `--offline` usa o último snapshot.

Limitações:

- EDF só existe nas rodadas diárias do KMV (poucas datas); o painel trimestral desde 2010 traz DD e σ, sem EDF;
- sem a coleta da CVM (abaixo), o setor B3 vem da classificação lida do Fundamentus pelo KMV: companhia sem página lá fica sem seção CNAE e sem
  valor de mercado; o de-para está em `prismo/coleta/dominios/setor_b3_cnae.csv` (casos ambíguos marcados);
- os índices são de retorno de preço (sem proventos) e não há retorno de saída: a perda depois do último negócio não
  aparece;
- sem a coleta da CVM, os índices têm **viés de sobrevivência** (só o cadastro atual do KMV) e o peso é o valor de
  mercado atual levado para trás pelo preço;
- o COTAHIST não traz fator de ajuste e o log de eventos do KMV só cobre 2025 em diante: salto com mudança do
  número de distribuição (acima de 1,6x) ou acima de 4x é zerado e contado; bonificações pequenas passam;
- no macro externo, o CDS 5 anos é a série principal de risco-país, mas é um proxy (spread de corporativos da
  América Latina); o EMBI+ foi descontinuado em 07/2024;
- os arquivos públicos da ANBIMA cobrem poucos dias: o histórico se acumula a cada coleta (a série longa exige
  cadastro no ANBIMA Data e não é usada);
- o DadosMercadoEstr não tem séries de atividade ou juros de China e Europa nem commodities fora do SGS.

## Coleta CVM: companhias canceladas, valor de mercado e eventos de default

```bash
python -m prismo.coleta cvm --config config/exemplo.yaml     # --semelhanca-minima 0.92 (nome aproximado)
```

| Saída em `dados/publicos/` | Conteúdo |
| --- | --- |
| `cvm/` | cadastro (inclusive canceladas), FCA, composição do capital (ITR/DFP) e capital social (FRE) |
| `ligacao/` | papel (código x emissor ISIN) → CNPJ, com a regra usada, cobertura por ano e `revisao_nomes.csv` |
| `retornos/` | retornos e índices com listadas e canceladas, ações em circulação e comparação por seção CNAE |
| `eventos/` | `default.csv` (eventos por CNPJ e data, com fontes e EDF anterior) e `kmv_descartados.csv` |

As regras estão no início de `ligacao.py`, `capital.py` e `eventos.py`. Limitações:

- o FCA só informa códigos de negociação de 2018 em diante; antes disso a ligação depende do ISIN e do nome de pregão.
  Vale conferir a lista de revisão: há papéis grandes que ficam abaixo do limite (ex.: BPAC, informado como "000000");
- a composição do capital só existe de 2020 em diante; antes, a quantidade vem do FRE, e antes da primeira divulgação
  ela é repetida para trás (`extrapolado`);
- as quantidades da CVM têm erros de preenchimento (milhares, ações a mais); as correções de `capital.py` não pegam
  todos;
- o setor das companhias que o KMV não tem vem de `dominios/setor_cvm_cnae.csv` (casos ambíguos marcados);
- a EDF anterior aos eventos vem do painel do KMV, cujo mapeamento DD → EDF foi estimado sobre defaults do próprio
  painel: a validação não é fora da amostra.

A validação separa **erros** (bloqueiam) de **alertas** (não bloqueiam); cada achado traz campo, regra, nº de linhas e exemplos de `id_operacao`.

## Reaproveitamento dos projetos irmãos

```
python -m prismo.coleta inventario                                    # docs/inventario_dados.{md,csv}
python -m prismo.coleta reaproveitamento --config config/exemplo.yaml  # spread, capital, fator, cenários, NGFS, sinais
```

Ver [docs/reaproveitamento.md](docs/reaproveitamento.md). Correções manuais em
`prismo/coleta/dominios/correcoes_manuais/`.
