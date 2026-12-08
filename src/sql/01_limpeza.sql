-- 01_limpeza.sql
-- Funções de limpeza usadas pelos SQL seguintes e as tabelas de referência (cadastros que já vêm
-- limpos). Os textos brutos (schema `bruto`, tudo VARCHAR) viram tabelas tipadas no schema
-- `limpo`. Nenhuma linha é descartada: o que não dá para corrigir fica NULL e aparece no
-- relatório de qualidade (10_qualidade.sql).

CREATE SCHEMA IF NOT EXISTS limpo;
CREATE SCHEMA IF NOT EXISTS analise;

-- Macros são funções SQL reutilizáveis (parecido com um método estático utilitário em Java).

-- Datas chegam em 4 formatos. Escolhemos o formato pelo padrão do texto, em vez de "tentar
-- todos", porque '27/11/24' com '%d/%m/%Y' viraria o ano 24 d.C.
CREATE OR REPLACE MACRO para_data(texto) AS
    CASE
        WHEN regexp_full_match(texto, '\d{2}/\d{2}/\d{4}') THEN strptime(texto, '%d/%m/%Y')::DATE
        WHEN regexp_full_match(texto, '\d{4}-\d{2}-\d{2}') THEN strptime(texto, '%Y-%m-%d')::DATE
        WHEN regexp_full_match(texto, '\d{2}/\d{2}/\d{2}') THEN strptime(texto, '%d/%m/%y')::DATE
        WHEN regexp_full_match(texto, '\d{2}-\d{2}-\d{4}') THEN strptime(texto, '%d-%m-%Y')::DATE
    END;

-- Data e hora: '07/12/2026 14:35' (tela de leads) ou '2026-12-07 14:35:00' (outra exportação)
CREATE OR REPLACE MACRO para_data_hora(texto) AS
    CASE
        WHEN regexp_full_match(texto, '\d{2}/\d{2}/\d{4} \d{2}:\d{2}')
            THEN strptime(texto, '%d/%m/%Y %H:%M')
        WHEN regexp_full_match(texto, '\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}')
            THEN strptime(texto, '%Y-%m-%d %H:%M:%S')
    END;

-- 'R$ 1.234,56' ou '1234,56' -> 1234.56
CREATE OR REPLACE MACRO para_decimal(texto) AS
    TRY_CAST(
        replace(replace(trim(replace(texto, 'R$', '')), '.', ''), ',', '.')
        AS DECIMAL(12, 2)
    );

-- Placa sem traço, espaço nem minúscula: 'abc-1234' -> 'ABC1234'; 'ABC 1D23' -> 'ABC1D23'.
-- Aceita o padrão antigo (3 letras + 4 números) e o Mercosul (3 letras, número, letra,
-- 2 números). Qualquer outra coisa vira NULL.
CREATE OR REPLACE MACRO normalizar_placa(texto) AS
    CASE
        WHEN regexp_full_match(
            upper(regexp_replace(texto, '[^A-Za-z0-9]', '', 'g')), '[A-Z]{3}[0-9][A-Z0-9][0-9]{2}'
        )
        THEN upper(regexp_replace(texto, '[^A-Za-z0-9]', '', 'g'))
    END;

-- 'Web Motors ' -> 'webmotors': chave para comparar textos digitados de jeitos diferentes
CREATE OR REPLACE MACRO chave_texto(texto) AS
    regexp_replace(lower(strip_accents(trim(texto))), '[^a-z0-9]', '', 'g');

-- Palavras da descrição do modelo, sem marca, em ordem alfabética:
-- 'Hyundai Hb20 Comfort 1,0' e 'HB20 1.0 Comfort' viram a mesma chave '1.0 comfort hb20'.
CREATE OR REPLACE MACRO chave_modelo(texto, marcas) AS
    array_to_string(
        list_sort(
            list_filter(
                string_split_regex(trim(lower(strip_accents(replace(texto, ',', '.')))), '\s+'),
                lambda palavra: NOT list_contains(marcas, palavra)
            )
        ),
        ' '
    );

-- Preço de vitrine (termina em 900), para arredondar uma sugestão de preço: 74.312 -> 73.900
CREATE OR REPLACE MACRO preco_vitrine(valor) AS round(valor / 1000) * 1000 - 100;

-- Mesmo arredondamento, mas sempre para cima: um piso nunca pode ficar abaixo do valor
CREATE OR REPLACE MACRO preco_vitrine_acima(valor) AS ceil((valor + 100) / 1000) * 1000 - 100;

-- Tabelas de referência ------------------------------------------------------------------

CREATE OR REPLACE TABLE limpo.modelos AS
SELECT
    id_modelo,
    marca,
    modelo,
    motor,
    versao,
    categoria,
    cambio,
    combustivel,
    modelo || ' ' || motor || ' ' || versao AS descricao
FROM bruto.modelos;

CREATE OR REPLACE TABLE limpo.fipe AS
SELECT
    id_modelo,
    ano_modelo::INTEGER AS ano_modelo,
    mes_referencia::DATE AS mes_referencia,
    valor_fipe::DOUBLE::DECIMAL(12, 2) AS valor_fipe
FROM bruto.fipe;

CREATE OR REPLACE TABLE limpo.vendedores AS
SELECT
    id_vendedor,
    nome,
    data_admissao::DATE AS data_admissao,
    pct_comissao::DOUBLE AS pct_comissao
FROM bruto.vendedores;

CREATE OR REPLACE TABLE limpo.portais AS
SELECT id_portal, nome, tipo_cobranca, chave_texto(nome) AS chave
FROM bruto.portais;
