"""Vendedores: como cada um vende, comparado com a equipe, e o que fazer nesta semana.

Fonte: src/sql/12_metricas_vendedores.sql, que parte das mesmas views das páginas Funil e
portais, Vendas e margem e Financiamento: os números que aparecem lá batem com os daqui.
A "equipe" é a loja toda (soma de todos os vendedores), não a média simples entre eles.
"""

import pandas as pd
import streamlit as st

from componentes import cabecalho, link_pagina, secao, seletor_periodo
from dados import calcular, consultar, referencia
from diagnostico import periodo
from formatacao import (
    formatar_data,
    formatar_mes,
    formatar_minutos,
    formatar_moeda,
    formatar_moeda_curta,
    formatar_numero,
    formatar_pct,
)
from graficos import NEUTRO, SERIES, barras_horizontais, linhas, mapa_de_calor, mostrar

AZUL, LARANJA = SERIES[0], SERIES[1]
PIOR = 0.20  # "muito pior que a equipe": 20% pior que o valor da loja toda (fica laranja)
POUCOS = "Poucos dados"
DIAS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]  # isodow: 1 = segunda


def moeda(valor: float) -> str:
    """R$ sem centavos, ou '—' sem valor."""
    return "—" if pd.isna(valor) else formatar_moeda(valor, 0)


def pct(valor: float) -> str:
    """Percentual com uma casa, ou '—' sem valor."""
    return "—" if pd.isna(valor) else formatar_pct(valor)


def pontos_percentuais(valor: float) -> str:
    """1.23 -> '+1,2 p.p.'; -0.5 -> '−0,5 p.p.' (p.p. = pontos percentuais)."""
    return f"{'+' if valor >= 0 else '−'}{formatar_numero(abs(valor), 1)} p.p."


def muito_pior(valor: float, equipe: float, maior_e_melhor: bool) -> bool:
    """True quando o valor está mais de PIOR (20%) pior que o da equipe."""
    if pd.isna(valor) or pd.isna(equipe) or not equipe:
        return False
    if maior_e_melhor:
        return valor < equipe * (1 - PIOR)
    return valor > equipe * (1 + PIOR)


cabecalho("Vendedores", "Como cada vendedor vende, comparado com a equipe toda.")
seletor_periodo()  # antes das consultas: elas leem o período escolhido
p = calcular("periodo", periodo)
parametros = consultar("SELECT * FROM analise.parametros").iloc[0]
MIN_LEADS, MIN_VENDAS = int(parametros.leads_minimos), int(parametros.vendas_minimas)
st.caption(
    f"Diferenças entre vendedores com poucos dados podem ser acaso. Com menos de {MIN_LEADS} "
    f"leads ou {MIN_VENDAS} vendas {p.texto}, a métrica aparece como **{POUCOS}**. Equipe: a "
    "loja toda, somando os vendedores."
)

ficha = consultar("SELECT * FROM analise.vendedores_ficha")
equipe = ficha[ficha.equipe].iloc[0]
vendedores = ficha[~ficha.equipe]
if not equipe.vendas and not equipe.leads:
    st.info(f"Nenhuma venda nem lead {p.texto}. Escolha um período maior.")
    st.stop()

# ---- 1. Ficha dos vendedores ----
secao(
    "Ficha dos vendedores",
    f"{p.texto.capitalize()}. Laranja (com ⚠): mais de {formatar_pct(PIOR, 0)} pior que a equipe.",
)
# (rótulo, coluna, formato, base "vendas" ou "leads", maior é melhor? None = não compara)
METRICAS = [
    ("Carros vendidos", "vendas", formatar_numero, "vendas", None),
    ("Margem real", "margem_real", moeda, "vendas", None),
    ("Margem real por carro", "margem_real_media", moeda, "vendas", True),
    ("Margem real (% do valor de venda)", "pct_margem_real", pct, "vendas", True),
    ("Conversão (% dos leads que viraram venda)", "conversao_lead_venda", pct, "leads", True),
    ("Primeira resposta (mediana)", "mediana_minutos_resposta", formatar_minutos, "leads", False),
    ("Leads sem resposta (% dos leads)", "pct_sem_resposta", pct, "leads", False),
    ("Desconto médio na negociação", "desconto_medio", moeda, "vendas", False),
    ("Desconto (% do último preço anunciado)", "pct_desconto", pct, "vendas", False),
    ("Vendas financiadas (% das vendas)", "pct_vendas_financiadas", pct, "vendas", True),
    ("Retorno do banco gerado", "retorno", moeda, "vendas", None),
    ("Retorno do banco por venda", "retorno_por_venda", moeda, "vendas", True),
]


