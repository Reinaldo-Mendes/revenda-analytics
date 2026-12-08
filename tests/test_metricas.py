"""Testes do SQL de limpeza e das métricas (src/sql/02 a 10).

Duas famílias de teste:
- limpeza x gabarito: o que sai do SQL tem que bater com os dados limpos do gerador (`verdade`);
- conciliação: todo número exibido é conferível, então cada recorte soma o total geral e o
  mesmo conceito ("carros parados", "vendas") dá o mesmo valor em todas as views.

`con` é o banco montado a partir dos CSVs sujos (conftest.py).
"""

from datetime import date

import pandas as pd
import pytest

from conftest import valor

CENTAVO = 0.01


def tabela(con, sql: str) -> pd.DataFrame:
    """Executa uma consulta e devolve um DataFrame (como um ResultSet já mapeado em objetos)."""
    return con.execute(sql).df()


def total_vendas(con) -> int:
    """Quantidade de carros vendidos no período: a referência para todos os recortes."""
    return valor(con, "SELECT count(*) FROM analise.margem_carros")


# --- Limpeza x gabarito ---------------------------------------------------------------------


@pytest.fixture(scope="module")
def veiculos(con, verdade):
    """Veículos limpos pelo SQL lado a lado com o gabarito, por id_veiculo."""
    limpo = tabela(con, "SELECT * FROM limpo.veiculos")
    return limpo.merge(verdade.tabelas["veiculos"], on="id_veiculo", suffixes=("", "_gabarito"))


def test_nenhum_veiculo_perdido(con, verdade):
    assert valor(con, "SELECT count(*) FROM limpo.veiculos") == len(verdade.tabelas["veiculos"])


@pytest.mark.parametrize(
    "coluna", ["placa", "id_modelo", "ano_fabricacao", "ano_modelo", "km", "origem"]
)
def test_veiculos_limpos_iguais_ao_gabarito(veiculos, coluna):
    diferentes = veiculos[veiculos[coluna] != veiculos[f"{coluna}_gabarito"]]
    assert diferentes.empty, diferentes[["id_veiculo", coluna, f"{coluna}_gabarito"]].head()


def test_data_de_entrada_igual_ao_gabarito(veiculos):
    limpa = pd.to_datetime(veiculos.data_entrada).dt.date
    assert (limpa == veiculos.data_entrada_gabarito).all()


def test_valor_de_compra_igual_ao_gabarito(veiculos):
    for coluna in ("valor_compra", "valor_repasse_consignacao"):
        limpo = veiculos[coluna].astype(float).fillna(0)
        gabarito = veiculos[f"{coluna}_gabarito"].astype(float).fillna(0)
        assert (limpo - gabarito).abs().max() < CENTAVO


def test_vendas_limpas_iguais_ao_gabarito(con, verdade):
    limpo = tabela(
        con, "SELECT id_venda, valor_venda, forma_pagamento, retorno_banco FROM limpo.vendas"
    )
    junto = limpo.merge(verdade.tabelas["vendas"], on="id_venda", suffixes=("", "_gabarito"))
    assert len(junto) == len(verdade.tabelas["vendas"])
    assert (junto.forma_pagamento == junto.forma_pagamento_gabarito).all()
    for coluna in ("valor_venda", "retorno_banco"):
        diferenca = junto[coluna].astype(float).fillna(0) - junto[f"{coluna}_gabarito"].fillna(0)
        assert diferenca.abs().max() < CENTAVO


def test_custos_vinculados_ao_carro_certo(con, verdade):
    """Custo com placa errada fica sem carro; nunca é vinculado ao carro de outro."""
    limpo = tabela(con, "SELECT id_custo, id_veiculo, valor FROM limpo.custos_preparacao")
    junto = limpo.merge(verdade.tabelas["custos_preparacao"], on="id_custo", suffixes=("", "_gab"))
    assert len(junto) == len(verdade.tabelas["custos_preparacao"])
    vinculados = junto[junto.id_veiculo.notna()]
    assert (vinculados.id_veiculo == vinculados.id_veiculo_gab).all()
    # os sem vínculo no gabarito nunca ganham um carro na limpeza
    assert junto[junto.sem_vinculo].id_veiculo.isna().all()
    assert abs(junto.valor.astype(float).sum() - junto.valor_gab.sum()) < CENTAVO


# --- Definições únicas ----------------------------------------------------------------------


