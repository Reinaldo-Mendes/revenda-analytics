"""Financiamento: quanto das vendas é financiado, quanto os bancos devolvem e o que se perdeu.

Fonte: src/sql/09_metricas_financiamento.sql. Retorno do banco: comissão que o banco paga à
revenda em cada venda financiada (entra na margem real). Ficha: o pedido de crédito do cliente.
"""

import pandas as pd
import streamlit as st

from componentes import area_larga, cabecalho, link_pagina, secao, seletor_periodo
from dados import calcular, consultar, referencia
from diagnostico import periodo
from formatacao import (
    formatar_data,
    formatar_moeda,
    formatar_moeda_curta,
    formatar_numero,
    formatar_pct,
)
from graficos import NEUTRO, SERIES, barras_horizontais, mostrar

AZUL, LARANJA = SERIES[0], SERIES[1]


def moeda(valor: float) -> str:
    """R$ sem centavos, ou '—' sem valor."""
    return "—" if pd.isna(valor) else formatar_moeda(valor, 0)


cabecalho("Financiamento", "Quanto das vendas é financiado e quanto os bancos devolvem.")
seletor_periodo()  # antes das consultas: elas leem o período escolhido
p = calcular("periodo", periodo)
st.caption(
    "Retorno do banco: a comissão que o banco paga à loja em cada venda financiada, um "
    "percentual do valor financiado. Ficha: o pedido de crédito do cliente enviado ao banco."
)
resumo = consultar("SELECT * FROM analise.financiamento_resumo").iloc[0]
perdidas = consultar("SELECT * FROM analise.oportunidades_perdidas")
a_vista = perdidas[perdidas.situacao == "Comprou à vista"]
nao_compraram = perdidas[perdidas.situacao == "Não comprou"]

# ---- KPIs ----
if resumo.vendas:
    col1, col2 = st.columns(2)
    col1.metric(
        "Vendas financiadas",
        formatar_numero(resumo.vendas_financiadas),
        f"{formatar_pct(resumo.pct_vendas_financiadas)} dos carros vendidos",
        delta_color="off",
        delta_arrow="off",
        border=True,
    )
    col2.metric(
        "Retorno dos bancos",
        formatar_moeda_curta(resumo.retorno or 0),
        f"{moeda(resumo.retorno_medio)} por venda financiada"
        if resumo.vendas_financiadas
        else None,
        delta_color="off",
        delta_arrow="off",
        border=True,
        help="Já está somado na margem real dos carros vendidos.",
    )
    col1, col2 = st.columns(2)
    col1.metric(
        "Valor financiado",
        formatar_moeda_curta(resumo.valor_financiado or 0),
        border=True,
        help="Quanto os clientes financiaram nos bancos (não é dinheiro da loja).",
    )
    col2.metric(
        "Retorno perdido",
        formatar_moeda_curta(a_vista.retorno_estimado.sum()),
        f"{formatar_numero(len(a_vista))} pagaram à vista com crédito aprovado",
        delta_color="off",
        delta_arrow="off",
        border=True,
        help="Estimativa: valor pedido na ficha × % de retorno que o banco pagou no período.",
    )
    st.caption(
        f"{p.texto.capitalize()}: {formatar_numero(resumo.vendas_financiadas)} dos "
        f"{formatar_numero(resumo.vendas)} carros vendidos foram financiados."
    )
else:
    st.info(f"Nenhum carro vendido {p.texto}. Escolha um período maior.")

# ---- Para ligar esta semana (hoje) ----
ref = referencia()
ligar = consultar("SELECT * FROM analise.credito_aprovado_recente")
secao(
    "Para ligar esta semana",
    f"Clientes com crédito aprovado nos últimos 30 dias (até {formatar_data(ref.data_referencia)})"
    " que ainda não compraram. Situação de hoje: não depende do período escolhido.",
)
if ligar.empty:
    st.caption("Nenhum cliente nesta situação hoje.")
