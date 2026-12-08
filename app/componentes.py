"""Peças de interface reutilizadas pelas páginas: menu, cabeçalho e cartões de achados."""

from __future__ import annotations

import streamlit as st

from dados import CHAVE_PERIODO, RAIZ, referencia  # noqa: F401  (RAIZ: src/ no caminho)
from diagnostico import Achado
from formatacao import formatar_data
from periodo import PADRAO, PERSONALIZADO, descrever, opcoes

# chave -> (arquivo, título no menu, ícone). Os ícones são do Material Symbols, do Google.
PAGINAS: dict[str, tuple[str, str, str]] = {
    "visao_geral": ("paginas/visao_geral.py", "Visão geral", ":material/space_dashboard:"),
    "marcas_modelos": (
        "paginas/marcas_modelos.py",
        "Marcas e modelos",
        ":material/directions_car:",
    ),
    "estoque": ("paginas/estoque.py", "Estoque", ":material/garage:"),
    "compra": ("paginas/compra.py", "Compra", ":material/shopping_cart:"),
    "vendas_margem": ("paginas/vendas_margem.py", "Vendas e margem", ":material/payments:"),
    "funil_portais": ("paginas/funil_portais.py", "Funil e portais", ":material/filter_alt:"),
    "financiamento": ("paginas/financiamento.py", "Financiamento", ":material/account_balance:"),
    "dados_brutos": ("paginas/dados_brutos.py", "Dados brutos", ":material/table_view:"),
    "seus_dados": ("paginas/seus_dados.py", "Seus dados", ":material/upload_file:"),
}

# tipo do achado -> (rótulo, ícone, cor do selo). Cor nunca vem sozinha: sempre com rótulo.
# Mesmas cores do resto do painel: laranja = problema, azul = contexto.
TIPOS_ACHADO = {
    "alerta": ("Atenção", ":material/warning:", "orange"),
    "oportunidade": ("Oportunidade", ":material/trending_up:", "green"),
    "info": ("Contexto", ":material/info:", "blue"),
}


def cabecalho(titulo: str, subtitulo: str | None = None) -> None:
    """Título da página com uma linha de contexto logo abaixo."""
    st.title(titulo, anchor=False)
    if subtitulo:
        st.caption(subtitulo)


def secao(titulo: str, subtitulo: str | None = None) -> None:
    """Título de seção (sem a âncora de link que o Streamlit põe nos títulos)."""
    st.subheader(titulo, anchor=False)
    if subtitulo:
        st.caption(subtitulo)


def escolher_grafico(opcoes: list[str], chave: str) -> str:
    """Seletor do tipo de gráfico; a primeira opção é a padrão.

    O Streamlit roda a página de novo a cada toque, então basta devolver a opção escolhida (não
    há um listener como em Java). Tocar na opção ativa a desmarca: nesse caso, vale a padrão.
    """
    escolha = st.segmented_control(
        "Ver como", opcoes, default=opcoes[0], key=chave, label_visibility="collapsed"
    )
    return escolha or opcoes[0]


def link_pagina(chave: str, rotulo: str, icone: str | None = None) -> None:
    """Link para outra página do menu."""
    caminho, _, icone_pagina = PAGINAS[chave]
    st.page_link(caminho, label=rotulo, icon=icone or icone_pagina)


def cartao_achado(achado: Achado, com_link: bool = True) -> None:
    """Cartão com selo do tipo, o número em destaque, a explicação e o link para o detalhe."""
    rotulo, icone, cor = TIPOS_ACHADO[achado.tipo]
    with st.container(border=True):
        st.badge(f"{rotulo} · {achado.tema}", icon=icone, color=cor)
        st.markdown(f"### {achado.valor}")
        st.markdown(achado.texto)
        if com_link:
            link_pagina(achado.pagina, "Ver detalhes", ":material/arrow_forward:")


def grade_de_cartoes(achados: list[Achado], com_link: bool = True) -> None:
    """Cartões em duas colunas (no celular, o Streamlit empilha numa coluna só)."""
    for i in range(0, len(achados), 2):
        colunas = st.columns(2)
        for coluna, achado in zip(colunas, achados[i : i + 2], strict=False):
            with coluna:
                cartao_achado(achado, com_link)


LARGURA_MAXIMA = 1400  # px: área larga para tabelas com muitas colunas