def celula(linha: pd.Series, coluna: str, formato, base: str, maior_e_melhor) -> tuple[str, bool]:
    """Texto da célula e se ela fica em destaque (laranja)."""
    if base == "vendas" and linha.vendas < MIN_VENDAS:
        return POUCOS, False
    if base == "leads" and linha.leads < MIN_LEADS:
        return POUCOS, False
    valor = linha[coluna]
    if pd.isna(valor):
        return "—", False
    texto = formato(valor)
    if maior_e_melhor is None or linha.equipe:
        return texto, False
    alerta = muito_pior(valor, equipe[coluna], maior_e_melhor)
    return (f"⚠ {texto}" if alerta else texto), alerta


textos, destaques = {}, {}
for _, v in [*vendedores.iterrows(), (None, equipe)]:
    pares = [celula(v, c, f, b, m) for _, c, f, b, m in METRICAS]
    textos[v.vendedor] = [t for t, _ in pares]
    destaques[v.vendedor] = [d for _, d in pares]
tabela_ficha = pd.DataFrame(textos, index=[r for r, *_ in METRICAS])
marcas = pd.DataFrame(destaques, index=tabela_ficha.index)
st.dataframe(
    tabela_ficha.style.apply(
        lambda _: marcas.map(lambda d: f"color: {LARANJA}; font-weight: 600" if d else ""),
        axis=None,
    ),
    column_config={"_index": st.column_config.TextColumn("Métrica", width=300)},
    height=35 * (len(tabela_ficha) + 1) + 3,  # todas as linhas, sem rolagem
)
alertas = [
    f"{v} ({', '.join(r.lower() for r, d in zip(tabela_ficha.index, marcas[v], strict=True) if d)})"
    for v in vendedores.vendedor
    if marcas[v].any()
]
st.caption(
    "Mais de 20% pior que a equipe: " + "; ".join(alertas) + "."
    if alertas
    else "Nenhum vendedor ficou mais de 20% pior que a equipe nas métricas comparadas."
)
st.caption(
    "Os números batem com as outras páginas: vendas, margem e desconto com Vendas e margem; "
    "leads, conversão e resposta com Funil e portais; financiamento com a página Financiamento."
)