def test_juros_do_plano_seguem_a_definicao(con):
    """Juros = valor financiado × taxa mensal × dias financiados / 30."""
    diferenca = valor(
        con,
        """
        SELECT max(abs(juros_plano
            - coalesce(valor_financiado_plano * taxa_plano * dias_financiados / 30, 0)))
        FROM analise.carros
        """,
    )
    assert diferenca <= CENTAVO


def test_margem_real_segue_a_definicao(con):
    """Venda − aquisição − preparação + retorno do banco − juros − comissão."""
    diferenca = valor(
        con,
        """
        SELECT max(abs(margem_real - (valor_venda - custo_aquisicao - preparacao
            + retorno_banco - juros_plano - comissao)))
        FROM analise.margem_carros
        """,
    )
    assert diferenca == 0


@pytest.mark.parametrize(
    "coluna",
    [
        "valor_venda",
        "custo_aquisicao",
        "preparacao",
        "retorno_banco",
        "juros_plano",
        "comissao",
        "margem_bruta",
        "margem_real",
        "pct_margem_real",
    ],
)
def test_nenhum_carro_vendido_sem_valor(con, coluna):
    """NULL some em silêncio nas somas: todo carro vendido precisa ter cada parcela da margem."""
    assert valor(con, f"SELECT count(*) - count({coluna}) FROM analise.margem_carros") == 0


def test_percentual_de_margem_sobre_o_valor_de_venda(con):
    diferenca = valor(
        con,
        "SELECT max(abs(pct_margem_real - margem_real / valor_venda)) FROM analise.margem_carros",
    )
    assert diferenca < 1e-9


def test_consignacao_desconta_o_repasse_ao_dono(con):
    diferenca = valor(
        con,
        """
        SELECT max(abs(custo_aquisicao - valor_repasse_consignacao))
        FROM analise.carros WHERE origem = 'Consignação'
        """,
    )
    assert diferenca == 0


# --- Conciliação: as partes somam o total ---------------------------------------------------


@pytest.mark.parametrize("view", ["margem_por_modelo", "margem_por_origem", "margem_por_vendedor"])
def test_recortes_de_margem_somam_o_total(con, view):
    recorte = valor(con, f"SELECT sum(margem_real) FROM analise.{view}")
    assert recorte == valor(con, "SELECT sum(margem_real) FROM analise.margem_carros")
    assert valor(con, f"SELECT sum(vendas) FROM analise.{view}") == total_vendas(con)


@pytest.mark.parametrize(
    "view",
    [
        "vendas_por_origem_lead",
        "compra_por_modelo",
        "compra_por_faixa_preco",
        "compra_por_idade",
        "financiamento_vendedores",
    ],
)
def test_recortes_de_vendas_somam_o_total(con, view):
    assert valor(con, f"SELECT sum(vendas) FROM analise.{view}") == total_vendas(con)
    assert valor(con, "SELECT vendas FROM analise.financiamento_resumo") == total_vendas(con)


def test_cascata_fecha_em_cada_subtotal(con):
    """Cada linha de total é a soma do total anterior com os passos entre eles."""
    cascata = tabela(con, "SELECT * FROM analise.cascata_margem ORDER BY ordem")
    acumulado = None
    for linha in cascata.itertuples():
        if linha.total:
            if acumulado is not None:
                assert linha.valor == pytest.approx(acumulado, abs=CENTAVO), linha.etapa
            acumulado = linha.valor
        else:
            acumulado += linha.valor
    margem = valor(con, "SELECT sum(margem_real) FROM analise.margem_carros")
    assert cascata.valor.iloc[-1] == pytest.approx(float(margem), abs=CENTAVO)


def test_resultado_do_periodo_desconta_a_preparacao_sem_carro(con):
    # fetchone mantém o Decimal do DuckDB (uma linha de DataFrame com tipos mistos vira float)
    vendidos, margem, lancamentos, sem_carro, resultado = con.execute(
        """
        SELECT carros_vendidos, margem_real_carros, lancamentos_sem_carro,
            preparacao_sem_carro, resultado
        FROM analise.resultado_periodo
        """
    ).fetchone()
    assert resultado == margem - sem_carro
    assert margem == valor(con, "SELECT sum(margem_real) FROM analise.margem_carros")
    assert vendidos == total_vendas(con)
    assert lancamentos > 0  # a sujeira precisa gerar o achado


