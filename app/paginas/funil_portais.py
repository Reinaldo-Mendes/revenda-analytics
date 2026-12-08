"""Funil e portais: de onde vêm os interessados, quantos viram venda e quanto custa cada venda.

Fonte: src/sql/08_metricas_funil.sql. O lead que virou venda conta na data da venda; os outros,
na data do contato. Assim as vendas de cada portal aqui são as mesmas das outras páginas.
"""

import pandas as pd
import streamlit as st

from componentes import cabecalho, link_pagina, secao, seletor_periodo
from dados import calcular, consultar
from diagnostico import periodo
from formatacao import formatar_moeda, formatar_moeda_curta, formatar_numero, formatar_pct
from graficos import SERIES, barras_horizontais, mostrar

AZUL, LARANJA = SERIES[0], SERIES[1]
PORTAL_CARO = 2  # custo por venda acima de 2x a mediana dos portais: laranja
POUCOS_LEADS = 100  # faixa com menos leads que isso: conversão pouco confiável


def minutos(valor: float) -> str:
    """11 -> '11 min'; 248 -> '4 h 8 min'; 3000 -> '2,1 dias'."""
    if pd.isna(valor):
        return "—"
    if valor < 60:
        return f"{formatar_numero(valor)} min"
    if valor < 1440:
        horas, resto = divmod(int(round(valor)), 60)
        return f"{horas} h {resto} min" if resto else f"{horas} h"
    return f"{formatar_numero(valor / 1440, 1)} dias"


def pct_de(parte: pd.Series, todo: pd.Series) -> pd.Series:
    """Parte ÷ todo em texto, com '—' quando o todo é zero."""
    return pd.Series(
        [formatar_pct(p / t) if t else "—" for p, t in zip(parte, todo, strict=True)],
        index=parte.index,
    )


cabecalho("Funil e portais", "De onde vêm os interessados e quantos viram venda.")
seletor_periodo()  # antes das consultas: elas leem o período escolhido
p = calcular("periodo", periodo)
st.caption(
    "Lead: cada contato de um interessado (mensagem, ligação ou formulário de um portal). "
    "Funil: o caminho do lead até a venda: atendimento, visita ou test drive, proposta e venda."
)
etapas = consultar("SELECT * FROM analise.funil_etapas ORDER BY ordem")
portais = consultar("SELECT * FROM analise.funil_portais ORDER BY vendas DESC")
origens = consultar("SELECT * FROM analise.vendas_por_origem_lead")
leads = int(etapas.leads.iloc[0])
if not leads:
    sem_nenhum = consultar("SELECT count(*) AS n FROM limpo.leads").n.iloc[0] == 0
    st.info(
        "Não há leads nos dados (o arquivo leads.csv não foi enviado ou está vazio)."
        if sem_nenhum
        else f"Nenhum lead {p.texto}. Escolha um período maior."
    )
    st.stop()
vendas_leads = int(etapas.leads.iloc[-1])
investimento = portais.investimento.sum()
vendas_portais = portais.vendas.sum()
vendas_total = origens.vendas.sum()

# ---- KPIs ----
col1, col2 = st.columns(2)
col1.metric("Leads", formatar_numero(leads), border=True, help="Contatos de interessados.")
col2.metric(
    "Vendas vindas de leads",
    formatar_numero(vendas_leads),
    f"{formatar_pct(vendas_leads / leads)} dos leads",
    delta_color="off",
    delta_arrow="off",
    border=True,
)
col1, col2 = st.columns(2)
col1.metric(
    "Investido nos portais",
    formatar_moeda_curta(investimento),
    border=True,
    help="Mensalidades e anúncios pagos, proporcionais aos dias do período.",
)
col2.metric(
    "Custo por venda",
    formatar_moeda(investimento / vendas_portais, 0) if vendas_portais else "—",
    border=True,
    help="Investimento nos portais ÷ vendas que vieram de leads dos portais.",
)
sem_lead = origens.loc[origens.origem_lead == "Loja/indicação", "vendas"].sum()
st.caption(
    f"{p.texto.capitalize()}. Dos {formatar_numero(vendas_total)} carros vendidos, "
    f"{formatar_numero(vendas_leads)} vieram de leads dos portais e {formatar_numero(sem_lead)} "
    "de clientes que vieram à loja ou por indicação, sem lead registrado."
)

