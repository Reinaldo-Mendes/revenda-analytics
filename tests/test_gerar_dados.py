"""Testes do gerador: os dados fictícios seguem as regras do CLAUDE.md e têm achados.

A fixture `verdade` (conftest.py) é a simulação limpa com a semente padrão; `con` é o banco
montado a partir dos CSVs sujos.
"""

import re
import unicodedata
from datetime import date

import pandas as pd
import pytest

from conftest import valor
from gerar_dados import (
    CATALOGO,
    POR_ID,
    aplicar_sujeira,
    simular_dados,
    subtrair_meses,
    variar_descricao,
)
from pipeline import TABELAS_BRUTAS

# --------------------------------------------------------------------------------------
# Funções de apoio
# --------------------------------------------------------------------------------------


def vendas_por_mes(verdade) -> pd.Series:
    """Vendas de cada mês completo do histórico (começa no dia 1º; só o último é parcial)."""
    meses = pd.to_datetime(verdade.tabelas["vendas"].data_venda).dt.to_period("M")
    return meses.value_counts().sort_index().iloc[:-1]


def estoque_no_fim(verdade) -> pd.DataFrame:
    """Carros em estoque no último dia, com a idade em dias."""
    v = verdade.tabelas["veiculos"]
    estoque = v[v.data_venda.isna()].copy()
    estoque["idade"] = [(verdade.data_fim - d).days for d in estoque.data_entrada]
    return estoque


def dias_ate_vender(verdade) -> pd.DataFrame:
    """Carros vendidos, com os dias entre a entrada e a venda."""
    v = verdade.tabelas["veiculos"]
    vendidos = v[v.data_venda.notna()].copy()
    vendidos["dias"] = [
        (s - e).days for s, e in zip(vendidos.data_venda, vendidos.data_entrada, strict=True)
    ]
    return vendidos


def leads_no_historico(verdade) -> pd.DataFrame:
    """Leads a partir do primeiro dia do histórico, com o tempo de resposta em minutos."""
    ld = verdade.tabelas["leads"]
    ld = ld[ld.data_hora_lead.dt.date >= verdade.data_inicio].copy()
    ld["resposta_min"] = (
        ld.data_hora_primeira_resposta - ld.data_hora_lead
    ).dt.total_seconds() / 60
    return ld


def tokens_descricao(texto: str) -> tuple[str, ...]:
    """Palavras da descrição sem marca, maiúsculas ou vírgula decimal (como a limpeza fará)."""
    texto = unicodedata.normalize("NFKD", texto.lower().replace(",", "."))
    marcas = {m.marca.lower() for m in CATALOGO}
    return tuple(sorted(p for p in texto.split() if p not in marcas))


# --------------------------------------------------------------------------------------
# Regras gerais
# --------------------------------------------------------------------------------------


def test_reprodutivel_com_a_mesma_semente(verdade):
    outra = simular_dados()
    for nome, tabela in verdade.tabelas.items():
        pd.testing.assert_frame_equal(tabela, outra.tabelas[nome], obj=nome)


def test_periodo_de_5_anos_a_partir_do_dia_1(verdade):
    assert verdade.data_inicio == subtrair_meses(verdade.data_fim, 60).replace(day=1)
    datas = pd.to_datetime(verdade.tabelas["vendas"].data_venda)
    assert datas.min().date() >= verdade.data_inicio
    assert datas.max().date() <= verdade.data_fim


def test_estoque_entre_40_e_70_carros(verdade):
    v = verdade.tabelas["veiculos"]
    entrada = pd.to_datetime(v.data_entrada)
    saida = pd.to_datetime(v.data_venda)
    dias = pd.date_range(verdade.data_inicio, verdade.data_fim)
    estoque = pd.Series([((entrada <= d) & (saida.isna() | (saida > d))).sum() for d in dias])
    assert estoque.between(40, 70).mean() >= 0.98
    assert estoque.between(35, 75).all()


