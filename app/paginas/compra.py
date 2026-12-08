"""Compra: o que comprar, o que evitar e quanto pagar na avaliação de um carro na troca.

Tudo sai dos carros VENDIDOS no período escolhido (src/sql/07_metricas_compra.sql). A regra de
classificação (Comprar / Evitar) é a mesma do achado "Modelos que não compensam" da Visão geral.
"""

import pandas as pd
import streamlit as st

from componentes import ESCOLHA, cabecalho, link_pagina, secao, seletor_periodo
from dados import calcular, consultar, referencia
from diagnostico import periodo
from formatacao import formatar_data, formatar_moeda, formatar_numero, formatar_pct
from graficos import NEUTRO, SERIES, barras_horizontais, mostrar

AZUL, LARANJA = SERIES[0], SERIES[1]
COR = {"Comprar": AZUL, "Evitar": LARANJA, "Neutro": NEUTRO, "Poucos dados": NEUTRO}
HELP_LUCRO_DIA = (
    "Margem real ÷ dias no pátio, somando todos os carros vendidos do grupo. Junta giro e "
    "margem num número só: quanto o carro deixa por dia que ocupa a vaga."
)
HELP_DIAS = "Dias da entrada à venda. Mediana: metade vendeu mais rápido, metade mais devagar."


def rotulo_barra(linha: pd.Series) -> str:
    """'R$ 543/dia · Comprar': valor e recomendação escritos (a cor nunca vem sozinha)."""
    return f"{formatar_moeda(linha.lucro_por_dia, 0)}/dia · {linha.recomendacao}"


def tabela_grupo(dados: pd.DataFrame, nome: str, chave: str) -> pd.DataFrame:
    """Tabela dos números de cada grupo (modelo, faixa de preço ou idade)."""
    return pd.DataFrame(
        {
            nome: dados[chave],
            "Recomendação": dados.recomendacao,
            "Vendidos": dados.vendas,
            "Dias (mediana)": dados.dias_mediana.map(formatar_numero),
            "Margem real": dados.pct_margem_real.map(formatar_pct),
            "Margem por carro": dados.margem_real_media.map(lambda v: formatar_moeda(v, 0)),
            "Lucro por dia": dados.lucro_por_dia.map(lambda v: formatar_moeda(v, 0)),
        }
    )


COLUNAS_GRUPO = {
    "Recomendação": st.column_config.TextColumn(width=110),
    "Vendidos": st.column_config.NumberColumn(width=70),
    "Dias (mediana)": st.column_config.TextColumn(width=90, help=HELP_DIAS),
    "Margem real": st.column_config.TextColumn(help="Margem real em % do valor de venda."),
    "Margem por carro": st.column_config.TextColumn(help="Margem real média de cada carro."),
    "Lucro por dia": st.column_config.TextColumn(help=HELP_LUCRO_DIA),
}


def grafico_grupo(dados: pd.DataFrame, chave: str, nome: str) -> None:
    """Barras de lucro por dia, uma por grupo, na cor da recomendação, e a tabela.

    As linhas pontilhadas são os limites da classificação: a cor segue o tamanho da barra.
    """
    fig = barras_horizontais(
        dados[chave].tolist(),
        dados.lucro_por_dia.tolist(),
        "Lucro por dia",
        textos=[rotulo_barra(r) for _, r in dados.iterrows()],
        cores=[COR[r] for r in dados.recomendacao],
    )
    for limite in (ref.limite_comprar, ref.limite_evitar):
        fig.add_vline(x=limite, line={"color": NEUTRO, "dash": "dot", "width": 1})
    mostrar(
        fig,
        tabela_grupo(dados, nome, chave),
        {nome: st.column_config.TextColumn(width=200)} | COLUNAS_GRUPO,
    )


cabecalho("Compra", "O que comprar, o que evitar e quanto pagar numa troca.")
seletor_periodo()  # antes das consultas: elas leem o período escolhido
p = calcular("periodo", periodo)
parametros = consultar("SELECT * FROM analise.parametros").iloc[0]
ref_dados = referencia()  # data mais recente dos dados (a "situação" do estoque)
ref = consultar("SELECT * FROM analise.referencia_compra").iloc[0]  # limites da classificação
loja = consultar(
    """
    SELECT count(*) AS vendas, sum(margem_real) / sum(valor_venda) AS pct,
        median(dias_em_estoque) AS dias
    FROM analise.margem_carros
    """
).iloc[0]
if not loja.vendas:
    st.info(f"Nenhum carro vendido {p.texto}. Escolha um período maior.")
    st.stop()

