"""Estoque: quanto tempo cada carro está no pátio, quanto isso custa e o que fazer com cada um.

Tudo aqui é a situação de HOJE (data de referência): não depende do período escolhido nas
outras páginas. As definições (parado, envelhecendo, valor investido, ação sugerida) vêm de
src/sql/05_metricas_estoque.sql, as mesmas usadas pela Visão geral.
"""

import pandas as pd
import streamlit as st

from componentes import cabecalho, link_pagina, secao
from dados import consultar, referencia
from formatacao import (
    formatar_data,
    formatar_mes,
    formatar_moeda,
    formatar_moeda_curta,
    formatar_numero,
    formatar_pct,
)
from graficos import NEUTRO, SERIES, barras_horizontais, dispersao, mostrar

AZUL, LARANJA = SERIES[0], SERIES[1]  # azul = ok, laranja = problema/parado (todo o painel)
ACOES = {  # ação -> (aba, explicação). A ordem é a de prioridade.
    "Baixar o preço": (
        "Baixar o preço",
        "Preço sugerido: FIPE + 3% para quem tem de 61 a 90 dias e a própria FIPE para quem "
        "passou de 90, sem ficar abaixo do **preço mínimo** (o que paga compra, preparação, "
        "juros do plano de estoque já pagos e comissão).",
    ),
    "Decidir o destino": (
        "Decidir o destino",
        "Mesmo vendendo pelo preço anunciado, a venda **já dá prejuízo**: compra, preparação, "
        "juros pagos e comissão passam do preço. Esperar só aumenta os juros. Opções: repassar "
        "a outra loja, levar a leilão ou aceitar a perda agora e liberar o dinheiro.",
    ),
    "Preço já no limite": (
        "Preço já no limite",
        "Já anunciados na FIPE ou no preço mínimo: baixar mais daria prejuízo. Vale rever o "
        "anúncio (fotos, descrição, portais) e combinar com os vendedores prioridade para eles.",
    ),
}


def moeda(valor: float) -> str:
    """R$ no padrão brasileiro, ou '—' quando não há valor (carro ainda sem anúncio)."""
    return "—" if pd.isna(valor) else formatar_moeda(valor, 0)


def entrada(linha: pd.Series, inicio_historico) -> str:
    """Data de entrada; antes do histórico, nunca uma data que o histórico não cobre."""
    if linha.entrou_antes_do_historico:
        return f"{formatar_mes(inicio_historico)} ou antes"
    return formatar_data(linha.data_entrada)


ref = referencia()
hoje = ref.data_referencia.date()
cabecalho(
    "Estoque",
    f"Situação em {formatar_data(hoje)} (dados até essa data). Esta página não depende do "
    "período escolhido "
    "nas outras.",
)

resumo = consultar("SELECT * FROM analise.resumo_estoque").iloc[0]
carros = consultar("SELECT * FROM analise.estoque_atual ORDER BY idade DESC")
parametros = consultar("SELECT * FROM analise.parametros").iloc[0]
taxa = parametros.taxa_oportunidade_mensal
custo_dia = resumo.custo_dia_juros + resumo.custo_dia_oportunidade

# ---- KPIs: o pátio em quatro números ----
col1, col2 = st.columns(2)
col1.metric(
    "Carros no pátio",
    formatar_numero(resumo.carros),
    border=True,
    help=f"Inclui {formatar_numero(resumo.em_preparacao)} em preparação (ainda sem anúncio).",
)
col2.metric(
    "Valor investido",
    formatar_moeda_curta(resumo.valor_investido),
    border=True,
    help="Compra + preparação. Na consignação, só a preparação: o carro não foi comprado e o "
    "repasse ao dono só sai quando ele for vendido.",
)
col1, col2 = st.columns(2)
col1.metric(
    "Parados há mais de 90 dias",
    formatar_numero(resumo.parados),
    border=True,
    help=f"{formatar_moeda(resumo.valor_investido_parados, 0)} investidos neles.",
)
col2.metric(
    "Custo de cada dia",
    formatar_moeda(custo_dia, 0),
    border=True,
    help="Juros do plano de estoque + o que o dinheiro próprio deixou de render. Detalhes na "
    "seção 'Quanto custa cada dia no pátio'.",
)
st.caption(
    f"{formatar_numero(resumo.em_preparacao)} em preparação · "
    f"{formatar_numero(resumo.envelhecendo)} envelhecendo (61 a 90 dias) · "
    f"{formatar_numero(resumo.parados)} parados (mais de 90 dias, "
    f"{formatar_numero(resumo.parados_no_plano)} deles financiados) · metade dos carros está no "
    f"pátio há até {formatar_numero(resumo.idade_mediana)} dias."
)

