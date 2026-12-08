"""Testes dos resumos e achados da Visão geral (src/diagnostico.py).

O que importa: cada número de um cartão é o mesmo que a página de detalhe mostra (mesma view),
e os textos seguem as regras do painel (base explícita, nada maior que o histórico).
`con` é o banco completo (conftest.py).
"""

from datetime import date

import pytest

import diagnostico as d
from conftest import valor
from formatacao import formatar_mes, formatar_moeda_curta, formatar_pct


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
    parados = valor(con, "SELECT parados FROM analise.resumo_estoque")
    investido = valor(con, "SELECT valor_investido_parados FROM analise.resumo_estoque")
    assert a.valor == formatar_moeda_curta(investido)
    assert a.texto.startswith(f"investidos em {parados} carros com mais de 90 dias")


def test_preparacao_sem_carro_igual_ao_resultado_do_periodo(con, achados):
    a = por_tema(achados, "Preparação sem carro")
    assert a.valor == formatar_moeda_curta(
        valor(con, "SELECT preparacao_sem_carro FROM analise.resultado_periodo")
    )
    qtd = valor(con, "SELECT lancamentos_sem_carro FROM analise.resultado_periodo")
    assert f"em {qtd} lançamentos" in a.texto


def test_portal_caro_igual_ao_funil(con, achados):
    a = por_tema(achados, "Portal caro")
    portal = a.tema.split(": ")[1]
    custo = valor(
        con, f"SELECT custo_por_venda FROM analise.funil_portais WHERE portal = '{portal}'"
    )
    assert a.valor == f"R$ {custo:,.0f} por venda".replace(",", ".")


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
    assert any(p.startswith("funil_portais") for p in tarefas)
    assert any(p.startswith("financiamento") for p in tarefas)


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
        "**Estoque hoje",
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
