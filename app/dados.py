"""Acesso ao banco analítico para as páginas do dashboard."""

from __future__ import annotations

import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ / "src") not in sys.path:  # o módulo é relido a cada interação (ver Home.py)
    sys.path.insert(0, str(RAIZ / "src"))  # para importar pipeline, formatacao e diagnostico

from pipeline import CAMINHO_BANCO, banco_atualizado, construir_banco  # noqa: E402


def versao_dos_arquivos() -> tuple:
    """Nome, data de modificação e tamanho dos CSVs, SQL e módulos de src/.

    É barato (só lê os metadados dos arquivos) e muda sempre que um push altera dados ou código.
    Entra na chave dos caches abaixo: arquivo mudou = cache antigo deixa de ser usado.
    """
    arquivos = [*(RAIZ / "data" / "raw").glob("*.csv"), *(RAIZ / "src").rglob("*.sql")]
    arquivos += (RAIZ / "src").glob("*.py")
    return tuple(sorted((str(a), a.stat().st_mtime_ns, a.stat().st_size) for a in arquivos))


@st.cache_resource(show_spinner="Preparando os dados...")
def garantir_banco(versao: tuple = ()) -> Path:
    """Monta o banco se ele não existir ou tiver sido feito com CSVs/SQL antigos.

    No Streamlit Cloud o arquivo .duckdb sobrevive a um novo deploy: sem essa checagem, código
    novo leria um banco velho (sem as views novas). Roda uma vez para cada `versao` dos arquivos.
    """
    if not banco_atualizado():
        construir_banco()
    return CAMINHO_BANCO


CHAVE_ENVIADOS = "banco_enviado"  # onde a página "Seus dados" guarda o banco da sessão
CHAVE_PERIODO = "periodo"  # (início, fim) escolhido no seletor; ausente = padrão (12 meses)

Periodo = tuple[date, date] | None


def periodo_escolhido() -> Periodo:
    """O período do seletor, ou None para o padrão do SQL (últimos 12 meses)."""
    return st.session_state.get(CHAVE_PERIODO)


def aplicar_periodo(con: duckdb.DuckDBPyConnection, periodo: Periodo) -> None:
    """Informa o período às views (`analise.periodo`) nesta conexão.

    `SET VARIABLE` vale só para a sessão da conexão (cada cursor é uma sessão nova), como um
    parâmetro que todas as views enxergam. As datas vêm de objetos `date`, nunca de texto livre.
    """
    if periodo is None:
        return
    inicio, fim = periodo
    con.execute(f"SET VARIABLE periodo_inicio = DATE '{inicio.isoformat()}'")
    con.execute(f"SET VARIABLE periodo_fim = DATE '{fim.isoformat()}'")


@st.cache_data(ttl=3600)
def _consultar(sql: str, versao: tuple, periodo: Periodo) -> pd.DataFrame:
    with duckdb.connect(garantir_banco(versao=versao), read_only=True) as con:
        aplicar_periodo(con, periodo)
        return con.execute(sql).df()


def banco_enviado() -> duckdb.DuckDBPyConnection | None:
    """Banco em memória com os dados que o visitante enviou, ou None (dados de demonstração).

    Fica no `st.session_state`, que é de cada aba do navegador (como uma HttpSession em Java):
    um visitante nunca vê os dados de outro, e eles somem quando a sessão termina.
    """
    return st.session_state.get(CHAVE_ENVIADOS)


def consultar(sql: str) -> pd.DataFrame:
    """Executa uma consulta só de leitura, com cache de 1 hora (ou até os arquivos mudarem).

    Com dados enviados, consulta o banco da sessão e sem cache: o cache do Streamlit é
    compartilhado entre visitantes, e os dados de um não podem ir parar nele.
    """
    periodo = periodo_escolhido()
    con = banco_enviado()
    if con is not None:
        cursor = con.cursor()
        aplicar_periodo(cursor, periodo)
        return cursor.execute(sql).df()
    return _consultar(sql, versao_dos_arquivos(), periodo)


@st.cache_data(ttl=3600)
def _calcular(nome: str, versao: tuple, periodo: Periodo, _funcao: Callable):
    with duckdb.connect(garantir_banco(versao=versao), read_only=True) as con:
        aplicar_periodo(con, periodo)
        return _funcao(con)


def calcular(nome: str, funcao: Callable, com_periodo: bool = True):
    """Roda uma função de `diagnostico` (que recebe a conexão) com cache.

    A chave do cache é o `nome` + a versão dos arquivos + o período: parâmetros com `_` na
    frente o Streamlit não tenta hashear (uma função não dá para comparar de forma confiável).
    `com_periodo=False` para o que é "hoje" (tarefas da semana): sempre o período padrão.
    """
    periodo = periodo_escolhido() if com_periodo else None
    con = banco_enviado()
    if con is not None:
        cursor = con.cursor()
        aplicar_periodo(cursor, periodo)
        return funcao(cursor)
    return _calcular(nome, versao_dos_arquivos(), periodo, funcao)


def referencia() -> pd.Series:
    """Datas inicial e de referência ("hoje") dos dados."""
    return consultar("SELECT * FROM analise.referencia").iloc[0]