def test_vendas_por_mes_na_faixa(verdade):
    """15 a 30 por mês na média e na grande maioria dos meses.

    Janeiro e fevereiro, mais fracos pela sazonalidade, podem ficar um pouco abaixo de 15. Em 60
    meses, alguns meses fortes (estoque reforçado antes de março, julho e dezembro) passam de 30:
    variação normal para uma loja que vende uns 25 carros por mês.
    """
    por_mes = vendas_por_mes(verdade)
    assert 15 <= por_mes.mean() <= 30
    assert por_mes.between(15, 30).mean() >= 0.80
    assert por_mes.between(10, 40).all()
    fora = por_mes[~por_mes.between(15, 30)]
    assert all(m.month in (1, 2) for m in fora.index[fora < 15])


def test_sazonalidade(verdade):
    media = vendas_por_mes(verdade).groupby(lambda m: m.month).mean()
    picos, fracos = media[[3, 7, 12]], media[[1, 2]]
    resto = media.drop([1, 2, 3, 7, 12]).mean()
    assert picos.min() > resto > fracos.max()


def test_tres_vendedores(verdade):
    assert len(verdade.tabelas["vendedores"]) == 3
    assert set(verdade.tabelas["vendas"].id_vendedor) == {"V1", "V2", "V3"}


def test_anos_e_km_coerentes(verdade):
    v = verdade.tabelas["veiculos"]
    assert v.ano_modelo.between(2012, 2024).all()
    assert (v.ano_modelo - v.ano_fabricacao).isin([0, 1]).all()
    idade = [
        max(0.25, (e - date(a, 7, 1)).days / 365.25)
        for e, a in zip(v.data_entrada, v.ano_fabricacao, strict=True)
    ]
    km_por_ano = v.km / idade
    assert km_por_ano.between(3_000, 35_000).all()


def test_giro_por_perfil(verdade):
    """Populares e SUVs vendem em 15 a 35 dias; médios e caros, em 60 a 120 (medianas)."""
    medianas = dias_ate_vender(verdade).groupby("grupo_giro").dias.median()
    assert 15 <= medianas["rapido"] <= 35
    assert 60 <= medianas["lento"] <= 120
    assert medianas["rapido"] < medianas["medio"] < medianas["lento"]


def test_todas_as_origens(verdade):
    origens = set(verdade.tabelas["veiculos"].origem)
    assert origens == {"Compra direta", "Troca na venda", "Leilão", "Consignação"}


def test_consignacao_sem_valor_de_compra_nem_plano(verdade):
    v = verdade.tabelas["veiculos"]
    consignados = v[v.origem == "Consignação"]
    assert consignados.valor_compra.isna().all()
    assert consignados.valor_repasse_consignacao.notna().all()
    assert not consignados.id_veiculo.isin(verdade.tabelas["plano_estoque"].id_veiculo).any()
    proprios = v[v.origem != "Consignação"]
    assert proprios.valor_compra.notna().all()


def test_integridade_das_ligacoes(verdade):
    t = verdade.tabelas
    ids = set(t["veiculos"].id_veiculo)
    assert set(t["vendas"].id_veiculo) <= ids
    assert set(t["vendas"].id_veiculo_troca.dropna()) <= ids
    assert set(t["vendas"].id_lead.dropna()) <= set(t["leads"].id_lead)
    assert set(t["leads"].id_veiculo.dropna()) <= ids
    assert set(t["custos_preparacao"].id_veiculo) <= ids
    assert set(t["historico_precos"].id_veiculo) <= ids
    assert set(t["plano_estoque"].id_veiculo) <= ids
    assert set(t["fichas_financiamento"].id_lead) <= set(t["leads"].id_lead)
    assert set(t["veiculos"].id_modelo) <= set(t["modelos"].id_modelo)
    assert t["vendas"].id_veiculo.is_unique


def test_cada_carro_vendido_tem_uma_venda(verdade):
    v = verdade.tabelas["veiculos"]
    vendidos = set(v[v.data_venda.notna()].id_veiculo)
    assert vendidos == set(verdade.tabelas["vendas"].id_veiculo)


