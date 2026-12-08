-- 08_metricas_funil.sql
-- Página Funil e portais: leads por portal, custo por venda, conversão por etapa e por vendedor,
-- tempo de primeira resposta.
--
-- Leads do período: o lead que virou venda conta na data da VENDA; os outros, na data do contato.
-- Assim "vendas do portal" no funil e nas vendas do período é o mesmo número, em qualquer
-- período (um lead de novembro vendido em dezembro é venda de dezembro nos dois lugares).

CREATE OR REPLACE VIEW analise.leads AS
SELECT
    l.*,
    coalesce(vd.data_venda, l.data_hora_lead::DATE) AS data_no_periodo,
    p.nome AS portal,
    v.nome AS vendedor,
    date_diff('minute', l.data_hora_lead, l.data_hora_primeira_resposta) AS minutos_resposta,
    CASE
        WHEN l.data_hora_primeira_resposta IS NULL THEN 'Sem resposta'
        WHEN minutos_resposta <= 15 THEN 'Até 15 min'
        WHEN minutos_resposta <= 60 THEN '15 min a 1 h'
        WHEN minutos_resposta <= 240 THEN '1 a 4 h'
        WHEN minutos_resposta <= 1440 THEN '4 a 24 h'
        ELSE 'Mais de 24 h'
    END AS faixa_resposta,
    CASE
        WHEN l.data_hora_primeira_resposta IS NULL THEN 6
        WHEN minutos_resposta <= 15 THEN 1
        WHEN minutos_resposta <= 60 THEN 2
        WHEN minutos_resposta <= 240 THEN 3
        WHEN minutos_resposta <= 1440 THEN 4
        ELSE 5
    END AS ordem_faixa_resposta
FROM limpo.leads AS l
CROSS JOIN analise.periodo AS pe
LEFT JOIN (SELECT id_lead, data_venda FROM limpo.vendas) AS vd USING (id_lead)
LEFT JOIN limpo.portais AS p USING (id_portal)
LEFT JOIN limpo.vendedores AS v USING (id_vendedor)
WHERE coalesce(vd.data_venda, l.data_hora_lead::DATE) BETWEEN pe.inicio AND pe.fim;

-- Funil: quantos leads chegaram ATÉ cada etapa (cada etapa nunca é maior que a anterior)
CREATE OR REPLACE VIEW analise.funil_etapas AS
SELECT
    e.ordem,
    e.etapa,
    count(l.id_lead) AS leads
FROM (VALUES (0, 'Lead'), (1, 'Atendimento'), (2, 'Visita'), (3, 'Proposta'), (4, 'Venda'))
    AS e(ordem, etapa)
LEFT JOIN analise.leads AS l ON l.etapa_num >= e.ordem
GROUP BY e.ordem, e.etapa
ORDER BY e.ordem;

-- Por portal. O investimento é mensal: cada mês entra proporcional aos dias dele que caem no
-- período (assim dois períodos vizinhos somam o investimento dos dois juntos).
CREATE OR REPLACE VIEW analise.investimento_periodo AS
SELECT
    i.id_portal,
    round(sum(
        i.valor
        * greatest(0, date_diff('day', greatest(i.mes, p.inicio), least(last_day(i.mes), p.fim)) + 1)
        / day(last_day(i.mes))
    ), 2) AS investimento
FROM limpo.investimento_portais AS i, analise.periodo AS p
GROUP BY i.id_portal;

CREATE OR REPLACE VIEW analise.funil_portais AS
WITH investimento AS (SELECT * FROM analise.investimento_periodo)
SELECT
    p.id_portal,
    p.nome AS portal,
    count(l.id_lead) AS leads,
    count(*) FILTER (WHERE l.etapa_num >= 1) AS atendimentos,
    count(*) FILTER (WHERE l.etapa_num >= 2) AS visitas,
    count(*) FILTER (WHERE l.etapa_num >= 3) AS propostas,
    count(*) FILTER (WHERE l.etapa_num >= 4) AS vendas,
    count(*) FILTER (WHERE l.etapa_num >= 4) / count(l.id_lead) AS conversao_lead_venda,
    i.investimento,
    i.investimento / count(l.id_lead) AS custo_por_lead,
    i.investimento / nullif(count(*) FILTER (WHERE l.etapa_num >= 4), 0) AS custo_por_venda
FROM limpo.portais AS p
LEFT JOIN analise.leads AS l USING (id_portal)
LEFT JOIN investimento AS i USING (id_portal)
GROUP BY p.id_portal, p.nome, i.investimento
ORDER BY p.id_portal;

-- De onde veio cada venda: portal do lead ou "Loja/indicação" (venda sem lead). Soma = total.
CREATE OR REPLACE VIEW analise.vendas_por_origem_lead AS
SELECT
    coalesce(l.portal, 'Loja/indicação') AS origem_lead,
    count(*) AS vendas,
    sum(m.valor_venda) AS faturamento,
    sum(m.margem_real) AS margem_real
FROM analise.margem_carros AS m
LEFT JOIN analise.leads AS l USING (id_lead)
GROUP BY origem_lead
ORDER BY vendas DESC;

-- Por vendedor
CREATE OR REPLACE VIEW analise.funil_vendedores AS
SELECT
    id_vendedor,
    vendedor,
    count(*) AS leads,
    count(*) FILTER (WHERE etapa_num >= 1) AS atendimentos,
    count(*) FILTER (WHERE etapa_num >= 2) AS visitas,
    count(*) FILTER (WHERE etapa_num >= 3) AS propostas,
    count(*) FILTER (WHERE etapa_num >= 4) AS vendas_de_leads,
    count(*) FILTER (WHERE etapa_num >= 4) / count(*) AS conversao_lead_venda,
    median(minutos_resposta) AS mediana_minutos_resposta,
    count(*) FILTER (WHERE data_hora_primeira_resposta IS NULL) / count(*) AS pct_sem_resposta,
    count(*) FILTER (WHERE minutos_resposta <= 15) / count(*) AS pct_resposta_ate_15min
FROM analise.leads
GROUP BY id_vendedor, vendedor
ORDER BY id_vendedor;

-- Tempo de primeira resposta: leads de cada vendedor em cada faixa de tempo
CREATE OR REPLACE VIEW analise.tempo_resposta AS
SELECT
    id_vendedor,
    vendedor,
    faixa_resposta,
    ordem_faixa_resposta,
    count(*) AS leads,
    count(*) FILTER (WHERE etapa_num >= 4) / count(*) AS conversao_lead_venda
FROM analise.leads
GROUP BY id_vendedor, vendedor, faixa_resposta, ordem_faixa_resposta
ORDER BY id_vendedor, ordem_faixa_resposta;
