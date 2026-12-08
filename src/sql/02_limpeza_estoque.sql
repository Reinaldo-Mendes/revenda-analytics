-- 02_limpeza_estoque.sql
-- Carros, custos de preparação, histórico de preços e plano de estoque (floor plan: a linha de
-- crédito do banco para a revenda manter carros no pátio).

-- Carros -------------------------------------------------------------------------------------
-- Sujeiras tratadas: placa em dois padrões e formatos, descrição do modelo com grafias
-- diferentes, ano em '2019/2020', '19/20' ou '2020', km com ponto de milhar e às vezes com um zero
-- a mais ou um dígito a menos, datas mistas, origem e valores escritos de vários jeitos.

CREATE OR REPLACE TABLE limpo.veiculos AS
WITH marcas AS (
    SELECT list(DISTINCT lower(strip_accents(marca))) AS lista FROM limpo.modelos
),
chaves_modelo AS (
    SELECT m.id_modelo, chave_modelo(m.descricao, marcas.lista) AS chave
    FROM limpo.modelos AS m, marcas
),
base AS (
    SELECT
        b.codigo AS id_veiculo,
        b.placa AS placa_bruta,
        normalizar_placa(b.placa) AS placa,
        b.descricao AS descricao_bruta,
        chave_modelo(b.descricao, marcas.lista) AS chave,
        b.ano AS ano_bruto,
        CASE WHEN b.ano LIKE '%/%' THEN split_part(b.ano, '/', 1) ELSE b.ano END AS fab,
        CASE WHEN b.ano LIKE '%/%' THEN split_part(b.ano, '/', 2) ELSE b.ano END AS mod,
        b.km AS km_texto,
        TRY_CAST(replace(b.km, '.', '') AS INTEGER) AS km_bruta,
        b.cor,
        b.cambio,
        b.combustivel,
        b.data_entrada AS data_entrada_bruta,
        para_data(b.data_entrada) AS data_entrada,
        b.origem AS origem_bruta,
        CASE
            WHEN chave_texto(b.origem) LIKE '%troca%' THEN 'Troca na venda'
            WHEN chave_texto(b.origem) LIKE 'leil%' THEN 'Leilão'
            WHEN chave_texto(b.origem) LIKE 'consig%' THEN 'Consignação'
            WHEN chave_texto(b.origem) LIKE 'compra%' THEN 'Compra direta'
        END AS origem,
        para_decimal(b.valor_compra) AS valor_compra,
        para_decimal(b.valor_repasse_consignacao) AS valor_repasse_consignacao
    FROM bruto.veiculos AS b, marcas
),
anos AS (
    SELECT
        *,
        -- '19' -> 2019 (todos os carros são de 2012 em diante)
        CASE WHEN length(fab) = 2 THEN 2000 + fab::INTEGER ELSE TRY_CAST(fab AS INTEGER) END
            AS ano_fabricacao,
        CASE WHEN length(mod) = 2 THEN 2000 + mod::INTEGER ELSE TRY_CAST(mod AS INTEGER) END
            AS ano_modelo
    FROM base
),
km AS (
    -- km por ano de uso: um carro roda de 5 a 26 mil km por ano. Um zero a mais dá 50 mil ou
    -- mais; um dígito a menos dá menos de 3 mil. Fora disso, a km digitada é mantida.
    SELECT
        *,
        km_bruta / greatest(
            0.25, date_diff('day', make_date(ano_fabricacao, 7, 1), data_entrada) / 365.25
        ) AS km_por_ano
    FROM anos
)
SELECT
    km.id_veiculo,
    km.placa,
    km.placa_bruta,
    cm.id_modelo,
    km.descricao_bruta,
    km.ano_fabricacao,
    km.ano_modelo,
    km.ano_bruto,
    CASE
        WHEN km.km_por_ano > 40000 THEN km.km_bruta // 10
        WHEN km.km_por_ano < 3000 THEN km.km_bruta * 10
        ELSE km.km_bruta
    END AS km,
    km.km_texto AS km_bruta,
    CASE
        WHEN km.km_por_ano > 40000 THEN 'Zero a mais'
        WHEN km.km_por_ano < 3000 THEN 'Dígito a menos'
    END AS correcao_km,
    km.cor,
    km.cambio,
    km.combustivel,
    km.data_entrada,
    km.data_entrada_bruta,
    km.origem,
    km.origem_bruta,
    km.valor_compra,
    km.valor_repasse_consignacao
FROM km
LEFT JOIN chaves_modelo AS cm USING (chave);

-- Custos de preparação ----------------------------------------------------------------------
-- O único vínculo com o carro é a placa digitada. Placa em branco ou com erro de digitação deixa
-- o custo sem carro (id_veiculo NULL): ele não entra na margem de nenhum carro e aparece numa
-- linha à parte ("Preparação sem carro identificado").

CREATE OR REPLACE TABLE limpo.custos_preparacao AS
WITH tipos(chave, tipo) AS (
    VALUES
        ('funilaria', 'Funilaria'),
        ('pintura', 'Pintura'),
        ('mecanica', 'Mecânica'),
        ('pneus', 'Pneus'),
        ('higienizacao', 'Higienização'),
        ('documentacao', 'Documentação')
)
SELECT
    c.id_custo,
    c.placa AS placa_bruta,
    normalizar_placa(c.placa) AS placa,
    v.id_veiculo,
    para_data(c.data) AS data,
    c.data AS data_bruta,
    t.tipo,
    c.fornecedor,
    para_decimal(c.valor) AS valor
FROM bruto.custos_preparacao AS c
LEFT JOIN limpo.veiculos AS v ON v.placa = normalizar_placa(c.placa)
LEFT JOIN tipos AS t ON t.chave = chave_texto(c.tipo);

-- Histórico de preços anunciados -----------------------------------------------------------

CREATE OR REPLACE TABLE limpo.historico_precos AS
SELECT
    codigo_veiculo AS id_veiculo,
    para_data(data) AS data_inicio,
    para_decimal(preco) AS preco_anunciado
FROM bruto.historico_precos;

-- Plano de estoque --------------------------------------------------------------------------

CREATE OR REPLACE TABLE limpo.plano_estoque AS
SELECT
    codigo_veiculo AS id_veiculo,
    banco,
    para_data(data_inicio) AS data_inicio,
    para_data(data_quitacao) AS data_quitacao,
    para_decimal(valor_financiado) AS valor_financiado,
    -- '1,59%' -> 0.0159
    round(TRY_CAST(replace(replace(taxa_mensal, '%', ''), ',', '.') AS DOUBLE) / 100, 6)
        AS taxa_mensal
FROM bruto.plano_estoque;