def test_lead_de_venda_esta_na_etapa_venda(verdade):
    t = verdade.tabelas
    etapas = t["leads"].set_index("id_lead").etapa_final
    assert (etapas[t["vendas"].id_lead.dropna()] == "Venda").all()
    assert (etapas == "Venda").sum() == t["vendas"].id_lead.notna().sum()


def test_fipe_cobre_entrada_e_venda_de_todos_os_carros(verdade):
    t = verdade.tabelas
    chaves = set(
        zip(t["fipe"].id_modelo, t["fipe"].ano_modelo, t["fipe"].mes_referencia, strict=True)
    )
    v = t["veiculos"]
    colunas = zip(v.id_modelo, v.ano_modelo, v.data_entrada, v.data_venda, strict=True)
    for modelo, ano, entrada, venda in colunas:
        assert (modelo, ano, entrada.replace(day=1)) in chaves
        if pd.notna(venda):
            assert (modelo, ano, venda.replace(day=1)) in chaves


def test_preco_anunciado_termina_em_900_e_reducoes_so_descem(verdade):
    h = verdade.tabelas["historico_precos"]
    assert (h.preco_anunciado % 1000 == 900).all()
    assert (h.groupby("id_veiculo").preco_anunciado.diff().dropna() < 0).all()


def test_plano_quitado_na_venda(verdade):
    t = verdade.tabelas
    plano = t["plano_estoque"].merge(t["veiculos"][["id_veiculo", "data_venda"]], on="id_veiculo")
    vendidos = plano[plano.data_venda.notna()]
    assert (vendidos.data_quitacao == vendidos.data_venda).all()
    assert plano[plano.data_venda.isna()].data_quitacao.isna().all()


# --------------------------------------------------------------------------------------
# Achados que o diagnóstico precisa encontrar
# --------------------------------------------------------------------------------------


def test_achado_carros_com_mais_de_90_dias(verdade):
    estoque = estoque_no_fim(verdade)
    assert 6 <= (estoque.idade > 90).sum() <= 20
    assert (estoque.idade < 730).all()  # ninguém mais velho que o histórico


def test_achado_compras_fora_do_perfil(verdade):
    vendidos = dias_ate_vender(verdade)
    fora = vendidos[vendidos.fora_do_perfil].dias.median()
    normais = vendidos[~vendidos.fora_do_perfil].dias.median()
    assert fora >= 2 * normais
    assert vendidos.fora_do_perfil.sum() >= 20


def test_achado_portal_caro_que_vende_pouco(verdade):
    t = verdade.tabelas
    investimento = t["investimento_portais"].groupby("id_portal").valor.sum()
    portal_da_venda = t["vendas"].merge(t["leads"][["id_lead", "id_portal"]], on="id_lead")
    vendas = portal_da_venda.id_portal.value_counts()
    custo_por_venda = investimento / vendas
    assert custo_por_venda.idxmax() == "P3"  # iCarros
    assert custo_por_venda["P3"] >= 4 * custo_por_venda.drop("P3").max()


def test_achado_vendedor_que_demora_a_responder(verdade):
    ld = leads_no_historico(verdade)
    mediana = ld.groupby("id_vendedor").resposta_min.median()
    conversao = ld.groupby("id_vendedor").etapa_final.apply(lambda e: (e == "Venda").mean())
    assert mediana["V3"] >= 10 * mediana.drop("V3").max()
    assert conversao.idxmin() == "V3"


def test_achado_oportunidades_de_financiamento_perdidas(verdade):
    t = verdade.tabelas
    aprovadas = set(t["fichas_financiamento"].query("status == 'Aprovada'").id_lead)
    vendas_a_vista = t["vendas"][t["vendas"].forma_pagamento == "À vista"]
    assert vendas_a_vista.id_lead.isin(aprovadas).sum() >= 10


def test_parte_das_vendas_e_financiada_com_retorno(verdade):
    vd = verdade.tabelas["vendas"]
    financiadas = vd[vd.forma_pagamento == "Financiado"]
    assert 0.35 <= len(financiadas) / len(vd) <= 0.65
    assert (financiadas.retorno_banco > 0).all()
    assert vd[vd.forma_pagamento == "À vista"].retorno_banco.isna().all()


