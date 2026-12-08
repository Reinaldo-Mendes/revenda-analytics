-- 03_limpeza_comercial.sql
-- Investimento nos portais, leads (contatos de interessados), vendas e fichas de financiamento.

-- Portal escrito de vários jeitos ('Web Motors', 'ICARROS', 'Insta') -> id do portal
CREATE OR REPLACE MACRO chave_portal(texto) AS
    CASE WHEN chave_texto(texto) LIKE 'insta%' THEN 'instagram' ELSE chave_texto(texto) END;

CREATE OR REPLACE TABLE limpo.investimento_portais AS
SELECT
    p.id_portal,
    strptime('01/' || i.mes, '%d/%m/%Y')::DATE AS mes,
    para_decimal(i.valor) AS valor
FROM bruto.investimento_portais AS i
LEFT JOIN limpo.portais AS p ON p.chave = chave_portal(i.portal);

-- Leads: etapa_num ordena o funil (0 = só o contato ... 4 = venda)
CREATE OR REPLACE TABLE limpo.leads AS
SELECT
    l.id_lead,
    para_data_hora(l.data_hora) AS data_hora_lead,
    p.id_portal,
    l.portal AS portal_bruto,
    nullif(l.codigo_veiculo, '') AS id_veiculo,
    l.id_vendedor,
    para_data_hora(l.data_hora_resposta) AS data_hora_primeira_resposta,
    l.etapa AS etapa_final,
    CASE l.etapa
        WHEN 'Lead' THEN 0
        WHEN 'Atendimento' THEN 1
        WHEN 'Visita' THEN 2
        WHEN 'Proposta' THEN 3
        WHEN 'Venda' THEN 4
    END AS etapa_num,
    para_data(l.data_visita) AS data_visita,
    para_data(l.data_proposta) AS data_proposta,
    para_decimal(l.valor_proposta) AS valor_proposta,
    nullif(l.motivo_perda, '') AS motivo_perda
FROM bruto.leads AS l
LEFT JOIN limpo.portais AS p ON p.chave = chave_portal(l.portal);

CREATE OR REPLACE TABLE limpo.vendas AS
SELECT
    id_venda,
    codigo_veiculo AS id_veiculo,
    nullif(id_lead, '') AS id_lead,
    id_vendedor,
    para_data(data_venda) AS data_venda,
    para_decimal(valor_venda) AS valor_venda,
    CASE
        WHEN chave_texto(forma_pagamento) LIKE 'financ%' THEN 'Financiado'
        WHEN chave_texto(forma_pagamento) LIKE '%vista%' THEN 'À vista'
    END AS forma_pagamento,
    forma_pagamento AS forma_pagamento_bruta,
    nullif(banco, '') AS banco_financiamento,
    para_decimal(valor_financiado) AS valor_financiado_cliente,
    para_decimal(retorno_banco) AS retorno_banco,
    nullif(codigo_veiculo_troca, '') AS id_veiculo_troca,
    para_decimal(valor_avaliacao_troca) AS valor_avaliacao_troca
FROM bruto.vendas;

CREATE OR REPLACE TABLE limpo.fichas_financiamento AS
SELECT
    id_ficha,
    id_lead,
    banco,
    para_data(data_envio) AS data_envio,
    status,
    para_decimal(valor_solicitado) AS valor_solicitado
FROM bruto.fichas_financiamento;
