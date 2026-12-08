"""Seus dados: enviar os CSVs exportados do sistema da revenda e ver o painel com eles.

Os arquivos viram um banco DuckDB em memória (src/enviados.py), guardado no st.session_state,
que é de cada aba do navegador. Nada vai para disco nem para o cache compartilhado.
"""

import duckdb
import pandas as pd
import streamlit as st

from componentes import cabecalho, link_pagina, secao
from dados import CHAVE_ENVIADOS, CHAVE_PERIODO, banco_enviado
from enviados import (
    ARQUIVOS,
    conferir,
    conferir_banco,
    identificar,
    ler_csv,
    modelo_zip,
    montar_banco,
)
from formatacao import formatar_data, formatar_numero

CHAVES_DO_PERIODO = (CHAVE_PERIODO, "periodo_rotulo", "periodo_datas")

cabecalho(
    "Seus dados",
    "Veja este mesmo painel com os dados da sua revenda: envie os arquivos CSV (planilha em "
    "texto, separada por ponto e vírgula) no formato do modelo.",
)
st.info(
    "**Para onde vão os arquivos:** são enviados ao servidor que hospeda este painel "
    "(Streamlit Community Cloud, um serviço de terceiros) e ficam só na memória durante a "
    "sua sessão. Não são gravados em disco nem compartilhados com outros visitantes, e são "
    "descartados quando a sessão termina.\n\n"
    "**Envie sem dados pessoais:** apague as colunas de nome, CPF (Cadastro de Pessoas "
    "Físicas), telefone e e-mail de clientes antes de enviar. As análises só precisam da placa "
    "ou do código de cada carro. No arquivo de vendedores, pode usar apelidos ou códigos no "
    "lugar dos nomes.",
    icon=":material/lock:",
)
st.warning(
    "**Navegue pelo menu do painel.** Recarregar a página (F5) ou fechar a aba apaga os dados "
    "enviados, e o painel volta à demonstração.",
    icon=":material/refresh:",
)


def recomecar_periodo() -> None:
    """Outros dados, outro histórico: o período volta ao padrão (últimos 12 meses)."""
    for chave in CHAVES_DO_PERIODO:
        st.session_state.pop(chave, None)


@st.cache_data
def modelo() -> bytes:
    """O modelo é sempre o mesmo: gera o ZIP uma vez só."""
    return modelo_zip()


# ---- 1. Modelo ----
secao(
    "1. Exporte os dados no formato do modelo",
    "Um arquivo CSV por tabela, com os mesmos nomes de arquivo e de colunas do modelo.",
)
st.markdown(
    "\n".join(
        f"- **{a.tabela}.csv** ({a.titulo}): {a.descricao}"
        + (" · *obrigatório*" if a.obrigatorio else "")
        for a in ARQUIVOS
    )
)
st.download_button(
    "Baixar o modelo (.zip com os 12 CSVs)",
    modelo(),
    file_name="modelo_revenda.zip",
    mime="application/zip",
    icon=":material/download:",
)
st.caption(
    "Cada CSV do modelo traz o cabeçalho e 3 linhas de exemplo (apague-as antes de preencher). "
    "Sem os opcionais, as páginas que dependem deles ficam vazias: sem leads, não há funil; "
    "sem FIPE, não há comparação com a tabela. Não precisa arrumar os dados antes: placas, "
    "grafias de modelo, datas em formatos diferentes e valores com R$ são tratados na limpeza."
)

# ---- 2. Enviar ----
secao("2. Envie os arquivos")
st.markdown(
    "Arraste os arquivos CSV para a caixa abaixo ou clique em **Escolher arquivos**. Pode "
    "enviar vários de uma vez; até 200 MB por arquivo."
)
# O st.file_uploader não tem parâmetro para os textos do botão e do limite (vêm em inglês:
# "Upload" e "200MB per file • CSV"). Este CSS troca só esses dois textos, dentro deste
# componente (classe st-key-arquivos_csv). Se uma versão nova do Streamlit mudar a estrutura,
# o pior caso é voltar o texto em inglês: as instruções acima continuam valendo.
st.html(
    "<style>"
    ".st-key-arquivos_csv [data-testid='stFileUploaderDropzone'] button"
    " [data-testid='stMarkdownContainer'] p,"
    " .st-key-arquivos_csv [data-testid='stFileUploaderDropzoneInstructions'] span"
    " { font-size: 0; }"
    ".st-key-arquivos_csv [data-testid='stFileUploaderDropzone'] button"
    " [data-testid='stMarkdownContainer'] p::after"
    " { content: 'Escolher arquivos'; font-size: 0.875rem; }"
    ".st-key-arquivos_csv [data-testid='stFileUploaderDropzoneInstructions'] span::after"
    " { content: 'Até 200 MB por arquivo · CSV'; font-size: 0.875rem; }"
    "</style>"
)
with st.container(key="arquivos_csv"):  # a chave dá ao container a classe do CSS acima
    arquivos = st.file_uploader(
        "Arquivos CSV", type=["csv"], accept_multiple_files=True, label_visibility="collapsed"
    )
