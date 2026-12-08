"""Testes da formatação brasileira e dos utilitários de texto do diagnóstico."""

from datetime import date

import pandas as pd
import pytest

from diagnostico import Achado, juntar, junto, ordenar_por_impacto
from formatacao import (
    formatar_data,
    formatar_dias,
    formatar_km,
    formatar_mes,
    formatar_moeda,
    formatar_moeda_curta,
    formatar_numero,
    formatar_pct,
)


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(1234.56, "R$ 1.234,56"), (0, "R$ 0,00"), (-10, "-R$ 10,00"), (1_000_000, "R$ 1.000.000,00")],
)
def test_formatar_moeda(valor, esperado):
    assert formatar_moeda(valor) == esperado


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(950, "R$ 950"), (12_345, "R$ 12,3 mil"), (1_234_567, "R$ 1,2 mi"), (-4_000, "-R$ 4,0 mil")],
)
def test_formatar_moeda_curta(valor, esperado):
    assert formatar_moeda_curta(valor) == esperado


def test_formatar_numero_e_pct():
    assert formatar_numero(1234567.8) == "1.234.568"
    assert formatar_numero(1234.5, 1) == "1.234,5"
    assert formatar_pct(0.3934) == "39,3%"
    assert formatar_pct(0.28, 0) == "28%"


def test_formatar_datas():
    assert formatar_data(date(2026, 3, 5)) == "05/03/2026"
    assert formatar_data(None) == ""
    assert formatar_data(pd.NaT) == ""
    assert formatar_mes(date(2025, 1, 1)) == "jan/2025"


def test_formatar_km_e_dias():
    assert formatar_km(45320) == "45.320 km"
    assert formatar_km(0) == "0 km"
    assert formatar_dias(1) == "1 dia"
    assert formatar_dias(12) == "12 dias"
    assert formatar_dias(0) == "0 dias"


def test_juntar_e_junto():
    assert juntar(["a"]) == "a"
    assert juntar(["a", "b", "c"]) == "a, b e c"
    assert " " not in junto("R$ 43,3 mil")


def test_achados_ordenados_por_impacto_com_contexto_no_fim():
    def achado(tipo, impacto):
        return Achado("t", "v", "x", tipo, "estoque", impacto)

    contexto = achado("info", 99_999)
    pequeno, grande = achado("alerta", 1_000), achado("oportunidade", 50_000)
    assert ordenar_por_impacto([contexto, pequeno, grande]) == [grande, pequeno, contexto]


def test_formatar_moeda_sem_menos_zero():
    """-0,15 arredondado para inteiro é zero: nada de '-R$ 0'."""
    assert formatar_moeda(-0.15, 0) == "R$ 0"
    assert formatar_moeda(-0.6, 0) == "-R$ 1"
