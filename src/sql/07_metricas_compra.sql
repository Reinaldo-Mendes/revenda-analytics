-- 07_metricas_compra.sql
-- Página Compra: o que gira rápido com boa margem, o que evitar e quanto pagar numa avaliação.
-- Tudo calculado sobre os carros vendidos no período escolhido (analise.margem_carros).

-- Perfil de cada carro vendido: faixa de preço (valor de venda) e idade na entrada
CREATE OR REPLACE VIEW analise.perfil_vendidos AS
SELECT
    m.*,
    CASE
        WHEN m.valor_venda <= 50000 THEN 'Até R$ 50 mil'
        WHEN m.valor_venda <= 80000 THEN 'R$ 50 a 80 mil'
        WHEN m.valor_venda <= 120000 THEN 'R$ 80 a 120 mil'
        ELSE 'Acima de R$ 120 mil'
    END AS faixa_preco,
    CASE
        WHEN m.valor_venda <= 50000 THEN 1
        WHEN m.valor_venda <= 80000 THEN 2
        WHEN m.valor_venda <= 120000 THEN 3
        ELSE 4
    END AS ordem_faixa_preco,
    year(m.data_entrada) - m.ano_modelo AS idade_na_entrada,
    CASE
        WHEN year(m.data_entrada) - m.ano_modelo <= 3 THEN 'Até 3 anos'
        WHEN year(m.data_entrada) - m.ano_modelo <= 7 THEN '4 a 7 anos'
        WHEN year(m.data_entrada) - m.ano_modelo <= 10 THEN '8 a 10 anos'
        ELSE '11 anos ou mais'
    END AS faixa_idade_carro,
    CASE
        WHEN year(m.data_entrada) - m.ano_modelo <= 3 THEN 1
        WHEN year(m.data_entrada) - m.ano_modelo <= 7 THEN 2
        WHEN year(m.data_entrada) - m.ano_modelo <= 10 THEN 3
        ELSE 4
    END AS ordem_faixa_idade
FROM analise.margem_carros AS m;

-- Macro de tabela: o mesmo resumo para qualquer agrupamento (como um método genérico em Java).
-- "Lucro por dia" = margem real ÷ dias em estoque: junta giro e margem num número só.
CREATE OR REPLACE MACRO resumo_compra(grupo) AS TABLE
SELECT
    grupo AS chave,
    count(*) AS vendas,
    median(dias_em_estoque) AS dias_mediana,
    sum(margem_real) AS margem_real,
    sum(margem_real) / sum(valor_venda) AS pct_margem_real,
    sum(margem_real) / count(*) AS margem_real_media,
    sum(margem_real) / sum(greatest(dias_em_estoque, 1)) AS lucro_por_dia
FROM analise.perfil_vendidos
GROUP BY ALL;

-- Referência da classificação: o lucro por dia da loja toda no período (mesma conta do
-- resumo_compra, com todos os carros vendidos) e os limites que saem dele.
CREATE OR REPLACE VIEW analise.referencia_compra AS
SELECT
    sum(m.margem_real) / sum(greatest(m.dias_em_estoque, 1)) AS lucro_por_dia_loja,
    sum(m.margem_real) / sum(m.valor_venda) AS pct_margem_loja,
    any_value(p.fator_comprar) * lucro_por_dia_loja AS limite_comprar,
    any_value(p.fator_evitar) * lucro_por_dia_loja AS limite_evitar,
    any_value(p.margem_minima) AS margem_minima,
    any_value(p.vendas_minimas) AS vendas_minimas
FROM analise.margem_carros AS m, analise.parametros AS p;

-- Classificação pelo mesmo número das barras da página (lucro por dia), com pelo menos 5 vendas:
--   Comprar = lucro por dia de 125% ou mais do da loja toda
--   Evitar  = lucro por dia abaixo de 25% do da loja, ou margem real abaixo de 5% do valor de venda
--   Neutro  = o resto
CREATE OR REPLACE MACRO classificar_compra(vendas, lucro_dia, pct) AS
    CASE
        WHEN vendas < (SELECT vendas_minimas FROM analise.referencia_compra) THEN 'Poucos dados'
        WHEN lucro_dia < (SELECT limite_evitar FROM analise.referencia_compra)
            OR pct < (SELECT margem_minima FROM analise.referencia_compra)
            THEN 'Evitar'
        WHEN lucro_dia >= (SELECT limite_comprar FROM analise.referencia_compra) THEN 'Comprar'
        ELSE 'Neutro'
    END;