minimo = int(parametros.vendas_minimas)
st.markdown(
    f"Base: os **{formatar_numero(loja.vendas)} carros vendidos {p.texto}**. Na loja toda, "
    f"eles ficaram {formatar_numero(loja.dias)} dias no pátio (mediana) e deixaram "
    f"{formatar_pct(loja.pct)} do valor de venda de margem real."
)
st.markdown(
    f"**Como cada grupo é classificado:** pelo **lucro por dia** no pátio, o número das barras. "
    f"Na loja toda, os carros deixaram {formatar_moeda(ref.lucro_por_dia_loja, 0)} por dia. "
    f"**Comprar** (azul): {formatar_moeda(ref.limite_comprar, 0)} por dia ou mais "
    f"({formatar_pct(parametros.fator_comprar, 0)} do da loja). **Evitar** (laranja): menos de "
    f"{formatar_moeda(ref.limite_evitar, 0)} por dia "
    f"({formatar_pct(parametros.fator_evitar, 0)} do da loja) ou margem real abaixo de "
    f"{formatar_pct(ref.margem_minima, 0)} do valor de venda. **Neutro** (cinza): entre os dois. "
    f"As linhas pontilhadas marcam os dois limites. Grupos com menos de {minimo} carros "
    "vendidos ficam como **Poucos dados**."
)
with st.expander("Por que lucro por dia"):
    st.markdown(
        "O lucro por dia é a margem real dividida pelos dias que os carros ficaram no pátio. "
        "Junta giro e margem num número só: um carro que deixa R$ 10 mil em 20 dias rende "
        "mais para a loja do que um que deixa R$ 12 mil em 100 dias, porque a vaga e o "
        "dinheiro voltam antes para o próximo carro. Por isso um modelo que demora um pouco "
        "mais, mas deixa bem mais margem, pode ficar acima de um que vende rápido com margem "
        "apertada. Os limites são relativos à própria loja: mudam com o período escolhido."
    )

# ---- Modelos ----
modelos = consultar("SELECT * FROM analise.compra_por_modelo ORDER BY lucro_por_dia DESC")
secao(
    "Modelos: o que comprar e o que evitar",
    f"Lucro por dia no pátio de cada modelo vendido {p.texto}, do maior para o menor.",
)
grafico_grupo(modelos, "descricao", "Modelo")
comprar = modelos[modelos.recomendacao == "Comprar"]
evitar = modelos[modelos.recomendacao == "Evitar"]
frases = []
if not comprar.empty:
    frases.append(
        f"**Comprar:** {formatar_numero(len(comprar))} modelos, com "
        f"{formatar_numero(comprar.vendas.sum())} dos {formatar_numero(loja.vendas)} carros "
        f"vendidos ({formatar_pct(comprar.vendas.sum() / loja.vendas)} dos carros vendidos)."
    )
if not evitar.empty:
    no_patio = int(evitar.em_estoque.sum())
    frases.append(
        f"**Evitar:** {', '.join(evitar.descricao)}"
        + (
            f"; em {formatar_data(ref_dados.data_referencia)} havia {formatar_numero(no_patio)} "
            "carros desses modelos no pátio."
            if no_patio
            else "."
        )
    )
if frases:
    st.markdown("  \n".join(frases))
with st.expander(f"No pátio em {formatar_data(ref_dados.data_referencia)}, por modelo"):
    st.dataframe(
        pd.DataFrame(
            {
                "Modelo": modelos.descricao,
                "Recomendação": modelos.recomendacao,
                "No pátio": modelos.em_estoque,
                "Parados": modelos.parados,
            }
        ),
        hide_index=True,
        column_config={
            "Modelo": st.column_config.TextColumn(width=200),
            "Parados": st.column_config.NumberColumn(help="No pátio há mais de 90 dias."),
        },
    )
    st.caption(
        f"Situação em {formatar_data(ref_dados.data_referencia)} (dados até essa data), igual "
        "à página Estoque (não depende do período)."
    )

