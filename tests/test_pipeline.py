"""Testes da mecânica do pipeline, com CSVs e SQL mínimos (só cabeçalho e uma linha).

O SQL de verdade precisa das colunas reais; ele é testado contra o gabarito do gerador em
test_gerar_dados.py e test_limpeza.py (fixture `con` do conftest.py).
"""

import duckdb
import pytest

from pipeline import TABELAS_BRUTAS, banco_atualizado, construir_banco

# Bytes, não texto: no Windows, write_text troca cada LF por CRLF (e CRLF viraria CR CR LF)
CSV_MINIMO = b"codigo;valor\r\n1;R$ 10,00\r\n"
SQL_MINIMO = "CREATE SCHEMA analise; CREATE TABLE analise.teste AS SELECT valor FROM bruto.vendas;"


@pytest.fixture
def pastas(tmp_path):
    """Pasta de CSVs mínimos e uma pasta SQL mínima, para os testes poderem alterá-las."""
    brutos = tmp_path / "raw"
    brutos.mkdir()
    for nome in TABELAS_BRUTAS:
        (brutos / f"{nome}.csv").write_bytes(CSV_MINIMO)
    sql = tmp_path / "sql"
    sql.mkdir()
    (sql / "01_teste.sql").write_text(SQL_MINIMO, encoding="utf-8")
    return brutos, sql


def test_carrega_todos_os_csvs_como_texto(pastas, tmp_path):
    brutos, sql = pastas
    banco = construir_banco(brutos, tmp_path / "teste.duckdb", sql)
    with duckdb.connect(banco, read_only=True) as con:
        for nome in TABELAS_BRUTAS:
            assert con.execute(f"SELECT valor FROM bruto.{nome}").fetchone()[0] == "R$ 10,00"


def test_banco_desatualizado_e_reconhecido(pastas, tmp_path):
    """Banco feito com CSV ou SQL antigo (ou sem a marca de versão) precisa ser reconstruído."""
    brutos, sql = pastas
    banco = tmp_path / "teste.duckdb"
    assert not banco_atualizado(banco, brutos, sql)  # não existe

    construir_banco(brutos, banco, sql)
    assert banco_atualizado(banco, brutos, sql)

    (sql / "99_nova_view.sql").write_text("SELECT 1;", encoding="utf-8")
    assert not banco_atualizado(banco, brutos, sql)  # SQL mudou
    (sql / "99_nova_view.sql").unlink()
    assert banco_atualizado(banco, brutos, sql)

    (brutos / "vendas.csv").write_bytes(CSV_MINIMO.replace(b"10,00", b"5,00"))
    assert not banco_atualizado(banco, brutos, sql)  # CSV mudou

    construir_banco(brutos, banco, sql)
    duckdb.connect(banco).execute("DROP TABLE meta.versao").close()
    assert not banco_atualizado(banco, brutos, sql)  # banco de antes da marca


def test_falha_no_sql_nao_estraga_o_banco_anterior(pastas, tmp_path):
    brutos, sql = pastas
    banco = construir_banco(brutos, tmp_path / "teste.duckdb", sql)
    (sql / "99_quebrado.sql").write_text("SELECT * FROM tabela_que_nao_existe;", encoding="utf-8")
    with pytest.raises(duckdb.Error):
        construir_banco(brutos, banco, sql)
    with duckdb.connect(banco, read_only=True) as con:  # o banco antigo continua inteiro
        assert con.execute("SELECT count(*) FROM bruto.vendas").fetchone()[0] == 1
