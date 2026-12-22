# PRISMO — Public-data Risk Integrated Scenario MOdel

Motor de VaR de crédito (PF e PJ, horizonte de 1 a 5 anos) calibrado apenas com dados públicos de mercado, aplicável a bancos dos segmentos S1–S5. O banco fornece uma base interna em layout fixo e o PRISMO gera um relatório em PDF.

**Estado atual (S1):** apenas a fundação — configuração, layout, validador e gerador de base hipotética. Coleta, calibragem e motor ainda não existem.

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

A validação separa **erros** (bloqueiam) de **alertas** (não bloqueiam); cada achado traz campo, regra, nº de linhas e exemplos de `id_operacao`.
