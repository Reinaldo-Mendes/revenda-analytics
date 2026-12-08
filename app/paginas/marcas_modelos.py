"""Marcas e modelos: o que a loja vende, em visão geral (mix de vendas do período).

Fonte: src/sql/11_metricas_mix.sql. "Modelo" aqui é o nome comercial sem a versão (Onix,
HB20); as outras páginas mostram cada versão (Onix 1.0 LT). Cada recorte soma o total de
carros vendidos e a margem real do período (testado).
"""

import pandas as pd
import streamlit as st

from componentes import cabecalho, link_pagina, secao, seletor_periodo
from dados import calcular, consultar
from diagnostico import modelos_ate_metade, periodo
from formatacao import formatar_moeda, formatar_moeda_curta, formatar_numero, formatar_pct
from graficos import NEUTRO, SERIES, barras_horizontais, dispersao, mostrar

AZUL, LARANJA = SERIES[0], SERIES[1]
MARGEM_BAIXA = 0.05  # abaixo de 5% do valor de venda: o mesmo corte das páginas Compra e Vendas
QTD_DESTAQUES = 3  # melhores, piores e os que mais vendem, nas frases
HELP_MARGEM = (
    "Margem real: venda − compra (ou repasse) − preparação + retorno do banco − juros do plano "
    "de estoque − comissão."
)


def moeda(valor: float) -> str:
    """R$ sem centavos, para tabelas."""
    return formatar_moeda(valor, 0)


def lista(nomes: list[str]) -> str:
    """['A', 'B', 'C'] -> 'A, B e C'."""
    return nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + " e " + nomes[-1]


def dias(valor: float) -> str:
    """Mediana de dias no pátio, sem casas decimais."""
    return f"{formatar_numero(round(valor))} dias"


cabecalho("Marcas e modelos", "O que a loja vende: marcas, modelos e categorias.")
seletor_periodo()  # antes das consultas: elas leem o período escolhido
p = calcular("periodo", periodo)
marcas = consultar("SELECT * FROM analise.vendas_por_marca")
if marcas.empty:
    st.info(f"Nenhum carro vendido {p.texto}. Escolha um período maior.")
    st.stop()
modelos = consultar("SELECT * FROM analise.vendas_por_modelo")
categorias = consultar("SELECT * FROM analise.vendas_por_categoria")
vendidos = int(marcas.vendas.sum())
pct_loja = marcas.margem_real.sum() / marcas.faturamento.sum()
versoes = int(modelos.versoes.sum())
st.caption(
    "Modelo: o nome comercial, sem a versão (Onix, HB20, Gol). As páginas Compra e Vendas e "
    "margem mostram cada versão (Onix 1.0 LT, Onix 1.0 Turbo Premier)."
)

# ---- Números gerais ----
col1, col2 = st.columns(2)
col1.metric("Carros vendidos", formatar_numero(vendidos), border=True)
col2.metric("Marcas", formatar_numero(len(marcas)), border=True)
col1, col2 = st.columns(2)
col1.metric(
    "Modelos diferentes",
    formatar_numero(len(modelos)),
    f"{formatar_numero(versoes)} versões",
    delta_color="off",
    delta_arrow="off",
    border=True,
    help="Modelos com pelo menos um carro vendido no período. Versão: o modelo com motor e "
    "acabamento (ex.: Onix 1.0 LT).",
)
categoria = categorias.iloc[0]
col2.metric(
    "Categoria que mais vende",
    categoria.categoria,
    f"{formatar_pct(categoria.pct_vendas, 0)} dos carros vendidos",
    delta_color="off",
    delta_arrow="off",
    border=True,
)

# ---- Destaques ----
secao("Destaques", f"Os carros vendidos {p.texto}.")
mais = marcas.iloc[0]
poucos = marcas[marcas.vendas == marcas.vendas.min()]
topo = modelos.head(QTD_DESTAQUES)
por_margem = modelos.sort_values("margem_real", ascending=False)
melhores = por_margem.head(QTD_DESTAQUES)
piores = por_margem.tail(QTD_DESTAQUES).iloc[::-1] if len(modelos) > QTD_DESTAQUES * 2 else None
metade = modelos_ate_metade(modelos.vendas.tolist())  # mesma conta do cartão da Visão geral
frases = [
    f"**Marca que mais vende:** {mais.marca}, com {formatar_numero(mais.vendas)} carros "
    f"({formatar_pct(mais.pct_vendas, 0)} dos carros vendidos)."
    + (
        f" **Menos vende:** {lista(poucos.marca.tolist())} "
        f"({formatar_numero(poucos.vendas.iloc[0])} "
        f"{'carro' if poucos.vendas.iloc[0] == 1 else 'carros'}"
        f"{' cada' if len(poucos) > 1 else ''})."
        if len(marcas) > 1
        else ""
    ),
    f"**Modelos que mais vendem:** {lista(topo.nome.tolist())}: juntos, "
    f"{formatar_numero(topo.vendas.sum())} carros ({formatar_pct(topo.pct_vendas.sum(), 0)} dos "
    f"carros vendidos). Metade das vendas veio de {formatar_numero(metade)} dos "
    f"{formatar_numero(len(modelos))} modelos.",
    "**Os que mais deixaram dinheiro:** "
    + lista([f"{m.nome} ({formatar_moeda_curta(m.margem_real)})" for m in melhores.itertuples()])
    + " de margem real no total.",
]
if piores is not None:
    frases.append(
        "**Os que menos deixaram:** "
        + lista(
            [
                f"{m.nome} ({formatar_moeda_curta(m.margem_real)} em "
                f"{formatar_numero(m.vendas)} {'carro' if m.vendas == 1 else 'carros'}, "
                f"{dias(m.dias_mediana)} no pátio)"
                for m in piores.itertuples()
            ]
        )
        + "."
    )