# ---- 1b. Evolução por vendedor ----
evolucao = consultar("SELECT * FROM analise.vendedores_evolucao")
ativos = vendedores[(vendedores.vendas > 0) | (vendedores.leads > 0)]
if not evolucao.empty and not ativos.empty:
    trimestral = bool(evolucao.trimestral.iloc[0])
    unidade = "Trimestre" if trimestral else "Mês"
    secao(
        "Evolução por vendedor",
        f"Cada {unidade.lower()} {p.texto}, contra a equipe. "
        + ("Por trimestre: o período passa de 24 meses." if trimestral else "Por mês."),
    )
    col1, col2 = st.columns(2)
    escolhido_ev = col1.selectbox("Vendedor", sorted(ativos.vendedor), key="evolucao_vendedor")
    n_vendedores = len(ativos)

    def por_vendedor(linha: pd.Series) -> float:
        """Carros vendidos: o da equipe vira média por vendedor, para comparar."""
        return linha.vendas / n_vendedores if linha.equipe else linha.vendas

    # rótulo -> (valor da linha ou None, texto do valor, eixo: formato, sufixo)
    INDICADORES_EV = {
        "Carros vendidos": (
            por_vendedor,
            lambda v: formatar_numero(v, 1 if v % 1 else 0),
            (",.0f", ""),
        ),
        "Margem real (% do valor de venda)": (
            lambda r: None if r.vendas < MIN_VENDAS else r.pct_margem_real * 100,
            lambda v: f"{formatar_numero(v, 1)}%",
            (",.0f", "%"),
        ),
        "Conversão (% dos leads que viraram venda)": (
            lambda r: None if r.leads < MIN_LEADS else r.conversao_lead_venda * 100,
            lambda v: f"{formatar_numero(v, 1)}%",
            (",.1f", "%"),
        ),
        "Primeira resposta (mediana)": (
            lambda r: None if r.leads < MIN_LEADS else r.mediana_minutos_resposta,
            formatar_minutos,
            (",.0f", " min"),
        ),
        "Leads sem resposta (% dos leads)": (
            lambda r: None if r.leads < MIN_LEADS else r.pct_sem_resposta * 100,
            lambda v: f"{formatar_numero(v, 1)}%",
            (",.0f", "%"),
        ),
    }
    indicador = col2.selectbox("Indicador", list(INDICADORES_EV), key="evolucao_indicador")
    calcula, texto_de, (formato_eixo, sufixo_eixo) = INDICADORES_EV[indicador]

    blocos = sorted(evolucao.inicio_bloco.unique())

    def rotulo_bloco(b) -> str:
        """'dez/2025' ou '4º tri/2025'."""
        b = pd.Timestamp(b)
        return f"{(b.month - 1) // 3 + 1}º tri/{b.year}" if trimestral else formatar_mes(b)

    def serie(nome: str) -> list[float | None]:
        """Valor de cada bloco; None (buraco) quando não há dados ou são poucos."""
        linhas_nome = evolucao[evolucao.vendedor == nome].set_index("inicio_bloco")
        valores = []
        for b in blocos:
            if b not in linhas_nome.index:
                valores.append(0.0 if indicador == "Carros vendidos" else None)
                continue
            v = calcula(linhas_nome.loc[b])
            valores.append(None if v is None or pd.isna(v) else float(v))
        return valores

    nome_equipe = "Média por vendedor" if indicador == "Carros vendidos" else "Equipe"
    valores_ev = {escolhido_ev: serie(escolhido_ev), nome_equipe: serie("Equipe")}
    textos_ev = {
        k: [POUCOS if v is None else texto_de(v) for v in vs] for k, vs in valores_ev.items()
    }
    rotulos_ev = [rotulo_bloco(b) for b in blocos]
    mostrar(
        linhas(
            rotulos_ev,
            valores_ev,
            formato_y=formato_eixo,
            prefixo="",
            sufixo=sufixo_eixo,
            cores=[AZUL, NEUTRO],
            textos_hover=textos_ev,
        ),
        pd.DataFrame({unidade: rotulos_ev, **textos_ev}),
        {unidade: st.column_config.TextColumn(width=120)},
    )
    # primeiro e último bloco podem estar cortados pelo período (ex.: 08/12 a 31/12)
    fim_bloco = (
        (lambda b: pd.Timestamp(b) + pd.offsets.QuarterEnd(0))
        if trimestral
        else (lambda b: pd.Timestamp(b) + pd.offsets.MonthEnd(0))
    )
    cortados = []
    if pd.Timestamp(blocos[0]) < pd.Timestamp(p.inicio):
        cortados.append(f"{rotulos_ev[0]} conta a partir de {formatar_data(p.inicio)}")
    if fim_bloco(blocos[-1]) > pd.Timestamp(p.fim):
        cortados.append(f"{rotulos_ev[-1]}, até {formatar_data(p.fim)}")
    st.caption(
        (
            f"Média por vendedor: carros vendidos pela loja ÷ {n_vendedores} vendedores. "
            if indicador == "Carros vendidos"
            else f"Equipe: a loja toda, o mesmo cálculo da ficha. Buraco na linha: "
            f"{unidade.lower()} com menos de "
            + (f"{MIN_VENDAS} vendas. " if "Margem" in indicador else f"{MIN_LEADS} leads. ")
        )
        + (
            "; ".join(cortados) + " (período cortado: menos vendas e leads para todos). "
            if cortados
            else ""
        )
        + f"Somando os {'trimestres' if trimestral else 'meses'}, as vendas e os leads dão "
        "os números da ficha."
    )

# ---- 2. Funil por vendedor ----
funil = consultar("SELECT * FROM analise.vendedores_funil")
ETAPAS = {
    "pct_atendimento": "Atendimento",
    "pct_visita": "Visita",
    "pct_proposta": "Proposta",
    "pct_venda": "Venda",
}
secao(
    "Funil por vendedor",
    "Em cada etapa, quantos passaram da etapa anterior: atendidos (% dos leads), visitas (% "
    "dos atendidos), propostas (% das visitas) e vendas (% das propostas). Cor: acima (azul) "
    "ou abaixo (laranja) da equipe na mesma etapa.",
)
funil_validos = funil[funil.leads >= MIN_LEADS]
if funil_validos.empty:
    st.caption(f"{POUCOS}: menos de {MIN_LEADS} leads por vendedor {p.texto}.")