def test_faixas_de_estoque_somam_o_estoque(con):
    resumo = tabela(con, "SELECT * FROM analise.resumo_estoque").iloc[0]
    faixas = tabela(con, "SELECT * FROM analise.estoque_faixas")
    assert faixas.carros.sum() == resumo.carros
    assert resumo.carros == valor(con, "SELECT count(*) FROM analise.estoque_atual")
    assert resumo.custo_dia_juros == pytest.approx(faixas.custo_dia_juros.sum())
    assert resumo.custo_dia_oportunidade == pytest.approx(faixas.custo_dia_oportunidade.sum())


def test_carros_parados_tem_uma_so_definicao(con):
    """Parados = faixa 90+ = mais de 90 dias, igual no resumo, nas faixas e na compra."""
    resumo = valor(con, "SELECT parados FROM analise.resumo_estoque")
    assert resumo == valor(
        con, "SELECT carros FROM analise.estoque_faixas WHERE faixa_idade = '90+'"
    )
    assert resumo == valor(con, "SELECT count(*) FROM analise.estoque_atual WHERE idade > 90")
    assert resumo == valor(con, "SELECT sum(parados) FROM analise.compra_por_modelo")
    assert resumo > 0  # o diagnóstico precisa ter achados


def test_funil_so_diminui(con):
    leads = tabela(con, "SELECT leads FROM analise.funil_etapas ORDER BY ordem").leads
    assert leads.is_monotonic_decreasing


@pytest.mark.parametrize("view", ["funil_portais", "funil_vendedores"])
def test_funil_por_portal_e_vendedor_soma_o_total(con, view):
    total = valor(con, "SELECT count(*) FROM analise.leads")
    assert valor(con, f"SELECT sum(leads) FROM analise.{view}") == total
    assert valor(con, "SELECT leads FROM analise.funil_etapas WHERE ordem = 0") == total


def test_tempo_de_resposta_soma_os_leads_de_cada_vendedor(con):
    por_faixa = tabela(
        con, "SELECT id_vendedor, sum(leads) AS leads FROM analise.tempo_resposta GROUP BY 1"
    )
    por_vendedor = tabela(con, "SELECT id_vendedor, leads FROM analise.funil_vendedores")
    junto = por_faixa.merge(por_vendedor, on="id_vendedor", suffixes=("_faixa", ""))
    assert (junto.leads_faixa == junto.leads).all()


def test_financiamento_por_banco_soma_o_resumo(con):
    resumo = tabela(con, "SELECT * FROM analise.financiamento_resumo").iloc[0]
    bancos = tabela(con, "SELECT * FROM analise.financiamento_bancos")
    assert bancos.vendas_financiadas.sum() == resumo.vendas_financiadas
    assert bancos.retorno.sum() == resumo.retorno
    assert resumo.retorno == valor(con, "SELECT sum(retorno_banco) FROM analise.margem_carros")


# --- Nada maior que o histórico -------------------------------------------------------------


def test_referencia_de_24_meses(con, verdade):
    ref = tabela(con, "SELECT * FROM analise.referencia").iloc[0]
    assert ref.data_referencia == pd.Timestamp(verdade.data_fim)
    assert ref.data_inicio == pd.Timestamp(verdade.data_inicio)


def test_nenhum_numero_de_dias_maior_que_o_historico(con):
    dias = valor(con, "SELECT dias_historico FROM analise.referencia")
    assert valor(con, "SELECT max(idade) FROM analise.estoque_atual") <= dias
    assert valor(con, "SELECT max(dias_em_estoque) FROM analise.margem_carros") <= dias


def test_vendas_dentro_do_historico(con, verdade):
    primeira, ultima = con.execute(
        "SELECT min(data_venda), max(data_venda) FROM analise.margem_carros"
    ).fetchone()
    assert verdade.data_inicio <= primeira and ultima <= verdade.data_fim
    assert isinstance(primeira, date)


# --- Período escolhido (analise.periodo) -----------------------------------------------------
# Cada cursor é uma sessão nova do DuckDB: o SET VARIABLE de um teste não vaza para os outros.


def com_periodo(con, inicio: date | None, fim: date | None = None):
    """Cursor com o período informado às views, como o painel faz."""
    cursor = con.cursor()
    if inicio:
        cursor.execute(f"SET VARIABLE periodo_inicio = DATE '{inicio}'")
    if fim:
        cursor.execute(f"SET VARIABLE periodo_fim = DATE '{fim}'")
    return cursor


