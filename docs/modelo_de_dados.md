# Modelo de dados da revenda

Dados fictícios de uma revenda pequena de seminovos. As tabelas passam por três camadas no DuckDB:

- **`bruto`:** os CSVs como saem do sistema da loja, tudo como texto e com a sujeira original.
- **`limpo`:** as mesmas tabelas com tipos corretos, placas e modelos padronizados e problemas sinalizados.
  Nenhuma linha é descartada.
- **`analise`:** as views de métricas lidas pelo painel e pelo bot.

## Relacionamentos

```
vendedores ─┬──────────────< leads >────────── portais ──< investimento_portais
            │                  │  │ (interesse)
            │                  │  ▼
            │                  │  veiculos >──── modelos ──< fipe
            │                  │ ▲   │  │
            │        (troca)   │ │   │  ├──< custos_preparacao   (vínculo pela placa; pode ficar sem carro)
            │                  │ │   │  ├──< historico_precos
            │                  ▼ │   │  └──< plano_estoque        (0 ou 1 por carro)
            └──────────────< vendas        fichas_financiamento >── leads
```

`A ──< B`: um A tem vários B. A venda aponta para o carro vendido e, se houve troca, para o carro que
entrou na troca (uma linha nova em `veiculos`, com origem "Troca na venda").

## Tabelas

### `modelos` (referência, sem sujeira)

`id_modelo`, `marca`, `modelo`, `motor`, `versao`, `categoria` (Hatch compacto, SUV compacto, Picape,
Sedã médio), `cambio`, `combustivel`.

### `fipe` (referência mensal, sem sujeira)

`id_modelo`, `ano_modelo`, `mes_referencia`, `valor_fipe`.
FIPE (Fundação Instituto de Pesquisas Econômicas) publica todo mês o preço médio de cada veículo. O valor
"na entrada", "na venda" ou "hoje" de um carro é buscado no mês correspondente.

### `veiculos`: cada carro que passou pelo estoque

| Coluna | Observação |
|---|---|
| `id_veiculo` | Código interno de estoque. |
| `placa` | Padrão antigo (ABC-1234) e Mercosul (ABC1D23), com e sem traço, maiúsculas e minúsculas. |
| `descricao` | Modelo como foi digitado ("Hb20 Comfort 1.0"). A limpeza liga ao `id_modelo`. |
| `ano` | "2019/2020" (fabricação/modelo), às vezes só "2020" ou "19/20". |
| `km` | Quilometragem na entrada. Às vezes com um zero a mais ou um dígito a menos. |
| `cor`, `cambio`, `combustivel` | |
| `data_entrada` | Formatos de data misturados. |
| `origem` | Compra direta, Troca na venda, Leilão, Consignação (com grafias variadas). |
| `valor_compra` | Vazio na consignação (o carro não é da loja). |
| `valor_repasse_consignacao` | Só na consignação: quanto vai para o dono quando o carro vender. |

### `custos_preparacao`: cada lançamento de custo

`id_custo`, `placa` (como foi digitada; é o único vínculo com o carro), `data`, `tipo` (Funilaria,
Pintura, Mecânica, Pneus, Higienização, Documentação), `fornecedor`, `valor`.
Parte dos lançamentos tem placa em branco ou digitada errada: são os custos sem carro vinculado.

### `historico_precos`: cada preço que o carro teve no anúncio

`id_veiculo`, `data_inicio`, `preco_anunciado`. A primeira linha é o preço de entrada no anúncio; cada
linha seguinte é uma redução.

### `plano_estoque`: financiamento do carro no plano de estoque (floor plan)

Plano de estoque (*floor plan*) é a linha de crédito do banco para a revenda manter carros no pátio.
`id_veiculo`, `banco`, `data_inicio`, `data_quitacao` (vazia enquanto o carro está no pátio),
`valor_financiado`, `taxa_mensal`.

### `vendedores`, `portais`, `investimento_portais`

- `vendedores`: `id_vendedor`, `nome` (fictício), `data_admissao`, `pct_comissao`.
- `portais`: `id_portal`, `nome` (Webmotors, OLX, iCarros, Instagram), `tipo_cobranca`.
- `investimento_portais`: `id_portal`, `mes`, `valor` (quanto a revenda pagou ao portal no mês).

### `leads`: cada contato de um interessado

`id_lead`, `data_hora_lead`, `id_portal` (grafias variadas), `id_veiculo` (vazio quando o interessado não
pediu um carro específico), `id_vendedor`, `data_hora_primeira_resposta` (vazia se ninguém respondeu),
`etapa_final` (Lead, Atendimento, Visita, Proposta, Venda), `data_visita`, `data_proposta`,
`valor_proposta`, `motivo_perda` (vazio quando virou venda ou ainda está em andamento).

O funil conta quantos leads chegaram **até** cada etapa: cada etapa nunca é maior que a anterior.

### `vendas`

`id_venda`, `id_veiculo`, `id_lead` (vazio para venda sem lead de portal: indicação ou cliente que passou
na loja, grupo "Loja/indicação"), `id_vendedor`, `data_venda`, `valor_venda`, `forma_pagamento`
(À vista ou Financiado), `banco_financiamento`, `valor_financiado_cliente`, `retorno_banco` (R$ que o
banco paga à revenda), `id_veiculo_troca`, `valor_avaliacao_troca`.
A troca é uma dimensão separada da forma de pagamento: uma venda pode ser financiada e com troca.

### `fichas_financiamento`: propostas de crédito enviadas aos bancos

`id_ficha`, `id_lead`, `banco`, `data_envio`, `status` (Aprovada, Recusada), `valor_solicitado`.
**Oportunidade perdida:** lead com ficha aprovada que virou venda à vista ou não comprou.