# ---- O que fazer: uma ação por carro envelhecendo ou parado ----
secao(
    "O que fazer com os carros envelhecendo e parados",
    "Carros com mais de 60 dias, separados pela ação sugerida. Do mais antigo para o mais novo.",
)
abas = st.tabs(
    [f"{aba} ({formatar_numero((carros.acao == acao).sum())})" for acao, (aba, _) in ACOES.items()]
)
for aba, (acao, (_, explicacao)) in zip(abas, ACOES.items(), strict=True):
    with aba:
        st.markdown(explicacao)
        grupo = carros[carros.acao == acao]
        if grupo.empty:
            st.caption("Nenhum carro nesta situação.")
            continue
        tabela = pd.DataFrame(
            {
                "Placa": grupo.placa,
                "Carro": grupo.descricao + " " + grupo.ano_modelo.astype(str),
                "Dias": grupo.idade,
                "Preço anunciado": grupo.preco_atual.map(moeda),
                "Preço sugerido": grupo.preco_sugerido.map(moeda),
                "Redução": grupo.reducao_sugerida.map(moeda),
                "FIPE atual": grupo.fipe_atual_ou_venda.map(moeda),
                "Preço mínimo": grupo.preco_minimo.map(moeda),
                "Sobra no preço anunciado": grupo.margem_projetada.map(moeda),
                "Custo por dia": (grupo.custo_dia_juros + grupo.custo_dia_oportunidade).map(
                    lambda v: formatar_moeda(v)
                ),
            }
        )
        if acao != "Baixar o preço":  # sem sugestão de redução: as colunas só repetiriam o preço
            tabela = tabela.drop(columns=["Preço sugerido", "Redução"])
        st.dataframe(
            tabela,
            hide_index=True,
            column_config={
                "Placa": st.column_config.TextColumn(width=80),
                "Carro": st.column_config.TextColumn(width=200),
                "Dias": st.column_config.NumberColumn(
                    width=50, help="Dias no pátio, desde a entrada."
                ),
                "Preço mínimo": st.column_config.TextColumn(
                    help="Abaixo deste preço a venda dá prejuízo: compra (ou repasse) + "
                    "preparação + juros já pagos + comissão do vendedor."
                ),
                "Sobra no preço anunciado": st.column_config.TextColumn(
                    help="Preço anunciado − compra − preparação − juros já pagos − comissão. "
                    "Sem desconto na negociação e sem retorno do banco."
                ),
                "Custo por dia": st.column_config.TextColumn(
                    help="Juros do plano de estoque + rendimento que o dinheiro próprio deixou "
                    "de ganhar, por dia."
                ),
            },
        )
if resumo.carros_com_reducao_sugerida:
    reducao = carros.reducao_sugerida.sum()
    st.caption(
        f"Baixar os {formatar_numero(resumo.carros_com_reducao_sugerida)} preços sugeridos "
        f"reduz o valor anunciado em {formatar_moeda(reducao, 0)} no total."
    )

# ---- Idade do estoque ----
faixas = consultar("SELECT * FROM analise.estoque_faixas ORDER BY ordem_faixa")
nomes = {
    "0-30": "0 a 30 dias",
    "31-60": "31 a 60 dias",
    "61-90": "61 a 90 dias",
    "90+": "Mais de 90 dias",
}
secao(
    "Idade do estoque",
    "Carros por tempo no pátio. Laranja: envelhecendo (61 a 90 dias) e parados (mais de 90).",
)
rotulos = [nomes[f] for f in faixas.faixa_idade]
fig = barras_horizontais(
    rotulos,
    faixas.carros.tolist(),
    "Carros",
    formato="%{x} carros",
    textos=[
        f"{'1 carro' if c == 1 else f'{formatar_numero(c)} carros'} · {formatar_moeda_curta(v)}"
        for c, v in zip(faixas.carros, faixas.valor_investido, strict=True)
    ],
    cores=[AZUL if o <= 2 else LARANJA for o in faixas.ordem_faixa],
)
mostrar(
    fig,
    pd.DataFrame(
        {
            "Faixa": rotulos,
            "Carros": faixas.carros,
            "No plano de estoque": faixas.carros_no_plano,
            "Valor investido": faixas.valor_investido.map(formatar_moeda),
            "Juros por dia": faixas.custo_dia_juros.map(formatar_moeda),
            "Rendimento perdido por dia": faixas.custo_dia_oportunidade.map(formatar_moeda),
        }
    ),
    {
        "No plano de estoque": st.column_config.NumberColumn(
            help="Carros financiados pelo banco no plano de estoque (floor plan)."
        ),
        "Rendimento perdido por dia": st.column_config.TextColumn(
            help=f"O que o dinheiro próprio renderia aplicado a {formatar_pct(taxa)} ao mês."
        ),
    },
)

