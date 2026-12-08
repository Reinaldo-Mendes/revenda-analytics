"""Visão geral: resumo do negócio, KPIs do último mês, o que fazer na semana e os achados."""

from datetime import date

import streamlit as st

from componentes import cabecalho, grade_de_cartoes, link_pagina, secao, seletor_periodo
from dados import banco_enviado, calcular, consultar, referencia
from diagnostico import (
    principais_achados,
    resumo_geral,
    resumo_meses,
    tarefas_da_semana,
    textos_resumo,
)
from formatacao import (
    formatar_data,
    formatar_mes,
    formatar_mes_completo,
    formatar_moeda,
    formatar_moeda_curta,
    formatar_numero,
    formatar_pct,
)
from graficos import barras_empilhadas, mostrar
from periodo import dados_atrasados

ref = referencia()
cabecalho(
    "Visão geral",
    f"Dados de {formatar_data(ref.data_inicio)} a {formatar_data(ref.data_referencia)} · "
    "estoque e tarefas na última data",
)
if banco_enviado() is None:
    st.badge("Revenda e dados fictícios", icon=":material/science:", color="gray")
else:
    st.badge("Dados enviados por você", icon=":material/upload_file:", color="blue")
# aviso só com dados reais: na demonstração, a data fictícia não é "atraso"
if banco_enviado() is not None and dados_atrasados(ref.data_referencia.date(), date.today()):
    st.info(
        f"Os dados mais recentes são de {formatar_data(ref.data_referencia)[:5]}. Atualize os "
        "arquivos para ver a situação atual.",
        icon=":material/update:",
    )
seletor_periodo(
    com_situacao=False
)  # a data do estoque já está no topo; antes das consultas: elas leem o período escolhido

# ---- Resumo em 30 segundos: o que o dono precisa saber antes de qualquer gráfico ----
achados = calcular("principais_achados", principais_achados)
geral = calcular("resumo_geral", resumo_geral)
secao(
    "Resumo do negócio",
    "O que os dados mostram, em 30 segundos. Vendas no período escolhido; estoque na data "
    "mais recente dos dados.",
)
with st.container(border=True):
    st.markdown("\n".join(f"- {texto}" for texto in textos_resumo(geral, achados)))

# ---- Para fazer esta semana ----
tarefas = calcular("tarefas_da_semana", tarefas_da_semana, com_periodo=False)  # sempre hoje
if tarefas:
    secao(
        "Para fazer esta semana",
        "Cada item abre a lista na página de detalhe.",
    )
    with st.container(border=True):
        for tarefa in tarefas:
            link_pagina(tarefa.pagina, tarefa.texto, tarefa.icone)


# ---- KPIs do último mês completo, contra o mesmo mês do ano anterior ----
def resultado_do_mes(meses: dict) -> None:
    """KPIs do último mês completo contra o mês de comparação, com minigráficos."""
    if meses["atual"] is None:
        st.caption(
            "Resultado do mês: os dados ainda não têm um mês completo. Os números do período "
            "estão no resumo acima."
        )
        return
    atual, comparacao = meses["atual"], meses["comparacao"]
    historico = meses["historico"]
    nome_comparacao = formatar_mes(comparacao["mes"]) if comparacao else ""
    secao(
        f"Resultado de {formatar_mes(atual['mes'])}",
        f"Comparado com {nome_comparacao} (mesmo mês do ano anterior: a revenda tem meses mais "
        "fortes e mais fracos). Minigráfico: últimos 12 meses completos."
        if comparacao and comparacao["mes"].month == atual["mes"].month
        else (f"Comparado com {nome_comparacao}. " if comparacao else "")
        + "Minigráfico: últimos meses completos.",
    )

    def variacao(chave: str) -> str | None:
        """Variação contra o mês de comparação, com sinal (o st.metric colore pelo sinal)."""
        if not comparacao or not comparacao[chave]:
            return None
        v = atual[chave] / comparacao[chave] - 1
        return f"{'+' if v >= 0 else '-'}{formatar_pct(abs(v))} vs {nome_comparacao}"

    def serie(chave: str, fator: float = 1) -> list[float]:
        """Valores do minigráfico, do mais antigo para o mais recente."""
        return [m[chave] * fator for m in historico]

    col1, col2 = st.columns(2)
    col1.metric(
        "Carros vendidos",
        formatar_numero(atual["vendas"]),
        variacao("vendas"),
        border=True,
        chart_data=serie("vendas"),
        chart_type="bar",
    )
    col2.metric(
        "Faturamento",
        formatar_moeda_curta(atual["faturamento"]),
        variacao("faturamento"),
        border=True,
        chart_data=serie("faturamento"),
        chart_type="area",
        help="Soma dos valores de venda dos carros vendidos no mês.",
    )
    col1, col2 = st.columns(2)
    col1.metric(
        "Margem real",
        formatar_moeda_curta(atual["margem_real"]),
        variacao("margem_real"),
        border=True,
        chart_data=serie("margem_real"),
        chart_type="area",
        help="Valor de venda − compra (ou repasse, na consignação) − preparação + retorno do "
        "banco − juros do plano de estoque − comissão do vendedor.",
    )
    pontos = (atual["pct_margem_real"] - comparacao["pct_margem_real"]) * 100 if comparacao else 0
    col2.metric(
        "Margem real (% do valor de venda)",
        formatar_pct(atual["pct_margem_real"]),
        f"{'+' if pontos >= 0 else '-'}{formatar_numero(abs(pontos), 1)} p.p. vs {nome_comparacao}"
        if comparacao
        else None,
        delta_color="normal" if abs(pontos) >= 0.05 else "off",  # 0,0 p.p. não é alta
        delta_arrow="auto" if abs(pontos) >= 0.05 else "off",
        border=True,
        chart_data=serie("pct_margem_real", 100),
        chart_type="line",
        help="p.p. = pontos percentuais: diferença direta entre duas porcentagens.",
    )


