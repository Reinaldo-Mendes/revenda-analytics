"""Dados brutos: como os dados chegam do sistema da loja e o que a limpeza corrige."""

import streamlit as st

from componentes import area_larga, cabecalho, link_pagina, secao
from dados import RAIZ, banco_enviado, consultar
from enviados import ARQUIVOS
from formatacao import formatar_numero

# O que a limpeza faz em cada exemplo de analise.exemplos_limpeza (mesma ordem da view)
EXPLICACOES = {
    "Placa": "Tira traço, espaço e minúscula. Os padrões antigo (ABC1234) e Mercosul (ABC1D23) "
    "continuam valendo.",
    "Modelo": "Cada um escreve o modelo de um jeito: a descrição é ligada ao nome padrão do "
    "cadastro de modelos, ignorando ordem das palavras, maiúsculas e a marca.",
    "Ano": "Ano com 2 dígitos (17/17) ou só um ano: vira ano de fabricação/modelo completo.",
    "Km (zero a mais)": "Um carro roda de 5 a 26 mil km por ano. Bem acima disso para a idade "
    "dele: um zero digitado a mais.",
    "Km (dígito a menos)": "Bem abaixo disso (menos de 3 mil km por ano): faltou um dígito.",
    "Data": "Datas em formatos misturados (dd/mm/aa, dd-mm-aaaa, aaaa-mm-dd): o formato é "
    "reconhecido pelo padrão do texto.",
    "Origem": "Mesma origem escrita de outro jeito: padronizada.",
    "Custo sem carro": "Custo de preparação com placa em branco ou que não existe: não é rateado "
    "entre os carros. Aparece à parte, como 'preparação sem carro identificado'.",
}

demonstracao = banco_enviado() is None
cabecalho(
    "Dados brutos",
    "Como os dados chegam do sistema da loja, antes de qualquer limpeza. "
    + (
        "Tudo fictício, gerado por script, mas com a bagunça de uma exportação real."
        if demonstracao
        else "Aqui, os arquivos que você enviou."
    ),
)

titulos = {a.tabela: a.titulo for a in ARQUIVOS}
contagens = consultar(
    " UNION ALL ".join(
        f"SELECT '{t}' AS tabela, count(*) AS linhas FROM bruto.{t}" for t in titulos
    )
)
qualidade = consultar("SELECT problema, quantidade FROM analise.qualidade_dados")
col1, col2 = st.columns(2)
col1.metric(
    "Linhas recebidas",
    formatar_numero(contagens.linhas.sum()),
    border=True,
    help=f"Nos {len(titulos)} arquivos CSV.",
)
col2.metric(
    "Problemas tratados",
    formatar_numero(qualidade.quantidade.sum()),
    border=True,
    help="Soma da tabela 'O que a limpeza encontrou', abaixo.",
)

# ---- Antes x depois ----
exemplos = consultar("SELECT * FROM analise.exemplos_limpeza ORDER BY ordem")
secao("Antes × depois da limpeza", "Um exemplo real de cada problema, lado a lado.")
st.markdown(
    "\n".join(
        f"- **{e.campo}:** `{e.como_veio}` → `{e.depois_da_limpeza}`. "
        f"{EXPLICACOES.get(e.campo, '')}"
        for e in exemplos.itertuples()
    )
)

# ---- Quanto de cada problema ----
secao(
    "O que a limpeza encontrou",
    "Quantas linhas tinham cada problema. As corrigidas entram normalmente nas análises.",
)
st.dataframe(
    qualidade.rename(columns={"problema": "Problema", "quantidade": "Linhas"}),
    hide_index=True,
    column_config={"Problema": st.column_config.TextColumn(width=480)},
)
sem_carro = consultar(
    """
    SELECT count(*) AS n, coalesce(sum(valor), 0) AS valor
    FROM limpo.custos_preparacao WHERE id_veiculo IS NULL
    """
).iloc[0]
if sem_carro.n:
    st.caption(
        f"Os {formatar_numero(sem_carro.n)} custos de preparação sem carro identificado (em "
        "todo o histórico) não entram na margem de nenhum carro: aparecem como linha à parte no "
        "resultado de cada período, na página Vendas e margem."
    )

# ---- Arquivos completos ----
secao(
    "Os arquivos como chegaram",
    "Separados por ponto e vírgula, sem nenhum tratamento."
    if demonstracao
    else "Cada arquivo enviado, sem nenhum tratamento.",
)
linhas = dict(zip(contagens.tabela, contagens.linhas, strict=True))
rotulo = st.pills("Arquivo", list(titulos.values()), default="Veículos") or "Veículos"
tabela = next(t for t, titulo in titulos.items() if titulo == rotulo)
bruto = consultar(f"SELECT * FROM bruto.{tabela}")
descricao = next(a.descricao for a in ARQUIVOS if a.tabela == tabela)
st.caption(
    f"`{tabela}.csv`: {descricao}. {formatar_numero(linhas[tabela])} linhas, "
    f"{len(bruto.columns)} colunas."
)
with area_larga("tabela_bruta", 1400):
    st.dataframe(bruto.fillna(""), hide_index=True, height=420)  # célula vazia aparece vazia
if demonstracao:  # para baixar, só os arquivos da demonstração (que estão no projeto)
    st.download_button(
        f"Baixar {tabela}.csv",
        (RAIZ / "data" / "raw" / f"{tabela}.csv").read_bytes(),
        file_name=f"{tabela}.csv",
        mime="text/csv",
        icon=":material/download:",
    )
link_pagina("seus_dados", "Ver este painel com os dados da sua revenda")