assinatura = tuple(a.file_id for a in arquivos)

if arquivos and st.session_state.get("arquivo_enviado") != assinatura:
    tabelas, nao_reconhecidos, leitura = {}, [], []
    for arquivo in arquivos:
        nome = identificar(arquivo.name)
        if nome is None:
            nao_reconhecidos.append(arquivo.name)
            continue
        try:
            tabelas[nome] = ler_csv(arquivo.getvalue())
        except (pd.errors.ParserError, UnicodeDecodeError) as erro:
            leitura.append(f"Não deu para ler **{arquivo.name}**: {str(erro).splitlines()[0]}")
    if nao_reconhecidos:
        st.warning(
            "Arquivos com nome fora do modelo (ignorados): "
            + ", ".join(nao_reconhecidos)
            + ". Renomeie para um dos nomes da lista acima.",
            icon=":material/help:",
        )
    secao("3. Confira o que foi lido")
    st.dataframe(
        pd.DataFrame(
            {
                "Arquivo": [f"{a.tabela}.csv" for a in ARQUIVOS],
                "Situação": [
                    "Recebido"
                    if a.tabela in tabelas
                    else ("Falta (obrigatório)" if a.obrigatorio else "Não enviado (opcional)")
                    for a in ARQUIVOS
                ],
                "Linhas": [len(tabelas[a.tabela]) if a.tabela in tabelas else 0 for a in ARQUIVOS],
            }
        ),
        hide_index=True,
        column_config={
            "Arquivo": st.column_config.TextColumn(width=200),
            "Situação": st.column_config.TextColumn(width=180),
        },
        height=36 * (len(ARQUIVOS) + 1),  # as 12 linhas à vista, sem rolar
    )
    problemas = leitura + conferir(tabelas)
    if problemas:
        st.error("Ainda não deu para montar o painel:", icon=":material/error:")
        st.markdown("\n".join(f"- {p}" for p in problemas))
    elif st.button("Montar o painel com estes dados", type="primary", icon=":material/play_arrow:"):
        with st.spinner("Limpando os dados e calculando as métricas..."):
            try:
                con = montar_banco(tabelas)
                problemas = conferir_banco(con)
            except duckdb.Error as erro:  # ex.: um valor que o SQL não consegue converter
                problemas = [
                    "Algum valor não está no formato esperado. Confira os arquivos com o "
                    f"modelo. Detalhe técnico: `{str(erro).splitlines()[0][:200]}`"
                ]
        if problemas:
            st.error("Ainda não deu para montar o painel:", icon=":material/error:")
            st.markdown("\n".join(f"- {p}" for p in problemas))
        else:
            st.session_state[CHAVE_ENVIADOS] = con
            st.session_state["arquivo_enviado"] = assinatura
            st.session_state["nome_arquivo_enviado"] = f"{len(tabelas)} arquivos CSV"
            recomecar_periodo()
            st.rerun()  # o topo de todas as páginas passa a dizer "Dados enviados por você"

# ---- Painel montado ----
con = banco_enviado()
if con is not None:
    secao("Painel montado com os seus dados")
    ref = con.execute("SELECT data_inicio, data_referencia FROM analise.referencia").fetchone()
    vendas = con.execute("SELECT count(*) FROM limpo.vendas").fetchone()[0]
    carros = con.execute("SELECT count(*) FROM analise.estoque_atual").fetchone()[0]
    st.success(
        f"Dados de {formatar_data(ref[0])} a {formatar_data(ref[1])} (o painel mostra a "
        f"situação em {formatar_data(ref[1])}): {formatar_numero(vendas)} vendas e "
        f"{formatar_numero(carros)} carros no pátio.",
        icon=":material/check_circle:",
    )
    st.markdown("Agora é só navegar pelo menu. Por onde começar:")
    link_pagina("visao_geral", "Resumo do negócio e o que fazer esta semana")
    link_pagina("estoque", "Carros parados e quanto custa cada dia")
    link_pagina("dados_brutos", "O que a limpeza corrigiu nos seus arquivos")