def test_periodo_padrao_e_os_ultimos_12_meses(con, verdade):
    inicio, fim, dias = con.execute("SELECT * FROM analise.periodo").fetchone()
    assert fim == verdade.data_fim
    assert inicio == date(fim.year - 1, fim.month, fim.day + 1)
    assert dias == 365


def test_periodo_e_cortado_no_historico(con, verdade):
    cursor = com_periodo(con, date(2000, 1, 1), date(2099, 1, 1))
    inicio, fim, _ = cursor.execute("SELECT * FROM analise.periodo").fetchone()
    assert (inicio, fim) == (verdade.data_inicio, verdade.data_fim)
    total = valor(cursor, "SELECT count(*) FROM analise.margem_carros")
    assert total == valor(con, "SELECT count(*) FROM analise.margem_carros_historico")


def test_vendas_mensais_somam_o_historico(con):
    historico = valor(con, "SELECT count(*) FROM analise.margem_carros_historico")
    assert valor(con, "SELECT sum(vendas) FROM analise.vendas_mensais") == historico


@pytest.mark.parametrize("corte", [date(2023, 1, 1), date(2025, 6, 15)])
def test_dois_periodos_vizinhos_somam_o_historico(con, verdade, corte):
    """Antes e depois de um corte: vendas, margem, leads, investimento e preparação sem carro."""
    antes = com_periodo(con, verdade.data_inicio, corte - pd.Timedelta(days=1))
    depois = com_periodo(con, corte, verdade.data_fim)
    tudo = com_periodo(con, verdade.data_inicio, verdade.data_fim)
    consultas = [
        "SELECT count(*) FROM analise.margem_carros",
        "SELECT sum(margem_real) FROM analise.margem_carros",
        "SELECT count(*) FROM analise.leads",
        "SELECT sum(vendas) FROM analise.funil_portais",
        "SELECT preparacao_sem_carro FROM analise.resultado_periodo",
    ]
    for sql in consultas:
        assert valor(antes, sql) + valor(depois, sql) == valor(tudo, sql), sql
    investimento = "SELECT sum(investimento) FROM analise.funil_portais"
    soma = valor(antes, investimento) + valor(depois, investimento)
    assert soma == pytest.approx(valor(tudo, investimento), abs=0.05)  # arredondamento por portal


@pytest.mark.parametrize(
    ("inicio", "fim"),
    [(date(2024, 1, 1), date(2024, 12, 31)), (date(2026, 3, 1), date(2026, 5, 31))],
)
def test_vendas_de_portal_iguais_no_funil_e_nas_vendas(con, inicio, fim):
    """Lead que virou venda conta na data da venda: o mesmo número nas duas páginas."""
    cursor = com_periodo(con, inicio, fim)
    funil = valor(cursor, "SELECT sum(vendas) FROM analise.funil_portais")
    vendas = valor(cursor, "SELECT count(*) FROM analise.margem_carros WHERE id_lead IS NOT NULL")
    assert funil == vendas
    portais = valor(
        cursor,
        "SELECT sum(vendas) FROM analise.vendas_por_origem_lead "
        "WHERE origem_lead <> 'Loja/indicação'",
    )
    assert portais == vendas


def test_estoque_nao_depende_do_periodo(con):
    cursor = com_periodo(con, date(2022, 1, 1), date(2022, 12, 31))
    for sql in (
        "SELECT count(*) FROM analise.estoque_atual",
        "SELECT parados FROM analise.resumo_estoque",
    ):
        assert valor(cursor, sql) == valor(con, sql)


# --- Estoque: definições da página Estoque ----------------------------------------------------


def test_valor_investido_nao_inclui_repasse_da_consignacao(con):
    """Consignado: a loja só gastou a preparação; o repasse sai quando o carro vender."""
    diferenca = valor(
        con,
        """
        SELECT max(abs(valor_investido - (coalesce(valor_compra, 0) + preparacao)))
        FROM analise.estoque_atual
        """,
    )
    assert diferenca == 0
    consignados = tabela(
        con,
        "SELECT valor_investido, preparacao FROM analise.estoque_atual "
        "WHERE origem = 'Consignação'",
    )
    assert (consignados.valor_investido == consignados.preparacao).all()