CREATE OR REPLACE VIEW analise.compra_por_modelo AS
SELECT
    m.descricao,
    m.categoria,
    r.*,
    classificar_compra(r.vendas, r.lucro_por_dia, r.pct_margem_real) AS recomendacao,
    (SELECT count(*) FROM analise.estoque_atual AS e WHERE e.id_modelo = r.chave) AS em_estoque,
    (SELECT count(*) FROM analise.estoque_atual AS e WHERE e.id_modelo = r.chave AND e.parado)
        AS parados
FROM resumo_compra(id_modelo) AS r
JOIN limpo.modelos AS m ON m.id_modelo = r.chave
ORDER BY lucro_por_dia DESC;

CREATE OR REPLACE VIEW analise.compra_por_faixa_preco AS
SELECT
    r.*,
    classificar_compra(r.vendas, r.lucro_por_dia, r.pct_margem_real) AS recomendacao,
    (SELECT min(ordem_faixa_preco) FROM analise.perfil_vendidos AS p
        WHERE p.faixa_preco = r.chave) AS ordem
FROM resumo_compra(faixa_preco) AS r
ORDER BY ordem;

CREATE OR REPLACE VIEW analise.compra_por_idade AS
SELECT
    r.*,
    classificar_compra(r.vendas, r.lucro_por_dia, r.pct_margem_real) AS recomendacao,
    (SELECT min(ordem_faixa_idade) FROM analise.perfil_vendidos AS p
        WHERE p.faixa_idade_carro = r.chave) AS ordem
FROM resumo_compra(faixa_idade_carro) AS r
ORDER BY ordem;

-- Valor máximo para pagar numa avaliação de troca, em % da FIPE do dia da entrada.
-- Com base no que aconteceu com o mesmo modelo: quanto ele vendeu, gastou de preparação, de juros
-- e de comissão e quanto o banco devolveu, todos em relação à FIPE na entrada. O que sobra, tirando
-- a margem real desejada (10% do valor de venda), é o máximo a pagar.
CREATE OR REPLACE VIEW analise.avaliacao_troca AS
WITH por_modelo AS (
    SELECT
        id_modelo,
        count(*) AS vendas,
        sum(fipe_entrada) AS fipe_entrada,
        sum(valor_venda) AS valor_venda,
        sum(preparacao) AS preparacao,
        sum(juros_plano) AS juros,
        sum(comissao) AS comissao,
        sum(retorno_banco) AS retorno,
        sum(custo_aquisicao) AS aquisicao
    FROM analise.margem_carros
    WHERE fipe_entrada IS NOT NULL
    GROUP BY id_modelo
)
-- Cada parcela vem separada (conta conferível): venda − preparação − juros − comissão + retorno
-- − margem desejada = máximo a pagar, tudo em % da FIPE na entrada.
SELECT
    m.id_modelo,
    m.descricao,
    m.categoria,
    pm.vendas,
    pm.vendas >= p.vendas_minimas AS dados_suficientes,
    pm.aquisicao / pm.fipe_entrada AS pct_pago_fipe,
    pm.valor_venda / pm.fipe_entrada AS pct_venda_fipe,
    pm.preparacao / pm.fipe_entrada AS pct_preparacao_fipe,
    pm.juros / pm.fipe_entrada AS pct_juros_fipe,
    pm.comissao / pm.fipe_entrada AS pct_comissao_fipe,
    pm.retorno / pm.fipe_entrada AS pct_retorno_fipe,
    pm.valor_venda * p.margem_alvo / pm.fipe_entrada AS pct_margem_alvo_fipe,
    pct_venda_fipe - pct_preparacao_fipe - pct_juros_fipe - pct_comissao_fipe
        + pct_retorno_fipe - pct_margem_alvo_fipe AS pct_maximo_fipe
FROM por_modelo AS pm
JOIN limpo.modelos AS m USING (id_modelo)
CROSS JOIN analise.parametros AS p
ORDER BY m.descricao;

-- Quanto a loja pagou, em % da FIPE na entrada, e quanto sobrou, por origem do carro vendido.
-- Na consignação, "pago" é o repasse ao dono.
CREATE OR REPLACE VIEW analise.pago_por_origem AS
SELECT
    origem,
    count(*) AS vendas,
    sum(custo_aquisicao) / sum(fipe_entrada) AS pct_pago_fipe,
    sum(margem_real) / sum(valor_venda) AS pct_margem_real
FROM analise.margem_carros
WHERE fipe_entrada IS NOT NULL
GROUP BY origem
ORDER BY pct_pago_fipe;