st.markdown("\n".join(f"- {f}" for f in frases))
st.caption(
    "Total de margem real = quantidade vendida × margem de cada carro: mostra quanto cada modelo "
    "rendeu à loja no período, não o que vale comprar agora (isso está na página Compra, que "
    "considera também o tempo parado no pátio)."
)

# ---- Marcas ----
secao("Carros vendidos por marca", "Participação de cada marca nas vendas.")
fig = barras_horizontais(
    marcas.marca.tolist(),
    marcas.vendas.tolist(),
    "Carros vendidos",
    formato="%{x} carros",
    textos=[
        f"{formatar_numero(m.vendas)} · {formatar_pct(m.pct_vendas, 0)}"
        for m in marcas.itertuples()
    ],
    cores=[AZUL] * len(marcas),
)
mostrar(
    fig,
    pd.DataFrame(
        {
            "Marca": marcas.marca,
            "Vendidos": marcas.vendas,
            "% dos vendidos": marcas.pct_vendas.map(formatar_pct),
            "Modelos": marcas.modelos,
            "Faturamento": marcas.faturamento.map(moeda),
            "Margem real": marcas.margem_real.map(moeda),
            "Margem real %": marcas.pct_margem_real.map(formatar_pct),
            "Dias no pátio": marcas.dias_mediana.round().astype(int),
        }
    ),
    {
        "Marca": st.column_config.TextColumn(width=130),
        "Modelos": st.column_config.NumberColumn(help="Modelos da marca vendidos no período."),
        "Margem real": st.column_config.TextColumn(help=HELP_MARGEM),
        "Margem real %": st.column_config.TextColumn(help="Margem real em % do valor de venda."),
        "Dias no pátio": st.column_config.NumberColumn(
            help="Mediana: metade dos carros da marca vendeu em até esse número de dias."
        ),
    },
    largura=860,
)

# ---- Modelos ----
secao("Carros vendidos por modelo", "Do que mais vende para o que menos vende.")
fig = barras_horizontais(
    modelos.nome.tolist(),
    modelos.vendas.tolist(),
    "Carros vendidos",
    formato="%{x} carros",
    textos=[
        f"{formatar_numero(m.vendas)} · {formatar_pct(m.pct_vendas, 0)}"
        for m in modelos.itertuples()
    ],
    cores=[AZUL] * len(modelos),
)
mostrar(fig)
st.caption(
    f"Porcentagem: dos {formatar_numero(vendidos)} carros vendidos {p.texto}. A tabela com a "
    "margem de cada modelo está no gráfico seguinte."
)

# ---- Quanto vende x quanto deixa ----
secao(
    "Quanto vende × quanto deixa",
    "Cada ponto é um modelo. Horizontal: carros vendidos; vertical: margem real em % do valor "
    "de venda. Laranja: menos de 5%.",
)
pontos = modelos.assign(
    x=modelos.vendas,
    y=modelos.pct_margem_real * 100,
    texto=[
        f"<b>{m.nome}</b><br>{formatar_numero(m.vendas)} vendidos · "
        f"{formatar_pct(m.pct_margem_real)} de margem real<br>"
        f"{formatar_moeda_curta(m.margem_real)} no total · {dias(m.dias_mediana)} no pátio"
        for m in modelos.itertuples()
    ],
)
baixa = pontos[pontos.pct_margem_real < MARGEM_BAIXA]
demais = pontos[pontos.pct_margem_real >= MARGEM_BAIXA]
fig = dispersao({"5% ou mais": demais, "Menos de 5%": baixa}, cores=[AZUL, LARANJA])
# nome escrito só nos modelos dos destaques (os outros, no toque): 17 nomes se sobreporiam
citados = set(topo.nome) | set(melhores.nome) | (set(piores.nome) if piores is not None else set())
escritos = pontos[pontos.nome.isin(citados)]
faixa_x = max(pontos.x.max() - pontos.x.min(), 1)
faixa_y = max(pontos.y.max() - pontos.y.min(), 1)


