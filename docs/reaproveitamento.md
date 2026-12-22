# Reaproveitamento dos projetos irmãos

```
python -m prismo.coleta inventario                                   # docs/inventario_dados.{md,csv}
python -m prismo.coleta reaproveitamento --config config/exemplo.yaml # B1-B6 (--ate 202609)
```

Os repositórios irmãos são somente leitura: os arquivos são copiados para o cache (`snapshot.py`, fora da janela
de 20h a 22h) e lidos da cópia. Com `--offline`, vale a cópia já feita. Saídas em `dados/publicos/` (fora do git).

| item | módulo | origem | saída no cache |
| --- | --- | --- | --- |
| B1 | `spreads.py` | KMV: curvas de crédito, escala mestra, debêntures | `spreads/{curva,parametros,observado,depara_escalas}` |
| B2 | `capital_regulatorio.py` | IF.data, relatório 5 (lógica do DadosBancoSafra) | `capital/{cnpj}` |
| B3 | `fator_banco.py` | IF.data e SCR.data | `fator_banco/{cnpj}_{AAAAMM}` e o JSON do perfil |
| B4 | `cenarios_icaap.py` | DadosMercadoEstr: cenários ICAAP | `cenarios_icaap/trajetorias` |
| B5 | `climatico.py` | RiscosClimaticos: NGFS CLIMACRED | `climatico/choques_secao` |
| B6 | `sinais.py` | KMV: Z-score, sinal do emissor, SND, documentos | `eventos/{default,sinais}` |

A calibragem consome B3, B4 e B6; o motor ainda não existe.

## B1. Escala do KMV x escala do PRISMO

O nível PRISMO cai no grau KMV pela PD de 12 meses (cortes de `escala_mestra.csv` do KMV):

| grau KMV | PD 12m | níveis PRISMO (calibragem de 30/09/2026) |
| --- | --- | --- |
| G1 | abaixo de 0,100% | P01 a P04 |
| G2 | 0,100% a 0,200% | P05, P06 |
| G3 | 0,200% a 0,400% | P07 a P09 |
| G4 | 0,400% a 1,250% | P10 a P12 |
| G5 | 1,250% a 2,000% | P13 |
| G6 | 2,000% a 3,500% | P14, P15 |
| G7 | 3,500% ou mais | P16 a P20 |

O grau dá só o formato da estrutura a termo; o nível de 12 meses é o do PRISMO. Fórmulas no cabeçalho de
`spreads.py`. Limites:
- o KMV publica curvas só desde 10/12/2026: não há curva na data-base da carteira nem histórico anterior;
- os parâmetros P->Q mudaram entre 10/12 e 15/12/2026 (reestimação do KMV); a série curta mistura as versões;
- em prazos longos a troca de grau faria um nível pior ter PD acumulada menor que a do melhor: vale a do melhor
  (coluna `monotonia_imposta`);
- `observado.csv` traz o spread de mercado mediano das debêntures DI+ por nível, para conferência: não entra na curva.

## B2. Capital

Conglomerado prudencial, desde 03/2015. `capital_regulatorio.pct_capital(valor, linha)` expressa VaR ou ES em % do
PR, do Nível 1 e do capital principal. O S5 não publica capital principal nem Nível 1.

## B3. Fator específico

Medida: vencido a partir de 15 dias (a única de atraso por modalidade no IF.data). Encolhimento e intervalo no
cabeçalho de `fator_banco.py`. Vai para o perfil na chave `fator_especifico`, que o `PerfilBanco` ignora ao
carregar (e descarta se o perfil for regravado por ele; `perfil` e `reaproveitamento` regravam a chave).

O padrão (`fator`) é a média com decaimento exponencial, meia-vida de 4 trimestres, encolhida para 1. A média desde
2014 encolhida fica em `fator_media`, como sensibilidade. O fator é medido em atraso acima de 15 dias; aplicá-lo à PD
supõe proporcionalidade.

## B4. Cenários ICAAP

De-para no cabeçalho de `cenarios_icaap.py`. Trajetórias determinísticas, sem regime. O cenário não tem imóveis nem
spread (ficam constantes aqui; a calibragem os preenche pela esperança condicional do VAR, tabela `cenarios_icaap` do
conjunto) e o IC-Br em reais é igual na base e no estresse.

## B5. NGFS

Curto prazo (até 2030), Brasil, 4 cenários. Para sobrepor, use `delta_probit`, não o ΔPD em p.p. (a PD base do
CLIMACRED é de mercado, muito acima da de crédito).

## B6. Eventos e sinais

Nenhum evento é criado. O Z-score é o do último balanço recebido antes do evento. O `sinal_emissor` só existe desde
12/2026: nenhum evento atual tem sinal anterior.

## Amostra fora da estimação do mapa DD->EDF (para a 3b)

Em `eventos/default`:
- `fora_da_estimacao`: o evento não está na base do KMV até a data de estimação do mapa;
- `rotulou_painel` falso: nenhuma observação do painel do mapa foi marcada como default por ele. É o recorte mais
  estrito, porque o painel termina antes da data de estimação e nem toda companhia tem observação nele.

## Correções manuais

Ver `prismo/coleta/dominios/correcoes_manuais/README.md`.

## Ano corrente

Os meses posteriores à última composição do capital entregue (ITR/DFP) têm o peso extrapolado. `status` mostra o
percentual e os meses. `cvm` rebaixa o ITR/DFP quando o `Last-Modified` do servidor é mais novo que o cache e refaz
os pesos. Nada agenda a execução.