# ---- Faixa de preço e idade ----
secao(
    "Faixa de preço e idade do carro",
    "Os mesmos números, agrupados pelo valor de venda e pela idade do carro quando entrou.",
)
aba_preco, aba_idade = st.tabs(["Faixa de preço", "Idade do carro"])
with aba_preco:
    faixas = consultar("SELECT * FROM analise.compra_por_faixa_preco ORDER BY ordem")
    grafico_grupo(faixas, "chave", "Faixa de preço")
    st.caption("Faixa pelo valor de venda do carro.")
with aba_idade:
    idades = consultar("SELECT * FROM analise.compra_por_idade ORDER BY ordem")
    grafico_grupo(idades, "chave", "Idade do carro")
    st.caption("Idade = ano da entrada na loja − ano do modelo.")


# ---- Origem: quanto se pagou em relação à FIPE ----
def secao_origem() -> None:
    """Quanto a loja pagou em % da FIPE, por origem (precisa da FIPE na entrada)."""
    origens = consultar("SELECT * FROM analise.pago_por_origem")
    secao(
        "Quanto a loja pagou, por origem do carro",
        "Valor pago em % da FIPE do dia da entrada. Na consignação, o repasse ao dono.",
    )
    if origens.empty:
        st.info(
            "Sem a tabela FIPE (fipe.csv) ou sem vendas no período: esta parte precisa do valor "
            "FIPE de cada carro na entrada.",
            icon=":material/info:",
        )
        return
    st.caption(
        "FIPE: tabela da Fundação Instituto de Pesquisas Econômicas com o preço médio de cada "
        "veículo, atualizada todo mês."
    )
    fig = barras_horizontais(
        origens.origem.tolist(),
        (origens.pct_pago_fipe * 100).tolist(),
        "Pago",
        formato="%{x:.1f}% da FIPE",
        textos=[f"{formatar_pct(v)} da FIPE" for v in origens.pct_pago_fipe],
        cores=[NEUTRO] * len(origens),
    )
    mostrar(
        fig,
        pd.DataFrame(
            {
                "Origem": origens.origem,
                "Vendidos": origens.vendas,
                "Pago (% da FIPE)": origens.pct_pago_fipe.map(formatar_pct),
                "Margem real": origens.pct_margem_real.map(formatar_pct),
            }
        ),
        {"Margem real": st.column_config.TextColumn(help="Margem real em % do valor de venda.")},
    )
    mais_barata, mais_cara = origens.iloc[0], origens.iloc[-1]
    st.caption(
        f"{mais_barata.origem}: a loja pagou {formatar_pct(mais_barata.pct_pago_fipe)} da FIPE e "
        f"ficou com {formatar_pct(mais_barata.pct_margem_real)} do valor de venda de margem real. "
        f"{mais_cara.origem}: {formatar_pct(mais_cara.pct_pago_fipe)} da FIPE e "
        f"{formatar_pct(mais_cara.pct_margem_real)} de margem real. Margem por origem em detalhe "
        "na página Vendas e margem."
    )


