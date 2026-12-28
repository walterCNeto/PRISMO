# Sumário executivo

O PRISMO (Public-data Risk Integrated Scenario MOdel) é um motor de risco de crédito para carteiras de pessoas físicas e jurídicas, com horizonte de um a cinco anos, calibrado apenas com dados públicos. Ele produz a distribuição da perda econômica e da perda contábil de uma carteira, da qual saem a perda esperada, o VaR, o ES e o capital econômico. A instituição fornece uma base de operações em layout fixo. Nesta versão pública, as bases são hipotéticas e não representam carteira de instituição alguma.

A cadeia de cálculo parte do estado da economia na data-base de <<v:data_base>>. Um modelo de Markov com três regimes e um vetor autorregressivo por regime geram trajetórias macroeconômicas. Modelos satélite por célula transformam cada trajetória em probabilidade de default. O fator da instituição e a frequência esperada de default das companhias listadas ajustam o nível. A simulação sorteia defaults, migrações, fatores setoriais e perdas dado o default.

- A leitura dos resultados distingue a perda bruta, a perda líquida da provisão do estágio 3 e a perda líquida de toda a provisão. O capital, igual ao VaR menos a perda esperada, é o mesmo nas três.
- Na base de exemplo do segmento S3, com <<v:ex_operacoes>> operações e <<v:cenarios_app>> cenários, o capital econômico de um ano a 99,9% é de <<v:ex_capital>>% da exposição, e o contábil, de <<v:ex_capital_contabil>>%.
- O maior efeito isolado sobre o capital econômico dessa base é o dos fatores setoriais, seguido da LGD estocástica.
- As premissas assumidas estão relacionadas no capítulo de validação e limitações, com valor central, faixa e fonte.

Os valores desta nota aparecem em percentual da exposição, com a carteira doméstica igual a 100. Os resultados são ilustrativos e o uso do PRISMO depende de autorização do autor.

# Visão geral

A figura resume a cadeia de cálculo, das séries macroeconômicas à distribuição de perdas e ao capital.

<<fig_cadeia>>

O macro é descrito por oito variáveis mensais, que são atividade, desemprego, Selic real, IPCA, câmbio, índice de commodities, preço real dos imóveis e spread do crédito. Os regimes de Markov classificam o estado da economia, e o vetor autorregressivo de cada regime propaga as variáveis. Os modelos satélite ligam essas variáveis à probabilidade de default de cada célula de carteira. O fator da instituição desloca o nível conforme o histórico de atraso dela em relação ao sistema. A frequência esperada de default das companhias listadas, obtida no modelo KMV, entra na calibragem como referência de nível das pessoas jurídicas, da escala de rating e da matriz de migração.

Na simulação, cada cenário combina uma trajetória macro, um conjunto de fatores setoriais e o sorteio dos defaults das maiores exposições. A parte granular da carteira é representada analiticamente. O resultado é uma perda por cenário e por horizonte, ponderada pela verossimilhança, da qual se extraem as medidas de risco.

# Dados públicos e calibragem

## Fontes

A calibragem de mercado é comum a todas as instituições. O quadro resume as fontes e o uso de cada uma.

<<tab_fontes>>

## Data-base e tratamento

A data-base é <<v:data_base>>. A semente dos sorteios é fixa e o conjunto de parâmetros é reprodutível a partir do cache de dados, com versão identificada por um código dos insumos, da configuração e do código.

O perímetro é a carteira doméstica. O IF.data não publica os estágios da Res. CMN 4.966, e a distribuição por nível de risco de AA a H só existe até dezembro de 2024. O estágio 3 é aproximado pelos ativos problemáticos sobre a carteira doméstica. O estágio 2 é o vencido acima de 15 dias que excede a inadimplência arrastada, medido no SCR.data por segmento e tipo de cliente, e funciona como um piso por atraso.

As séries macroeconômicas são mensais, em percentual ou pontos percentuais, com a data de referência de cada série. A atividade, o câmbio e o índice de commodities entram como variação em doze meses. A série de desemprego emenda a PNAD Contínua à PME e é dessazonalizada. A Selic real é a Selic deflacionada pelo IPCA de doze meses.

