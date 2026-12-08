-- 12_metricas_vendedores.sql
-- Página Vendedores: o desempenho de cada vendedor no período escolhido.
--
-- Tudo parte das views das outras páginas, para os números baterem:
--   vendas, margem, desconto e comissão -> analise.margem_carros / margem_por_vendedor
--   leads, funil e resposta             -> analise.leads / funil_vendedores
--   financiamento                       -> analise.financiamento_vendedores, oportunidades_perdidas
-- A "equipe" é a loja toda (soma das vendas e dos leads de todos), não a média dos vendedores.
-- Recortes com menos de 20 leads ou 5 vendas (analise.parametros) aparecem como "Poucos dados"
-- na página.

-- Ficha: uma linha por vendedor (todos os cadastrados, mesmo sem venda no período) e uma linha
-- 'Equipe' com a loja toda.
CREATE OR REPLACE VIEW analise.vendedores_ficha AS
WITH por_vendedor AS (
    SELECT
        v.id_vendedor,
        v.nome AS vendedor,
        coalesce(m.vendas, 0) AS vendas,
        m.faturamento,
        m.descontos,
        m.margem_real,
        m.pct_margem_real,
        m.margem_real_media,
        m.comissao,
        coalesce(f.leads, 0) AS leads,
        f.vendas_de_leads,
        f.conversao_lead_venda,
        f.mediana_minutos_resposta,
        f.pct_sem_resposta,
        fi.vendas_financiadas,
        fi.pct_vendas_financiadas,
        fi.retorno
    FROM limpo.vendedores AS v
    LEFT JOIN analise.margem_por_vendedor AS m USING (id_vendedor)
    LEFT JOIN analise.funil_vendedores AS f USING (id_vendedor)
    LEFT JOIN analise.financiamento_vendedores AS fi USING (id_vendedor)
),
equipe AS (
    SELECT
        'EQUIPE' AS id_vendedor,
        'Equipe' AS vendedor,
        (SELECT count(*) FROM analise.margem_carros) AS vendas,
        (SELECT sum(valor_venda) FROM analise.margem_carros) AS faturamento,
        (SELECT sum(desconto) FROM analise.margem_carros) AS descontos,
        (SELECT sum(margem_real) FROM analise.margem_carros) AS margem_real,
        (SELECT sum(margem_real) / sum(valor_venda) FROM analise.margem_carros)
            AS pct_margem_real,
        (SELECT sum(margem_real) / count(*) FROM analise.margem_carros) AS margem_real_media,
        (SELECT sum(comissao) FROM analise.margem_carros) AS comissao,
        (SELECT count(*) FROM analise.leads) AS leads,
        (SELECT count(*) FILTER (WHERE etapa_num >= 4) FROM analise.leads) AS vendas_de_leads,
        (SELECT count(*) FILTER (WHERE etapa_num >= 4) / count(*) FROM analise.leads)
            AS conversao_lead_venda,
        (SELECT median(minutos_resposta) FROM analise.leads) AS mediana_minutos_resposta,
        (SELECT count(*) FILTER (WHERE data_hora_primeira_resposta IS NULL) / count(*)
            FROM analise.leads) AS pct_sem_resposta,
        (SELECT vendas_financiadas FROM analise.financiamento_resumo) AS vendas_financiadas,
        (SELECT pct_vendas_financiadas FROM analise.financiamento_resumo)
            AS pct_vendas_financiadas,
        (SELECT retorno FROM analise.financiamento_resumo) AS retorno
)
SELECT
    *,
    descontos / vendas AS desconto_medio,
    descontos / (faturamento + descontos) AS pct_desconto,
    retorno / vendas AS retorno_por_venda,
    vendedor = 'Equipe' AS equipe
FROM (SELECT * FROM por_vendedor UNION ALL BY NAME SELECT * FROM equipe)
ORDER BY equipe, vendedor;

-- Funil por vendedor: % que passa de cada etapa para a seguinte (mesma base da tabela da página
-- Funil e portais) e a equipe toda.
CREATE OR REPLACE VIEW analise.vendedores_funil AS
SELECT
    vendedor,
    equipe,
    leads,
    atendimentos / nullif(leads, 0) AS pct_atendimento,
    visitas / nullif(atendimentos, 0) AS pct_visita,
    propostas / nullif(visitas, 0) AS pct_proposta,
    vendas_de_leads / nullif(propostas, 0) AS pct_venda
FROM (
    SELECT vendedor, false AS equipe, leads, atendimentos, visitas, propostas, vendas_de_leads
    FROM analise.funil_vendedores
    UNION ALL
    SELECT
        'Equipe', true, count(*),
        count(*) FILTER (WHERE etapa_num >= 1),
        count(*) FILTER (WHERE etapa_num >= 2),
        count(*) FILTER (WHERE etapa_num >= 3),
        count(*) FILTER (WHERE etapa_num >= 4)
    FROM analise.leads
)
ORDER BY equipe, vendedor;

