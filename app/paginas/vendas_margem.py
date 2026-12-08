"""Vendas e margem: do preço anunciado ao que sobra, por carro, modelo, origem e vendedor.

Tudo sai dos carros vendidos no período escolhido (src/sql/06_metricas_margem.sql). Margem real
= valor de venda − compra (ou repasse) − preparação + retorno do banco − juros do plano de
estoque − comissão, sempre em % do valor de venda. Cada recorte soma o total (testado).
"""

import math

import pandas as pd
import streamlit as st

from componentes import area_larga, cabecalho, link_pagina, secao, seletor_periodo
from dados import calcular, consultar
from diagnostico import periodo
from formatacao import (
    formatar_data,
    formatar_moeda,
    formatar_moeda_curta,
    formatar_numero,
    formatar_pct,
)
from graficos import SERIES, barras_horizontais, cascata, histograma, mostrar

AZUL, LARANJA = SERIES[0], SERIES[1]
MARGEM_BAIXA = 0.05  # abaixo de 5% do valor de venda: o mesmo corte do "Evitar" da página Compra
HELP_MARGEM_REAL = (
    "Venda − compra (ou repasse) − preparação + retorno do banco − juros do plano de estoque "
    "− comissão."
)
HELP_PCT = "Margem real em % do valor de venda."


def moeda(valor: float) -> str:
    """R$ sem centavos, para tabelas."""
    return formatar_moeda(valor, 0)


cabecalho("Vendas e margem", "Do preço anunciado ao que sobra de verdade.")
seletor_periodo()  # antes das consultas: elas leem o período escolhido
p = calcular("periodo", periodo)
resultado = consultar("SELECT * FROM analise.resultado_periodo").iloc[0]
if not resultado.carros_vendidos:
    st.info(f"Nenhum carro vendido {p.texto}. Escolha um período maior.")
    st.stop()
vendidos = int(resultado.carros_vendidos)
pct_loja = resultado.margem_real_carros / resultado.faturamento

# ---- KPIs do período ----
col1, col2 = st.columns(2)
col1.metric("Carros vendidos", formatar_numero(vendidos), border=True)
col2.metric("Faturamento", formatar_moeda_curta(resultado.faturamento), border=True)
col1, col2 = st.columns(2)
col1.metric(
    "Margem real",
    formatar_moeda_curta(resultado.margem_real_carros),
    f"{formatar_pct(pct_loja)} do valor de venda",
    delta_color="off",
    delta_arrow="off",
    border=True,
    help=HELP_MARGEM_REAL,
)
col2.metric(
    "Resultado do período",
    formatar_moeda_curta(resultado.resultado),
    f"− {formatar_moeda_curta(resultado.preparacao_sem_carro)} de preparação sem carro",
    delta_color="off",
    delta_arrow="off",
    border=True,
    help="Margem real dos carros − preparação lançada sem carro identificado.",
)
st.caption(
    f"Carros vendidos {p.texto}. Resultado = margem real dos carros "
    f"({formatar_moeda(resultado.margem_real_carros, 0)}) − preparação sem carro identificado "
    f"({formatar_moeda(resultado.preparacao_sem_carro, 0)} em "
    f"{formatar_numero(resultado.lancamentos_sem_carro)} lançamentos sem placa válida, que não "
    "entram na margem de nenhum carro)."
)