# ---- Funil ----
secao(
    "Do lead à venda",
    f"Quantos dos {formatar_numero(leads)} leads chegaram a cada etapa {p.texto}.",
)
anteriores = [None, *etapas.leads.iloc[:-1]]
fig = barras_horizontais(
    etapas.etapa.tolist(),
    etapas.leads.tolist(),
    "Leads",
    formato="%{x:,.0f} leads",
    textos=[f"{formatar_numero(n)} · {formatar_pct(n / leads)} dos leads" for n in etapas.leads],
    cores=[AZUL] * len(etapas),
)
mostrar(
    fig,
    pd.DataFrame(
        {
            "Etapa": etapas.etapa,
            "Leads": etapas.leads,
            "% dos leads": (etapas.leads / leads).map(formatar_pct),
            "% da etapa anterior": [
                "—" if a is None else formatar_pct(n / a) if a else "—"
                for n, a in zip(etapas.leads, anteriores, strict=True)
            ],
        }
    ),
    {
        "% da etapa anterior": st.column_config.TextColumn(
            help="Dos que chegaram à etapa anterior, quantos passaram para esta."
        )
    },
)
passagens = [
    (etapas.etapa.iloc[i], etapas.leads.iloc[i] / etapas.leads.iloc[i - 1])
    for i in range(1, len(etapas))
    if etapas.leads.iloc[i - 1]
]
pior = min(passagens, key=lambda x: x[1])
st.caption(
    "Passagem de uma etapa para a seguinte: "
    + "; ".join(f"{nome.lower()} {formatar_pct(taxa)}" for nome, taxa in passagens)
    + f". A maior perda está na passagem para **{pior[0].lower()}**: só "
    f"{formatar_pct(pior[1])} dos que chegaram à etapa anterior seguiram."
)

# ---- Portais ----
secao(
    "Quanto custa cada venda, por portal",
    "Investimento no portal ÷ vendas que vieram dos leads dele. Laranja: mais que o dobro da "
    "mediana dos portais.",
)
st.caption(
    "Webmotors, OLX e iCarros são portais de anúncio de veículos; o Instagram, rede social "
    "com anúncios pagos."
)
custo = portais.dropna(subset=["custo_por_venda"]).sort_values("custo_por_venda")
limite = PORTAL_CARO * custo.custo_por_venda.median()
fig = barras_horizontais(
    custo.portal.tolist(),
    custo.custo_por_venda.tolist(),
    "Custo por venda",
    textos=[
        f"{formatar_moeda(c.custo_por_venda, 0)} por venda · {formatar_numero(c.vendas)} vendas"
        for c in custo.itertuples()
    ],
    cores=[LARANJA if v > limite else AZUL for v in custo.custo_por_venda],
)
portais = portais.merge(
    origens.rename(columns={"origem_lead": "portal", "vendas": "vendas_origem"}),
    on="portal",
    how="left",
)
mostrar(
    fig,
    pd.DataFrame(
        {
            "Portal": portais.portal,
            "Leads": portais.leads,
            "Vendas": portais.vendas,
            "Conversão": pct_de(portais.vendas, portais.leads),
            "Investimento": portais.investimento.map(lambda v: formatar_moeda(v, 0)),
            "Custo por lead": portais.custo_por_lead.map(formatar_moeda),
            "Custo por venda": portais.custo_por_venda.map(
                lambda v: "sem venda" if pd.isna(v) else formatar_moeda(v, 0)
            ),
            "Margem real das vendas": portais.margem_real.fillna(0).map(
                lambda v: formatar_moeda(v, 0)
            ),
        }
    ),
    {
        "Conversão": st.column_config.TextColumn(help="Vendas em % dos leads do portal."),
        "Margem real das vendas": st.column_config.TextColumn(
            help="Margem real somada dos carros vendidos a leads do portal (já sem comissão "
            "e juros). O investimento no portal não está descontado dela."
        ),
    },
)
retorno = portais.assign(retorno=portais.margem_real.fillna(0) / portais.investimento)
melhor = retorno.loc[retorno.retorno.idxmax()]
pior_r = retorno.loc[retorno.retorno.idxmin()]
st.caption(
    f"Cada R$ 1 investido em {melhor.portal} trouxe {formatar_moeda(melhor.retorno)} de margem "
    f"real em vendas; em {pior_r.portal}, {formatar_moeda(pior_r.retorno)}. Os quatro portais "
    f"somam {formatar_moeda(investimento, 0)} investidos e {formatar_numero(vendas_portais)} "
    "vendas."
)

