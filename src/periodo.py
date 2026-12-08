"""Períodos de análise que o painel oferece e como descrevê-los em texto.

O período escolhido vale para vendas, margem, compra, funil e financiamento. O que é "hoje"
(estoque, carros parados, tarefas da semana) não muda com ele. O SQL lê o período de
`analise.periodo`; sem escolha, usa o padrão (últimos 12 meses).
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from formatacao import formatar_data, formatar_mes

PADRAO = "Últimos 12 meses"
PERSONALIZADO = "Escolher as datas"
MESES_RECENTES = (12, 6, 3)


def menos_meses(d: date, meses: int) -> date:
    """date(2026, 3, 31) - 1 mês -> date(2026, 2, 28) (o dia é ajustado ao fim do mês)."""
    total = d.year * 12 + d.month - 1 - meses
    ano, mes = divmod(total, 12)
    return date(ano, mes + 1, min(d.day, calendar.monthrange(ano, mes + 1)[1]))


def ultimos_meses(referencia: date, meses: int) -> tuple[date, date]:
    """Os últimos `meses` meses até `referencia`, inclusive: 12 meses = 365 ou 366 dias."""
    return menos_meses(referencia, meses) + timedelta(days=1), referencia


def opcoes(inicio_historico: date, referencia: date) -> dict[str, tuple[date, date]]:
    """Rótulo -> (início, fim) das opções prontas, cortadas no histórico.

    Opções que não têm nenhum dia dentro do histórico (ex.: "ano passado" num histórico de
    3 meses) ficam de fora, e "Últimos N meses" só aparece se o histórico cobre os N meses
    inteiros. As outras que passam do início do histórico começam nele.
    """
    ano = referencia.year
    candidatas = {f"Últimos {n} meses": ultimos_meses(referencia, n) for n in MESES_RECENTES} | {
        f"Este ano ({ano})": (date(ano, 1, 1), referencia),
        f"Ano passado ({ano - 1})": (date(ano - 1, 1, 1), date(ano - 1, 12, 31)),
        f"Histórico completo (desde {formatar_mes(inicio_historico)})": (
            inicio_historico,
            referencia,
        ),
    }
    return {
        rotulo: (max(inicio, inicio_historico), min(fim, referencia))
        for rotulo, (inicio, fim) in candidatas.items()
        if fim >= inicio_historico
        and inicio <= referencia
        # "Últimos 6 meses" num histórico de 2 meses prometeria dados que não existem
        and not (rotulo.startswith("Últimos") and inicio < inicio_historico)
    }


def descrever(inicio: date, fim: date, inicio_historico: date, referencia: date) -> str:
    """Texto do período para frases: 'nos últimos 12 meses', 'em 2025', 'de 01/03 a ...'."""
    if fim == referencia:
        n = meses_recentes(inicio, fim)
        if n:
            return f"nos últimos {n} meses"
        if inicio == inicio_historico and inicio.day == 1:
            return f"desde {formatar_mes(inicio)}"
        if inicio == date(fim.year, 1, 1):
            return f"em {fim.year} (até {fim:%d/%m})"
        return f"desde {formatar_data(inicio)}"
    if ano_inteiro(inicio, fim):
        return f"em {inicio.year}"
    return f"de {formatar_data(inicio)} a {formatar_data(fim)}"


def ano_inteiro(inicio: date, fim: date) -> bool:
    """True se o período é um ano do calendário completo (1º/jan a 31/dez)."""
    return (inicio, fim) == (date(inicio.year, 1, 1), date(inicio.year, 12, 31))


def meses_recentes(inicio: date, fim: date) -> int | None:
    """12, 6 ou 3 se o período é "os últimos N meses" até `fim`; senão None."""
    return next((n for n in MESES_RECENTES if (inicio, fim) == ultimos_meses(fim, n)), None)


def anterior(inicio: date, fim: date) -> tuple[date, date]:
    """O período equivalente logo antes, para comparar (ano com ano, N meses com N meses)."""
    if ano_inteiro(inicio, fim):
        return date(inicio.year - 1, 1, 1), date(inicio.year - 1, 12, 31)
    n = meses_recentes(inicio, fim)
    if n:
        return ultimos_meses(inicio - timedelta(days=1), n)
    dias = (fim - inicio).days + 1
    return inicio - timedelta(days=dias), inicio - timedelta(days=1)


def descrever_anterior(inicio: date, fim: date) -> str:
    """Texto do período anterior: 'nos 12 meses anteriores', 'em 2024' ou as datas."""
    if ano_inteiro(inicio, fim):
        return f"em {inicio.year - 1}"
    n = meses_recentes(inicio, fim)
    if n:
        return f"nos {n} meses anteriores"
    a_inicio, a_fim = anterior(inicio, fim)
    return f"no período anterior ({formatar_data(a_inicio)} a {formatar_data(a_fim)})"


DIAS_ATRASO = 3  # dados mais antigos que isso (em relação à data real): avisar o usuário


def dados_atrasados(data_referencia: date, hoje: date, limite: int = DIAS_ATRASO) -> bool:
    """True quando o dado mais recente tem mais de `limite` dias em relação à data real."""
    return (hoje - data_referencia).days > limite
