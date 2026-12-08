-- 06_metricas_margem.sql
-- Página Vendas e margem: margem real de cada carro vendido e os recortes por modelo, origem e
-- vendedor. Definição única (docs/modelo_de_dados.md):
--
--   margem bruta = valor de venda − aquisição (compra ou repasse da consignação) − preparação
--   margem real  = margem bruta + retorno do banco − juros do plano de estoque − comissão
--
-- Os custos de preparação sem carro identificado não entram em nenhum carro: aparecem em
-- `analise.resultado_periodo`, numa linha à parte.
--
-- `margem_carros_historico` tem todas as vendas (tendência mensal); `margem_carros`, só as do
-- período escolhido (analise.periodo). Todos os recortes partem de `margem_carros`.

CREATE OR REPLACE VIEW analise.margem_carros_historico AS
SELECT
    c.id_veiculo,
    c.id_venda,
    c.placa,
    c.id_modelo,
    c.descricao,
    c.marca,
    c.modelo,
    c.categoria,
    c.ano_modelo,
    c.origem,
    c.id_vendedor,
    v.nome AS vendedor,
    c.data_entrada,
    c.data_venda,
    c.dias_em_estoque,
    c.forma_pagamento,
    c.banco_financiamento,
    c.valor_financiado_cliente,
    c.id_lead,
    c.preco_inicial,
    c.preco_inicial - c.preco_atual AS reducoes,
    c.preco_atual AS preco_final,
    c.preco_atual - c.valor_venda AS desconto,
    c.valor_venda,
    c.custo_aquisicao,
    c.preparacao,
    c.valor_venda - c.custo_aquisicao - c.preparacao AS margem_bruta,
    coalesce(c.retorno_banco, 0) AS retorno_banco,
    c.juros_plano,
    c.comissao,
    -- coalesce de novo, e não o apelido `retorno_banco` acima: quando um nome existe como coluna
    -- da tabela e como apelido, o DuckDB usa a coluna (NULL nas vendas à vista)
    margem_bruta + coalesce(c.retorno_banco, 0) - c.juros_plano - c.comissao AS margem_real,
    margem_real / c.valor_venda AS pct_margem_real,
    c.fipe_entrada,
    c.fipe_atual_ou_venda AS fipe_venda
FROM analise.carros AS c
LEFT JOIN limpo.vendedores AS v USING (id_vendedor)
WHERE c.situacao = 'Vendido';

CREATE OR REPLACE VIEW analise.margem_carros AS
SELECT m.*
FROM analise.margem_carros_historico AS m, analise.periodo AS p
WHERE m.data_venda BETWEEN p.inicio AND p.fim;

-- Recortes: mesma conta, agrupada de jeitos diferentes. A soma de cada recorte é o total.

CREATE OR REPLACE VIEW analise.margem_por_modelo AS
SELECT
    id_modelo,
    descricao,
    categoria,
    count(*) AS vendas,
    sum(valor_venda) AS faturamento,
    sum(margem_bruta) AS margem_bruta,
    sum(margem_real) AS margem_real,
    sum(margem_real) / sum(valor_venda) AS pct_margem_real,
    sum(margem_real) / count(*) AS margem_real_media,
    median(dias_em_estoque) AS dias_mediana
FROM analise.margem_carros
GROUP BY ALL
ORDER BY margem_real DESC;

CREATE OR REPLACE VIEW analise.margem_por_origem AS
SELECT
    origem,
    count(*) AS vendas,
    sum(valor_venda) AS faturamento,
    sum(margem_bruta) AS margem_bruta,
    sum(margem_real) AS margem_real,
    sum(margem_real) / sum(valor_venda) AS pct_margem_real,
    sum(margem_real) / count(*) AS margem_real_media,
    median(dias_em_estoque) AS dias_mediana
FROM analise.margem_carros
GROUP BY ALL
ORDER BY margem_real DESC;

CREATE OR REPLACE VIEW analise.margem_por_vendedor AS
SELECT
    id_vendedor,
    vendedor,
    count(*) AS vendas,
    sum(valor_venda) AS faturamento,
    sum(desconto) AS descontos,
    sum(margem_real) AS margem_real,
    sum(margem_real) / sum(valor_venda) AS pct_margem_real,
    sum(margem_real) / count(*) AS margem_real_media,
    sum(comissao) AS comissao
FROM analise.margem_carros
GROUP BY ALL
ORDER BY margem_real DESC;

-- Vendas e margem real por mês, sempre no histórico completo (tendência, visão geral).
CREATE OR REPLACE VIEW analise.vendas_mensais AS
SELECT
    date_trunc('month', m.data_venda)::DATE AS mes,
    count(*) AS vendas,
    sum(m.valor_venda) AS faturamento,
    sum(m.margem_real) AS margem_real,
    sum(m.margem_real) / sum(m.valor_venda) AS pct_margem_real,
    -- o primeiro mês só é completo se o histórico começa no dia 1º
    (date_trunc('month', m.data_venda) > date_trunc('month', r.data_inicio)
        OR day(r.data_inicio) = 1)
        AND date_trunc('month', m.data_venda) < date_trunc('month', r.data_referencia)
        AS mes_completo
FROM analise.margem_carros_historico AS m, analise.referencia AS r
GROUP BY ALL
ORDER BY mes;

-- Do preço anunciado ao que sobra (cascata), somando todos os carros vendidos
CREATE OR REPLACE VIEW analise.cascata_margem AS
SELECT * FROM (
    SELECT 1 AS ordem, 'Preço anunciado inicial' AS etapa, sum(preco_inicial) AS valor, true AS total
    FROM analise.margem_carros
    UNION ALL SELECT 2, 'Reduções de preço', -sum(reducoes), false FROM analise.margem_carros
    UNION ALL SELECT 3, 'Desconto na negociação', -sum(desconto), false FROM analise.margem_carros
    UNION ALL SELECT 4, 'Valor de venda', sum(valor_venda), true FROM analise.margem_carros
    UNION ALL SELECT 5, 'Compra ou repasse', -sum(custo_aquisicao), false FROM analise.margem_carros
    UNION ALL SELECT 6, 'Preparação', -sum(preparacao), false FROM analise.margem_carros
    UNION ALL SELECT 7, 'Margem bruta', sum(margem_bruta), true FROM analise.margem_carros
    UNION ALL SELECT 8, 'Retorno do banco', sum(retorno_banco), false FROM analise.margem_carros
    UNION ALL SELECT 9, 'Juros do plano de estoque', -sum(juros_plano), false
        FROM analise.margem_carros
    UNION ALL SELECT 10, 'Comissão', -sum(comissao), false FROM analise.margem_carros
    UNION ALL SELECT 11, 'Margem real', sum(margem_real), true FROM analise.margem_carros
)
ORDER BY ordem;

-- Resultado do período: margem real dos carros vendidos − preparação sem carro identificado
CREATE OR REPLACE VIEW analise.resultado_periodo AS
WITH carros AS (
    SELECT
        count(*) AS carros_vendidos,
        sum(valor_venda) AS faturamento,
        sum(margem_real) AS margem_real_carros
    FROM analise.margem_carros
),
sem_carro AS (
    SELECT count(*) AS lancamentos_sem_carro, coalesce(sum(c.valor), 0) AS preparacao_sem_carro
    FROM limpo.custos_preparacao AS c, analise.periodo AS p
    WHERE c.id_veiculo IS NULL AND c.data BETWEEN p.inicio AND p.fim
)
SELECT *, margem_real_carros - preparacao_sem_carro AS resultado
FROM carros, sem_carro;