# ---- Cascata: do preço anunciado ao que sobra ----
etapas = consultar("SELECT * FROM analise.cascata_margem ORDER BY ordem")
secao(
    "Do preço anunciado ao que sobra",
    f"Todos os {formatar_numero(vendidos)} carros vendidos {p.texto}, somados. Azul: totais; "
    "laranja: o que sai; azul nas etapas: o que entra (retorno do banco).",
)
fig = cascata(
    [(e.etapa, e.valor, bool(e.total)) for e in etapas.itertuples()],
    [
        formatar_moeda_curta(e.valor)
        if e.total
        else ("+ " if e.valor > 0 else "− ") + formatar_moeda_curta(abs(e.valor))
        for e in etapas.itertuples()
    ],
)
mostrar(
    fig,
    pd.DataFrame(
        {
            "Etapa": etapas.etapa,
            "Total": etapas.valor.map(moeda),
            "Por carro": (etapas.valor / vendidos).map(moeda),
            "% do valor de venda": (etapas.valor / resultado.faturamento).map(formatar_pct),
        }
    ),
    {"Etapa": st.column_config.TextColumn(width=200)},
)
por = {e.etapa: e.valor / vendidos for e in etapas.itertuples()}
st.markdown(
    f"Por carro, em média: anunciado por {moeda(por['Preço anunciado inicial'])}, vendido por "
    f"{moeda(por['Valor de venda'])} (reduções e desconto levaram "
    f"{moeda(-por['Reduções de preço'] - por['Desconto na negociação'])}) e sobraram "
    f"**{moeda(por['Margem real'])} de margem real**, {formatar_pct(pct_loja)} do valor de venda."
)

# ---- Margem real por carro ----
carros = consultar("SELECT * FROM analise.margem_carros ORDER BY margem_real")
prejuizo = carros[carros.margem_real < 0]
secao(
    "Margem real de cada carro",
    "Quantos carros ficaram em cada faixa de margem real (% do valor de venda).",
)
pct = carros.pct_margem_real * 100
inicio = 5 * math.floor(pct.min() / 5)
fim = 5 * math.ceil(pct.max() / 5)
fig = histograma(
    {"Com lucro": pct[pct >= 0].tolist(), "Com prejuízo": pct[pct < 0].tolist()},
    inicio,
    fim if fim > inicio else inicio + 5,
    2.5 if fim - inicio <= 60 else 5,
    sufixo="%",
)
fig.update_yaxes(title_text="Carros")
mostrar(fig)
st.caption(
    f"{formatar_numero(len(prejuizo))} dos {formatar_numero(vendidos)} carros vendidos "
    f"({formatar_pct(len(prejuizo) / vendidos)} dos carros vendidos) deram prejuízo, somando "
    f"{moeda(-prejuizo.margem_real.sum())}. Metade dos carros deixou mais de "
    f"{formatar_pct(carros.pct_margem_real.median())} do valor de venda."
)
if not prejuizo.empty:
    with st.expander(f"Os {formatar_numero(len(prejuizo))} carros que deram prejuízo"):
        with area_larga("tabela_prejuizo", 1260):
            st.dataframe(
                pd.DataFrame(
                    {
                        "Placa": prejuizo.placa,
                        "Carro": prejuizo.descricao + " " + prejuizo.ano_modelo.astype(str),
                        "Venda": prejuizo.data_venda.map(formatar_data),
                        "Dias": prejuizo.dias_em_estoque,
                        "Origem": prejuizo.origem,
                        "Vendedor": prejuizo.vendedor,
                        "Valor de venda": prejuizo.valor_venda.map(moeda),
                        "Compra ou repasse": prejuizo.custo_aquisicao.map(moeda),
                        "Preparação": prejuizo.preparacao.map(moeda),
                        "Juros": prejuizo.juros_plano.map(moeda),
                        "Margem real": prejuizo.margem_real.map(moeda),
                    }
                ),
                hide_index=True,
                column_config={
                    "Placa": st.column_config.TextColumn(width=80),
                    "Carro": st.column_config.TextColumn(width=250),
                    "Dias": st.column_config.NumberColumn(
                        width=50, help="Dias da entrada à venda."
                    ),
                    "Juros": st.column_config.TextColumn(help="Juros do plano de estoque pagos."),
                    "Margem real": st.column_config.TextColumn(help=HELP_MARGEM_REAL),
                },
            )
        st.caption("Do maior prejuízo para o menor.")