else:
    matriz = funil_validos.set_index("vendedor")[list(ETAPAS)].rename(columns=ETAPAS) * 100
    # a cor é a diferença para a equipe (azul acima, laranja abaixo); o texto, o % da etapa
    time_pct = matriz.loc["Equipe"] if "Equipe" in matriz.index else matriz.mean()
    fig = mapa_de_calor(
        matriz - time_pct,
        "%{z:+.1f} p.p. em relação à equipe",
        divergente=True,
        textos=matriz.map(lambda v: "—" if pd.isna(v) else f"{v:.0f}%"),
    )
    mostrar(
        fig,
        funil.assign(
            **{e: funil[c].map(pct) for c, e in ETAPAS.items()},
            Leads=funil.leads,
        )[["vendedor", "Leads", *ETAPAS.values()]].rename(columns={"vendedor": "Vendedor"}),
        {"Vendedor": st.column_config.TextColumn(width=180)},
    )
    time = funil[funil.equipe].iloc[0]
    frases = []
    for v in funil_validos[~funil_validos.equipe].itertuples():
        relacao = {c: getattr(v, c) / time[c] - 1 for c in ETAPAS if time[c]}
        pior = min(relacao, key=relacao.get)
        if relacao[pior] < 0:
            frases.append(
                f"**{v.vendedor}** perde mais em **{ETAPAS[pior].lower()}**: "
                f"{pct(getattr(v, pior))} passaram, contra {pct(time[pior])} na equipe."
            )
        else:
            frases.append(f"**{v.vendedor}** está igual ou acima da equipe em todas as etapas.")
    st.markdown("\n".join(f"- {f}" for f in frases))

# ---- 3. Margem ajustada pelo mix ----
ajustada = consultar("SELECT * FROM analise.vendedores_margem_ajustada")
secao(
    "Margem ajustada pelo mix de carros",
    "Cada venda comparada com a margem real (% do valor de venda) mediana do mesmo modelo no "
    "período; média por vendedor.",
)
st.caption(
    "Assim a comparação é da venda, não do carro: quem vende mais SUVs, que deixam mais "
    "margem, não sai na frente só por isso."
)
validos = ajustada[ajustada.vendas >= MIN_VENDAS].sort_values("margem_ajustada", ascending=False)
if validos.empty:
    st.caption(f"{POUCOS}: nenhum vendedor com {MIN_VENDAS} vendas {p.texto}.")
else:
    pontos = validos.margem_ajustada * 100
    fig = barras_horizontais(
        validos.vendedor.tolist(),
        pontos.tolist(),
        "Margem ajustada",
        formato="%{x:+.1f} p.p.",
        textos=[pontos_percentuais(v) for v in pontos],
        cores=[AZUL if v >= 0 else LARANJA for v in pontos],
    )
    mostrar(
        fig,
        ajustada.assign(
            ajuste=[
                POUCOS if a.vendas < MIN_VENDAS else pontos_percentuais(a.margem_ajustada * 100)
                for a in ajustada.itertuples()
            ]
        )[["vendedor", "vendas", "ajuste"]].rename(
            columns={"vendedor": "Vendedor", "vendas": "Vendas", "ajuste": "Margem ajustada"}
        ),
        {
            "Vendedor": st.column_config.TextColumn(width=180),
            "Margem ajustada": st.column_config.TextColumn(
                help="Média, nas vendas do vendedor, de: margem real % da venda − margem real % "
                "mediana do mesmo modelo no período. p.p. = pontos percentuais."
            ),
        },
    )
    st.caption(
        "Azul: vendeu acima do normal para os mesmos carros. Laranja: abaixo. p.p. = pontos "
        "percentuais (diferença direta entre duas porcentagens)."
    )

# ---- 4. Desconto ----
desconto = consultar("SELECT * FROM analise.vendedores_desconto")
d_equipe = desconto[desconto.equipe].iloc[0] if desconto.equipe.any() else None
limite = parametros.desconto_alto
secao(
    "Desconto na negociação",
    f"Desconto: último preço anunciado − valor de venda. Desconto alto: acima de "
    f"{formatar_pct(limite, 0)} do último preço anunciado.",
)
d_vend = desconto[~desconto.equipe].copy()
if d_equipe is None or d_vend.empty:
    st.caption(f"Nenhuma venda {p.texto}.")
