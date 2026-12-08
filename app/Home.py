"""Ponto de entrada do dashboard: configura a página e monta o menu de navegação.

Rodar com: uv run streamlit run app/Home.py

Cada página fica em app/paginas/. O `st.navigation` substitui a pasta `pages/` automática e
deixa escolher título, ícone e ordem do menu (como um roteador num app web em Java).
"""

import sys
from pathlib import Path

import streamlit as st

# Depois de um push, o Streamlit Cloud atualiza os arquivos mas mantém o processo Python: módulos
# já importados (src/, app/) ficariam na versão antiga e quebrariam com o código novo
# (ImportError). Por isso, quando algum .py do projeto muda no disco, descartamos os módulos do
# próprio projeto para que sejam lidos de novo. Só quando muda: o Streamlit roda as sessões de
# vários visitantes ao mesmo tempo (threads do mesmo processo), e descartar a cada interação
# faria uma sessão apagar módulos que outra está importando. Os caches do Streamlit continuam
# valendo, porque são guardados fora dos módulos.
PASTAS_DO_PROJETO = {
    Path(__file__).resolve().parent,
    Path(__file__).resolve().parent.parent / "src",
}
versao_do_codigo = max(
    arquivo.stat().st_mtime for pasta in PASTAS_DO_PROJETO for arquivo in pasta.glob("*.py")
)
# guardado no módulo sys, que vive o processo todo (um "campo estático" global, como em Java)
if getattr(sys, "_revenda_versao_do_codigo", versao_do_codigo) != versao_do_codigo:
    for nome, modulo in list(sys.modules.items()):
        arquivo = getattr(modulo, "__file__", None)
        if (
            not nome.startswith("__")
            and arquivo
            and Path(arquivo).resolve().parent in PASTAS_DO_PROJETO
        ):
            sys.modules.pop(nome, None)  # outra sessão pode ter tirado antes: sem erro
sys._revenda_versao_do_codigo = versao_do_codigo

from componentes import PAGINAS  # noqa: E402
from dados import CHAVE_ENVIADOS, CHAVE_PERIODO, banco_enviado  # noqa: E402

st.set_page_config(
    page_title="Revenda Analytics",
    page_icon=":material/directions_car:",
    layout="wide",  # gráficos e tabelas com a largura toda da tela (apresentações)
)
# Texto com largura de leitura: linhas de mais de ~900 px cansam. Gráficos, tabelas e cartões
# continuam com a largura toda. Os seletores são da versão do Streamlit (data-testid), estáveis
# há várias versões; se mudarem, o pior caso é o texto voltar a ocupar a largura toda.
st.html(
    "<style>"
    "[data-testid='stMarkdownContainer'], [data-testid='stCaptionContainer'],"
    " [data-testid='stHeading'], [data-testid='stAlert'], [data-testid='stSelectbox'],"
    " [data-testid='stDateInput'], [data-testid='stFileUploader'] { max-width: 900px; }"
    # caixas com borda só de texto (resumo, tarefas): da largura do texto, não da tela
    " [data-testid='stLayoutWrapper']:not(:has([data-testid='stPlotlyChart'],"
    " [data-testid='stDataFrame'], [data-testid='stHorizontalBlock'])) { max-width: 940px; }"
    # linhas de KPIs e de cartões: duas colunas legíveis, sem esticar até a borda
    " [data-testid='stHorizontalBlock']:not(:has([data-testid='stPlotlyChart'],"
    " [data-testid='stDataFrame'])) { max-width: 1200px; }"
    "</style>"
)

paginas = [
    st.Page(caminho, title=titulo, icon=icone, default=chave == "visao_geral")
    for chave, (caminho, titulo, icone) in PAGINAS.items()
]
pagina = st.navigation(paginas, position="top")

# Com dados enviados pelo visitante, todas as páginas avisam e oferecem o caminho de volta.
if banco_enviado() is not None:
    with st.container(border=True):
        nome = st.session_state.get("nome_arquivo_enviado", "planilha enviada")
        st.markdown(f":material/upload_file: Você está vendo **os seus dados** ({nome}).")
        st.caption("Use o menu para navegar: recarregar a página (F5) apaga estes dados.")
        if st.button("Voltar aos dados de demonstração", icon=":material/undo:"):
            for chave in (
                CHAVE_ENVIADOS,
                "arquivo_enviado",
                "nome_arquivo_enviado",
                CHAVE_PERIODO,  # outro histórico: o período volta ao padrão (12 meses)
                "periodo_rotulo",
                "periodo_datas",
            ):
                st.session_state.pop(chave, None)  # o banco em memória é descartado
            st.rerun()
pagina.run()
