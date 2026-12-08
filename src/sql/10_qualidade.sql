-- 10_qualidade.sql
-- Página Dados brutos: o que a limpeza encontrou e corrigiu, com um exemplo de antes x depois para
-- cada problema. Os exemplos são sempre a primeira ocorrência (a página mostra sempre as mesmas).

CREATE OR REPLACE VIEW analise.qualidade_dados AS
SELECT problema, quantidade FROM (
    SELECT 1 AS ordem, 'Placas com traço, espaço ou minúscula (padronizadas)' AS problema,
        count(*) FILTER (WHERE placa_bruta <> placa) AS quantidade
    FROM limpo.veiculos
    UNION ALL
    SELECT 2, 'Placas no padrão antigo (ABC-1234)',
        count(*) FILTER (WHERE regexp_full_match(placa, '[A-Z]{3}[0-9]{4}'))
    FROM limpo.veiculos
    UNION ALL
    SELECT 3, 'Placas fora de qualquer padrão (não reconhecidas)', count(*) FILTER (WHERE placa IS NULL)
    FROM limpo.veiculos
    UNION ALL
    SELECT 4, 'Modelos escritos diferente do nome padrão (reconhecidos)',
        count(*) FILTER (WHERE v.descricao_bruta <> m.descricao)
    FROM limpo.veiculos AS v LEFT JOIN limpo.modelos AS m USING (id_modelo)
    UNION ALL
    SELECT 5, 'Modelos não reconhecidos', count(*) FILTER (WHERE id_modelo IS NULL)
    FROM limpo.veiculos
    UNION ALL
    SELECT 6, 'Km com um zero a mais (corrigida)', count(*) FILTER (WHERE correcao_km = 'Zero a mais')
    FROM limpo.veiculos
    UNION ALL
    SELECT 7, 'Km com um dígito a menos (corrigida)',
        count(*) FILTER (WHERE correcao_km = 'Dígito a menos')
    FROM limpo.veiculos
    UNION ALL
    SELECT 8, 'Datas de entrada fora do formato dd/mm/aaaa (convertidas)',
        count(*) FILTER (WHERE NOT regexp_full_match(data_entrada_bruta, '\d{2}/\d{2}/\d{4}'))
    FROM limpo.veiculos
    UNION ALL
    SELECT 9, 'Datas que não foi possível ler',
        (SELECT count(*) FILTER (WHERE data_entrada IS NULL) FROM limpo.veiculos)
        + (SELECT count(*) FILTER (WHERE data_venda IS NULL) FROM limpo.vendas)
        + (SELECT count(*) FILTER (WHERE data IS NULL) FROM limpo.custos_preparacao)
        + (SELECT count(*) FILTER (WHERE data_hora_lead IS NULL) FROM limpo.leads)
    UNION ALL
    SELECT 10, 'Origem do carro escrita de outro jeito (padronizada)',
        count(*) FILTER (WHERE origem_bruta <> origem)
    FROM limpo.veiculos
    UNION ALL
    SELECT 11, 'Portal do lead escrito de outro jeito (padronizado)',
        count(*) FILTER (WHERE l.portal_bruto <> p.nome)
    FROM limpo.leads AS l LEFT JOIN limpo.portais AS p USING (id_portal)
    UNION ALL
    SELECT 12, 'Forma de pagamento escrita de outro jeito (padronizada)',
        count(*) FILTER (WHERE forma_pagamento_bruta <> forma_pagamento)
    FROM limpo.vendas
    UNION ALL
    SELECT 13, 'Custos de preparação sem carro identificado (placa em branco ou errada)',
        count(*) FILTER (WHERE id_veiculo IS NULL)
    FROM limpo.custos_preparacao
)
ORDER BY ordem;

-- Antes x depois: um exemplo de cada tipo de problema
CREATE OR REPLACE VIEW analise.exemplos_limpeza AS
SELECT * FROM (
    (SELECT 1 AS ordem, 'Placa' AS campo, placa_bruta AS como_veio, placa AS depois_da_limpeza
     FROM limpo.veiculos WHERE placa_bruta <> placa ORDER BY id_veiculo LIMIT 1)
    UNION ALL
    (SELECT 2, 'Modelo', v.descricao_bruta, m.descricao
     FROM limpo.veiculos AS v JOIN limpo.modelos AS m USING (id_modelo)
     WHERE lower(v.descricao_bruta) <> lower(m.descricao) ORDER BY v.id_veiculo LIMIT 1)
    UNION ALL
    (SELECT 3, 'Ano', ano_bruto, ano_fabricacao || '/' || ano_modelo
     FROM limpo.veiculos WHERE length(ano_bruto) = 5 ORDER BY id_veiculo LIMIT 1)
    UNION ALL
    (SELECT 4, 'Km (zero a mais)', km_bruta, km::VARCHAR
     FROM limpo.veiculos WHERE correcao_km = 'Zero a mais' ORDER BY id_veiculo LIMIT 1)
    UNION ALL
    (SELECT 5, 'Km (dígito a menos)', km_bruta, km::VARCHAR
     FROM limpo.veiculos WHERE correcao_km = 'Dígito a menos' ORDER BY id_veiculo LIMIT 1)
    UNION ALL
    (SELECT 6, 'Data', data_entrada_bruta, strftime(data_entrada, '%d/%m/%Y')
     FROM limpo.veiculos WHERE regexp_full_match(data_entrada_bruta, '\d{2}/\d{2}/\d{2}')
     ORDER BY id_veiculo LIMIT 1)
    UNION ALL
    (SELECT 7, 'Origem', origem_bruta, origem
     FROM limpo.veiculos WHERE origem_bruta <> origem ORDER BY id_veiculo LIMIT 1)
    UNION ALL
    (SELECT 8, 'Custo sem carro', coalesce(nullif(placa_bruta, ''), '(placa em branco)'),
        'não entra em nenhum carro'
     FROM limpo.custos_preparacao WHERE id_veiculo IS NULL ORDER BY id_custo LIMIT 1)
)
ORDER BY ordem;
