# PRISMO — Public-data Risk Integrated Scenario MOdel

Motor de VaR de crédito (PF e PJ, horizonte de 1 a 5 anos) calibrado apenas com dados públicos de mercado, aplicável a bancos dos segmentos S1–S5. O banco fornece uma base interna em layout fixo e o PRISMO gera um relatório em PDF.

**Estado atual (S2a):** configuração, layout, validador, gerador de base hipotética, coleta das fontes do BCB e perfil real do banco. Calibragem e motor ainda não existem.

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

Limitações do perfil real (registradas em `procedencia` e no `*_conciliacao.csv` de cada perfil):

- o nível de risco AA–H só existe até 12/2024 (Res. CMN 4.966): o perfil usa o último publicado;
- o exterior não tem abertura e é distribuído proporcionalmente no reescalonamento;
- UF e parte das seções CNAE são repartidas com o SCR.data do segmento; "Micro" vai para ME;
- garantia não existe no IF.data: vem das premissas do gerador;
- o webservice do SGS usado para conferir nomes das séries será desativado a partir de 15/01/2027;
- `cnpj_banco: "00000000"` do config de exemplo é, na verdade, a raiz do Banco do Brasil.

A validação separa **erros** (bloqueiam) de **alertas** (não bloqueiam); cada achado traz campo, regra, nº de linhas e exemplos de `id_operacao`.