A Res. CMN 4.966 alterou o nível das taxas de inadimplência do SCR.data em janeiro de 2025. Nas células em que a quebra é significativa, o salto local de três meses em torno da mudança é descontado, e a piora gradual posterior permanece na série como risco de crédito.

## Carteira hipotética

O gerador sorteia clientes e operações e ajusta os saldos até reproduzir, dentro de tolerâncias, o saldo total, as participações por modalidade, porte, seção, região e prazo, a concentração e os estágios aproximados de um perfil publicado. Cada operação recebe garantia conforme a modalidade, um cliente e um grupo econômico, e é enquadrada nas carteiras C1 a C5 da Res. BCB 352. Garantias, concentração e distribuição das operações dentro de cada célula são imputadas.

# Metodologia

## Probabilidade de default por célula

As células cruzam, na pessoa física, a modalidade e, na pessoa jurídica, a seção CNAE e o porte, com agrupamento das células pequenas. O SCR.data informa o estoque de operações inadimplidas sobre a carteira, e não o fluxo de novos defaults. Em regime estacionário o estoque é o fluxo multiplicado pelo tempo médio de permanência, de modo que a conversão de estoque em fluxo é

$$ PD_{12m} = \text{taxa de estoque} \times \frac{12}{\text{permanência em meses}} $$

A permanência é premissa assumida, de 9 meses na pessoa física e 12 meses na jurídica.

## Ancoragem de mercado

Nas pessoas jurídicas o nível é ancorado na frequência esperada de default das companhias listadas, a EDF. A distância ao default parte do modelo estrutural de Merton (1974), na forma usada no KMV (Crosbie e Bohn, 2003),

$$ DD = \frac{\ln(V/DP) + (r - \sigma_V^2/2)\,T}{\sigma_V \sqrt{T}} $$

em que $V$ é o valor do ativo, $\sigma_V$ a sua volatilidade, $DP$ o passivo circulante mais metade do não circulante, $r$ a taxa livre de risco e $T$ um ano. A EDF é uma função logística da distância ao default estimada sobre defaults observados, com piso. Em cada seção, o fator de ancoragem é a razão entre a média da mediana da EDF e a média da taxa de estoque nas datas comuns,

$$ PD_{s,t} = \kappa_s \times \text{taxa de estoque}_{s,t}, \qquad \kappa_s = \frac{\overline{\text{mediana da } EDF_{s}}}{\overline{\text{taxa de estoque}_{s}}} $$

A taxa de estoque dá a dinâmica e a EDF dá o nível. Seções sem companhias suficientes recebem o fator agregado, encolhido em logaritmo.

## Escala P01 a P20

A escala tem vinte níveis de adimplentes e o nível de default. A grade é espaçada em logaritmo entre o piso e o percentil 99 da EDF das listadas. A PD de cada nível é a mediana da EDF observada entre os cortes, encolhida para uma curva log-linear quando há poucas observações e tornada monotônica, com piso de 0,030%. A PD de cada operação é a da sua célula, ordenada dentro dela pela escala.

<<tab_escala>>

## Fator da instituição

A razão entre o atraso acima de 15 dias da instituição e o do sistema, por modalidade, é ponderada com decaimento exponencial de meia-vida de quatro trimestres e encolhida para um por Bayes empírico. O fator multiplica a PD de mercado da célula. A média simples desde 2014 é a sensibilidade. Nos segmentos S2 e S4 do modo de demonstração o fator é um, por premissa assumida.

## Modelos satélite

O logit da PD mensal de cada célula é explicado por variáveis macroeconômicas defasadas de zero a doze meses,

$$ \text{logit}\,(PD^{m}_{c,t}) = \alpha_c + \sum_{v} \beta_{c,v}\, x_{v,t-l_v} $$

com no máximo quatro variáveis escolhidas pelo critério de informação bayesiano e sinais econômicos impostos. O modelo é aceito quando todas as variáveis têm sinal e estatística t suficientes e o erro fora da amostra, com o macro realizado, é menor que o da média histórica. A célula sem modelo aceito herda as inclinações do agregado do mesmo tipo de pessoa. São <<v:n_proprios>> de <<v:n_celulas>> células com modelo próprio. O desvio da data-base em relação ao satélite é carregado para a frente com a persistência do resíduo, decaindo mês a mês.

## Regimes orientados a crédito