def area_larga(chave: str, largura_px: int = LARGURA_MAXIMA):
    """Container que passa da coluna central (layout "centered"), com até `largura_px` px.

    Para tabelas com muitas colunas: o resto da página continua centralizado. Use a largura
    que a tabela precisa (assim ela não sobra vazia à direita). O Streamlit dá a cada
    container com `key` a classe CSS `st-key-<chave>`; a margem negativa centraliza a área
    (o % da margem é da largura de quem a contém). Dentro de um st.expander, o expander
    deixa a área passar da borda. No celular, a área é a tela toda.
    Uso: `with area_larga("tabela_estoque", 1100): st.dataframe(...)`.
    """
    largura = f"min({largura_px}px, calc(100vw - 2rem))"
    st.html(
        f"<style>.st-key-{chave} {{ width: {largura}; max-width: none; "
        f"margin-left: calc((100% - {largura}) / 2); }}"
        f" details:has(.st-key-{chave}), [data-testid='stExpanderDetails']:has(.st-key-{chave})"
        " { overflow: visible; }</style>"
    )
    return st.container(key=chave)


def guardar_rotulo() -> None:
    """Callback do seletor: guarda a opção escolhida, que vale para todas as páginas."""
    st.session_state["periodo_rotulo"] = st.session_state["seletor_periodo"]


def guardar_datas() -> None:
    """Callback do calendário: guarda as datas só quando as duas foram escolhidas."""
    datas = st.session_state["seletor_datas"]
    if len(datas) == 2:  # enquanto escolhe, o calendário devolve só a primeira data
        st.session_state["periodo_datas"] = tuple(datas)


def seletor_periodo() -> None:
    """Seletor do período de análise, no topo das páginas que dependem dele.

    A escolha vale para todas as páginas da sessão. O estado de um widget não sobrevive com
    segurança à troca de página (o Streamlit pode recriá-lo com o valor padrão, a primeira
    opção). Por isso a escolha fica em chaves próprias (`periodo_rotulo`, `periodo_datas`),
    que só mudam quando o usuário mexe no seletor (callback `on_change`, como um listener em
    Java), e o widget é sempre restaurado a partir delas antes de ser desenhado.
    Precisa rodar antes das consultas da página: elas leem o período do session_state.
    """
    ref = referencia()
    inicio_hist, hoje = ref.data_inicio.date(), ref.data_referencia.date()
    prontas = opcoes(inicio_hist, hoje)
    rotulos = [*prontas, PERSONALIZADO]
    estado = st.session_state
    if estado.get("periodo_rotulo") not in rotulos:  # ex.: dados enviados com outro histórico
        estado["periodo_rotulo"] = PADRAO if PADRAO in rotulos else rotulos[0]
    estado["seletor_periodo"] = estado["periodo_rotulo"]
    st.selectbox(
        "Período de análise",
        rotulos,
        key="seletor_periodo",
        on_change=guardar_rotulo,
        help="Vale para vendas, margem, compra, funil e financiamento em todas as páginas. "
        "Estoque, carros parados e tarefas da semana mostram sempre a situação de hoje.",
    )
    rotulo = estado["periodo_rotulo"]
    if rotulo == PERSONALIZADO:
        padrao = prontas.get(PADRAO, (inicio_hist, hoje))
        inicio, fim = estado.setdefault("periodo_datas", padrao)
        # datas fora do histórico (ex.: dados enviados depois da escolha) voltam ao padrão
        if inicio < inicio_hist or fim > hoje or inicio > fim:
            inicio, fim = estado["periodo_datas"] = padrao
        # restaura o widget, exceto no meio de uma escolha (só a primeira data clicada)
        if len(estado.get("seletor_datas", ())) != 1:
            estado["seletor_datas"] = (inicio, fim)
        st.date_input(
            "De / até",
            key="seletor_datas",
            on_change=guardar_datas,
            min_value=inicio_hist,
            max_value=hoje,
            format="DD/MM/YYYY",
        )
        inicio, fim = estado["periodo_datas"]
    else:
        inicio, fim = prontas[rotulo]
    # o padrão fica como None: as views já usam os 12 meses sem precisar de SET VARIABLE
    estado[CHAVE_PERIODO] = None if rotulo == PADRAO else (inicio, fim)
    st.caption(
        f"Período: {formatar_data(inicio)} a {formatar_data(fim)} "
        f"({descrever(inicio, fim, inicio_hist, hoje)}). Estoque e tarefas: situação de hoje, "
        f"{formatar_data(hoje)}."
    )
