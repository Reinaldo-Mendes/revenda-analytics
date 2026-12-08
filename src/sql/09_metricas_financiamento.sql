-- 09_metricas_financiamento.sql
-- Página Financiamento: quanto das vendas é financiado, quanto os bancos devolvem (retorno) e as
-- oportunidades perdidas.
--
-- Oportunidade perdida = lead do período com ficha aprovada em algum banco que não virou venda
-- financiada: o cliente pagou à vista ou não comprou. O retorno perdido é estimado com o valor
-- solicitado na ficha × o % de retorno que aquele banco pagou nas vendas financiadas.

CREATE OR REPLACE VIEW analise.financiamento_resumo AS
SELECT
    count(*) AS vendas,
    count(*) FILTER (WHERE forma_pagamento = 'Financiado') AS vendas_financiadas,
    count(*) FILTER (WHERE forma_pagamento = 'Financiado') / count(*) AS pct_vendas_financiadas,
    sum(valor_financiado_cliente) AS valor_financiado,
    sum(retorno_banco) AS retorno,
    sum(retorno_banco) / count(*) FILTER (WHERE forma_pagamento = 'Financiado') AS retorno_medio
FROM analise.margem_carros;

CREATE OR REPLACE VIEW analise.financiamento_bancos AS
WITH vendas AS (
    SELECT
        c.banco_financiamento AS banco,
        count(*) AS vendas_financiadas,
        sum(c.valor_financiado_cliente) AS valor_financiado,
        sum(c.retorno_banco) AS retorno
    FROM analise.margem_carros AS c
    WHERE c.forma_pagamento = 'Financiado'
    GROUP BY c.banco_financiamento
),
fichas AS (
    SELECT
        f.banco,
        count(*) AS fichas_enviadas,
        count(*) FILTER (WHERE f.status = 'Aprovada') AS fichas_aprovadas
    FROM limpo.fichas_financiamento AS f
    JOIN analise.leads AS l USING (id_lead)
    GROUP BY f.banco
)
SELECT
    banco,
    coalesce(f.fichas_enviadas, 0) AS fichas_enviadas,
    coalesce(f.fichas_aprovadas, 0) AS fichas_aprovadas,
    f.fichas_aprovadas / f.fichas_enviadas AS pct_aprovacao,
    coalesce(v.vendas_financiadas, 0) AS vendas_financiadas,
    v.valor_financiado,
    v.retorno,
    v.retorno / v.valor_financiado AS pct_retorno
FROM vendas AS v
FULL JOIN fichas AS f USING (banco)
ORDER BY retorno DESC NULLS LAST;

CREATE OR REPLACE VIEW analise.oportunidades_perdidas AS
WITH aprovadas AS (
    SELECT
        f.id_lead,
        -- se mais de um banco aprovou, conta o de maior retorno
        arg_max(f.banco, b.pct_retorno) AS banco,
        max(f.valor_solicitado) AS valor_solicitado,
        max(b.pct_retorno) AS pct_retorno
    FROM limpo.fichas_financiamento AS f
    JOIN analise.financiamento_bancos AS b USING (banco)
    WHERE f.status = 'Aprovada'
    GROUP BY f.id_lead
)
SELECT
    l.id_lead,
    l.data_hora_lead::DATE AS data_lead,
    l.portal,
    l.id_vendedor,
    l.vendedor,
    l.id_veiculo,
    a.banco,
    a.valor_solicitado,
    CASE WHEN l.etapa_num = 4 THEN 'Comprou à vista' ELSE 'Não comprou' END AS situacao,
    round(a.valor_solicitado * a.pct_retorno, 2) AS retorno_estimado
FROM aprovadas AS a
JOIN analise.leads AS l USING (id_lead)
LEFT JOIN limpo.vendas AS v USING (id_lead)
WHERE v.forma_pagamento IS DISTINCT FROM 'Financiado';

CREATE OR REPLACE VIEW analise.financiamento_vendedores AS
SELECT
    m.id_vendedor,
    m.vendedor,
    count(*) AS vendas,
    count(*) FILTER (WHERE m.forma_pagamento = 'Financiado') AS vendas_financiadas,
    count(*) FILTER (WHERE m.forma_pagamento = 'Financiado') / count(*)
        AS pct_vendas_financiadas,
    sum(m.retorno_banco) AS retorno,
    (SELECT count(*) FROM analise.oportunidades_perdidas AS o
        WHERE o.id_vendedor = m.id_vendedor AND o.situacao = 'Comprou à vista')
        AS vendas_a_vista_com_ficha_aprovada,
    (SELECT sum(retorno_estimado) FROM analise.oportunidades_perdidas AS o
        WHERE o.id_vendedor = m.id_vendedor AND o.situacao = 'Comprou à vista')
        AS retorno_perdido_a_vista
FROM analise.margem_carros AS m
GROUP BY m.id_vendedor, m.vendedor
ORDER BY m.id_vendedor;

-- Para ligar esta semana: clientes com ficha aprovada nos últimos 30 dias (até a data de
-- referência) que ainda não compraram, aqui nem em outra loja. Situação de HOJE: não depende
-- do período escolhido, igual à tarefa da Visão geral, que conta esta mesma lista.
CREATE OR REPLACE VIEW analise.credito_aprovado_recente AS
SELECT
    l.id_lead,
    l.data_hora_lead::DATE AS data_lead,
    max(f.data_envio) AS data_aprovacao,
    p.nome AS portal,
    v.nome AS vendedor,
    l.etapa_final,
    l.motivo_perda,
    string_agg(DISTINCT f.banco, ', ' ORDER BY f.banco) AS bancos,
    max(f.valor_solicitado) AS valor_solicitado,
    c.descricao || ' ' || c.ano_modelo AS carro,
    c.placa,
    c.situacao AS situacao_carro
FROM limpo.fichas_financiamento AS f
JOIN limpo.leads AS l USING (id_lead)
CROSS JOIN analise.referencia AS r
LEFT JOIN limpo.portais AS p USING (id_portal)
LEFT JOIN limpo.vendedores AS v USING (id_vendedor)
LEFT JOIN analise.carros AS c USING (id_veiculo)
WHERE f.status = 'Aprovada'
    AND l.id_lead NOT IN (SELECT id_lead FROM limpo.vendas WHERE id_lead IS NOT NULL)
    AND l.data_hora_lead::DATE > r.data_referencia - 30
    AND l.data_hora_lead::DATE <= r.data_referencia
    -- quem já comprou em outra loja não é mais oportunidade
    AND l.motivo_perda IS DISTINCT FROM 'Comprou em outro lugar'
GROUP BY ALL
ORDER BY data_lead DESC;