def test_acoes_do_estoque_somam_o_estoque_e_batem_com_o_resumo(con):
    acoes = tabela(con, "SELECT acao, count(*) AS n FROM analise.estoque_atual GROUP BY acao")
    n = dict(zip(acoes.acao, acoes.n, strict=True))
    resumo = tabela(con, "SELECT * FROM analise.resumo_estoque").iloc[0]
    assert sum(n.values()) == resumo.carros
    assert n.get("Em preparação", 0) == resumo.em_preparacao
    assert n.get("Baixar o preço", 0) == resumo.carros_com_reducao_sugerida
    assert n.get("Decidir o destino", 0) == resumo.carros_decidir_destino
    # todo carro com mais de 60 dias tem uma das três ações; os outros estão no prazo
    assert (
        valor(
            con,
            """
        SELECT count(*) FROM analise.estoque_atual
        WHERE anunciado AND (idade > 60) <> (acao IN
            ('Baixar o preço', 'Decidir o destino', 'Preço já no limite'))
        """,
        )
        == 0
    )


def test_preco_sugerido_nunca_abaixo_do_minimo_nem_acima_do_atual(con):
    assert (
        valor(
            con,
            """
        SELECT count(*) FROM analise.estoque_atual
        WHERE preco_sugerido IS NOT NULL
            AND (preco_sugerido > preco_atual
                 OR (preco_sugerido < preco_minimo AND preco_sugerido < preco_atual))
        """,
        )
        == 0
    )


def test_custo_por_dia_das_faixas_soma_o_resumo(con):
    faixas = tabela(con, "SELECT * FROM analise.estoque_faixas")
    resumo = tabela(con, "SELECT * FROM analise.resumo_estoque").iloc[0]
    assert faixas.valor_investido.sum() == pytest.approx(resumo.valor_investido)
    parados = faixas[faixas.faixa_idade == "90+"].iloc[0]
    assert parados.valor_investido == pytest.approx(resumo.valor_investido_parados)
    assert parados.custo_dia_juros + parados.custo_dia_oportunidade == pytest.approx(
        resumo.custo_dia_parados
    )


# --- Compra -------------------------------------------------------------------------------


def test_grupos_da_compra_somam_os_carros_vendidos(con):
    vendas = valor(con, "SELECT count(*) FROM analise.margem_carros")
    margem = valor(con, "SELECT sum(margem_real) FROM analise.margem_carros")
    for view in ("compra_por_modelo", "compra_por_faixa_preco", "compra_por_idade"):
        assert valor(con, f"SELECT sum(vendas) FROM analise.{view}") == vendas, view
        assert valor(con, f"SELECT sum(margem_real) FROM analise.{view}") == pytest.approx(
            margem
        ), view
    assert valor(con, "SELECT sum(vendas) FROM analise.pago_por_origem") == valor(
        con, "SELECT count(*) FROM analise.margem_carros WHERE fipe_entrada IS NOT NULL"
    )


def test_conta_da_avaliacao_de_troca_fecha(con):
    """Venda − preparação − juros − comissão + retorno − margem desejada = máximo a pagar."""
    troca = tabela(con, "SELECT * FROM analise.avaliacao_troca")
    conta = (
        troca.pct_venda_fipe
        - troca.pct_preparacao_fipe
        - troca.pct_juros_fipe
        - troca.pct_comissao_fipe
        + troca.pct_retorno_fipe
        - troca.pct_margem_alvo_fipe
    )
    assert (conta - troca.pct_maximo_fipe).abs().max() < 1e-9
    assert troca.pct_maximo_fipe.between(0.5, 1.1).all()


@pytest.mark.parametrize(
    "view", ["compra_por_modelo", "compra_por_faixa_preco", "compra_por_idade"]
)
def test_classificacao_da_compra_segue_a_regra(con, view):
    """Comprar/Evitar pelo lucro por dia (o número das barras), relativo ao da loja toda."""
    grupos = tabela(con, f"SELECT * FROM analise.{view}")
    loja = valor(
        con,
        "SELECT sum(margem_real) / sum(greatest(dias_em_estoque, 1)) FROM analise.margem_carros",
    )
    for g in grupos.itertuples():
        if g.vendas < 5:
            assert g.recomendacao == "Poucos dados"
        elif g.lucro_por_dia < 0.25 * loja or g.pct_margem_real < 0.05:
            assert g.recomendacao == "Evitar"
        elif g.lucro_por_dia >= 1.25 * loja:
            assert g.recomendacao == "Comprar"
        else:
            assert g.recomendacao == "Neutro"