else:
    with area_larga("tabela_ligar", 1160):
        st.dataframe(
            pd.DataFrame(
                {
                    "Lead": ligar.id_lead,
                    "Contato": ligar.data_lead.map(formatar_data),
                    "Vendedor": ligar.vendedor,
                    "Carro de interesse": ligar.carro.fillna("—"),
                    "No pátio": ligar.situacao_carro.map(
                        {"Em estoque": "Sim", "Vendido": "Não"}
                    ).fillna("—"),
                    "Crédito": ligar.valor_solicitado.map(moeda),
                    "Bancos": ligar.bancos,
                    "Parou em": ligar.etapa_final,
                    "Motivo anotado": ligar.motivo_perda.fillna("—"),
                }
            ),
            hide_index=True,
            column_config={
                "Lead": st.column_config.TextColumn(
                    width=80, help="Código do lead: o contato do cliente fica no sistema da loja."
                ),
                "Carro de interesse": st.column_config.TextColumn(width=230),
                "No pátio": st.column_config.TextColumn(
                    width=70,
                    help="O carro de interesse ainda está à venda? Se não, ofereça um parecido.",
                ),
                "Crédito": st.column_config.TextColumn(
                    width=90, help="Valor pedido na ficha aprovada (o maior, se houve mais de uma)."
                ),
                "Parou em": st.column_config.TextColumn(help="Última etapa do funil do lead."),
            },
        )
    st.caption(
        f"{formatar_numero(len(ligar))} clientes, do contato mais recente para o mais antigo. "
        "Quem anotou que comprou em outro lugar não entra na lista."
    )

if not resumo.vendas:
    st.stop()

# ---- Bancos ----
bancos = consultar(
    "SELECT * FROM analise.financiamento_bancos ORDER BY pct_retorno DESC NULLS LAST"
)
secao(
    "Quanto cada banco devolve",
    f"Retorno em % do valor financiado nas vendas {p.texto}.",
)
com_venda = bancos.dropna(subset=["pct_retorno"])
fig = barras_horizontais(
    com_venda.banco.tolist(),
    (com_venda.pct_retorno * 100).tolist(),
    "Retorno",
    formato="%{x:.1f}% do valor financiado",
    textos=[
        f"{formatar_pct(b.pct_retorno)} · {formatar_moeda_curta(b.retorno)} em "
        f"{formatar_numero(b.vendas_financiadas)} vendas"
        for b in com_venda.itertuples()
    ],
    cores=[AZUL] * len(com_venda),
)
mostrar(
    fig,
    pd.DataFrame(
        {
            "Banco": bancos.banco,
            "Fichas enviadas": bancos.fichas_enviadas,
            "Aprovadas": bancos.fichas_aprovadas,
            "Aprovação": bancos.pct_aprovacao.map(lambda v: "—" if pd.isna(v) else formatar_pct(v)),
            "Vendas financiadas": bancos.vendas_financiadas,
            "Valor financiado": bancos.valor_financiado.map(moeda),
            "Retorno": bancos.retorno.map(moeda),
            "Retorno %": bancos.pct_retorno.map(lambda v: "—" if pd.isna(v) else formatar_pct(v)),
        }
    ),
    {
        "Banco": st.column_config.TextColumn(width=150),
        "Fichas enviadas": st.column_config.NumberColumn(
            help="Fichas de leads do período (um cliente pode ter ficha em mais de um banco)."
        ),
        "Aprovação": st.column_config.TextColumn(help="Fichas aprovadas em % das enviadas."),
        "Retorno %": st.column_config.TextColumn(help="Retorno em % do valor financiado."),
    },
    largura=880,
)
st.caption(
    "Bancos fictícios. Quando mais de um banco aprova a mesma ficha, vale oferecer primeiro o de "
    "maior retorno, se as condições para o cliente forem parecidas."
)