O índice de estresse é a soma das séries macroeconômicas defasadas, ponderadas pelo efeito de cada uma sobre a PD agregada da carteira. Um modelo de Markov com troca de regimes sobre o índice, na linha de Hamilton (1989), define expansão, normal e crise. O número de regimes é o de menor critério de informação entre os que cumprem um critério econômico de aceite, que exige PD agregada mais alta, desemprego e spread em alta, atividade em queda e a inclusão da recessão de 2015-16.

Cada regime $r$ tem um vetor autorregressivo próprio, com intercepto escrito em torno da média do regime,

$$ y_t = (I - \textstyle\sum_l A_{r,l})\,\mu_r + \sum_l A_{r,l}\, y_{t-l} + \varepsilon_t, \qquad \varepsilon_t \sim N(0, S_r) $$

As defasagens de cada regime são encolhidas para o vetor autorregressivo agrupado, porque a crise tem poucos meses. A trajetória média é ancorada nas medianas anuais do Focus para IPCA, Selic, câmbio e PIB.

<<tab_regimes>>

<<tab_transicao>>

A recessão de 2015-16 é identificada como crise. Os episódios de 2008-09 e 2020 não o são, porque os estímulos seguraram a inadimplência.

## PD condicional e fatores setoriais

Em cada cenário o satélite dá a PD anual da célula dada a trajetória macro, $\overline{PD}_{c,t}$, e o fator residual do setor desloca essa PD na escala do probit, no modelo de um fator de Vasicek (2002),

$$ PD_{c,t}(Z) = \Phi\!\left(\frac{\Phi^{-1}(\overline{PD}_{c,t}) - \sqrt{\rho_c}\,Z_{s,t}}{\sqrt{1-\rho_c}}\right) $$

com valores negativos de $Z$ indicando piora. Há um fator por modalidade na pessoa física e por seção CNAE na jurídica. Os fatores são correlacionados entre setores e seguem um processo autorregressivo anual. A correlação total de cada célula é estimada na série histórica de inadimplência pelo ajuste de Vasicek. Como o macro simulado já gera parte dessa correlação, a correlação residual é calibrada dentro do próprio motor, para que a correlação implícita na taxa de default simulada no primeiro ano iguale a estimada. Nas pessoas jurídicas grandes há um piso dado pela correlação dos retornos de ativo das listadas.

<<tab_correlacao>>

A taxa de default mensal é constante dentro do ano. Operações do mesmo grupo econômico têm latentes correlacionadas, na lógica de um modelo de cópula, e o default de uma operação leva as demais do mesmo cliente a estágio 3, sem somar defaults ao nível calibrado.

## Matriz de migração

As operações sobreviventes migram entre os vinte níveis por uma matriz anual estimada no painel trimestral de EDF, alisada entre níveis vizinhos. Os limiares $C(k,j)$ da matriz são condicionados ao fator setorial e à variação da PD macro do ano, $m$, no esquema de Gupton, Finger e Bhatia (1997),

$$ P(\text{nível final} \geq j \mid k, Z, m) = \Phi\!\left(\frac{C(k,j) + m - \sqrt{\rho}\,Z}{\sqrt{1-\rho}}\right) $$

A matriz é deslocada para preservar a PD esperada de cada nível de partida, o que retira a reversão à média própria das companhias listadas.

## Estágios e provisão

A classificação segue a Res. CMN 4.966. Atraso acima de 90 dias é estágio 3 e atraso acima de 30 dias é ao menos estágio 2. No horizonte simulado há aumento significativo de risco, e portanto estágio 2, quando a PD atual chega a 2,000 vezes a PD de origem ou quando o nível cai três posições na escala. O estágio 1 provisiona a perda esperada de doze meses e o estágio 2, a de toda a vida da operação,

$$ E_1 = \max\{[1-(1-PD)^{u_{12}}]\,LGD \times EAD,\; \text{piso}_1\}, \qquad E_2 = \max\{[1-(1-PD)^{u_{vida}}]\,LGD \times EAD,\; \text{piso}_2,\; E_1\} $$

em que $u$ é o número de anos equivalentes de exposição. Os pisos são os da Res. BCB 352, a perda incorrida mínima do art. 76 para o ativo inadimplido em todos os segmentos e a provisão adicional do art. 78 nos segmentos S4 e S5. A Res. CMN 2.682 foi substituída e só aparece nesta nota como leitura histórica dos níveis de risco de AA a H publicados até dezembro de 2024.