@pytest.mark.parametrize(
    "view", ["compra_por_modelo", "compra_por_faixa_preco", "compra_por_idade"]
)
def test_cor_segue_a_ordem_do_lucro_por_dia(con, view):
    """Ordenando pelo lucro por dia, nenhum Comprar fica abaixo de um Neutro ou Evitar."""
    grupos = tabela(
        con,
        f"SELECT * FROM analise.{view} WHERE recomendacao <> 'Poucos dados' "
        "ORDER BY lucro_por_dia DESC",
    )
    nivel = {"Comprar": 2, "Neutro": 1, "Evitar": 0}
    niveis = [nivel[r] for r in grupos.recomendacao]
    # a margem abaixo de 5% pode rebaixar um grupo para Evitar; fora isso, a ordem é a da cor
    sem_margem_baixa = [
        n for n, pct in zip(niveis, grupos.pct_margem_real, strict=True) if pct >= 0.05
    ]
    assert sem_margem_baixa == sorted(sem_margem_baixa, reverse=True)


def test_cascata_por_carro_fecha_com_a_margem_real(con):
    """Anunciado − reduções − desconto = venda; venda − compra − preparação = bruta; e assim
    até a margem real. Cada total da cascata é a soma das etapas antes dele."""
    etapas = tabela(con, "SELECT * FROM analise.cascata_margem ORDER BY ordem")
    acumulado = 0.0
    for e in etapas.itertuples():
        if e.total and e.ordem > 1:
            assert float(e.valor) == pytest.approx(acumulado), e.etapa
        acumulado = float(e.valor) if e.total else acumulado + float(e.valor)
    assert float(etapas.valor.iloc[-1]) == pytest.approx(
        float(valor(con, "SELECT sum(margem_real) FROM analise.margem_carros"))
    )


# --- Funil e portais -------------------------------------------------------------------------


def test_funil_portais_vendedores_e_tempo_somam_o_funil(con):
    etapas = tabela(con, "SELECT * FROM analise.funil_etapas ORDER BY ordem")
    assert etapas.leads.is_monotonic_decreasing
    leads, vendas = int(etapas.leads.iloc[0]), int(etapas.leads.iloc[-1])
    assert valor(con, "SELECT sum(leads) FROM analise.funil_portais") == leads
    assert valor(con, "SELECT sum(vendas) FROM analise.funil_portais") == vendas
    assert valor(con, "SELECT sum(leads) FROM analise.funil_vendedores") == leads
    assert valor(con, "SELECT sum(vendas_de_leads) FROM analise.funil_vendedores") == vendas
    assert valor(con, "SELECT sum(leads) FROM analise.tempo_resposta") == leads
    assert valor(con, "SELECT sum(vendas) FROM analise.vendas_por_origem_lead") == valor(
        con, "SELECT count(*) FROM analise.margem_carros"
    )


# --- Financiamento ---------------------------------------------------------------------------


def test_financiamento_bancos_e_vendedores_somam_o_resumo(con):
    resumo = tabela(con, "SELECT * FROM analise.financiamento_resumo").iloc[0]
    bancos = tabela(con, "SELECT * FROM analise.financiamento_bancos")
    vendedores = tabela(con, "SELECT * FROM analise.financiamento_vendedores")
    assert bancos.vendas_financiadas.sum() == resumo.vendas_financiadas
    assert float(bancos.retorno.sum()) == pytest.approx(float(resumo.retorno))
    assert vendedores.vendas_financiadas.sum() == resumo.vendas_financiadas
    assert float(vendedores.retorno.sum()) == pytest.approx(float(resumo.retorno))
    a_vista = valor(
        con,
        "SELECT count(*) FROM analise.oportunidades_perdidas WHERE situacao = 'Comprou à vista'",
    )
    assert vendedores.vendas_a_vista_com_ficha_aprovada.sum() == a_vista


def test_aprovados_financiaram_ou_estao_nas_oportunidades_perdidas(con):
    """Cliente com ficha aprovada: financiou, pagou à vista ou não comprou (soma = aprovados)."""
    aprovados = valor(
        con,
        """
        SELECT count(DISTINCT f.id_lead) FROM limpo.fichas_financiamento AS f
        JOIN analise.leads AS l USING (id_lead) WHERE f.status = 'Aprovada'
        """,
    )
    financiaram = valor(
        con,
        """
        SELECT count(*) FROM analise.margem_carros AS m
        WHERE m.forma_pagamento = 'Financiado' AND m.id_lead IN
            (SELECT id_lead FROM limpo.fichas_financiamento WHERE status = 'Aprovada')
        """,
    )
    perdidas = valor(con, "SELECT count(*) FROM analise.oportunidades_perdidas")
    assert financiaram + perdidas == aprovados