# ---- Avaliação de troca ----
def secao_troca() -> None:
    """Valor máximo a pagar numa troca, em % da FIPE (precisa da FIPE na entrada)."""
    troca = consultar("SELECT * FROM analise.avaliacao_troca ORDER BY descricao")
    secao(
        "Quanto pagar num carro na troca",
        "Valor máximo para a avaliação, calculado com o que aconteceu com o mesmo modelo: preço "
        "de venda, preparação, juros, comissão e retorno do banco, todos em % da FIPE.",
    )
    if troca.empty:
        st.info(
            "Sem a tabela FIPE (fipe.csv) ou sem vendas no período: esta parte precisa do valor "
            "FIPE de cada carro na entrada.",
            icon=":material/info:",
        )
        return
    col1, col2 = st.columns(2)
    escolhido = col1.selectbox("Modelo", troca.descricao, key="troca_modelo", placeholder=ESCOLHA)
    linha = troca[troca.descricao == escolhido].iloc[0]
    # a FIPE do mês mais recente de todos os modelos (uma consulta só, com cache); o filtro
    # pelo modelo é feito no pandas: o código do modelo vem dos dados e nunca entra no SQL
    fipe_atual = consultar(
        """
        SELECT id_modelo, ano_modelo, valor_fipe::DOUBLE AS valor_fipe
        FROM limpo.fipe
        WHERE mes_referencia = (SELECT max(mes_referencia) FROM limpo.fipe)
        """
    )
    anos_fipe = fipe_atual[fipe_atual.id_modelo == linha.id_modelo].sort_values(
        "ano_modelo", ascending=False
    )
    if anos_fipe.empty:
        st.info(f"Sem valor FIPE recente para o {escolhido} na tabela FIPE enviada.")
        return
    ano = col2.selectbox(
        "Ano do modelo", anos_fipe.ano_modelo, key="troca_ano", placeholder=ESCOLHA
    )
    fipe = anos_fipe[anos_fipe.ano_modelo == ano].iloc[0]
    maximo = linha.pct_maximo_fipe * fipe.valor_fipe

    col1, col2 = st.columns(2)
    col1.metric("FIPE atual", formatar_moeda(fipe.valor_fipe, 0), border=True)
    col2.metric(
        f"Pagar no máximo ({formatar_pct(linha.pct_maximo_fipe)} da FIPE)",
        formatar_moeda(maximo, 0),
        border=True,
        help=f"Para sobrar {formatar_pct(parametros.margem_alvo, 0)} do valor de venda de margem "
        "real, com carro em estado e quilometragem normais para o ano.",
    )
    if not linha.dados_suficientes:
        st.warning(
            f"Só {formatar_numero(linha.vendas)} {escolhido} vendidos {p.texto}: use o valor como "
            "referência fraca ou escolha um período maior."
        )
    conta = [
        ("Venda esperada", linha.pct_venda_fipe),
        ("− Preparação", -linha.pct_preparacao_fipe),
        ("− Juros do plano de estoque", -linha.pct_juros_fipe),
        ("− Comissão do vendedor", -linha.pct_comissao_fipe),
        ("+ Retorno do banco", linha.pct_retorno_fipe),
        (
            f"− Margem desejada ({formatar_pct(parametros.margem_alvo, 0)} da venda)",
            -linha.pct_margem_alvo_fipe,
        ),
        ("= Máximo a pagar", linha.pct_maximo_fipe),
    ]
    st.dataframe(
        pd.DataFrame(
            {
                "Conta": [nome for nome, _ in conta],
                # o sinal já está no nome da linha: os valores aparecem sem sinal
                "% da FIPE": [formatar_pct(abs(v)) for _, v in conta],
                "Neste carro": [formatar_moeda(abs(v) * fipe.valor_fipe, 0) for _, v in conta],
            }
        ),
        hide_index=True,
        column_config={"Conta": st.column_config.TextColumn(width=260)},
    )
    pago = linha.pct_pago_fipe
    st.caption(
        f"Média dos {formatar_numero(linha.vendas)} {escolhido} vendidos {p.texto}. Por eles, a "
        f"loja pagou em média {formatar_pct(pago)} da FIPE"
        + (
            f", **acima** do máximo: a margem ficou abaixo dos "
            f"{formatar_pct(parametros.margem_alvo, 0)} desejados."
            if pago > linha.pct_maximo_fipe
            else "."
        )
    )
    with st.expander("Máximo a pagar de todos os modelos"):
        st.dataframe(
            pd.DataFrame(
                {
                    "Modelo": troca.descricao,
                    "Vendidos": troca.vendas,
                    "Pagar no máximo": troca.pct_maximo_fipe.map(
                        lambda v: f"{formatar_pct(v)} da FIPE"
                    ),
                    "Pago em média": troca.pct_pago_fipe.map(
                        lambda v: f"{formatar_pct(v)} da FIPE"
                    ),
                    "Vendido em média": troca.pct_venda_fipe.map(
                        lambda v: f"{formatar_pct(v)} da FIPE"
                    ),
                }
            ),
            hide_index=True,
            column_config={
                "Modelo": st.column_config.TextColumn(width=200),
                "Pago em média": st.column_config.TextColumn(
                    help="Na consignação, o repasse ao dono."
                ),
            },
        )


secao_origem()
secao_troca()
link_pagina("estoque", "Ver os carros parados no pátio")