# ---- Vendedores ----
vendedores = consultar("SELECT * FROM analise.funil_vendedores ORDER BY conversao_lead_venda DESC")
# o corte de "lead lento" (1 hora) vem de analise.parametros, o mesmo do cartão da Visão geral
resposta_rapida = consultar("SELECT minutos_resposta_rapida FROM analise.parametros").iloc[0, 0]
secao(
    "Conversão por vendedor",
    "Leads de cada vendedor que viraram venda. Laranja: primeira resposta em mais de 1 hora "
    "(mediana).",
)
fig = barras_horizontais(
    vendedores.vendedor.tolist(),
    (vendedores.conversao_lead_venda * 100).tolist(),
    "Conversão",
    formato="%{x:.1f}% dos leads",
    textos=[
        f"{formatar_pct(v.conversao_lead_venda)} dos leads · responde em "
        f"{minutos(v.mediana_minutos_resposta)}"
        for v in vendedores.itertuples()
    ],
    cores=[LARANJA if v > resposta_rapida else AZUL for v in vendedores.mediana_minutos_resposta],
)
mostrar(
    fig,
    pd.DataFrame(
        {
            "Vendedor": vendedores.vendedor,
            "Leads": vendedores.leads,
            "Atendidos": pct_de(vendedores.atendimentos, vendedores.leads),
            "Visita": pct_de(vendedores.visitas, vendedores.atendimentos),
            "Proposta": pct_de(vendedores.propostas, vendedores.visitas),
            "Venda": pct_de(vendedores.vendas_de_leads, vendedores.propostas),
            "Vendas": vendedores.vendas_de_leads,
            "Conversão": vendedores.conversao_lead_venda.map(formatar_pct),
            "1ª resposta (mediana)": vendedores.mediana_minutos_resposta.map(minutos),
            "Sem resposta": vendedores.pct_sem_resposta.map(formatar_pct),
        }
    ),
    {
        "Vendedor": st.column_config.TextColumn(width=160),
        "Atendidos": st.column_config.TextColumn(help="% dos leads que tiveram atendimento."),
        "Visita": st.column_config.TextColumn(help="% dos atendidos que visitaram a loja."),
        "Proposta": st.column_config.TextColumn(help="% das visitas que viraram proposta."),
        "Venda": st.column_config.TextColumn(help="% das propostas que viraram venda."),
        "Conversão": st.column_config.TextColumn(help="Vendas em % dos leads."),
        "1ª resposta (mediana)": st.column_config.TextColumn(
            help="Tempo até a primeira resposta ao lead: metade foi respondida mais rápido."
        ),
        "Sem resposta": st.column_config.TextColumn(help="% dos leads nunca respondidos."),
    },
)
equilibrado = vendedores.leads.max() <= 1.2 * vendedores.leads.min()
st.caption(
    (
        "Os leads foram divididos entre os vendedores em quantidades parecidas, por isso a "
        "conversão compara bem o atendimento de cada um. "
        if equilibrado
        else "Os vendedores receberam quantidades bem diferentes de leads: compare a conversão "
        "com cuidado. "
    )
    + "Margem por vendedor: página Vendas e margem."
)

# ---- Tempo de resposta ----
faixas = consultar(
    """
    SELECT faixa_resposta, ordem_faixa_resposta, sum(leads) AS leads,
        sum(leads * conversao_lead_venda) / sum(leads) AS conversao
    FROM analise.tempo_resposta
    GROUP BY ALL
    ORDER BY ordem_faixa_resposta
    """
)
tempos = consultar("SELECT * FROM analise.tempo_resposta")
# "Mais de 24 h" costuma ter poucos leads: com menos de POUCOS_LEADS, entra em "Mais de 4 h"
# (uma barra grande feita de 40 leads contaria uma história que os dados não sustentam)
if faixas.loc[faixas.ordem_faixa_resposta == 5, "leads"].sum() < POUCOS_LEADS:
    juntar_4h = {"4 a 24 h": "Mais de 4 h", "Mais de 24 h": "Mais de 4 h"}
    for tabela_faixas in (faixas, tempos):
        tabela_faixas["faixa_resposta"] = tabela_faixas.faixa_resposta.replace(juntar_4h)
        tabela_faixas["ordem_faixa_resposta"] = tabela_faixas.ordem_faixa_resposta.replace(5, 4)
    faixas["vendas"] = faixas.leads * faixas.conversao
    faixas = (
        faixas.groupby(["ordem_faixa_resposta", "faixa_resposta"], as_index=False)[
            ["leads", "vendas"]
        ]
        .sum()
        .assign(conversao=lambda f: f.vendas / f.leads)
    )