## Perda dado o default

Não há dado público de recuperação por operação. A LGD é construída por tipo de garantia a partir de desconto de venda, custos, prazo de recuperação e depreciação, com o valor da garantia deflacionado e descontado pela Selic real da trajetória mais um prêmio. Com exposição unitária,

$$ V_d = c\, e^{\sum g_t} (1-\delta)^{d/12}, \qquad VP_g = \frac{\min\{V_d(1-h),\, D\}}{D}, \qquad D = \prod (1+i_t) $$

$$ LGD = 1 - VP_g + \frac{k}{D} - f\,(1-VP_g)\,(1-LGD_{sem}) $$

em que $c$ é a cobertura, $g_t$ a variação real do preço da garantia, $\delta$ a depreciação anual, $d$ o mês do default, $h$ o desconto de venda, $k$ o custo, $D$ o fator de desconto do prazo de recuperação, $f$ a fração recuperada sobre a parte descoberta e $LGD_{sem}$ a perda sem garantia. O resultado fica entre zero e um. Na recessão somam-se a venda forçada no regime de crise e o congestionamento da cobrança quando a PD agregada sobe.

Nas recuperações que dependem de crédito, a perda responde à PD do cenário pela relação de Frye e Jacobs (2012),

$$ L(PD) = \frac{\Phi\big(\Phi^{-1}(PD) - q\big)}{PD}, \qquad q = \Phi^{-1}(PD_0) - \Phi^{-1}(PD_0\, L_0) $$

em que $PD_0$ e $L_0$ são o par de referência. A mesma relação aplicada à LGD de referência funciona como piso quando a PD sobe, de modo que a LGD condicional não cai quando a PD do cenário aumenta.

<<tab_lgd>>

## Exposição no default

A exposição no default é o saldo programado da operação mais o fator de conversão de crédito (CCF) aplicado ao limite não utilizado. A âncora $c_0$ de cada produto vem do art. 21 da Res. BCB 229, e o CCF cresce com o estágio e com a piora da PD até um máximo no default,

$$ CCF = c_0 + (c_{max} - c_0)\,\big[1 - (1 - w_s)\, e^{-\kappa_{CCF}\, \max(\ln(PD_t/PD_0),\,0)}\big] $$

A forma, o máximo, a sensibilidade $\kappa_{CCF}$ e o peso $w_s$ do estágio 2 são premissas assumidas.

<<tab_ccf>>

## Perda econômica e perda contábil

A perda econômica é medida contra o valor contábil líquido na data-base. Ela soma as perdas de default descontadas, a variação de valor dos sobreviventes pela migração e a perda do estoque em estágio 3 líquida da provisão existente. O valor dos sobreviventes desconta os fluxos remanescentes pela curva prefixada mais o spread do nível. Quando a provisão do estoque supera a perda estimada dele, a perda esperada pode ser negativa.

A perda contábil soma a variação da provisão dos estágios 1 e 2, os defaults e o complemento do estoque em estágio 3, e se divide em despesa de provisão e baixas a prejuízo. Nenhuma das duas abate margem financeira.

## Leituras condicional e incondicional

A leitura condicional parte do estado da economia na data-base e das expectativas do Focus. A incondicional sorteia o estado inicial da distribuição estacionária dos regimes, sem âncora, e remarca a PD e a provisão de partida ao estado sorteado. A correlação residual é recalibrada para que a correlação total não mude. As duas são calculadas com carteira constante, em que as operações são repostas, e em runoff, em que a carteira só amortiza.

## Medidas de risco

Para um nível de confiança $\alpha$, o VaR é a menor perda $x$ com $P(L > x) \leq 1 - \alpha$, o ES é a perda média a partir do VaR e o capital econômico é o VaR menos a perda esperada,

$$ K_{\alpha} = VaR_{\alpha}(L) - E[L] $$

## Amostragem por importância e ponto de sela

O quantil de 99,9% depende de poucos cenários numa simulação simples. Os choques macro e os fatores setoriais são inclinados na direção da cauda, com a intensidade que leva a perda média ao VaR de um piloto, e um quarto dos cenários fica sem inclinação. Cada cenário recebe o peso de verossimilhança, como em Glasserman e Li (2005),