resultado_do_mes(calcular("resumo_meses", resumo_meses, com_periodo=False))  # último mês

# ---- Achados ----
com_impacto = [a for a in achados if a.tipo != "info"]
contexto = [a for a in achados if a.tipo == "info"]
if com_impacto:
    secao(
        "Onde está o dinheiro",
        "O número de cada cartão é o impacto estimado em R$ por ano, do maior para o menor. "
        "Calculado no período escolhido e convertido para um ano (carros parados: o estoque "
        "na data mais recente dos dados).",
    )
    grade_de_cartoes(com_impacto, "cartoes_impacto")
if contexto:
    secao("Contexto")
    grade_de_cartoes(contexto, "cartoes_contexto")

# ---- Carros vendidos por mês ----
secao(
    "Carros vendidos por mês",
    "Todo o histórico, independente do período escolhido. Mês incompleto: barra apagada. Mais "
    "vendas em março, julho e dezembro; janeiro e fevereiro costumam ser fracos.",
)
mensal = consultar("SELECT * FROM analise.vendas_mensais ORDER BY mes")
rotulos = [formatar_mes(m) for m in mensal.mes]
# 60 meses não cabem no eixo: rótulo só em janeiro de cada ano (com pouco histórico, todos)
janeiros = [r for r, m in zip(rotulos, mensal.mes, strict=True) if m.month == 1]
fig = barras_empilhadas(
    rotulos,
    {"Carros vendidos": mensal.vendas.tolist()},
    mensal.mes_completo.tolist(),
    formato="%{y:,.0f} carros",
    prefixo="",
    marcas=janeiros if len(janeiros) >= 2 else rotulos,
    nomes_completos=[formatar_mes_completo(m) for m in mensal.mes],
)
tabela = mensal.assign(
    Mês=rotulos,
    **{
        "Carros vendidos": mensal.vendas,
        "Faturamento": mensal.faturamento.map(formatar_moeda),
        "Margem real": mensal.margem_real.map(formatar_moeda),
        "Margem real (% do valor de venda)": mensal.pct_margem_real.map(formatar_pct),
        "Mês completo": mensal.mes_completo.map({True: "Sim", False: "Não"}),
    },
)[
    [
        "Mês",
        "Carros vendidos",
        "Faturamento",
        "Margem real",
        "Margem real (% do valor de venda)",
        "Mês completo",
    ]
]
mostrar(
    fig,
    tabela,
    {
        "Mês": st.column_config.TextColumn(width="small"),
        "Carros vendidos": st.column_config.NumberColumn(width="small"),
        "Margem real": st.column_config.TextColumn(
            width="medium", help="Já descontados preparação, juros do plano de estoque e comissão."
        ),
        "Margem real (% do valor de venda)": st.column_config.TextColumn(
            "Margem real %", width="small", help="Margem real ÷ valor de venda do mês."
        ),
        "Mês completo": st.column_config.TextColumn(
            width="small", help="Não = o histórico começa ou termina no meio do mês."
        ),
    },
)

# ---- Qualidade dos dados ----
with st.expander("Qualidade dos dados recebidos do sistema", icon=":material/fact_check:"):
    st.write(
        "Antes da análise, os dados exportados do sistema da revenda passaram por limpeza. "
        "Isto foi o que precisou ser corrigido:"
    )
    qualidade = consultar(
        "SELECT problema AS Problema, quantidade AS Quantidade FROM analise.qualidade_dados"
    )
    st.dataframe(qualidade, hide_index=True)
    link_pagina("dados_brutos", "Ver os dados como chegaram e o antes × depois")