else:
    # custo por ano do desconto acima do % da equipe; a comissão cai junto com o preço
    excesso = (d_vend.pct_desconto - d_equipe.pct_desconto).clip(lower=0)
    d_vend["custo_anual"] = excesso * d_vend.preco_anunciado * (1 - d_vend.pct_comissao) / p.anos
    d_vend["pct_alto"] = d_vend.vendas_desconto_alto / d_vend.vendas
    validos = d_vend[d_vend.vendas >= MIN_VENDAS].sort_values("pct_alto", ascending=False)
    pct_alto_equipe = d_equipe.vendas_desconto_alto / d_equipe.vendas
    if not validos.empty:
        fig = barras_horizontais(
            validos.vendedor.tolist(),
            (validos.pct_alto * 100).tolist(),
            "Vendas com desconto alto",
            formato="%{x:.1f}% das vendas",
            textos=[
                f"{pct(v.pct_alto)} das vendas · {formatar_numero(v.vendas_desconto_alto)} de "
                f"{formatar_numero(v.vendas)}"
                for v in validos.itertuples()
            ],
            cores=[
                LARANJA if muito_pior(v, pct_alto_equipe, False) else AZUL for v in validos.pct_alto
            ],
        )

        def poucos_ou(linha, texto: str) -> str:
            return POUCOS if linha.vendas < MIN_VENDAS else texto

        mostrar(
            fig,
            pd.DataFrame(
                {
                    "Vendedor": [*d_vend.vendedor, "Equipe"],
                    "Desconto médio": [
                        poucos_ou(v, moeda(v.desconto_medio)) for v in d_vend.itertuples()
                    ]
                    + [moeda(d_equipe.desconto_medio)],
                    "Desconto %": [poucos_ou(v, pct(v.pct_desconto)) for v in d_vend.itertuples()]
                    + [pct(d_equipe.pct_desconto)],
                    "Desconto alto": [
                        poucos_ou(
                            v, f"{formatar_numero(v.vendas_desconto_alto)} ({pct(v.pct_alto)})"
                        )
                        for v in d_vend.itertuples()
                    ]
                    + [
                        f"{formatar_numero(d_equipe.vendas_desconto_alto)} ({pct(pct_alto_equipe)})"
                    ],
                    "Desconto após redução": [
                        f"{formatar_numero(v.descontos_apos_reducao)} de "
                        f"{formatar_numero(v.vendas_com_reducao)} · "
                        f"{moeda(v.valor_descontos_apos_reducao)}"
                        for v in [*d_vend.itertuples(), d_equipe]
                    ],
                    "Custo por ano": [
                        poucos_ou(v, moeda(v.custo_anual)) for v in d_vend.itertuples()
                    ]
                    + ["—"],
                }
            ),
            {
                "Vendedor": st.column_config.TextColumn(width=180),
                "Desconto médio": st.column_config.TextColumn(
                    help="Igual à página Vendas e margem: soma dos descontos ÷ vendas."
                ),
                "Desconto %": st.column_config.TextColumn(
                    help="Descontos em % do último preço anunciado dos carros vendidos."
                ),
                "Desconto alto": st.column_config.TextColumn(
                    help=f"Vendas com desconto acima de {formatar_pct(limite, 0)} do último "
                    "preço anunciado (e % das vendas do vendedor)."
                ),
                "Desconto após redução": st.column_config.TextColumn(
                    help="Vendas com desconto em carros que já tinham tido o preço reduzido, "
                    "do total de vendas de carros com redução, e a soma desses descontos."
                ),
                "Custo por ano": st.column_config.TextColumn(
                    help="Estimativa: margem real a mais por ano se o desconto (% do preço "
                    "anunciado) fosse o da equipe. Já descontada a comissão, que também cairia."
                ),
            },
        )
    caros = d_vend[(d_vend.vendas >= MIN_VENDAS) & (d_vend.custo_anual > 0)]
    caros = caros.sort_values("custo_anual", ascending=False)
    st.caption(
        f"Na equipe, {pct(pct_alto_equipe)} das vendas tiveram desconto alto. "
        + (
            "Potencial estimado, se o desconto fosse o % da equipe: "
            + "; ".join(
                f"{v.vendedor}, {moeda(v.custo_anual)} de margem real por ano"
                for v in caros.itertuples()
            )
            + "."
            if not caros.empty
            else "Ninguém deu, em %, mais desconto que a equipe."
        )
    )

# ---- 5. Financiamento ----
fin = consultar("SELECT * FROM analise.vendedores_financiamento")
secao(
    "Financiamento",
    "Ficha enviada ao banco, escolha do banco e clientes com crédito aprovado que pagaram à vista.",
)
if not fin.empty:
    fin_v = fin[~fin.equipe]
    linhas = [*fin_v.itertuples(), *fin[fin.equipe].itertuples()]

    def taxa(parte: int, todo: int) -> str:
        return POUCOS if todo < MIN_VENDAS else pct(parte / todo)

    st.dataframe(
        pd.DataFrame(
            {
                "Vendedor": [f.vendedor for f in linhas],
                "Vendas vindas de leads": [f.vendas_de_leads for f in linhas],
                "Com ficha enviada": [taxa(f.vendas_com_ficha, f.vendas_de_leads) for f in linhas],
                "Mais de um banco aprovou": [f.financiadas_com_opcoes for f in linhas],
                "Fechou com o de maior retorno": [
                    taxa(f.fechou_melhor_banco, f.financiadas_com_opcoes) for f in linhas
                ],
            }
        ),
        hide_index=True,
        column_config={
            "Vendedor": st.column_config.TextColumn(width=180),
            "Com ficha enviada": st.column_config.TextColumn(
                help="% das vendas vindas de leads em que o cliente teve ficha enviada a algum "
                "banco. A ficha fica ligada ao lead: vendas sem lead não entram na base."
            ),
            "Mais de um banco aprovou": st.column_config.NumberColumn(
                help="Vendas financiadas em que mais de um banco aprovou o crédito."
            ),
            "Fechou com o de maior retorno": st.column_config.TextColumn(
                help="% dessas vendas fechadas com o banco que mais devolve à loja (maior % de "
                "retorno no período, como na página Financiamento)."
            ),
        },
    )