$$ w(\xi) = \frac{\varphi(\xi)}{\sum_j a_j\, \varphi(\xi - \delta_j)} $$

em que $a_j$ é a fração dos cenários com o deslocamento $\delta_j$. As maiores exposições e os grupos econômicos são sorteados, e a parte granular é representada pelo quantil da soma de perdas independentes, obtido pela aproximação de ponto de sela de Lugannani e Rice (1980),

$$ P(L \leq x) \approx \Phi(r) + \varphi(r)\left(\frac{1}{r} - \frac{1}{v}\right), \qquad r = \text{sgn}(t)\sqrt{2\,(t x - K(t))}, \qquad v = t\sqrt{K''(t)} $$

em que $K$ é a função geradora de cumulantes e $t$ resolve $K'(t) = x$.

## Contribuições de Euler

A contribuição de cada parcela ao ES de 99,9% é a média da sua perda nos cenários em que a carteira atinge o VaR, pelo princípio de Euler descrito por Tasche (2008). As contribuições somam o ES. O capital alocado à parcela $i$ é

$$ K_i = K \times \frac{ES_i - E[L_i]}{ES - E[L]} $$

O capital por fonte de risco é a diferença entre o capital completo e o capital com a fonte desligada, uma por vez. Como as fontes interagem, a soma não fecha com o total e a diferença aparece numa linha própria.

# Validação e limitações

## Testes do núcleo

Para cada base, o motor confere a perda esperada exata contra a analítica, o caso de um fator com macro fixo contra a fórmula de Vasicek, a cobertura da PD das células, a reprodutibilidade pela semente, os limites de perda e de provisão e o modo condicional contra o exato, que sorteia cada operação.

## Reprodução do CreditLens

Em modo degenerado, com um período, sem macro nem regimes e com LGD e exposição fixas, o núcleo reproduz o CreditLens, um modelo gaussiano de dois níveis desenvolvido à parte. A tabela traz as carteiras sintéticas.

<<tab_creditlens>>

## Réguas de capital

A régua ASRF aplica a fórmula de Basileia III (BCBS, 2005; Gordy, 2003) com a PD, a LGD e o prazo da própria carteira. A régua Vasicek-filme troca a correlação regulatória pela estimada nas séries de inadimplência. As duas supõem um único fator comum, enquanto o PRISMO diversifica entre setores. A tabela mostra o capital de um ano a 99,9% das três instituições hipotéticas publicadas no app.

<<tab_asrf>>

## Backtest contra a despesa de provisão

O motor é refeito em cada data-base desde 2014 com a carteira da época, e a perda contábil esperada de um ano é comparada com a despesa de provisão publicada nos quatro trimestres seguintes. Os parâmetros são os da data-base final, o que limita o alcance do teste, fora da amostra no estado da economia e na carteira e dentro da amostra nos parâmetros.

<<tab_backtest>>

## EDF, satélites e correlação

A EDF é testada com os eventos de default que ficaram fora da estimação do mapa entre distância ao default e frequência. Essa amostra tem poucos eventos, e o poder do teste é baixo.

<<tab_edf>>

Os satélites são reestimados até o fim de 2014 e de 2019 e projetam os dois anos seguintes com o macro realizado. Em 2015-16 superestimam a PD, sobretudo na pessoa jurídica.

<<tab_teste>>

A correlação implícita na taxa de default simulada no primeiro ano é comparada com a estimada nas séries e deve cair no intervalo dela, como mostra a tabela de correlação do capítulo de metodologia.

## Precisão da cauda

A tabela compara o erro-padrão do VaR de 99,9% em um ano, na perda econômica condicional do Banco S3, com e sem inclinação da amostragem.

<<tab_precisao>>

## Premissas assumidas

Cada linha é uma premissa incorporada ao cálculo, com o valor central, a faixa usada nas sensibilidades quando há uma, e a fonte.

<<tab_premissas>>

## Limitações

