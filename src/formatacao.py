"""Formatação no padrão brasileiro, usada pelo dashboard e pelo bot do Telegram."""

from __future__ import annotations

from datetime import date

import pandas as pd

MESES = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]  # fmt: skip
MESES_ABREV = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def formatar_numero(valor: float, casas: int = 0) -> str:
    """1234567.8 -> '1.234.568' (ponto no milhar, vírgula no decimal)."""
    texto = f"{valor:,.{casas}f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def formatar_moeda(valor: float, casas: int = 2) -> str:
    """1234.5 -> 'R$ 1.234,50'; negativos ficam '-R$ 10,00' (e -0,15 com 0 casas, 'R$ 0')."""
    sinal = "-" if round(valor, casas) < 0 else ""
    return f"{sinal}R$ {formatar_numero(abs(valor), casas)}"


def formatar_moeda_curta(valor: float) -> str:
    """Valor resumido para KPIs: 'R$ 950', 'R$ 12,3 mil', 'R$ 1,2 mi'."""
    absoluto = abs(valor)
    sinal = "-" if valor < 0 else ""
    if absoluto >= 1_000_000:
        return f"{sinal}R$ {formatar_numero(absoluto / 1_000_000, 1)} mi"
    if absoluto >= 1_000:
        return f"{sinal}R$ {formatar_numero(absoluto / 1_000, 1)} mil"
    return f"{sinal}R$ {formatar_numero(absoluto, 0)}"


def formatar_pct(fracao: float, casas: int = 1) -> str:
    """0.3934 -> '39,3%'."""
    return f"{formatar_numero(fracao * 100, casas)}%"


def formatar_data(d: date | None) -> str:
    """date(2026, 11, 26) -> '26/11/2026'; None/NaT -> ''."""
    return "" if d is None or pd.isna(d) else d.strftime("%d/%m/%Y")


def formatar_mes(d: date) -> str:
    """date(2026, 11, 1) -> 'nov/2026'."""
    return f"{MESES_ABREV[d.month - 1]}/{d.year}"


def formatar_mes_completo(d: date) -> str:
    """date(2026, 11, 1) -> 'novembro de 2026' (para tooltips)."""
    return f"{MESES[d.month - 1]} de {d.year}"


def formatar_km(km: float) -> str:
    """45320 -> '45.320 km'."""
    return f"{formatar_numero(km)} km"


def formatar_dias(dias: int) -> str:
    """1 -> '1 dia'; 12 -> '12 dias'."""
    return f"{formatar_numero(dias)} {'dia' if dias == 1 else 'dias'}"


def formatar_minutos(valor: float) -> str:
    """11 -> '11 min'; 248 -> '4 h 8 min'; 3000 -> '2,1 dias'."""
    if pd.isna(valor):
        return "—"
    if valor < 60:
        return f"{formatar_numero(valor)} min"
    if valor < 1440:
        horas, resto = divmod(int(round(valor)), 60)
        return f"{horas} h {resto} min" if resto else f"{horas} h"
    return f"{formatar_numero(valor / 1440, 1)} dias"