# ---- O que aconteceu com quem teve crédito aprovado ----
aprovados = (
    consultar(
        """
    SELECT count(DISTINCT f.id_lead) AS n
    FROM limpo.fichas_financiamento AS f
    JOIN analise.leads AS l USING (id_lead)
    WHERE f.status = 'Aprovada'
    """
    )
    .iloc[0]
    .n
)
financiaram = aprovados - len(perdidas)
secao(
    "O que aconteceu com quem teve crédito aprovado",
    f"Os {formatar_numero(aprovados)} clientes com ficha aprovada {p.texto}.",
)
destinos = pd.DataFrame(
    {
        "destino": ["Financiou", "Pagou à vista", "Não comprou"],
        "clientes": [financiaram, len(a_vista), len(nao_compraram)],
        "retorno": [
            float(resumo.retorno or 0),
            a_vista.retorno_estimado.sum(),
            nao_compraram.retorno_estimado.sum(),
        ],
    }
)
fig = barras_horizontais(
    destinos.destino.tolist(),
    destinos.clientes.tolist(),
    "Clientes",
    formato="%{x} clientes",
    textos=[
        f"{formatar_numero(d.clientes)} · {formatar_pct(d.clientes / aprovados)}"
        if aprovados
        else "0"
        for d in destinos.itertuples()
    ],
    cores=[AZUL, LARANJA, NEUTRO],
)
mostrar(
    fig,
    pd.DataFrame(
        {
            "O que aconteceu": destinos.destino,
            "Clientes": destinos.clientes,
            "% dos aprovados": (destinos.clientes / max(aprovados, 1)).map(formatar_pct),
        }
    ),
)
sem_lead = int(resumo.vendas_financiadas) - financiaram
if sem_lead > 0:
    st.caption(
        f"Financiou: {formatar_numero(financiaram)} das "
        f"{formatar_numero(resumo.vendas_financiadas)} vendas financiadas. As outras "
        f"{formatar_numero(sem_lead)} foram de clientes que vieram à loja ou por indicação, "
        "sem lead nem ficha registrados."
    )
if len(a_vista):
    st.caption(
        f"Pagou à vista (laranja): {formatar_numero(len(a_vista))} clientes tinham o "
        f"financiamento aprovado e pagaram à vista. Se tivessem financiado, o banco devolveria "
        f"cerca de {moeda(a_vista.retorno_estimado.sum())} à loja. Não comprou (cinza): "
        f"{formatar_numero(len(nao_compraram))} clientes; os mais recentes estão na lista para "
        "ligar acima."
    )

# ---- Por vendedor ----
vendedores = consultar("SELECT * FROM analise.financiamento_vendedores")
secao(
    "Financiamento por vendedor",
    "Quem oferece o financiamento: vendas financiadas e clientes com crédito aprovado que "
    "pagaram à vista.",
)
vendedores = vendedores.sort_values("vendas_a_vista_com_ficha_aprovada", ascending=False)
fig = barras_horizontais(
    vendedores.vendedor.tolist(),
    vendedores.vendas_a_vista_com_ficha_aprovada.tolist(),
    "À vista com crédito aprovado",
    formato="%{x} vendas",
    textos=[
        f"{formatar_numero(v.vendas_a_vista_com_ficha_aprovada)} à vista · "
        f"{moeda(v.retorno_perdido_a_vista or 0)} perdidos"
        for v in vendedores.itertuples()
    ],
    cores=[LARANJA] * len(vendedores),
)
mostrar(
    fig,
    pd.DataFrame(
        {
            "Vendedor": vendedores.vendedor,
            "Vendas": vendedores.vendas,
            "Financiadas": vendedores.vendas_financiadas,
            "% financiadas": vendedores.pct_vendas_financiadas.map(formatar_pct),
            "Retorno": vendedores.retorno.map(moeda),
            "À vista com crédito aprovado": vendedores.vendas_a_vista_com_ficha_aprovada,
            "Retorno perdido": vendedores.retorno_perdido_a_vista.fillna(0).map(moeda),
        }
    ),
    {
        "Vendedor": st.column_config.TextColumn(width=160),
        "% financiadas": st.column_config.TextColumn(
            help="Vendas financiadas em % das vendas do vendedor."
        ),
        "À vista com crédito aprovado": st.column_config.NumberColumn(
            help="Vendas pagas à vista de clientes que tinham financiamento aprovado."
        ),
        "Retorno perdido": st.column_config.TextColumn(
            help="Estimativa: valor pedido na ficha × % de retorno do banco no período."
        ),
    },
    largura=840,
)
st.caption(
    "Pagar à vista pode ser escolha do cliente. Mas, com crédito já aprovado, vale o vendedor "
    "mostrar a conta do financiamento antes de fechar."
)
link_pagina("vendas_margem", "Onde o retorno do banco entra na margem real")