# ---- Por modelo ----
modelos = consultar("SELECT * FROM analise.margem_por_modelo ORDER BY margem_real DESC")
secao(
    "Margem real por modelo",
    f"Quanto cada modelo deixou no total {p.texto}. Laranja: menos de 5% do valor de venda.",
)
fig = barras_horizontais(
    modelos.descricao.tolist(),
    modelos.margem_real.tolist(),
    "Margem real",
    textos=[
        f"{formatar_moeda_curta(m.margem_real)} · {formatar_pct(m.pct_margem_real)}"
        for m in modelos.itertuples()
    ],
    cores=[LARANJA if v < MARGEM_BAIXA else AZUL for v in modelos.pct_margem_real],
)
mostrar(
    fig,
    pd.DataFrame(
        {
            "Modelo": modelos.descricao,
            "Vendidos": modelos.vendas,
            "Faturamento": modelos.faturamento.map(moeda),
            "Margem bruta": modelos.margem_bruta.map(moeda),
            "Margem real": modelos.margem_real.map(moeda),
            "Margem real %": modelos.pct_margem_real.map(formatar_pct),
            "Por carro": modelos.margem_real_media.map(moeda),
        }
    ),
    {
        "Modelo": st.column_config.TextColumn(width=200),
        "Margem bruta": st.column_config.TextColumn(
            help="Venda − compra (ou repasse) − preparação."
        ),
        "Margem real": st.column_config.TextColumn(help=HELP_MARGEM_REAL),
        "Margem real %": st.column_config.TextColumn(help=HELP_PCT),
        "Por carro": st.column_config.TextColumn(help="Margem real média de cada carro."),
    },
    largura=790,
)
st.caption(
    "Margem por dia no pátio e o que comprar: página Compra. Aqui, o total que cada modelo "
    "deixou no período."
)

# ---- Por origem ----
origens = consultar("SELECT * FROM analise.margem_por_origem ORDER BY margem_real_media DESC")
secao("Margem real por origem do carro", "Quanto sobrou, em média, em cada carro vendido.")
fig = barras_horizontais(
    origens.origem.tolist(),
    origens.margem_real_media.tolist(),
    "Margem real por carro",
    textos=[
        f"{moeda(o.margem_real_media)} por carro · {formatar_pct(o.pct_margem_real)}"
        for o in origens.itertuples()
    ],
    cores=[LARANJA if v < MARGEM_BAIXA else AZUL for v in origens.pct_margem_real],
)
mostrar(
    fig,
    pd.DataFrame(
        {
            "Origem": origens.origem,
            "Vendidos": origens.vendas,
            "Faturamento": origens.faturamento.map(moeda),
            "Margem real": origens.margem_real.map(moeda),
            "Margem real %": origens.pct_margem_real.map(formatar_pct),
            "Por carro": origens.margem_real_media.map(moeda),
            "Dias (mediana)": origens.dias_mediana.map(formatar_numero),
        }
    ),
    {
        "Margem real %": st.column_config.TextColumn(help=HELP_PCT),
        "Dias (mediana)": st.column_config.TextColumn(
            help="Dias da entrada à venda; metade vendeu mais rápido, metade mais devagar."
        ),
    },
    largura=710,
)
st.caption(
    "Na consignação, o carro não é da loja: a margem é a diferença entre a venda e o repasse "
    "ao dono, sem dinheiro próprio parado. Quanto a loja pagou em % da FIPE, por origem: "
    "página Compra."
)

