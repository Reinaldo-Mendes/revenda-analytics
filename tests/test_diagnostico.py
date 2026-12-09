"""Testes dos resumos e achados da Visão geral (src/diagnostico.py).

O que importa: cada número de um cartão é o mesmo que a página de detalhe mostra (mesma view),
e os textos seguem as regras do painel (base explícita, nada maior que o histórico).
`con` é o banco completo (conftest.py).
"""

from datetime import date

import pytest

import diagnostico as d
from conftest import valor
from formatacao import formatar_data, formatar_mes, formatar_moeda_curta, formatar_pct

NBSP = "\u00a0"  # espaço que não quebra (diagnostico.junto)


@pytest.fixture(scope="module")
def achados(con):
    return d.principais_achados(con)


def por_tema(achados, inicio: str) -> d.Achado:
    """O achado cujo tema começa com `inicio`."""
    return next(a for a in achados if a.tema.startswith(inicio))


def test_juntar_e_contar():
    assert d.juntar(["a"]) == "a"
    assert d.juntar(["a", "b", "c"]) == "a, b e c"
    assert d.contar(1, "carro", "carros") == "1 carro"
    assert d.contar(1234, "carro", "carros") == "1.234 carros"


def test_achados_ordenados_por_impacto_e_contexto_no_fim(achados):
    tipos = [a.tipo for a in achados]
    assert tipos.index("info") == len(tipos) - tipos.count("info")
    impactos = [a.impacto for a in achados if a.tipo != "info"]
    assert impactos == sorted(impactos, reverse=True)


def test_achados_esperados_nos_dados_de_demonstracao(achados):
    temas = {a.tema.split(":")[0] for a in achados}
    assert {
        "Carros parados",
        "Resposta lenta aos leads",
        "Modelos que não compensam",
        "Preparação sem carro",
        "Crédito aprovado não usado",
        "Portal caro",
    } <= temas


def test_achados_apontam_para_paginas_do_menu(achados):
    from componentes import PAGINAS

    assert {a.pagina for a in achados} <= set(PAGINAS)


def test_carros_parados_iguais_ao_estoque(con, achados):
    """Mesmo conceito, mesmo número: o cartão usa o resumo da página Estoque."""
    a = por_tema(achados, "Carros parados")
    r = con.execute(
        "SELECT parados, valor_investido_parados, prejuizo_parados, custo_dia_parados, "
        "perda_anual_parados, carros_decidir_destino FROM analise.resumo_estoque"
    ).fetchone()
    parados, investido, prejuizo, custo_dia, perda, com_prejuizo = r
    # perda anual = prejuízo dos que já dão prejuízo + custo do dia × 365
    assert float(perda) == pytest.approx(float(prejuizo) + float(custo_dia) * 365)
    prejuizo_carros = valor(
        con,
        "SELECT -sum(margem_projetada) FROM analise.estoque_atual "
        "WHERE parado AND margem_projetada < 0",
    )
    assert float(prejuizo) == pytest.approx(float(prejuizo_carros))
    assert a.valor == formatar_moeda_curta(perda) and a.impacto == pytest.approx(float(perda))
    assert (
        f"São {formatar_moeda_curta(investido)} investidos em {parados} carros"
        in a.texto.replace(NBSP, " ")
    )
    assert f"dos {com_prejuizo} carros que já dão prejuízo" in a.texto


def test_preparacao_sem_carro_igual_ao_resultado_do_periodo(con, achados):
    a = por_tema(achados, "Preparação sem carro")
    total = valor(con, "SELECT preparacao_sem_carro FROM analise.resultado_periodo")
    anos = d.periodo(con).anos
    assert a.valor == formatar_moeda_curta(float(total) / anos)
    qtd = valor(con, "SELECT lancamentos_sem_carro FROM analise.resultado_periodo")
    assert f"em {qtd} lançamentos" in a.texto


def test_portal_caro_igual_ao_funil(con, achados):
    a = por_tema(achados, "Portal caro")
    portal = a.tema.split(": ")[1]
    custo, investimento, vendas = con.execute(
        "SELECT custo_por_venda, investimento, vendas FROM analise.funil_portais "
        f"WHERE portal = '{portal}'"
    ).fetchone()
    assert f"R$ {custo:,.0f}".replace(",", ".") in a.texto.replace(NBSP, " ")
    outros = con.execute(
        "SELECT sum(investimento) / sum(vendas) FROM analise.funil_portais "
        f"WHERE investimento > 0 AND portal <> '{portal}'"
    ).fetchone()[0]
    economia = (float(investimento) - vendas * float(outros)) / d.periodo(con).anos
    assert a.valor == formatar_moeda_curta(economia)


