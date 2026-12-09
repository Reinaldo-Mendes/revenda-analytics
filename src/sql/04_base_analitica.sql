-- 04_base_analitica.sql
-- Parâmetros, datas de referência e a tabela `analise.carros`: uma linha por carro com tudo o
-- que as páginas precisam (preços, preparação, plano de estoque, FIPE, venda). Todas as métricas
-- partem daqui, para que um mesmo conceito tenha sempre o mesmo número em todas as páginas.

-- Parâmetros visíveis no painel
CREATE OR REPLACE VIEW analise.parametros AS
SELECT
    0.01::DOUBLE AS taxa_oportunidade_mensal,  -- rendimento do dinheiro próprio (próximo do CDI)
    90 AS dias_parado,                         -- "carro parado" = mais de 90 dias em estoque
    60 AS dias_envelhecendo,                   -- de 61 a 90 dias: alerta antes de virar parado
    60 AS minutos_resposta_rapida,              -- lead lento = respondido depois disso ou sem resposta
    0.10::DOUBLE AS margem_alvo,               -- margem real desejada, em % do valor de venda
    5 AS vendas_minimas,                       -- abaixo disso, poucos dados para recomendar
    20 AS leads_minimos,                       -- página Vendedores: abaixo disso, poucos dados
    0.03::DOUBLE AS desconto_alto,             -- desconto acima de 3% do último preço anunciado
    -- página Compra: limites do lucro por dia, relativos ao lucro por dia da loja toda
    1.25::DOUBLE AS fator_comprar,             -- Comprar: 125% ou mais do lucro por dia da loja
    0.25::DOUBLE AS fator_evitar,              -- Evitar: menos de 25% do lucro por dia da loja
    0.05::DOUBLE AS margem_minima;             -- Evitar também: margem real abaixo de 5%

-- Datas de referência: "hoje" é o último dia com movimento; o histórico tem até 5 anos.
CREATE OR REPLACE TABLE analise.referencia AS
WITH datas AS (
    SELECT
        greatest(
            (SELECT max(data_hora_lead)::DATE FROM limpo.leads),
            (SELECT max(data_venda) FROM limpo.vendas),
            (SELECT max(data_entrada) FROM limpo.veiculos)
        ) AS data_referencia,
        -- sem venda nem lead (só carros recém-chegados), o histórico começa no primeiro carro
        coalesce(
            least(
                (SELECT min(data_venda) FROM limpo.vendas),
                (SELECT min(data_hora_lead)::DATE FROM limpo.leads)
            ),
            (SELECT min(data_entrada) FROM limpo.veiculos)
        ) AS primeiro_movimento
)
SELECT
    data_referencia,
    -- até 5 anos, a partir do dia 1º do mês (primeiro mês completo); com menos dados, desde o
    -- primeiro movimento
    greatest(
        date_trunc('month', data_referencia - INTERVAL 60 MONTH)::DATE, primeiro_movimento
    ) AS data_inicio,
    date_diff('day', data_inicio, data_referencia) AS dias_historico
FROM datas;

-- Período escolhido no painel. Padrão: últimos 12 meses (365 dias até "hoje"). O painel muda
-- o período com `SET VARIABLE periodo_inicio = DATE '...'` (e `periodo_fim`) na sessão: é como
-- um parâmetro que vale só para aquela conexão, e todas as views abaixo o enxergam.
-- O que é "hoje" (estoque, carros parados) não depende do período.
CREATE OR REPLACE VIEW analise.periodo AS
SELECT
    greatest(
        coalesce(
            getvariable('periodo_inicio')::DATE,
            (r.data_referencia - INTERVAL 12 MONTH + INTERVAL 1 DAY)::DATE
        ),
        r.data_inicio
    ) AS inicio,
    least(coalesce(getvariable('periodo_fim')::DATE, r.data_referencia), r.data_referencia)
        AS fim,
    date_diff('day', inicio, fim) + 1 AS dias
FROM analise.referencia AS r;

-- Um carro por linha ----------------------------------------------------------------------