# ---- Por vendedor ----
vendedores = consultar("SELECT * FROM analise.margem_por_vendedor ORDER BY margem_real DESC")
secao(
    "Margem real por vendedor",
    "Vendas, desconto dado na negociação e o que sobrou de cada venda.",
)
desconto_pct = vendedores.descontos / (vendedores.faturamento + vendedores.descontos)
fig = barras_horizontais(
    vendedores.vendedor.tolist(),
    vendedores.margem_real.tolist(),
    "Margem real",
    textos=[
        f"{formatar_moeda_curta(v.margem_real)} · {formatar_numero(v.vendas)} vendas"
        for v in vendedores.itertuples()
    ],
    cores=[AZUL] * len(vendedores),
)
mostrar(
    fig,
    pd.DataFrame(
        {
            "Vendedor": vendedores.vendedor,
            "Vendas": vendedores.vendas,
            "Faturamento": vendedores.faturamento.map(moeda),
            "Desconto médio": (vendedores.descontos / vendedores.vendas).map(moeda),
            "Desconto %": desconto_pct.map(formatar_pct),
            "Margem real": vendedores.margem_real.map(moeda),
            "Margem real %": vendedores.pct_margem_real.map(formatar_pct),
            "Por venda": vendedores.margem_real_media.map(moeda),
            "Comissão": vendedores.comissao.map(moeda),
        }
    ),
    {
        "Vendedor": st.column_config.TextColumn(width=160),
        "Desconto médio": st.column_config.TextColumn(
            help="Diferença média entre o último preço anunciado e o valor de venda."
        ),
        "Desconto %": st.column_config.TextColumn(
            help="Descontos em % do último preço anunciado dos carros que ele vendeu."
        ),
        "Margem real %": st.column_config.TextColumn(help=HELP_PCT),
        "Comissão": st.column_config.TextColumn(help="Já descontada da margem real."),
    },
    largura=930,
)
maior, menor = vendedores.pct_margem_real.idxmax(), vendedores.pct_margem_real.idxmin()
if maior != menor:
    v_maior, v_menor = vendedores.loc[maior], vendedores.loc[menor]
    st.caption(
        f"{v_maior.vendedor} ficou com {formatar_pct(v_maior.pct_margem_real)} do valor de "
        f"venda de margem real (desconto de {formatar_pct(desconto_pct[maior])}); "
        f"{v_menor.vendedor}, com {formatar_pct(v_menor.pct_margem_real)} (desconto de "
        f"{formatar_pct(desconto_pct[menor])}). A margem também depende dos carros que cada "
        "um vendeu, não só do desconto. Conversão de leads por vendedor: página Funil e portais."
    )

# ---- Todos os carros vendidos ----
secao(
    "Todos os carros vendidos", f"{p.texto.capitalize()}, da venda mais recente para a mais antiga."
)
lista = carros.sort_values("data_venda", ascending=False)
with area_larga("tabela_vendidos", 1720):
    st.dataframe(
        pd.DataFrame(
            {
                "Venda": lista.data_venda.map(formatar_data),
                "Placa": lista.placa,
                "Carro": lista.descricao + " " + lista.ano_modelo.astype(str),
                "Origem": lista.origem,
                "Vendedor": lista.vendedor,
                "Pagamento": lista.forma_pagamento,
                "Dias": lista.dias_em_estoque,
                "Anunciado": lista.preco_inicial.map(moeda),
                "Valor de venda": lista.valor_venda.map(moeda),
                "Compra ou repasse": lista.custo_aquisicao.map(moeda),
                "Preparação": lista.preparacao.map(moeda),
                "Retorno do banco": lista.retorno_banco.map(moeda),
                "Juros": lista.juros_plano.map(moeda),
                "Comissão": lista.comissao.map(moeda),
                "Margem real": lista.margem_real.map(moeda),
                "Margem real %": lista.pct_margem_real.map(formatar_pct),
            }
        ),
        hide_index=True,
        column_config={
            "Placa": st.column_config.TextColumn(width=80),
            "Carro": st.column_config.TextColumn(width=250),
            "Dias": st.column_config.NumberColumn(width=50, help="Dias da entrada à venda."),
            "Anunciado": st.column_config.TextColumn(help="Primeiro preço anunciado."),
            "Juros": st.column_config.TextColumn(help="Juros do plano de estoque pagos."),
            "Margem real": st.column_config.TextColumn(help=HELP_MARGEM_REAL),
            "Margem real %": st.column_config.TextColumn(help=HELP_PCT),
        },
    )
link_pagina("financiamento", "Quanto os bancos devolvem nas vendas financiadas")