# ---- Custo de cada dia ----
secao("Quanto custa cada dia no pátio", "Dois custos diferentes, mostrados separados.")
col1, col2 = st.columns(2)
col1.metric(
    "Juros do plano de estoque",
    f"{formatar_moeda(resumo.custo_dia_juros, 0)} por dia",
    border=True,
    help="Dinheiro que sai do caixa: juros pagos ao banco pelos carros financiados.",
)
col2.metric(
    "Rendimento perdido",
    f"{formatar_moeda(resumo.custo_dia_oportunidade, 0)} por dia",
    border=True,
    help=f"Taxa de referência: {formatar_pct(taxa)} ao mês.",
)
financiados = int(carros.no_plano.sum())
st.markdown(
    f"- **Juros do plano de estoque:** o plano de estoque (*floor plan*) é a linha de crédito "
    f"do banco para a loja manter carros no pátio. Em {formatar_data(hoje)}, "
    f"{formatar_numero(financiados)} dos "
    f"{formatar_numero(resumo.carros)} carros estão nele, e os juros saem do caixa todo dia. "
    "Eles entram na margem real de cada carro vendido.\n"
    f"- **Rendimento perdido (custo de oportunidade):** o dinheiro da própria loja parado nos "
    f"carros poderia estar aplicado. Com a taxa de referência de {formatar_pct(taxa)} ao mês "
    "(perto do CDI, o Certificado de Depósito Interbancário, base das aplicações de renda "
    "fixa), deixa de render esse valor por dia. Não sai do caixa, por isso **não** entra na "
    "margem real: aparece só nesta página.\n"
    f"- **Por mês:** cerca de {formatar_moeda(custo_dia * 30, 0)} ao todo"
    + (
        f"; só os {formatar_numero(resumo.parados)} carros parados custam "
        f"{formatar_moeda(resumo.custo_dia_parados * 30, 0)} por mês."
        if resumo.parados
        else ". Nenhum carro parado (mais de 90 dias)."
    )
)
if resumo.parados:
    st.markdown(
        f"- **Perda estimada dos carros parados:** "
        f"{formatar_moeda(resumo.perda_anual_parados, 0)} por ano = "
        f"{formatar_moeda(resumo.prejuizo_parados, 0)} de prejuízo dos "
        f"{formatar_numero(resumo.carros_decidir_destino)} que já dão prejuízo pelo preço "
        f"anunciado (aba 'Decidir o destino') + {formatar_moeda(resumo.custo_dia_parados, 0)} "
        "por dia de juros e rendimento perdido × 365 dias, se continuarem no pátio. É o número "
        "do cartão 'Carros parados' da Visão geral."
    )