def test_credito_aprovado_recente_nao_depende_do_periodo(con):
    padrao = valor(con, "SELECT count(*) FROM analise.credito_aprovado_recente")
    cur = com_periodo(con, date(2024, 1, 1), date(2024, 12, 31))
    sql = "SELECT count(*) FROM analise.credito_aprovado_recente"
    assert cur.execute(sql).fetchone()[0] == padrao
    assert padrao > 0


# --- Marcas e modelos (11_metricas_mix.sql) ---------------------------------------------------


@pytest.mark.parametrize("view", ["vendas_por_marca", "vendas_por_modelo", "vendas_por_categoria"])
def test_mix_soma_o_total_de_vendidos_e_de_margem(con, view):
    """Marcas, modelos e categorias somam os carros vendidos, a margem real e 100%."""
    vendidos = valor(con, "SELECT count(*) FROM analise.margem_carros")
    margem = float(valor(con, "SELECT sum(margem_real) FROM analise.margem_carros"))
    recorte = tabela(con, f"SELECT * FROM analise.{view}")
    assert recorte.vendas.sum() == vendidos
    assert float(recorte.margem_real.sum()) == pytest.approx(margem, abs=CENTAVO)
    assert float(recorte.pct_vendas.sum()) == pytest.approx(1)


def test_mix_conta_modelos_e_versoes(con):
    """Modelos diferentes = pares marca + modelo; versões = id_modelo distintos vendidos."""
    modelos = tabela(con, "SELECT * FROM analise.vendas_por_modelo")
    pares = valor(con, "SELECT count(DISTINCT (marca, modelo)) FROM analise.margem_carros")
    versoes = valor(con, "SELECT count(DISTINCT id_modelo) FROM analise.margem_carros")
    assert len(modelos) == pares
    assert modelos.versoes.sum() == versoes
    marcas = tabela(con, "SELECT * FROM analise.vendas_por_marca")
    assert marcas.modelos.sum() == len(modelos)  # cada modelo é de uma marca só


def test_conversao_por_resposta_soma_os_leads(con):
    """Rápidos + lentos = todos os leads; lentos = respondidos depois de 1 hora + sem resposta."""
    c = con.execute("SELECT * FROM analise.conversao_por_resposta").fetchdf().iloc[0]
    assert c.leads_rapidos + c.leads_lentos == c.leads
    assert c.leads_respondidos_tarde + c.leads_sem_resposta == c.leads_lentos
    assert c.conversao_lentos == pytest.approx(c.vendas_lentos / c.leads_lentos)
    partes = (
        c.conversao_respondidos_tarde * c.leads_respondidos_tarde
        + c.conversao_sem_resposta * c.leads_sem_resposta
    )
    assert partes / c.leads_lentos == pytest.approx(c.conversao_lentos)
    # a coluna resposta_lenta de analise.leads é a única definição
    corte = con.execute("SELECT minutos_resposta_rapida FROM analise.parametros").fetchone()[0]
    lentos = con.execute(
        f"SELECT count(*) FROM analise.leads WHERE minutos_resposta IS NULL "
        f"OR minutos_resposta > {corte}"
    ).fetchone()[0]
    assert lentos == c.leads_lentos


# ---- Página Vendedores: os mesmos números de Funil, Vendas e margem e Financiamento ----


def test_ficha_dos_vendedores_igual_as_outras_paginas(con):
    ficha = tabela(con, "SELECT * FROM analise.vendedores_ficha WHERE NOT equipe")
    margem = tabela(con, "SELECT * FROM analise.margem_por_vendedor").set_index("id_vendedor")
    funil = tabela(con, "SELECT * FROM analise.funil_vendedores").set_index("id_vendedor")
    fin = tabela(con, "SELECT * FROM analise.financiamento_vendedores").set_index("id_vendedor")
    for v in ficha.itertuples():
        assert v.vendas == margem.loc[v.id_vendedor, "vendas"]
        assert v.margem_real == pytest.approx(margem.loc[v.id_vendedor, "margem_real"])
        assert v.desconto_medio == pytest.approx(
            margem.loc[v.id_vendedor, "descontos"] / margem.loc[v.id_vendedor, "vendas"]
        )
        assert v.conversao_lead_venda == pytest.approx(
            funil.loc[v.id_vendedor, "conversao_lead_venda"]
        )
        assert v.mediana_minutos_resposta == funil.loc[v.id_vendedor, "mediana_minutos_resposta"]
        assert v.pct_vendas_financiadas == pytest.approx(
            fin.loc[v.id_vendedor, "pct_vendas_financiadas"]
        )
        assert v.retorno == pytest.approx(fin.loc[v.id_vendedor, "retorno"])