def posicao(ponto) -> str:
    """Nome em cima do ponto (embaixo, se outro nome escrito está perto e mais alto)."""
    vizinhos = escritos[
        (escritos.nome != ponto.nome)
        & ((escritos.x - ponto.x).abs() < 0.15 * faixa_x)
        & ((escritos.y - ponto.y).abs() < 0.15 * faixa_y)
        # mais alto; em empate, a ordem do nome decide (só um dos dois desce)
        & ((escritos.y > ponto.y) | ((escritos.y == ponto.y) & (escritos.nome < ponto.nome)))
    ]
    vertical = "bottom" if len(vizinhos) else "top"
    # perto das bordas, o nome vai para dentro do gráfico em vez de ficar centrado
    if ponto.x > pontos.x.max() - 0.15 * faixa_x:
        return f"{vertical} left"
    if ponto.x < pontos.x.min() + 0.15 * faixa_x:
        return f"{vertical} right"
    return f"{vertical} center"


for traco, grupo in zip(fig.data, (demais, baixa), strict=True):
    traco.update(
        mode="markers+text",
        text=[n if n in citados else "" for n in grupo.nome],
        textposition=[posicao(g) for g in grupo.itertuples()],
    )
media_vendas = vendidos / len(modelos)
fig.add_hline(y=pct_loja * 100, line={"color": NEUTRO, "width": 1, "dash": "dot"})
fig.add_vline(x=media_vendas, line={"color": NEUTRO, "width": 1, "dash": "dot"})
fig.update_yaxes(ticksuffix="%", tickformat=",.0f")
fig.update_xaxes(rangemode="tozero")
folga = 2.5  # pontos percentuais: espaço para o nome escrito abaixo de um ponto perto de 0%
fig.update_yaxes(range=[min(pontos.y.min(), 0) - folga, pontos.y.max() + folga])
mostrar(
    fig,
    pd.DataFrame(
        {
            "Modelo": modelos.nome,
            "Categoria": modelos.categoria,
            "Vendidos": modelos.vendas,
            "Versões": modelos.versoes,
            "Faturamento": modelos.faturamento.map(moeda),
            "Margem real": modelos.margem_real.map(moeda),
            "Margem real %": modelos.pct_margem_real.map(formatar_pct),
            "Por carro": modelos.margem_real_media.map(moeda),
            "Dias no pátio": modelos.dias_mediana.round().astype(int),
        }
    ),
    {
        "Modelo": st.column_config.TextColumn(width=170),
        "Categoria": st.column_config.TextColumn(width=120),
        "Margem real": st.column_config.TextColumn(help=HELP_MARGEM),
        "Margem real %": st.column_config.TextColumn(help="Margem real em % do valor de venda."),
        "Por carro": st.column_config.TextColumn(help="Margem real média de cada carro."),
        "Dias no pátio": st.column_config.NumberColumn(
            help="Mediana: metade dos carros do modelo vendeu em até esse número de dias."
        ),
    },
    largura=1000,
)
st.caption(
    f"Linhas pontilhadas: a margem da loja toda ({formatar_pct(pct_loja)} do valor de venda) e a "
    f"média de {formatar_numero(media_vendas, 1)} carros vendidos por modelo. Acima e à direita: "
    "vende muito e deixa bem. Abaixo e à esquerda: vende pouco e deixa pouco. Nome escrito: os "
    "modelos citados nos destaques; os outros aparecem ao tocar no ponto."
)

# ---- Categorias ----
secao("Por categoria", "Hatches, SUVs, picapes e sedãs: quanto cada tipo de carro vende e deixa.")
st.dataframe(
    pd.DataFrame(
        {
            "Categoria": categorias.categoria,
            "Vendidos": categorias.vendas,
            "% dos vendidos": categorias.pct_vendas.map(formatar_pct),
            "Modelos": categorias.modelos,
            "Margem real": categorias.margem_real.map(moeda),
            "Margem real %": categorias.pct_margem_real.map(formatar_pct),
            "Dias no pátio": categorias.dias_mediana.round().astype(int),
        }
    ),
    hide_index=True,
    column_config={
        "Categoria": st.column_config.TextColumn(width=130),
        "Margem real": st.column_config.TextColumn(help=HELP_MARGEM),
        "Margem real %": st.column_config.TextColumn(help="Margem real em % do valor de venda."),
        "Dias no pátio": st.column_config.NumberColumn(
            help="Mediana: metade dos carros da categoria vendeu em até esse número de dias."
        ),
    },
)
link_pagina("compra", "O que comprar: modelos que giram rápido e deixam boa margem")
link_pagina("vendas_margem", "Margem real de cada versão e de cada carro vendido")