# ---- Preço anunciado x FIPE ----
anunciados = carros[carros.anunciado].copy()
anunciados["pct_fipe"] = (anunciados.preco_sobre_fipe - 1) * 100
secao(
    "Preço anunciado x FIPE",
    "Cada ponto é um carro anunciado. Horizontal: dias no pátio. Vertical: quanto o preço "
    "anunciado está acima (ou abaixo) da FIPE atual.",
)
st.caption(
    "FIPE: tabela da Fundação Instituto de Pesquisas Econômicas com o preço médio de cada "
    "veículo, atualizada todo mês."
)
anunciados["x"] = anunciados.idade
anunciados["y"] = anunciados.pct_fipe
anunciados["texto"] = [
    f"<b>{r.descricao} {r.ano_modelo}</b> ({r.placa})<br>{r.idade} dias no pátio<br>"
    f"Anunciado: {moeda(r.preco_atual)}<br>FIPE: {moeda(r.fipe_atual_ou_venda)}<br>"
    f"{formatar_pct(r.preco_sobre_fipe - 1)} {'acima' if r.preco_sobre_fipe >= 1 else 'abaixo'}"
    " da FIPE"
    for r in anunciados.itertuples()
]
ate_60 = anunciados[anunciados.idade <= parametros.dias_envelhecendo]
mais_60 = anunciados[anunciados.idade > parametros.dias_envelhecendo]
fig = dispersao({"Até 60 dias": ate_60, "Mais de 60 dias": mais_60}, cores=[AZUL, LARANJA])
folga = 2  # pontos percentuais acima e abaixo: nenhum carro fica colado na borda
fig.update_yaxes(
    ticksuffix="%",
    tickformat=",.0f",
    range=[min(anunciados.y.min(), 0) - folga, anunciados.y.max() + folga],
)
fig.add_hline(y=0, line={"color": NEUTRO, "width": 1, "dash": "dot"})
fig.add_vline(x=parametros.dias_parado, line={"color": NEUTRO, "width": 1, "dash": "dot"})
fig.add_annotation(
    x=parametros.dias_parado, y=1, yref="paper", text="90 dias", showarrow=False, xanchor="left"
)
mostrar(
    fig,
    pd.DataFrame(
        {
            "Placa": anunciados.placa,
            "Carro": anunciados.descricao + " " + anunciados.ano_modelo.astype(str),
            "Dias": anunciados.idade,
            "Preço anunciado": anunciados.preco_atual.map(moeda),
            "FIPE atual": anunciados.fipe_atual_ou_venda.map(moeda),
            "Acima da FIPE": (anunciados.preco_sobre_fipe - 1).map(formatar_pct),
        }
    ),
)
mediana_ate_60 = ate_60.preco_sobre_fipe.median() - 1
mediana_mais_60 = mais_60.preco_sobre_fipe.median() - 1
st.caption(
    f"O eixo vertical não começa em zero: os preços vão de "
    f"{formatar_pct(anunciados.preco_sobre_fipe.min() - 1)} a "
    f"{formatar_pct(anunciados.preco_sobre_fipe.max() - 1)} em relação à FIPE (linha "
    "pontilhada = preço igual à FIPE). Em mediana, os carros com até 60 dias estão "
    f"{formatar_pct(mediana_ate_60)} acima da FIPE"
    + (
        f", e os com mais de 60 dias, {formatar_pct(mediana_mais_60)} (já com as reduções feitas)."
        if not mais_60.empty
        else "."
    )
)

# ---- Todos os carros ----
secao("Todos os carros no pátio", "Do mais antigo para o mais novo.")
inicio_hist = ref.data_inicio.date()
st.dataframe(
    pd.DataFrame(
        {
            "Placa": carros.placa,
            "Carro": carros.descricao + " " + carros.ano_modelo.astype(str),
            "Situação": carros.acao,
            "Origem": carros.origem,
            "Entrada": [entrada(r, inicio_hist) for _, r in carros.iterrows()],
            "Dias": carros.idade,
            "Investido": carros.valor_investido.map(moeda),
            "Preço anunciado": carros.preco_atual.map(moeda),
            "FIPE atual": carros.fipe_atual_ou_venda.map(moeda),
            "Reduções": carros.qtd_reducoes,
            "No plano": carros.no_plano.map({True: "Sim", False: "Não"}),
            "Juros por dia": carros.custo_dia_juros.map(formatar_moeda),
            "Rendimento perdido por dia": carros.custo_dia_oportunidade.map(formatar_moeda),
        }
    ),
    hide_index=True,
    column_config={
        "Placa": st.column_config.TextColumn(width=80),
        "Carro": st.column_config.TextColumn(width=200),
        "Situação": st.column_config.TextColumn(
            width=150,
            help="Em preparação (sem anúncio), No prazo (até 60 dias) ou a ação sugerida para "
            "os carros com mais de 60 dias.",
        ),
        "Dias": st.column_config.NumberColumn(width=50),
        "Investido": st.column_config.TextColumn(
            help="Compra + preparação. Na consignação, só a preparação."
        ),
        "Reduções": st.column_config.NumberColumn(
            width=70, help="Quantas vezes o preço do anúncio já foi reduzido."
        ),
        "No plano": st.column_config.TextColumn(
            width=70, help="Financiado pelo banco no plano de estoque (floor plan)."
        ),
    },
)
link_pagina("compra", "Quais modelos comprar para o estoque girar mais rápido")