def test_cartoes_de_impacto_mostram_o_valor_por_ano(achados):
    """Todo cartão com impacto mostra o impacto anual que o ordena, em R$."""
    for a in achados:
        if a.tipo != "info":
            assert a.valor == formatar_moeda_curta(a.impacto), a.tema
            assert a.texto.startswith("por ano"), a.tema


def test_financiadas_igual_ao_resumo_de_financiamento(con, achados):
    a = por_tema(achados, "Vendas financiadas")
    pct = valor(con, "SELECT pct_vendas_financiadas FROM analise.financiamento_resumo")
    assert a.valor == formatar_pct(pct, 0)


def test_percentuais_dos_achados_tem_base_explicita(achados):
    """Todo '%' no texto vem acompanhado de 'dos'/'do' (a base), nunca solto.

    Numa lista ('2,5%, 3,0% e 5,0% do valor de venda'), a base vem depois do último item.
    """
    import re

    for a in achados:
        for trecho in a.texto.split("%")[1:]:
            if re.match(r"(, | e )\d", trecho):  # meio de uma lista de percentuais
                continue
            assert trecho.lstrip().startswith(("do", "da", "e ", "dessa")), (a.tema, trecho[:30])


def test_textos_nao_citam_periodo_maior_que_o_historico(achados, verdade):
    inicio = formatar_mes(verdade.data_inicio)  # o primeiro mês do histórico, nunca antes
    for a in achados:
        if "desde" in a.texto:
            assert f"desde {inicio}" in a.texto


def test_tarefas_batem_com_as_views(con):
    tarefas = {t.pagina + t.icone: t.texto for t in d.tarefas_da_semana(con)}
    reduzir = valor(con, "SELECT carros_com_reducao_sugerida FROM analise.resumo_estoque")
    assert tarefas["estoque:material/sell:"].startswith(f"Baixar o preço de {reduzir} carros")
    # leads sem resposta e crédito aprovado: a lista da semana da página Vendedores
    sem_resposta = valor(
        con,
        "SELECT count(*) FROM analise.vendedores_pendencias WHERE pendencia = 'Lead sem resposta'",
    )
    credito = valor(con, "SELECT count(*) FROM analise.credito_aprovado_recente")
    assert tarefas["vendedores:material/mark_chat_unread:"].startswith(
        f"Responder {sem_resposta} leads"
    )
    assert tarefas["vendedores:material/call:"].startswith(f"Ligar para {credito} clientes")


def test_cartoes_apontam_para_paginas_que_existem(con):
    from componentes import PAGINAS

    for a in d.principais_achados(con):
        assert a.pagina in PAGINAS
        if a.outra_pagina:
            assert a.outra_pagina[0] in PAGINAS
    lento = next(a for a in d.principais_achados(con) if a.tema == "Resposta lenta aos leads")
    assert lento.outra_pagina == ("vendedores", "Ver cada vendedor")


def test_resumo_geral_dentro_do_total(con):
    """Padrão: últimos 12 meses contra os 12 anteriores, ambos dentro do histórico."""
    g = d.resumo_geral(con)
    assert g["vendas"] == valor(con, "SELECT count(*) FROM analise.margem_carros")
    total = valor(con, "SELECT count(*) FROM analise.margem_carros_historico")
    assert g["vendas_anterior"] > 0 and g["vendas"] + g["vendas_anterior"] <= total
    assert g["texto_periodo"] == "nos últimos 12 meses"
    assert g["texto_anterior"] == "nos 12 meses anteriores"
    assert g["carros"] == valor(con, "SELECT count(*) FROM analise.estoque_atual")
    assert g["parados"] == valor(con, "SELECT parados FROM analise.resumo_estoque")