- O estágio 2 da base hipotética é uma aproximação por atraso, incorporada como premissa, e não inclui o aumento significativo de risco na data-base.
- A PD da operação em estágio 2 na data-base é a da sua célula, ordenada pela escala. O multiplicador de PD do estágio 2 da calibragem fica fora do motor, por premissa assumida.
- O CCF dinâmico reage à PD macro da célula, e a resposta ao fator setorial fica fora dele, por premissa assumida.
- A aproximação de ponto de sela perde precisão com poucos defaults esperados, abaixo de cerca de três. Com menos de um, o quantil baixo é a perda nula.
- O backtest tem poucas datas depois de 2025 com os quatro trimestres seguintes completos.
- O número de regimes e o índice de estresse foram escolhidos para que o regime de crise cumprisse o critério de aceite, de modo que cumpri-lo não é um teste independente.
- As curvas de juros e de spread usadas no preço dos sobreviventes são de dezembro de 2026, posteriores à data-base, e entram como premissa assumida.
- Recuperações e saques de limite não têm dado público por operação. A LGD e o CCF são premissas assumidas.
- Garantias, concentração e a distribuição das operações dentro de cada célula da carteira hipotética são imputadas.
- A matriz de migração vem de companhias listadas e é aplicada a toda a carteira, como premissa assumida.
- As correlações residuais têm erro-padrão alto e ficam sem recalibragem nas sensibilidades. O capital deve ser lido junto com a faixa das sensibilidades de correlação.

# Guia de uso do app

## Barra lateral

A barra lateral escolhe a instituição, sempre anônima, a carteira (constante ou runoff), a leitura (condicional ou incondicional), o horizonte de um a cinco anos, a perda (econômica, contábil ou por default) e o nível de confiança. No app publicado todos os valores aparecem em percentual da exposição.

## Páginas

- **Visão geral.** Cartões de perda esperada, VaR, ES e capital, distribuição de perdas com o cenário de estresse do ICAAP, réguas de capital e três achados principais.
- **Carteira.** Composição da base por tipo de pessoa, modalidade, seção, estágio e garantia, concentração, fator da instituição e conciliação com o IF.data.
- **Cauda.** Contribuições de Euler, capital por fonte de risco, maiores contribuintes e trajetória dos cenários que mais pesam no ES.
- **Cenários.** Cenários ICAAP base e estresse e os quatro cenários do NGFS contra a distribuição estocástica.
- **Sensibilidades.** Variação do capital com uma premissa por vez nos extremos da faixa.
- **Validação.** Reprodução do CreditLens, backtest, EDF, teste condicional, correlação implícita e precisão.
- **Calibragem.** Escala, regimes, LGD, CCF e satélites.
- **Nota técnica.** Este documento, navegável e em PDF.
- **Use o PRISMO.** Execução do motor sobre base de exemplo ou base enviada.

## Modo Use o PRISMO

A página oferece os segmentos S1 a S5 da regulação prudencial. A calibragem de mercado é a mesma para todos. A régua de provisão da Res. BCB 352 e a concentração típica são próprias de cada segmento, sendo simplificada em S4 e S5. A composição típica e o fator da instituição existem para S1, S3 e S5. Em S2 e S4 valem parâmetros genéricos, e a página avisa.

Para cada segmento há uma base de exemplo de 2.000 operações de um banco fictício, um modelo de layout com 20 linhas e um dicionário de campos. A base de exemplo é pequena e por isso mais concentrada que uma carteira real, o que eleva o capital.

Há três modos.

- **Exemplo guiado.** Roda a base de exemplo e explica cada resultado ao lado.
- **Validar minha base.** Recebe um arquivo CSV ou XLSX no layout, confere os campos e mostra os erros, que bloqueiam, e os alertas, que não bloqueiam.
- **Rodar.** Executa o motor na base de exemplo ou na base aprovada, com um ano, carteira constante, leitura condicional e <<v:cenarios_app>> cenários.

O arquivo tem limite de 5.000 linhas e de 10 MB. A execução leva de segundos a poucos minutos. Os resultados podem ser baixados em CSV.

## Sigilo

Use apenas bases hipotéticas. Dados reais de clientes não devem ser enviados, por sigilo bancário e pela legislação de proteção de dados. A base enviada fica somente na memória da sessão, sem gravação em disco, em log ou em cache, e é descartada pelo botão próprio ou ao fim da sessão. Para uso com carteira real, o PRISMO é instalado no ambiente da própria instituição.

## Layout da base