# gráfico que antes ficava na página Financiamento (lá ficou um link para cá)
fin_vend = consultar("SELECT * FROM analise.financiamento_vendedores")
fin_vend = fin_vend.sort_values("vendas_a_vista_com_ficha_aprovada", ascending=False)
st.markdown("**Clientes com crédito aprovado que pagaram à vista**")
if fin_vend.empty:
    st.caption(f"Nenhuma venda {p.texto}.")
else:
    fig = barras_horizontais(
        fin_vend.vendedor.tolist(),
        fin_vend.vendas_a_vista_com_ficha_aprovada.tolist(),
        "À vista com crédito aprovado",
        formato="%{x} vendas",
        textos=[
            f"{formatar_numero(v.vendas_a_vista_com_ficha_aprovada)} à vista · "
            f"{moeda(v.retorno_perdido_a_vista or 0)} perdidos"
            for v in fin_vend.itertuples()
        ],
        cores=[LARANJA] * len(fin_vend),
    )
    mostrar(
        fig,
        pd.DataFrame(
            {
                "Vendedor": fin_vend.vendedor,
                "Vendas": fin_vend.vendas,
                "Financiadas": fin_vend.vendas_financiadas,
                "% financiadas": fin_vend.pct_vendas_financiadas.map(formatar_pct),
                "Retorno": fin_vend.retorno.map(moeda),
                "À vista com crédito aprovado": fin_vend.vendas_a_vista_com_ficha_aprovada,
                "Retorno perdido": fin_vend.retorno_perdido_a_vista.fillna(0).map(moeda),
            }
        ),
        {
            "Vendedor": st.column_config.TextColumn(width=180),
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
    )
    st.caption(
        "Pagar à vista pode ser escolha do cliente. Mas, com crédito já aprovado, vale o "
        "vendedor mostrar a conta do financiamento antes de fechar."
    )

# ---- 6. Resposta por horário ----
horario = consultar("SELECT * FROM analise.leads_por_horario")
secao(
    "Resposta por horário",
    f"Leads da equipe toda {p.texto}, pelo dia e pela hora em que chegaram (faixas de 2 horas).",
)
if horario.empty:
    st.caption(f"Nenhum lead {p.texto}.")
else:
    horario["dia"] = horario.dia_semana.map(lambda d: DIAS[d - 1])
    horario["faixa"] = horario.hora_inicio.map(lambda h: f"{h}–{h + 2}h")
    validos = horario[horario.leads >= MIN_LEADS]

    def grade(coluna: str) -> pd.DataFrame:
        """Dia × faixa de horário; faixa com poucos leads fica vazia."""
        g = validos.pivot_table(index="dia", columns="faixa", values=coluna, aggfunc="first")
        dias = [d for d in DIAS if d in g.index]
        faixas = sorted(g.columns, key=lambda f: int(f.split("–")[0]))
        return g.reindex(index=dias, columns=faixas)

    aba_conv, aba_resp = st.tabs(["Conversão", "Tempo de resposta"])
    with aba_conv:
        conv = grade("conversao") * 100
        mostrar(
            mapa_de_calor(
                conv,
                "%{z:.1f}% viraram venda",
                textos=conv.map(lambda v: "" if pd.isna(v) else f"{formatar_numero(v, 1)}%"),
            ),
            pd.DataFrame(
                {
                    "Dia": horario.dia,
                    "Horário": horario.faixa,
                    "Leads": horario.leads,
                    "Conversão": [
                        POUCOS if h.leads < MIN_LEADS else pct(h.conversao)
                        for h in horario.itertuples()
                    ],
                    "Primeira resposta (mediana)": [
                        POUCOS
                        if h.leads < MIN_LEADS
                        else formatar_minutos(h.mediana_minutos_resposta)
                        for h in horario.itertuples()
                    ],
                }
            ),
        )
    with aba_resp:
        resp = grade("mediana_minutos_resposta")
        mostrar(
            mapa_de_calor(
                resp,
                "%{z:.0f} min (mediana)",
                textos=resp.map(lambda v: "" if pd.isna(v) else formatar_minutos(v)),
            )
        )
    if not validos.empty:
        pior_conv = validos.loc[validos.conversao.idxmin()]
        pior_resp = validos.loc[validos.mediana_minutos_resposta.idxmax()]
        st.caption(
            f"Pior conversão: **{pior_conv.dia}, {pior_conv.faixa}** ({pct(pior_conv.conversao)} "
            f"dos {formatar_numero(pior_conv.leads)} leads viraram venda). Resposta mais lenta: "
            f"**{pior_resp.dia}, {pior_resp.faixa}** "
            f"({formatar_minutos(pior_resp.mediana_minutos_resposta)} em mediana). Faixas com "
            f"menos de {MIN_LEADS} leads ficam em branco."
        )

# ---- 7. Giro ----
giro = consultar("SELECT * FROM analise.vendedores_giro")
secao(
    "Quem vende os carros mais antigos",
    "Carros vendidos que estavam há mais de 60 e mais de 90 dias no pátio. Vender o carro "
    "parado libera vaga e dinheiro.",
)
g_vend = giro[~giro.equipe & (giro.vendas >= MIN_VENDAS)].copy()
if g_vend.empty:
    st.caption(f"{POUCOS}: nenhum vendedor com {MIN_VENDAS} vendas {p.texto}.")
else:
    g_vend["pct_60"] = g_vend.mais_60 / g_vend.vendas
    g_vend = g_vend.sort_values("pct_60", ascending=False)
    fig = barras_horizontais(
        g_vend.vendedor.tolist(),
        (g_vend.pct_60 * 100).tolist(),
        "Mais de 60 dias",
        formato="%{x:.1f}% das vendas",
        textos=[
            f"{pct(v.pct_60)} das vendas · {formatar_numero(v.mais_60)} com mais de 60 dias, "
            f"{formatar_numero(v.mais_90)} com mais de 90"
            for v in g_vend.itertuples()
        ],
        cores=[AZUL] * len(g_vend),
    )
    mostrar(
        fig,
        giro.assign(
            pct60=(giro.mais_60 / giro.vendas).map(pct),
            pct90=(giro.mais_90 / giro.vendas).map(pct),
        )[["vendedor", "vendas", "mais_60", "pct60", "mais_90", "pct90"]].rename(
            columns={
                "vendedor": "Vendedor",
                "vendas": "Vendas",
                "mais_60": "Mais de 60 dias",
                "pct60": "% das vendas (60)",
                "mais_90": "Mais de 90 dias",
                "pct90": "% das vendas (90)",
            }
        ),
        {"Vendedor": st.column_config.TextColumn(width=180)},
    )

# ---- 8. Comissão x margem ----
secao(
    "Comissão x margem real",
    "Quanto da margem real que cada um gerou foi pago em comissão, e uma simulação.",
)
com = vendedores[vendedores.vendas > 0].copy()
if com.empty or not equipe.margem_real:
    st.caption(f"Nenhuma venda {p.texto}.")
else:
    atual = equipe.comissao / equipe.margem_real
    x = st.number_input(
        "Comissão simulada (% da margem real)",
        min_value=0.0,
        max_value=100.0,
        value=round(atual * 100, 2),
        step=0.5,
        format="%.2f",
        help="Começa no valor que mantém o custo total de comissão igual ao de hoje.",
    )
    # no valor inicial, usa a taxa exata: o campo arredonda a 2 casas e o total não bateria
    taxa = atual if x == round(atual * 100, 2) else x / 100
    com["simulada"] = com.margem_real.clip(lower=0) * taxa
    st.dataframe(
        pd.DataFrame(
            {
                "Vendedor": com.vendedor,
                "Margem real": com.margem_real.map(moeda),
                "Comissão paga": com.comissao.map(moeda),
                "Comissão ÷ margem": [
                    POUCOS if v.vendas < MIN_VENDAS else pct(v.comissao / v.margem_real)
                    for v in com.itertuples()
                ],
                "Comissão simulada": com.simulada.map(moeda),
                "Diferença": (com.simulada - com.comissao).map(
                    lambda v: ("+" if v >= 0 else "−") + moeda(abs(v))
                ),
            }
        ),
        hide_index=True,
        column_config={
            "Vendedor": st.column_config.TextColumn(width=180),
            "Comissão paga": st.column_config.TextColumn(
                help="Hoje: um % do valor de venda (já descontada da margem real)."
            ),
            "Comissão simulada": st.column_config.TextColumn(
                help="% simulado × margem real gerada (margem negativa não gera comissão)."
            ),
        },
    )
    st.caption(
        f"Hoje a comissão é um % do valor de venda e soma {moeda(equipe.comissao)}, "
        f"{pct(atual)} da margem real da equipe. Pagando sobre a margem, ganha mais quem vende "
        "com menos desconto e carros que deixam mais. A simulação não muda a margem real das "
        "outras páginas."
    )

# ---- 9. Potencial ----
secao(
    "Potencial estimado",
    "Para quem converte menos leads que a equipe: quanto daria com a conversão da equipe.",
)
margem_lead = consultar(
    "SELECT avg(margem_real) AS m FROM analise.margem_carros WHERE id_lead IS NOT NULL"
).iloc[0, 0]
abaixo = vendedores[
    (vendedores.leads >= MIN_LEADS)
    & (vendedores.conversao_lead_venda < equipe.conversao_lead_venda)
]
if abaixo.empty or pd.isna(margem_lead):
    st.caption("Nenhum vendedor converte menos que a equipe (com leads suficientes).")
else:
    for v in abaixo.itertuples():
        vendas_a_mais = (equipe.conversao_lead_venda - v.conversao_lead_venda) * v.leads / p.anos
        with st.container(border=True):
            st.badge(
                f"Potencial estimado · {v.vendedor}", icon=":material/insights:", color="green"
            )
            st.markdown(
                f"Se tivesse a conversão média da equipe ({pct(equipe.conversao_lead_venda)} dos "
                f"leads, contra {pct(v.conversao_lead_venda)}): "
                f"**+{formatar_numero(vendas_a_mais)} vendas** e "
                f"**{formatar_moeda_curta(vendas_a_mais * margem_lead)} de margem real por ano**."
            )
    st.caption(
        f"Margem real média de uma venda vinda de lead {p.texto}: {moeda(margem_lead)}. É uma "
        "estimativa: parte da diferença pode vir dos leads que cada um recebeu (portal, modelo, "
        "horário), não só do atendimento."
    )

# ---- 10. Lista da semana ----
ref = referencia()
secao(
    "Lista da semana",
    f"Situação em {formatar_data(ref.data_referencia)} (dados até essa data). Não depende do "
    "período escolhido.",
)
nomes = sorted(vendedores.vendedor)
escolhido = st.selectbox("Vendedor", ["Todos", *nomes], key="lista_vendedor")
pend = consultar("SELECT * FROM analise.vendedores_pendencias")
ligar = consultar("SELECT * FROM analise.credito_aprovado_recente")
if escolhido != "Todos":
    pend = pend[pend.vendedor == escolhido]
    ligar = ligar[ligar.vendedor == escolhido]
sem_resposta = pend[pend.pendencia == "Lead sem resposta"]
propostas = pend[pend.pendencia == "Proposta em aberto"]
st.markdown(
    f"- **Leads sem resposta (últimos 7 dias):** {formatar_numero(len(sem_resposta))}\n"
    f"- **Propostas em aberto:** {formatar_numero(len(propostas))}\n"
    f"- **Crédito aprovado nos últimos 30 dias, sem compra:** {formatar_numero(len(ligar))}"
)
if not pend.empty:
    st.dataframe(
        pd.DataFrame(
            {
                "Pendência": pend.pendencia,
                "Vendedor": pend.vendedor,
                "Contato": pend.data_lead.map(lambda d: d.strftime("%d/%m/%Y %H:%M")),
                "Portal": pend.portal,
                "Carro": pend.carro,
                "Proposta": pend.valor_proposta.map(moeda),
            }
        ),
        hide_index=True,
        column_config={
            "Pendência": st.column_config.TextColumn(width=150),
            "Vendedor": st.column_config.TextColumn(width=160),
            "Carro": st.column_config.TextColumn(width=240),
            "Proposta": st.column_config.TextColumn(
                help="Valor da proposta, quando há (sem venda e sem motivo de perda registrado)."
            ),
        },
    )
if not ligar.empty:
    st.dataframe(
        pd.DataFrame(
            {
                "Vendedor": ligar.vendedor,
                "Contato": ligar.data_lead.map(formatar_data),
                "Aprovado em": ligar.data_aprovacao.map(formatar_data),
                "Bancos": ligar.bancos,
                "Valor pedido": ligar.valor_solicitado.map(moeda),
                "Carro": ligar.carro,
            }
        ),
        hide_index=True,
        column_config={
            "Vendedor": st.column_config.TextColumn(width=160),
            "Carro": st.column_config.TextColumn(width=240),
        },
    )
    st.caption("A mesma lista de 'Para ligar esta semana', na página Financiamento.")
link_pagina("funil_portais", "Leads e conversão por portal: Funil e portais")
link_pagina("vendas_margem", "Margem de cada carro vendido: Vendas e margem")
