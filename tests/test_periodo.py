"""Testes das opções e textos de período (src/periodo.py)."""

from datetime import date

import pytest

import periodo as per

INICIO = date(2021, 12, 1)
HOJE = date(2026, 12, 7)


def test_menos_meses_ajusta_o_fim_do_mes():
    assert per.menos_meses(date(2026, 3, 31), 1) == date(2026, 2, 28)
    assert per.menos_meses(date(2024, 3, 31), 1) == date(2024, 2, 29)
    assert per.menos_meses(date(2026, 1, 15), 13) == date(2024, 12, 15)


def test_opcoes_prontas():
    op = per.opcoes(INICIO, HOJE)
    assert list(op)[0] == per.PADRAO
    assert op["Últimos 12 meses"] == (date(2025, 12, 8), HOJE)
    assert op["Este ano (2026)"] == (date(2026, 1, 1), HOJE)
    assert op["Ano passado (2025)"] == (date(2025, 1, 1), date(2025, 12, 31))
    assert op["Histórico completo (desde dez/2021)"] == (INICIO, HOJE)


def test_opcoes_cortadas_num_historico_curto():
    """Dados enviados com 4 meses: sem 'ano passado' nem 12 e 6 meses (não cabem nos dados)."""
    inicio = date(2026, 8, 10)
    op = per.opcoes(inicio, HOJE)
    assert "Ano passado (2025)" not in op
    assert "Últimos 12 meses" not in op and "Últimos 6 meses" not in op
    assert op["Últimos 3 meses"] == per.ultimos_meses(HOJE, 3)
    assert op["Este ano (2026)"] == (inicio, HOJE)
    assert all(i >= inicio and f <= HOJE for i, f in op.values())


@pytest.mark.parametrize(
    ("inicio", "fim", "texto"),
    [
        (date(2025, 12, 8), HOJE, "nos últimos 12 meses"),
        (date(2026, 9, 8), HOJE, "nos últimos 3 meses"),
        (INICIO, HOJE, "desde dez/2021"),
        (date(2026, 1, 1), HOJE, "em 2026 (até 07/12)"),
        (date(2026, 2, 1), HOJE, "desde 01/02/2026"),
        (date(2025, 1, 1), date(2025, 12, 31), "em 2025"),
        (date(2026, 3, 1), date(2026, 5, 31), "de 01/03/2026 a 31/05/2026"),
    ],
)
def test_descrever(inicio, fim, texto):
    assert per.descrever(inicio, fim, INICIO, HOJE) == texto


def test_periodo_anterior_equivalente():
    # ano com ano (2024 é bissexto: não dá para contar 365 dias para trás)
    assert per.anterior(date(2025, 1, 1), date(2025, 12, 31)) == (
        date(2024, 1, 1),
        date(2024, 12, 31),
    )
    assert per.descrever_anterior(date(2025, 1, 1), date(2025, 12, 31)) == "em 2024"
    # 12 meses com os 12 meses de antes, sem buraco nem sobreposição
    a_inicio, a_fim = per.anterior(date(2025, 12, 8), HOJE)
    assert (a_inicio, a_fim) == (date(2024, 12, 8), date(2025, 12, 7))
    assert per.descrever_anterior(date(2025, 12, 8), HOJE) == "nos 12 meses anteriores"
    # datas livres: mesmo número de dias, logo antes
    assert per.anterior(date(2026, 3, 1), date(2026, 3, 10)) == (
        date(2026, 2, 19),
        date(2026, 2, 28),
    )


def test_dados_atrasados_so_depois_de_3_dias():
    from periodo import dados_atrasados

    assert not dados_atrasados(date(2026, 12, 5), date(2026, 12, 8))  # 3 dias: ainda em dia
    assert dados_atrasados(date(2026, 12, 4), date(2026, 12, 8))
