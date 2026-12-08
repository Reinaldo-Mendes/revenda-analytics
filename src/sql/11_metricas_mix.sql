-- 11_metricas_mix.sql
-- Página Marcas e modelos: o mix de vendas do período (o que a loja vende), por marca, por
-- modelo e por categoria.
--
-- "Modelo" aqui é o nome comercial sem a versão (Onix, HB20, Gol). As outras páginas mostram
-- cada versão (Onix 1.0 LT, Onix 1.0 Turbo Premier), que é onde preço e giro mudam de verdade.
-- Todas as views partem de analise.margem_carros (os carros vendidos no período): a soma de
-- cada recorte bate com o total de carros vendidos e com a margem real do período.
-- Carro sem modelo identificado (descrição que a limpeza não ligou ao cadastro de modelos)
-- entra como 'Não identificado', para a soma continuar batendo com o total.

CREATE OR REPLACE VIEW analise.vendidos_mix AS
SELECT
    * REPLACE (
        coalesce(marca, 'Não identificado') AS marca,
        coalesce(modelo, 'Não identificado') AS modelo,
        coalesce(categoria, 'Não identificada') AS categoria
    )
FROM analise.margem_carros;

CREATE OR REPLACE VIEW analise.vendas_por_marca AS
SELECT
    marca,
    count(*) AS vendas,
    count(*) / sum(count(*)) OVER () AS pct_vendas,
    count(DISTINCT modelo) AS modelos,
    sum(valor_venda) AS faturamento,
    sum(margem_real) AS margem_real,
    sum(margem_real) / sum(valor_venda) AS pct_margem_real,
    median(dias_em_estoque) AS dias_mediana
FROM analise.vendidos_mix
GROUP BY marca
ORDER BY vendas DESC, marca;

CREATE OR REPLACE VIEW analise.vendas_por_modelo AS
SELECT
    marca,
    modelo,
    CASE WHEN marca = modelo THEN modelo ELSE marca || ' ' || modelo END AS nome,
    any_value(categoria) AS categoria,
    count(DISTINCT id_modelo) AS versoes,
    count(*) AS vendas,
    count(*) / sum(count(*)) OVER () AS pct_vendas,
    sum(valor_venda) AS faturamento,
    sum(margem_real) AS margem_real,
    sum(margem_real) / sum(valor_venda) AS pct_margem_real,
    sum(margem_real) / count(*) AS margem_real_media,
    median(dias_em_estoque) AS dias_mediana
FROM analise.vendidos_mix
GROUP BY marca, modelo
ORDER BY vendas DESC, nome;

CREATE OR REPLACE VIEW analise.vendas_por_categoria AS
SELECT
    categoria,
    count(*) AS vendas,
    count(*) / sum(count(*)) OVER () AS pct_vendas,
    count(DISTINCT marca || ' ' || modelo) AS modelos,
    sum(margem_real) AS margem_real,
    sum(margem_real) / sum(valor_venda) AS pct_margem_real,
    median(dias_em_estoque) AS dias_mediana
FROM analise.vendidos_mix
GROUP BY categoria
ORDER BY vendas DESC;