# --------------------------------------------------------------------------------------
# Sujeira dos CSVs
# --------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def sujos(verdade):
    """As tabelas no formato que sai do sistema da loja."""
    return aplicar_sujeira(verdade)


def test_csvs_tem_as_tabelas_do_pipeline(sujos):
    assert set(sujos) == set(TABELAS_BRUTAS)


def test_placas_nos_dois_padroes(sujos):
    placas = sujos["veiculos"].placa.str.upper().str.replace(r"[^A-Z0-9]", "", regex=True)
    antigas = placas.str.fullmatch(r"[A-Z]{3}\d{4}")
    mercosul = placas.str.fullmatch(r"[A-Z]{3}\d[A-Z]\d{2}")
    assert (antigas | mercosul).all()
    assert antigas.sum() >= 50 and mercosul.sum() >= 50
    assert sujos["veiculos"].placa.str.contains("-").any()


def test_grafias_diferentes_do_mesmo_modelo(verdade, sujos):
    hb20 = sujos["veiculos"].descricao[verdade.tabelas["veiculos"].id_modelo == "HB20-COMFORT"]
    assert hb20.nunique() >= 4


def test_toda_grafia_e_reconhecivel_pelas_palavras():
    """A limpeza vai comparar as palavras da descrição: toda variação precisa bater."""
    import numpy as np

    rng = np.random.default_rng(0)
    padrao = {tokens_descricao(m.descricao): m.id_modelo for m in CATALOGO}
    assert len(padrao) == len(CATALOGO)  # nenhum par de modelos com as mesmas palavras
    for modelo in CATALOGO:
        for _ in range(50):
            assert padrao[tokens_descricao(variar_descricao(modelo, rng))] == modelo.id_modelo


def test_km_digitada_errada_em_poucos_carros(verdade, sujos):
    km = sujos["veiculos"].km.str.replace(".", "", regex=False).astype(int)
    erradas = km != verdade.tabelas["veiculos"].km
    assert 0.01 <= erradas.mean() <= 0.06


def test_datas_em_formatos_mistos(sujos):
    datas = sujos["veiculos"].data_entrada
    formatos = {
        r"\d{2}/\d{2}/\d{4}",
        r"\d{4}-\d{2}-\d{2}",
        r"\d{2}/\d{2}/\d{2}",
        r"\d{2}-\d{2}-\d{4}",
    }
    for formato in formatos:
        assert datas.str.fullmatch(formato).any(), formato


def test_custos_sem_veiculo_vinculado(verdade, sujos):
    placas = set(verdade.tabelas["veiculos"].placa)
    lancadas = (
        sujos["custos_preparacao"].placa.str.upper().str.replace(r"[^A-Z0-9]", "", regex=True)
    )
    sem_vinculo = ~lancadas.isin(placas)
    assert (sem_vinculo == verdade.tabelas["custos_preparacao"].sem_vinculo).all()
    assert 0.02 <= sem_vinculo.mean() <= 0.07


def test_valores_em_dois_formatos(sujos):
    valores = sujos["vendas"].valor_venda
    assert valores.str.startswith("R$").any()
    assert valores.str.fullmatch(r"\d+,\d{2}").any()


# --------------------------------------------------------------------------------------
# CSVs no pipeline
# --------------------------------------------------------------------------------------


def test_pipeline_carrega_todas_as_linhas(con, sujos):
    for nome, tabela in sujos.items():
        assert valor(con, f"SELECT count(*) FROM bruto.{nome}") == len(tabela), nome


def test_nenhum_dado_pessoal_nos_csvs(sujos):
    """Os CSVs não têm nome, CPF, telefone nem e-mail de cliente."""
    proibidas = re.compile(r"cpf|telefone|celular|e-?mail|cliente", re.IGNORECASE)
    for nome, tabela in sujos.items():
        assert not [c for c in tabela.columns if proibidas.search(c)], nome


def test_modelos_do_catalogo_conferem(verdade):
    modelos = verdade.tabelas["modelos"].set_index("id_modelo")
    for id_modelo, linha in modelos.iterrows():
        assert POR_ID[id_modelo].categoria == linha.categoria