CREATE OR REPLACE TABLE analise.carros AS
WITH ref AS (SELECT * FROM analise.referencia),
precos AS (
    SELECT
        id_veiculo,
        min(data_inicio) AS data_anuncio,
        arg_min(preco_anunciado, data_inicio) AS preco_inicial,
        arg_max(preco_anunciado, data_inicio) AS preco_atual,
        count(*) - 1 AS qtd_reducoes
    FROM limpo.historico_precos
    GROUP BY id_veiculo
),
preparacao AS (
    SELECT id_veiculo, sum(valor) AS preparacao, count(*) AS qtd_servicos
    FROM limpo.custos_preparacao
    WHERE id_veiculo IS NOT NULL
    GROUP BY id_veiculo
),
base AS (
    SELECT
        v.id_veiculo,
        v.placa,
        v.id_modelo,
        m.marca,
        m.modelo,
        m.descricao,
        m.categoria,
        v.ano_fabricacao,
        v.ano_modelo,
        v.km,
        v.cor,
        v.cambio,
        v.combustivel,
        v.data_entrada,
        v.origem,
        v.valor_compra,
        v.valor_repasse_consignacao,
        coalesce(v.valor_compra, v.valor_repasse_consignacao) AS custo_aquisicao,
        coalesce(pr.preparacao, 0)::DECIMAL(12, 2) AS preparacao,
        coalesce(pr.qtd_servicos, 0) AS qtd_servicos,
        p.data_anuncio,
        p.preco_inicial,
        p.preco_atual,
        coalesce(p.qtd_reducoes, 0) AS qtd_reducoes,
        s.id_venda,
        s.data_venda,
        s.valor_venda,
        s.id_vendedor,
        s.id_lead,
        s.forma_pagamento,
        s.banco_financiamento,
        s.valor_financiado_cliente,
        s.retorno_banco,
        s.id_veiculo_troca,
        CASE WHEN s.id_venda IS NULL THEN 'Em estoque' ELSE 'Vendido' END AS situacao,
        date_diff('day', v.data_entrada, coalesce(s.data_venda, ref.data_referencia))
            AS dias_em_estoque,
        v.data_entrada < ref.data_inicio AS entrou_antes_do_historico,
        pl.banco AS banco_plano,
        pl.valor_financiado AS valor_financiado_plano,
        pl.taxa_mensal AS taxa_plano,
        date_diff('day', pl.data_inicio, coalesce(pl.data_quitacao, ref.data_referencia))
            AS dias_financiados,
        vd.pct_comissao,
        ref.data_referencia
    FROM limpo.veiculos AS v
    CROSS JOIN ref
    LEFT JOIN limpo.modelos AS m USING (id_modelo)
    LEFT JOIN precos AS p USING (id_veiculo)
    LEFT JOIN preparacao AS pr USING (id_veiculo)
    LEFT JOIN limpo.vendas AS s USING (id_veiculo)
    LEFT JOIN limpo.plano_estoque AS pl USING (id_veiculo)
    LEFT JOIN limpo.vendedores AS vd ON vd.id_vendedor = s.id_vendedor
)
SELECT
    b.* EXCLUDE (pct_comissao, data_referencia),
    -- juros do plano de estoque: valor financiado × taxa mensal × dias / 30 (juros simples)
    round(coalesce(b.valor_financiado_plano * b.taxa_plano * b.dias_financiados / 30, 0), 2)
        ::DECIMAL(12, 2) AS juros_plano,
    round(coalesce(b.valor_venda * b.pct_comissao, 0), 2)::DECIMAL(12, 2) AS comissao,
    fe.valor_fipe AS fipe_entrada,
    -- FIPE do mês da venda; para quem está em estoque, a do mês atual
    fs.valor_fipe AS fipe_atual_ou_venda
FROM base AS b
LEFT JOIN limpo.fipe AS fe
    ON fe.id_modelo = b.id_modelo
    AND fe.ano_modelo = b.ano_modelo
    AND fe.mes_referencia = date_trunc('month', b.data_entrada)::DATE
LEFT JOIN limpo.fipe AS fs
    ON fs.id_modelo = b.id_modelo
    AND fs.ano_modelo = b.ano_modelo
    AND fs.mes_referencia = date_trunc('month', coalesce(b.data_venda, b.data_referencia))::DATE;
