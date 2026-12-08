"""Testes das macros de limpeza (src/sql/01_limpeza.sql) e da sujeira do gerador.

A sujeira gerada por Python precisa ser desfeita pelo SQL: estes testes ligam as duas pontas.
A fixture `con` vem do conftest.py: é o banco completo, onde as macros ficam gravadas.
"""

from datetime import date

import numpy as np
import pytest

from gerar_dados import formatar_data_suja, formatar_decimal_br, formatar_moeda_br, subtrair_meses


def aplicar(con, macro: str, texto: str | None):
    """Executa uma macro sobre um texto e devolve o resultado."""
    return con.execute(f"SELECT {macro}(?::VARCHAR)", [texto]).fetchone()[0]


@pytest.mark.parametrize("texto", ["07/12/2026", "2026-12-07", "07/12/26", "07-12-2026"])
def test_para_data_entende_os_quatro_formatos(con, texto):
    assert aplicar(con, "para_data", texto) == date(2026, 12, 7)


def test_para_data_desconhecida_vira_nulo(con):
    assert aplicar(con, "para_data", "dez/2026") is None
    assert aplicar(con, "para_data", None) is None


def test_datas_sujas_do_gerador_voltam_ao_original(con):
    rng = np.random.default_rng(42)
    originais = [date(2025, 1, 1), date(2025, 2, 28), date(2026, 12, 7)] * 30
    for original in originais:
        assert aplicar(con, "para_data", formatar_data_suja(original, rng)) == original


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [("R$ 89.900,00", 89900), ("1234,56", 1234.56), (" 75000 ", 75000), ("abc", None)],
)
def test_para_decimal(con, texto, esperado):
    obtido = aplicar(con, "para_decimal", texto)
    assert (obtido is None) if esperado is None else float(obtido) == pytest.approx(esperado)


def test_valores_do_gerador_voltam_ao_original(con):
    for valor in (0.5, 1234.5, 89_900.0, 1_250_000.99):
        assert float(aplicar(con, "para_decimal", formatar_moeda_br(valor))) == valor
        assert float(aplicar(con, "para_decimal", formatar_decimal_br(valor))) == valor


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("ABC-1234", "ABC1234"),  # padrão antigo
        ("abc1234", "ABC1234"),
        ("ABC1D23", "ABC1D23"),  # padrão Mercosul
        (" abc 1d23 ", "ABC1D23"),
        ("AB1234", None),  # faltando letra
        ("ABCD123", None),
        ("", None),
    ],
)
def test_normalizar_placa(con, texto, esperado):
    assert aplicar(con, "normalizar_placa", texto) == esperado


def test_subtrair_meses_ajusta_fim_de_mes():
    assert subtrair_meses(date(2026, 12, 7), 24) == date(2024, 12, 7)
    assert subtrair_meses(date(2026, 3, 31), 1) == date(2026, 2, 28)
