# Correções manuais

Prevalecem sobre as regras automáticas, ficam registradas no manifesto das saídas que alteram e aparecem no
`python -m prismo.coleta status`. Rode `python -m prismo.coleta cvm --config ...` depois de editar.

- `ligacao_ticker_cnpj.csv`: liga o papel (código de negociação + posições 3-6 do ISIN) ao CNPJ; regra `manual`.
- `paridade_on_pn.csv`: onde a ON não negocia e vale uma fração da PN.
- `eventos.csv`: `acao` = `incluir` ou `excluir`. `excluir` retira os eventos do mesmo CNPJ e tipo a até 730 dias
  da data; `incluir` acrescenta um evento com `conciliacao` = `manual`. `tipo` como na base de eventos.

Toda linha precisa de `fonte`.