def test_equipe_e_a_soma_dos_vendedores(con):
    ficha = tabela(con, "SELECT * FROM analise.vendedores_ficha")
    equipe, vend = ficha[ficha.equipe].iloc[0], ficha[~ficha.equipe]
    for coluna in ("vendas", "margem_real", "descontos", "comissao", "leads", "vendas_de_leads"):
        assert vend[coluna].sum() == pytest.approx(equipe[coluna]), coluna
    assert equipe.vendas == valor(con, "SELECT count(*) FROM analise.margem_carros")
    assert equipe.pct_vendas_financiadas == pytest.approx(
        valor(con, "SELECT pct_vendas_financiadas FROM analise.financiamento_resumo")
    )
    etapas = dict(con.execute("SELECT etapa, leads FROM analise.funil_etapas").fetchall())
    funil = tabela(con, "SELECT * FROM analise.vendedores_funil WHERE equipe").iloc[0]
    assert funil.pct_venda == pytest.approx(etapas["Venda"] / etapas["Proposta"])
    assert funil.pct_atendimento == pytest.approx(etapas["Atendimento"] / etapas["Lead"])


@pytest.mark.parametrize(
    ("view", "colunas"),
    [
        ("vendedores_desconto", ["vendas", "descontos", "vendas_desconto_alto"]),
        ("vendedores_financiamento", ["vendas_de_leads", "vendas_com_ficha"]),
        ("vendedores_giro", ["vendas", "mais_60", "mais_90"]),
    ],
)
def test_recortes_dos_vendedores_somam_a_equipe(con, view, colunas):
    t = tabela(con, f"SELECT * FROM analise.{view}")
    equipe, vend = t[t.equipe].iloc[0], t[~t.equipe]
    for coluna in colunas:
        assert vend[coluna].sum() == equipe[coluna], coluna


def test_leads_por_horario_somam_os_leads_do_periodo(con):
    assert valor(con, "SELECT sum(leads) FROM analise.leads_por_horario") == valor(
        con, "SELECT count(*) FROM analise.leads"
    )


def test_margem_ajustada_compara_com_o_mesmo_modelo(con):
    """Se todas as vendas de um modelo fossem iguais, a diferença seria zero: média ponderada
    das diferenças por vendedor = média das diferenças de todas as vendas."""
    ajustada = tabela(con, "SELECT * FROM analise.vendedores_margem_ajustada")
    geral = valor(
        con,
        "SELECT avg(d) FROM (SELECT pct_margem_real - median(pct_margem_real) "
        "OVER (PARTITION BY id_modelo) AS d FROM analise.margem_carros)",
    )
    ponderada = (ajustada.margem_ajustada * ajustada.vendas).sum() / ajustada.vendas.sum()
    assert ponderada == pytest.approx(geral)


def test_evolucao_por_vendedor_soma_a_ficha(con):
    """Somando os meses (ou trimestres), vendas, margem e leads dão os números da ficha."""
    evol = tabela(
        con,
        "SELECT vendedor, sum(vendas) AS vendas, sum(margem_real) AS margem_real, "
        "sum(leads) AS leads, sum(vendas_de_leads) AS vendas_de_leads "
        "FROM analise.vendedores_evolucao GROUP BY vendedor",
    ).set_index("vendedor")
    ficha = tabela(con, "SELECT * FROM analise.vendedores_ficha").set_index("vendedor")
    for nome, linha in ficha.iterrows():
        if not (linha.vendas or linha.leads):
            continue
        for coluna in ("vendas", "margem_real", "leads", "vendas_de_leads"):
            assert evol.loc[nome, coluna] == pytest.approx(linha[coluna]), (nome, coluna)


def test_evolucao_fica_trimestral_acima_de_24_meses(con, verdade):
    cursor = com_periodo(con, verdade.data_inicio)  # histórico completo: 60 meses
    evol = tabela(cursor, "SELECT * FROM analise.vendedores_evolucao")
    assert evol.trimestral.all()
    assert set(pd.to_datetime(evol.inicio_bloco).dt.month) <= {1, 4, 7, 10}
    vendas = valor(cursor, "SELECT count(*) FROM analise.margem_carros")
    assert evol[evol.equipe].vendas.sum() == vendas