A tabela relaciona os campos do layout. Identificadores e rótulos ficam a critério da instituição, e os valores monetários são informados na moeda nacional.

<<tab_layout>>

# Leitura dos resultados

## As medidas

A **perda esperada** (PE) é a perda média no horizonte. É custo do negócio e deve estar no preço e na provisão. O **VaR** a 99,9% é a perda superada em apenas um de cada mil cenários. O **ES** é a perda média a partir do VaR e informa a gravidade da cauda. O **capital** é o VaR menos a PE, o colchão para o ano ruim.

## Três leituras da perda

A perda **bruta** não abate provisão. A **líquida do estágio 3** abate a provisão já constituída das operações inadimplidas e é a perda econômica das demais páginas. A **líquida de toda a provisão** abate também a dos estágios 1 e 2. Como a provisão existente é uma constante, ela desloca a PE, o VaR e o ES na mesma medida e não altera o capital. A perda por default é sempre bruta. Valor líquido negativo indica provisão acima da perda estimada.

## Intervalo do VaR

O intervalo de 95% do VaR vem da reamostragem dos cenários. Ele mede o ruído da simulação. A incerteza da base, das premissas e do modelo fica fora dele e é avaliada pelas sensibilidades.

## Exemplo numérico da base S3

O exemplo usa a base de exemplo do segmento S3, com <<v:ex_operacoes>> operações, <<v:cenarios_app>> cenários, um ano, carteira constante e leitura condicional. A carteira tem <<v:ex_pj>>% do saldo em pessoas jurídicas, <<v:ex_estagio3>>% em estágio 3 e <<v:ex_top10>>% nos dez maiores grupos econômicos. A provisão constituída soma <<v:ex_provisao>>% da exposição.

<<tab_ex_medidas>>

Na perda econômica, a PE líquida do estágio 3 é de <<v:ex_pe>>% e a bruta, de <<v:ex_pe_bruta>>%. A diferença é a provisão do estoque inadimplido. O VaR é de <<v:ex_var>>%, com intervalo de 95% de <<v:ex_var_inf>>% a <<v:ex_var_sup>>%, e o capital, de <<v:ex_capital>>%. Em linguagem de gestão, um ano na cauda de um em mil consome <<v:ex_capital>>% da exposição além da perda média.

## Decomposição por fonte de risco

A tabela mostra quanto o capital cai quando cada fonte é desligada. A maior barra indica onde agir primeiro, por limite, garantia ou diversificação.

<<tab_ex_fontes>>

Entre as fontes identificadas, os fatores setoriais e a LGD estocástica têm os maiores efeitos nesta base. Na perda contábil, a linha do risco de cada nome e da interação entre as fontes também é relevante. O CCF dinâmico tem efeito praticamente nulo, e o fator da instituição tem efeito negativo, dentro do erro de simulação.

## Decomposição por modalidade e setor

A participação no saldo mede o tamanho, e a participação no capital mede o risco. Onde o capital supera muito o saldo há concentração de risco, candidata a limite menor, preço maior ou mais garantia.

<<tab_ex_modalidade>>

<<tab_ex_setor>>

Na carteira constante, parte da cauda vem das operações de reposição, concedidas durante a piora. As operações em estágio 3 podem ter contribuição negativa à cauda, porque a provisão delas supera a perda estimada.

## Cenários

Os cenários ICAAP impõem uma trajetória macro única, e os cenários do NGFS somam choques por seção CNAE às trajetórias estocásticas, sem atingir a pessoa física. O percentil é o da perda esperada do cenário na distribuição estocástica. A tabela usa a rodada completa do Banco S3, publicada na página Cenários, com 10.000 cenários e carteira hipotética maior que a base de exemplo.

<<tab_cenarios>>

Um cenário determinístico de estresse corresponde a um ponto da distribuição estocástica, em geral distante do quantil de 99,9%. Ele responde à pergunta sobre uma história econômica específica, e o VaR responde à pergunta sobre a probabilidade de uma perda.

## Sensibilidades

Cada premissa varia sozinha. A tabela traz as dez maiores variações do capital econômico do Banco S3.

<<tab_tornado>>

As premissas de correlação são as que mais movem o capital. A correlação residual não é observável em dados públicos com a precisão que o quantil de 99,9% exige, e por isso o capital deve ser lido junto com essa faixa.