def test_textos_do_resumo(con, achados):
    textos = d.textos_resumo(d.resumo_geral(con), achados)
    assert [t.split(":**")[0] for t in textos] == [
        "**Vendas",
        "**Como vendem",
        "**O que vende",
        f"**Estoque em {formatar_data(d.periodo(con).referencia)}",
        "**Onde agir primeiro",
    ]
    assert "dos carros vendidos" in textos[1]  # percentual com a base
    assert "dos carros vendidos" in textos[2]


def test_resumo_meses_compara_com_o_mesmo_mes_do_ano_anterior(con):
    m = d.resumo_meses(con)
    atual, comparacao = m["atual"]["mes"], m["comparacao"]["mes"]
    assert comparacao == date(atual.year - 1, atual.month, 1)
    assert len(m["historico"]) == 12 and m["historico"][-1]["mes"] == atual
    # o mês atual (incompleto) nunca entra
    assert atual < valor(
        con, "SELECT date_trunc('month', data_referencia)::DATE FROM analise.referencia"
    )


def test_resumo_o_que_vende_usa_os_numeros_da_pagina_marcas_e_modelos(con):
    """Um conceito, um número: modelos e marcas do resumo = linhas das views da página."""
    from diagnostico import resumo_geral

    geral = resumo_geral(con)
    assert (
        geral["modelos"]
        == con.execute("SELECT count(*) FROM analise.vendas_por_modelo").fetchone()[0]
    )
    assert (
        geral["marcas"]
        == con.execute("SELECT count(*) FROM analise.vendas_por_marca").fetchone()[0]
    )
    assert len(geral["mais_vendidos"]) == 3


def test_modelos_ate_metade():
    assert d.modelos_ate_metade([10, 5, 5]) == 1  # 10 de 20 já é metade
    assert d.modelos_ate_metade([5, 4, 3, 2]) == 2
    assert d.modelos_ate_metade([1]) == 1


def test_o_que_mais_vende_igual_a_pagina_marcas_e_modelos(con, achados):
    """Um conceito, um número: o cartão usa as views da página Marcas e modelos."""
    a = por_tema(achados, "O que mais vende")
    marca, vendas = con.execute(
        "SELECT marca, vendas FROM analise.vendas_por_marca LIMIT 1"
    ).fetchone()
    assert a.valor == marca and a.texto.startswith(f"vendeu {vendas} carros")
    assert a.tipo == "info" and a.pagina == "marcas_modelos"
    melhor = valor(
        con, "SELECT nome FROM analise.vendas_por_modelo ORDER BY margem_real DESC LIMIT 1"
    )
    assert f"foi o {melhor} (" in a.texto
    modelos = valor(con, "SELECT count(*) FROM analise.vendas_por_modelo")
    assert f" dos {modelos} modelos;" in a.texto


def test_cartoes_de_modelos_seguem_a_classificacao_da_compra(con, achados):
    """'Melhor compra' = a barra Comprar mais alta; 'Não compensam' = os modelos Evitar."""
    melhor = valor(
        con,
        "SELECT descricao FROM analise.compra_por_modelo WHERE recomendacao = 'Comprar' "
        "ORDER BY lucro_por_dia DESC LIMIT 1",
    )
    assert por_tema(achados, "Melhor compra").valor == melhor
    evitar = con.execute(
        "SELECT descricao FROM analise.compra_por_modelo WHERE recomendacao = 'Evitar'"
    ).fetchall()
    texto = por_tema(achados, "Modelos que não compensam").texto
    assert all(nome in texto for (nome,) in evitar)


def test_resposta_lenta_compara_dentro_de_cada_portal(con, achados):
    """Potencial = metade de Σ (leads lentos × diferença de conversão) de cada portal."""
    a = por_tema(achados, "Resposta lenta aos leads")
    assert a.tipo == "estimativa"
    portais = con.execute("SELECT * FROM analise.conversao_resposta_por_portal").fetchdf()
    soma = (portais.leads_lentos * (portais.conversao_rapidos - portais.conversao_lentos)).sum()
    margem = valor(
        con, "SELECT avg(margem_real) FROM analise.margem_carros WHERE id_lead IS NOT NULL"
    )
    esperado = 0.5 * soma / d.periodo(con).anos * float(margem)
    assert a.impacto == pytest.approx(esperado)
    assert "se metade da diferença de conversão vier da demora na resposta" in a.texto
    assert por_tema(achados, "Modelos que não compensam").tipo == "estimativa"
