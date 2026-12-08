-- 05_metricas_estoque.sql
-- Página Estoque: idade de cada carro, quanto custa cada dia parado, alerta de carros envelhecendo
-- com sugestão de preço, e preço anunciado x FIPE.
--
-- Definições únicas (as mesmas em todas as páginas):
--   carro parado       = em estoque há mais de 90 dias (faixa "90+")
--   carro envelhecendo = em estoque de 61 a 90 dias
--   valor investido    = compra + preparação (na consignação, só a preparação: o carro não foi
--                        comprado e o repasse ao dono só sai quando ele for vendido)
--   ação sugerida      = Baixar o preço / Decidir o destino / Preço já no limite (ver abaixo)
--   custo do dia       = juros do plano de estoque (dinheiro que sai do caixa)
--                        + rendimento que o dinheiro próprio deixou de ganhar (custo de
--                        oportunidade), sempre mostrados separados

CREATE OR REPLACE VIEW analise.estoque_atual AS
WITH base AS (
    SELECT
        c.*,
        c.dias_em_estoque AS idade,
        CASE
            WHEN c.dias_em_estoque <= 30 THEN '0-30'
            WHEN c.dias_em_estoque <= 60 THEN '31-60'
            WHEN c.dias_em_estoque <= p.dias_parado THEN '61-90'
            ELSE '90+'
        END AS faixa_idade,
        c.dias_em_estoque > p.dias_parado AS parado,
        c.dias_em_estoque > p.dias_envelhecendo AND c.dias_em_estoque <= p.dias_parado
            AS envelhecendo,
        c.valor_financiado_plano IS NOT NULL AS no_plano,
        c.data_anuncio IS NOT NULL AS anunciado,
        -- dinheiro da própria loja no carro: compra + preparação − o que o banco financiou
        -- (na consignação, só a preparação: o carro não foi comprado)
        coalesce(c.valor_compra, 0) + c.preparacao - coalesce(c.valor_financiado_plano, 0)
            AS capital_proprio,
        (SELECT avg(pct_comissao) FROM limpo.vendedores) AS pct_comissao_media,
        p.taxa_oportunidade_mensal
    FROM analise.carros AS c, analise.parametros AS p
    WHERE c.situacao = 'Em estoque'
)
SELECT
    * EXCLUDE (pct_comissao_media, taxa_oportunidade_mensal),
    CASE faixa_idade WHEN '0-30' THEN 1 WHEN '31-60' THEN 2 WHEN '61-90' THEN 3 ELSE 4 END
        AS ordem_faixa,
    round(coalesce(valor_financiado_plano * taxa_plano / 30, 0), 2) AS custo_dia_juros,
    round(capital_proprio * taxa_oportunidade_mensal / 30, 2) AS custo_dia_oportunidade,
    custo_dia_juros + custo_dia_oportunidade AS custo_dia_total,
    preco_atual / fipe_atual_ou_venda AS preco_sobre_fipe,
    -- o que sobraria se vendesse hoje pelo preço anunciado (sem desconto e sem retorno de banco)
    round(
        preco_atual - custo_aquisicao - preparacao - juros_plano
        - preco_atual * pct_comissao_media, 2
    ) AS margem_projetada,
    -- abaixo deste preço a venda dá prejuízo (já contando os juros pagos até hoje)
    preco_vitrine_acima(
        (custo_aquisicao + preparacao + juros_plano) / (1 - pct_comissao_media)
    ) AS preco_minimo,
    -- sugestão para quem está envelhecendo ou parado: FIPE + 3% (61 a 90 dias) ou a FIPE (90+),
    -- sem passar do preço atual e sem ficar abaixo do preço mínimo
    CASE
        WHEN anunciado AND (parado OR envelhecendo)
            THEN least(
                preco_atual,
                greatest(
                    preco_vitrine(fipe_atual_ou_venda * CASE WHEN parado THEN 1.00 ELSE 1.03 END),
                    preco_minimo
                )
            )
    END AS preco_sugerido,
    coalesce(preco_atual - preco_sugerido, 0) AS reducao_sugerida,
    coalesce(valor_compra, 0) + preparacao AS valor_investido,
    -- uma ação por carro; a Visão geral conta as tarefas da semana por esta coluna
    CASE
        WHEN NOT anunciado THEN 'Em preparação'
        WHEN reducao_sugerida > 0 THEN 'Baixar o preço'
        -- parado que dá prejuízo até no preço atual: repasse, leilão ou aceitar a perda já
        WHEN parado AND margem_projetada < 0 THEN 'Decidir o destino'
        -- já está na FIPE (ou no preço mínimo): baixar mais daria prejuízo
        WHEN parado OR envelhecendo THEN 'Preço já no limite'
        ELSE 'No prazo'
    END AS acao
FROM base;

-- Faixas de idade: a soma das faixas é o estoque total
CREATE OR REPLACE VIEW analise.estoque_faixas AS
SELECT
    faixa_idade,
    ordem_faixa,
    count(*) AS carros,
    count(*) FILTER (WHERE no_plano) AS carros_no_plano,
    sum(valor_investido) AS valor_investido,
    sum(custo_dia_juros) AS custo_dia_juros,
    sum(custo_dia_oportunidade) AS custo_dia_oportunidade
FROM analise.estoque_atual
GROUP BY ALL
ORDER BY ordem_faixa;

-- Resumo em uma linha (KPIs da página e da visão geral)
CREATE OR REPLACE VIEW analise.resumo_estoque AS
SELECT
    count(*) AS carros,
    count(*) FILTER (WHERE NOT anunciado) AS em_preparacao,
    count(*) FILTER (WHERE parado) AS parados,
    count(*) FILTER (WHERE parado AND no_plano) AS parados_no_plano,
    count(*) FILTER (WHERE envelhecendo) AS envelhecendo,
    sum(valor_investido) AS valor_investido,
    sum(valor_investido) FILTER (WHERE parado) AS valor_investido_parados,
    sum(custo_dia_juros) AS custo_dia_juros,
    sum(custo_dia_oportunidade) AS custo_dia_oportunidade,
    sum(custo_dia_total) FILTER (WHERE parado) AS custo_dia_parados,
    count(*) FILTER (WHERE acao = 'Baixar o preço') AS carros_com_reducao_sugerida,
    count(*) FILTER (WHERE acao = 'Decidir o destino') AS carros_decidir_destino,
    median(idade) AS idade_mediana,
    coalesce(sum(custo_dia_juros) FILTER (WHERE parado), 0) AS custo_dia_juros_parados,
    -- perda estimada por ano dos carros parados (o número do cartão na Visão geral):
    -- prejuízo dos que já dão prejuízo pelo preço anunciado + custo do dia × 365
    coalesce(-sum(margem_projetada) FILTER (WHERE acao = 'Decidir o destino'), 0)
        AS prejuizo_parados,
    prejuizo_parados + coalesce(custo_dia_parados, 0) * 365 AS perda_anual_parados
FROM analise.estoque_atual;