secao(
    "Quanto mais rápido a resposta, mais venda",
    "Conversão dos leads (% que virou venda) pelo tempo até a primeira resposta. Laranja: mais "
    "de 1 hora ou sem resposta.",
)
fig = barras_horizontais(
    faixas.faixa_resposta.tolist(),
    (faixas.conversao * 100).tolist(),
    "Conversão",
    formato="%{x:.1f}% dos leads",
    textos=[
        f"{formatar_pct(f.conversao)} · {formatar_numero(f.leads)} leads"
        + (" (poucos)" if f.leads < POUCOS_LEADS else "")
        for f in faixas.itertuples()
    ],
    cores=[AZUL if o <= 2 else LARANJA for o in faixas.ordem_faixa_resposta],
)
por_vendedor = tempos.pivot_table(
    index="vendedor", columns="ordem_faixa_resposta", values="leads", aggfunc="sum", fill_value=0
)
nomes = dict(zip(faixas.ordem_faixa_resposta, faixas.faixa_resposta, strict=True))
distribuicao = por_vendedor.div(por_vendedor.sum(axis=1), axis=0).map(formatar_pct)
distribuicao.columns = [nomes[c] for c in distribuicao.columns]
mostrar(
    fig,
    pd.DataFrame(
        {
            "Primeira resposta": faixas.faixa_resposta,
            "Leads": faixas.leads,
            "% dos leads": (faixas.leads / leads).map(formatar_pct),
            "Conversão": faixas.conversao.map(formatar_pct),
        }
    ),
)
# mesma definição e mesmos números do cartão "Resposta lenta aos leads" da Visão geral
c = consultar("SELECT * FROM analise.conversao_por_resposta").iloc[0]


def conversao(valor: float) -> str:
    """Conversão em texto, com '—' quando o grupo não tem leads."""
    return "—" if pd.isna(valor) else formatar_pct(valor)


st.caption(
    f"Respondidos em até 1 hora: {conversao(c.conversao_rapidos)} viraram venda. Depois de 1 "
    f"hora ou sem resposta: {conversao(c.conversao_lentos)}. Separando esse segundo grupo: "
    f"{conversao(c.conversao_respondidos_tarde)} dos respondidos depois de 1 hora "
    f"({formatar_numero(c.leads_respondidos_tarde)} leads) e "
    f"{conversao(c.conversao_sem_resposta)} dos sem resposta "
    f"({formatar_numero(c.leads_sem_resposta)} leads)."
    + (
        f" Faixas com menos de {POUCOS_LEADS} leads (marcadas como poucos) variam muito por acaso."
        if (faixas.leads < POUCOS_LEADS).any()
        else ""
    )
)
por_portal = consultar("SELECT * FROM analise.conversao_resposta_por_portal")
portais_validos = por_portal.dropna(subset=["conversao_rapidos", "conversao_lentos"])
em_todos = not portais_validos.empty and bool(
    (portais_validos.conversao_rapidos > portais_validos.conversao_lentos).all()
)
st.caption(
    "Isso mostra uma associação, não prova que a demora causa a perda: outras diferenças "
    "entre os leads (portal, modelo, horário) também podem explicar parte da diferença."
    + (
        " Comparando só leads do mesmo portal, a resposta em até 1 hora continua convertendo "
        "mais em todos os portais."
        if em_todos
        else ""
    )
)
st.markdown("**Como cada vendedor responde** (% dos leads dele em cada faixa)")
st.dataframe(
    distribuicao.reset_index().rename(columns={"vendedor": "Vendedor"}),
    hide_index=True,
    column_config={"Vendedor": st.column_config.TextColumn(width=160)},
)
link_pagina("visao_geral", "Quanto a resposta lenta custa por ano: Visão geral")
