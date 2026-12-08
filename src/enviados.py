"""Monta um banco em memória com os CSVs enviados na página "Seus dados".

Os arquivos seguem o mesmo formato dos CSVs da demonstração (data/raw/): mesmos nomes de arquivo
e de colunas, separados por ponto e vírgula. Nada é gravado em disco: os bytes viram DataFrames
(pandas), que viram tabelas de um DuckDB em memória, e o mesmo SQL de src/sql/ roda em cima.
"""

from __future__ import annotations

import io
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path

import duckdb
import pandas as pd

from pipeline import PASTA_BRUTOS, PASTA_SQL, TABELAS_BRUTAS, executar_sql

LINHAS_DE_EXEMPLO = 3  # linhas da demonstração que vão no modelo, para mostrar o formato


@dataclass(frozen=True)
class Arquivo:
    """Um CSV esperado: o que ele traz e se o painel funciona sem ele."""

    tabela: str
    titulo: str
    descricao: str
    obrigatorio: bool = False


ARQUIVOS = (
    Arquivo("veiculos", "Veículos", "todos os carros que entraram na loja (vendidos ou não)", True),
    Arquivo("vendas", "Vendas", "uma linha por carro vendido", True),
    Arquivo(
        "modelos", "Modelos", "os modelos que a loja trabalha (o nome padrão de cada um)", True
    ),
    Arquivo("vendedores", "Vendedores", "código, nome ou apelido e % de comissão", True),
    Arquivo("custos_preparacao", "Custos de preparação", "funilaria, pintura, mecânica..."),
    Arquivo("historico_precos", "Histórico de preços", "cada mudança no preço anunciado"),
    Arquivo("plano_estoque", "Plano de estoque", "carros financiados pelo banco (floor plan)"),
    Arquivo("fipe", "Tabela FIPE", "valor FIPE de cada modelo e ano, mês a mês"),
    Arquivo("portais", "Portais", "Webmotors, OLX, iCarros, Instagram..."),
    Arquivo("investimento_portais", "Investimento nos portais", "quanto foi pago por mês"),
    Arquivo("leads", "Leads", "cada contato de interessado e até onde ele chegou no funil"),
    Arquivo("fichas_financiamento", "Fichas de financiamento", "pedidos de crédito aos bancos"),
)
assert {a.tabela for a in ARQUIVOS} == set(TABELAS_BRUTAS)  # um item por tabela do pipeline


def sem_acento(texto: str) -> str:
    """'Veículos.CSV' -> 'veiculos.csv'."""
    normal = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in normal if not unicodedata.combining(c))


def colunas_do_modelo() -> dict[str, list[str]]:
    """As colunas de cada CSV, lidas do cabeçalho dos arquivos da demonstração."""
    return {
        nome: pd.read_csv(PASTA_BRUTOS / f"{nome}.csv", sep=";", nrows=0, encoding="utf-8-sig")
        .columns.str.strip()
        .tolist()
        for nome in TABELAS_BRUTAS
    }


def modelo_zip() -> bytes:
    """ZIP com um CSV por tabela: o cabeçalho e algumas linhas de exemplo da demonstração."""
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w", zipfile.ZIP_DEFLATED) as zipado:
        for nome in TABELAS_BRUTAS:
            linhas = Path(PASTA_BRUTOS / f"{nome}.csv").read_text(encoding="utf-8-sig")
            exemplo = "\n".join(linhas.splitlines()[: LINHAS_DE_EXEMPLO + 1]) + "\n"
            # utf-8-sig: o Excel no Windows abre os acentos certo com o BOM no início
            zipado.writestr(f"{nome}.csv", exemplo.encode("utf-8-sig"))
    return memoria.getvalue()


def identificar(nome_arquivo: str) -> str | None:
    """Nome do arquivo -> tabela ('Veículos.csv' -> 'veiculos'), ou None se não reconhecer."""
    base = sem_acento(Path(nome_arquivo).stem).strip().replace(" ", "_").replace("-", "_")
    return base if base in TABELAS_BRUTAS else None


def ler_csv(conteudo: bytes) -> pd.DataFrame:
    """CSV em texto, tudo como texto (a tipagem e a limpeza são feitas no SQL).

    Aceita UTF-8 (com ou sem BOM) e Latin-1 (padrão antigo do Excel no Windows); separador
    ponto e vírgula, ou vírgula se o arquivo tiver uma coluna só com ponto e vírgula.
    """
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = conteudo.decode("latin-1")
    primeira = texto.split("\n", 1)[0]
    separador = ";" if primeira.count(";") >= primeira.count(",") else ","
    tabela = pd.read_csv(
        io.StringIO(texto), sep=separador, dtype=str, keep_default_na=False, na_values=[""]
    )
    tabela.columns = tabela.columns.str.strip()
    return tabela


def conferir(tabelas: dict[str, pd.DataFrame]) -> list[str]:
    """Problemas que impedem montar o painel: arquivo obrigatório ou coluna faltando."""
    modelo = colunas_do_modelo()
    problemas = [
        f"Falta o arquivo **{a.tabela}.csv** ({a.titulo}: {a.descricao})."
        for a in ARQUIVOS
        if a.obrigatorio and a.tabela not in tabelas
    ]
    for nome, tabela in tabelas.items():
        faltam = [c for c in modelo[nome] if c not in tabela.columns]
        if faltam:
            problemas.append(f"**{nome}.csv** sem as colunas: {', '.join(faltam)}.")
        elif tabela.empty and nome in {a.tabela for a in ARQUIVOS if a.obrigatorio}:
            problemas.append(f"**{nome}.csv** está vazio.")
    return problemas


def montar_banco(tabelas: dict[str, pd.DataFrame]) -> duckdb.DuckDBPyConnection:
    """Banco em memória com as tabelas enviadas (as que faltam entram vazias) e o SQL do painel.

    Colunas a mais nos arquivos são ignoradas: só entram as do modelo.
    """
    modelo = colunas_do_modelo()
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA bruto")
    for nome in TABELAS_BRUTAS:
        colunas = modelo[nome]
        tabela = tabelas.get(nome, pd.DataFrame(columns=colunas))[colunas].astype("string")
        con.register("enviada", tabela)  # o DataFrame vira uma tabela consultável, sem cópia
        con.execute(f"CREATE TABLE bruto.{nome} AS SELECT * FROM enviada")
        con.unregister("enviada")
    executar_sql(con, PASTA_SQL)
    return con


def conferir_banco(con: duckdb.DuckDBPyConnection) -> list[str]:
    """Problemas que só aparecem depois da limpeza (ex.: nenhuma venda com data legível)."""
    problemas = []
    vendas = con.execute(
        "SELECT count(*) FROM limpo.vendas WHERE data_venda IS NOT NULL"
    ).fetchone()[0]
    if not vendas:
        problemas.append("Nenhuma venda com data legível em vendas.csv (use dd/mm/aaaa).")
    sem_modelo = con.execute(
        "SELECT count(*) FILTER (WHERE id_modelo IS NULL), count(*) FROM limpo.veiculos"
    ).fetchone()
    if sem_modelo[1] and sem_modelo[0] == sem_modelo[1]:
        problemas.append(
            "Nenhum carro de veiculos.csv foi ligado a um modelo de modelos.csv: confira se a "
            "descrição dos carros traz a marca e o modelo cadastrados."
        )
    return problemas