## Margem real (definição única)

```
  Preço anunciado inicial               (1ª linha de historico_precos)
− Reduções de preço
= Preço anunciado final
− Desconto na negociação
= VALOR DE VENDA
− Valor de compra                       (ou repasse ao dono, na consignação)
− Custos de preparação                  (só os ligados ao carro)
= MARGEM BRUTA
+ Retorno do banco                      (só vendas financiadas)
− Juros do plano de estoque             (valor financiado × taxa mensal × dias financiados / 30)
− Comissão do vendedor                  (valor de venda × % do vendedor)
= MARGEM REAL                           (em %: "% do valor de venda")
```

Decisões:

- **Dinheiro próprio:** a margem real desconta só os juros pagos ao banco. O rendimento que o dinheiro
  próprio deixou de ganhar (custo de oportunidade, com taxa visível no painel) aparece apenas na página
  Estoque, separado e com nome, no "custo de cada dia parado".
- **Custos sem carro vinculado:** não são rateados. Aparecem numa linha à parte: margem real dos carros −
  preparação sem carro identificado = resultado do período.
- **Custo dos portais:** fica fora da margem por carro; aparece como custo por venda em "Funil e portais".

### Exemplo: HB20 2020, 48 dias no pátio, vendido financiado

| Etapa | Valor |
|---|---:|
| Valor de venda | R$ 71.500,00 |
| − Valor de compra | − R$ 62.000,00 |
| − Preparação | − R$ 2.300,00 |
| **Margem bruta** (10,1% do valor de venda) | **R$ 7.200,00** |
| + Retorno do banco | + R$ 1.100,00 |
| − Juros do plano de estoque (R$ 43.400 × 1,6% × 48/30) | − R$ 1.111,04 |
| − Comissão do vendedor (1% de R$ 71.500) | − R$ 715,00 |
| **Margem real** (9,1% do valor de venda) | **R$ 6.473,96** |

## Período de análise

O painel analisa por padrão os **últimos 12 meses** e deixa o visitante escolher outro período. As views
leem o período de `analise.periodo`, que usa as variáveis de sessão `periodo_inicio` e `periodo_fim`
(`SET VARIABLE` do DuckDB) e, sem elas, os 12 meses até a data de referência. O período é sempre cortado no
histórico.

| Segue o período | Não segue (situação de hoje ou tendência) |
|---|---|
| `margem_carros` e recortes, cascata, resultado do período, compra, leads e funil, financiamento, `vendedores_*` (página Vendedores, menos as pendências), `leads_por_horario` | `estoque_atual`, `resumo_estoque`, `estoque_faixas`, `vendas_mensais`, `margem_carros_historico`, `vendedores_pendencias` (lista da semana) |

- **Lead no período:** o lead que virou venda conta na data da venda; os outros, na data do contato. Assim
  as vendas de cada portal são as mesmas no funil e nas vendas, em qualquer período.
- **Evolução por vendedor (exceção):** os gráficos de tendência mensal mostram o histórico completo,
  mas a `vendedores_evolucao` segue o período, como o resto da página Vendedores: um ponto por mês, ou
  por trimestre quando o período passa de 24 meses. Somando os meses, dá o número da ficha do vendedor.
- **Investimento nos portais:** mensal; cada mês entra proporcional aos dias dele dentro do período, para
  dois períodos vizinhos somarem o total.

## Parâmetros da análise

Ficam em `analise.parametros` (`src/sql/04_base_analitica.sql`), num lugar só, para o mesmo corte
valer em todas as páginas.

| Parâmetro | Valor | Para que serve |
|---|---|---|
| `taxa_oportunidade_mensal` | 1% ao mês | Rendimento que o dinheiro próprio deixou de ganhar (só na página Estoque) |
| `dias_parado` | 90 dias | "Carro parado": mais de 90 dias em estoque |
| `dias_envelhecendo` | 60 dias | De 61 a 90 dias: alerta antes de virar parado |
| `minutos_resposta_rapida` | 60 min | Lead lento: respondido depois disso ou sem resposta |
| `margem_alvo` | 10% | Margem real desejada, em % do valor de venda |
| `vendas_minimas` | 5 vendas | Abaixo disso: poucos dados para recomendar ou comparar |
| `leads_minimos` | 20 leads | Página Vendedores: abaixo disso, a métrica aparece como "Poucos dados" |
| `desconto_alto` | 3% | Página Vendedores: desconto acima de 3% do último preço anunciado |
| `fator_comprar` | 125% | Compra: "Comprar" com lucro por dia de 125% ou mais do da loja |
| `fator_evitar` | 25% | Compra: "Evitar" com lucro por dia abaixo de 25% do da loja |
| `margem_minima` | 5% | Compra: "Evitar" também com margem real abaixo de 5% |

## Histórico

5 anos (60 meses) até a data final do gerador, começando no dia 1º do mês: de 01/12/2021 a 07/12/2026.
Assim o primeiro mês do histórico é completo e só o último (o mês da data final) é parcial. Com dados
enviados pelo visitante, o painel usa até 5 anos, a partir do dia 1º do mês, ou desde o primeiro
movimento, se houver menos dados. A simulação começa alguns meses antes (aquecimento), para o estoque
do primeiro dia já ter carros de idades variadas. Por isso alguns carros têm entrada anterior ao início do
histórico: o painel mostra "dez/2021 ou antes" para eles, nunca um número de dias maior que o histórico.
Da mesma forma, uma venda dos primeiros dias pode vir de um lead de alguns dias antes do início (o lead
fica na tabela para a venda não perder o portal de origem).