-- Margem ajustada pelo mix: cada venda comparada com a mediana da margem % das vendas do mesmo
-- modelo (versão) no período. Positivo = vendeu aquele carro melhor que o normal.
CREATE OR REPLACE VIEW analise.vendedores_margem_ajustada AS
WITH vendas AS (
    SELECT
        vendedor,
        pct_margem_real
            - median(pct_margem_real) OVER (PARTITION BY id_modelo) AS diferenca
    FROM analise.margem_carros
)
SELECT vendedor, count(*) AS vendas, avg(diferenca) AS margem_ajustada
FROM vendas
GROUP BY vendedor
ORDER BY margem_ajustada DESC;

-- Desconto na negociação: último preço anunciado − valor de venda (a mesma coluna `desconto` de
-- Vendas e margem).
CREATE OR REPLACE VIEW analise.vendedores_desconto AS
SELECT
    coalesce(vendedor, 'Equipe') AS vendedor,
    vendedor IS NULL AS equipe,
    count(*) AS vendas,
    sum(desconto) AS descontos,
    sum(preco_final) AS preco_anunciado,
    sum(desconto) / count(*) AS desconto_medio,
    sum(desconto) / sum(preco_final) AS pct_desconto,
    count(*) FILTER (WHERE desconto / preco_final > (SELECT desconto_alto FROM analise.parametros))
        AS vendas_desconto_alto,
    count(*) FILTER (WHERE reducoes > 0 AND desconto > 0) AS descontos_apos_reducao,
    sum(desconto) FILTER (WHERE reducoes > 0 AND desconto > 0) AS valor_descontos_apos_reducao,
    count(*) FILTER (WHERE reducoes > 0) AS vendas_com_reducao,
    any_value(comissao / valor_venda) AS pct_comissao
FROM analise.margem_carros
GROUP BY GROUPING SETS ((vendedor), ())
ORDER BY equipe, vendedor;

-- Financiamento: ficha enviada e escolha do banco.
-- Fichas ficam ligadas ao lead: só as vendas que vieram de um lead podem ter ficha registrada.
-- Banco de maior retorno: o de maior % de retorno no período (analise.financiamento_bancos,
-- a mesma regra das oportunidades perdidas).
CREATE OR REPLACE VIEW analise.vendedores_financiamento AS
WITH fichas AS (
    SELECT
        f.id_lead,
        count(*) AS fichas,
        count(*) FILTER (WHERE f.status = 'Aprovada') AS aprovadas,
        arg_max(f.banco, b.pct_retorno) FILTER (WHERE f.status = 'Aprovada') AS melhor_banco
    FROM limpo.fichas_financiamento AS f
    LEFT JOIN analise.financiamento_bancos AS b USING (banco)
    GROUP BY f.id_lead
),
vendas AS (
    SELECT m.vendedor, m.id_lead, m.forma_pagamento, m.banco_financiamento, f.fichas,
        f.aprovadas, f.melhor_banco
    FROM analise.margem_carros AS m
    LEFT JOIN fichas AS f USING (id_lead)
)
SELECT
    coalesce(vendedor, 'Equipe') AS vendedor,
    vendedor IS NULL AS equipe,
    count(*) FILTER (WHERE id_lead IS NOT NULL) AS vendas_de_leads,
    count(*) FILTER (WHERE fichas > 0) AS vendas_com_ficha,
    count(*) FILTER (WHERE forma_pagamento = 'Financiado' AND aprovadas > 1)
        AS financiadas_com_opcoes,
    count(*) FILTER (
        WHERE forma_pagamento = 'Financiado' AND aprovadas > 1
            AND banco_financiamento = melhor_banco
    ) AS fechou_melhor_banco
FROM vendas
GROUP BY GROUPING SETS ((vendedor), ())
ORDER BY equipe, vendedor;

-- Resposta por horário: leads do período (equipe toda) por dia da semana e faixa de 2 horas
-- do momento em que o lead chegou.
CREATE OR REPLACE VIEW analise.leads_por_horario AS
SELECT
    isodow(data_hora_lead) AS dia_semana,  -- 1 = segunda ... 7 = domingo
    hour(data_hora_lead) // 2 * 2 AS hora_inicio,
    count(*) AS leads,
    count(*) FILTER (WHERE etapa_num >= 4) / count(*) AS conversao,
    median(minutos_resposta) AS mediana_minutos_resposta
FROM analise.leads
GROUP BY ALL
ORDER BY dia_semana, hora_inicio;