# Referencial teórico

O modelo estrutural de Merton (1974) trata o default como o valor do ativo abaixo da dívida e está na base da distância ao default e da EDF descritas por Crosbie e Bohn (2003). Vasicek (2002) obtém a distribuição da perda de uma carteira granular com um fator sistêmico. Gordy (2003) mostra as condições em que o capital por contribuição é invariante à carteira, fundamento da fórmula ASRF de Basileia, cuja lógica é apresentada pelo comitê (BCBS, 2005).

Os modelos de carteira CreditRisk+ (Credit Suisse First Boston, 1997) e CreditMetrics (Gupton, Finger e Bhatia, 1997) representam, respectivamente, o default por intensidades com fatores e a migração por limiares latentes. O PRISMO usa a segunda lógica para a migração e os fatores latentes para o default.

A dependência com o ciclo usa o modelo de troca de regimes de Hamilton (1989). A cauda é calculada com a amostragem por importância de Glasserman e Li (2005) e a aproximação de ponto de sela de Lugannani e Rice (1980), e é decomposta pelo princípio de Euler (Tasche, 2008). A dependência entre a perda dado o default e a taxa de default segue Frye e Jacobs (2012). O arcabouço contábil é o da Res. CMN 4.966 e da Res. BCB 352, convergente com o IFRS 9, e as âncoras de exposição são as da Res. BCB 229.

## Referências

- Basel Committee on Banking Supervision (2005). An explanatory note on the Basel II IRB risk weight functions. Bank for International Settlements, julho de 2005. https://www.bis.org/bcbs/irbriskweight.pdf
- Banco Central do Brasil (2022). Resolução BCB nº 229, de 12 de maio de 2022. https://www.bcb.gov.br/content/financialstability/Brazilian_Prudential_Financial_Regulation_Docs/Resolution_BCB_229.pdf
- Banco Central do Brasil (2023). Resolução BCB nº 352, de 23 de novembro de 2023.
- Conselho Monetário Nacional (2021). Resolução CMN nº 4.966, de 25 de novembro de 2021.
- Credit Suisse First Boston (1997). CreditRisk+, a credit risk management framework.
- Crosbie, P. e Bohn, J. (2003). Modeling default risk. Moody's KMV, 18 de dezembro de 2003.
- Frye, J. e Jacobs, M. (2012). Credit loss and systematic loss given default. Journal of Credit Risk, 8(1), 109-140. https://www.risk.net/journal-credit-risk/2164245/credit-loss-and-systematic-loss-given-default
- Glasserman, P. e Li, J. (2005). Importance sampling for portfolio credit risk. Management Science, 51(11), 1643-1656. https://doi.org/10.1287/mnsc.1050.0415
- Gordy, M. B. (2003). A risk-factor model foundation for ratings-based bank capital rules. Journal of Financial Intermediation, 12(3), 199-232. https://www.sciencedirect.com/science/article/abs/pii/S1042957303000408
- Gupton, G. M., Finger, C. C. e Bhatia, M. (1997). CreditMetrics, technical document. J.P. Morgan, abril de 1997. https://www.msci.com/resources/technical_documentation/CMTD1.pdf
- Hamilton, J. D. (1989). A new approach to the economic analysis of nonstationary time series and the business cycle. Econometrica, 57(2), 357-384. https://doi.org/10.2307/1912559
- IFRS Foundation. IFRS 9, Financial Instruments. https://www.ifrs.org/issued-standards/list-of-standards/ifrs-9-financial-instruments/
- Lugannani, R. e Rice, S. (1980). Saddle point approximation for the distribution of the sum of independent random variables. Advances in Applied Probability, 12(2), 475-490. https://doi.org/10.2307/1426607
- Merton, R. C. (1974). On the pricing of corporate debt, the risk structure of interest rates. The Journal of Finance, 29(2), 449-470. https://doi.org/10.1111/j.1540-6261.1974.tb03058.x
- Tasche, D. (2008). Capital allocation to business units and sub-portfolios, the Euler principle. arXiv 0708.2542. https://arxiv.org/abs/0708.2542
- Vasicek, O. (2002). The distribution of loan portfolio value. Risk, 15(12), 160-162. https://www.risk.net/node/1500333