-- Giro: carros vendidos que estavam há mais de 60 e mais de 90 dias no pátio.
CREATE OR REPLACE VIEW analise.vendedores_giro AS
SELECT
    coalesce(vendedor, 'Equipe') AS vendedor,
    vendedor IS NULL AS equipe,
    count(*) AS vendas,
    count(*) FILTER (WHERE dias_em_estoque > (SELECT dias_envelhecendo FROM analise.parametros))
        AS mais_60,
    count(*) FILTER (WHERE dias_em_estoque > (SELECT dias_parado FROM analise.parametros))
        AS mais_90
FROM analise.margem_carros
GROUP BY GROUPING SETS ((vendedor), ())
ORDER BY equipe, vendedor;

-- Lista da semana: situação na data mais recente dos dados (não depende do período).
-- Leads sem resposta dos últimos 7 dias e propostas em aberto (sem venda e sem motivo de perda).
CREATE OR REPLACE VIEW analise.vendedores_pendencias AS
SELECT
    v.nome AS vendedor,
    CASE WHEN l.data_hora_primeira_resposta IS NULL THEN 'Lead sem resposta'
        ELSE 'Proposta em aberto' END AS pendencia,
    l.data_hora_lead AS data_lead,
    p.nome AS portal,
    c.descricao || ' ' || c.ano_modelo AS carro,
    l.valor_proposta
FROM limpo.leads AS l
CROSS JOIN analise.referencia AS r
LEFT JOIN limpo.vendedores AS v USING (id_vendedor)
LEFT JOIN limpo.portais AS p USING (id_portal)
LEFT JOIN analise.carros AS c USING (id_veiculo)
WHERE (
        l.data_hora_primeira_resposta IS NULL
        AND l.data_hora_lead::DATE > r.data_referencia - 7
        AND l.data_hora_lead::DATE <= r.data_referencia
    )
    OR (l.etapa_num = 3 AND l.motivo_perda IS NULL)
ORDER BY data_lead DESC;

-- Evolução por vendedor: cada mês do período (ou trimestre, se o período passa de 24 meses).
-- Mesmas bases da ficha: somando os meses de um vendedor, dá o número dele na ficha.
CREATE OR REPLACE VIEW analise.vendedores_evolucao AS
WITH escala AS (
    SELECT inicio, fim, date_diff('month', inicio, fim) >= 24 AS trimestral
    FROM analise.periodo
),
vendas AS (
    SELECT
        CASE WHEN e.trimestral THEN date_trunc('quarter', m.data_venda)
            ELSE date_trunc('month', m.data_venda) END AS inicio_bloco,
        coalesce(m.vendedor, 'Equipe') AS vendedor,
        m.vendedor IS NULL AS equipe,
        count(*) AS vendas,
        sum(m.valor_venda) AS faturamento,
        sum(m.margem_real) AS margem_real
    FROM analise.margem_carros AS m, escala AS e
    GROUP BY GROUPING SETS ((inicio_bloco, m.vendedor), (inicio_bloco))
),
leads AS (
    SELECT
        CASE WHEN e.trimestral THEN date_trunc('quarter', l.data_no_periodo)
            ELSE date_trunc('month', l.data_no_periodo) END AS inicio_bloco,
        coalesce(l.vendedor, 'Equipe') AS vendedor,
        l.vendedor IS NULL AS equipe,
        count(*) AS leads,
        count(*) FILTER (WHERE l.etapa_num >= 4) AS vendas_de_leads,
        median(l.minutos_resposta) AS mediana_minutos_resposta,
        count(*) FILTER (WHERE l.data_hora_primeira_resposta IS NULL) AS leads_sem_resposta
    FROM analise.leads AS l, escala AS e
    GROUP BY GROUPING SETS ((inicio_bloco, l.vendedor), (inicio_bloco))
)
SELECT
    inicio_bloco,
    (SELECT trimestral FROM escala) AS trimestral,
    vendedor,
    equipe,
    coalesce(v.vendas, 0) AS vendas,
    coalesce(v.faturamento, 0) AS faturamento,
    coalesce(v.margem_real, 0) AS margem_real,
    v.margem_real / nullif(v.faturamento, 0) AS pct_margem_real,
    coalesce(l.leads, 0) AS leads,
    coalesce(l.vendas_de_leads, 0) AS vendas_de_leads,
    l.vendas_de_leads / nullif(l.leads, 0) AS conversao_lead_venda,
    l.mediana_minutos_resposta,
    l.leads_sem_resposta / nullif(l.leads, 0) AS pct_sem_resposta
FROM vendas AS v
FULL OUTER JOIN leads AS l USING (inicio_bloco, vendedor, equipe)
ORDER BY inicio_bloco, equipe, vendedor;
