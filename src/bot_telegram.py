"""Envia o resumo semanal da revenda para um chat do Telegram.

Configuração (variáveis de ambiente; no GitHub Actions elas vêm dos Secrets):
    TELEGRAM_TOKEN    token do bot, dado pelo @BotFather
    TELEGRAM_CHAT_ID  id do chat que recebe a mensagem
    DASHBOARD_URL     (opcional) link do dashboard, incluído no fim da mensagem

Uso:
    uv run python src/bot_telegram.py              # envia (ou só mostra, se faltar token)
    uv run python src/bot_telegram.py --mostrar    # só mostra a mensagem, nunca envia

Conteúdo: vendas dos últimos 7 dias contra os 7 anteriores, o estoque de hoje, as tarefas da
semana e os achados de maior impacto, com as mesmas funções (e os mesmos números) do painel.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from html import escape

import duckdb
import requests

from diagnostico import contar, principais_achados, tarefas_da_semana
from formatacao import formatar_data, formatar_moeda_curta, formatar_pct
from pipeline import CAMINHO_BANCO, banco_atualizado, construir_banco

LIMITE_TELEGRAM = 4096  # tamanho máximo de uma mensagem (conferido nos testes)
QTD_ACHADOS = 2  # só os de maior impacto: o detalhe fica no painel


def comparar(atual: float, anterior: float) -> str:
    """Variação contra a semana anterior, com seta: ' (▲ 10,0% vs semana anterior)'."""
    if not anterior:
        return ""
    variacao = atual / anterior - 1
    seta = "▲" if variacao >= 0 else "▼"
    return f" ({seta} {formatar_pct(abs(variacao))} vs semana anterior)"


def html(markdown: str) -> str:
    """Markdown simples do painel -> HTML do Telegram: escapa e troca **x** por <b>x</b>."""
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escape(markdown, quote=False))


def semana(con: duckdb.DuckDBPyConnection) -> dict:
    """Vendas dos últimos 7 dias até a data de referência e dos 7 dias anteriores."""
    linha = con.execute(
        """
        SELECT
            r.data_referencia AS hoje,
            count(*) FILTER (WHERE m.data_venda > r.data_referencia - 7) AS vendas,
            coalesce(sum(m.valor_venda) FILTER (WHERE m.data_venda > r.data_referencia - 7), 0)
                ::DOUBLE AS faturamento,
            coalesce(sum(m.margem_real) FILTER (WHERE m.data_venda > r.data_referencia - 7), 0)
                ::DOUBLE AS margem,
            count(*) FILTER (WHERE m.data_venda <= r.data_referencia - 7) AS vendas_anterior,
            coalesce(sum(m.valor_venda) FILTER (WHERE m.data_venda <= r.data_referencia - 7), 0)
                ::DOUBLE AS faturamento_anterior
        FROM analise.referencia AS r
        LEFT JOIN analise.margem_carros_historico AS m
            ON m.data_venda > r.data_referencia - 14 AND m.data_venda <= r.data_referencia
        GROUP BY r.data_referencia
        """
    ).fetchone()
    colunas = ("hoje", "vendas", "faturamento", "margem", "vendas_anterior", "faturamento_anterior")
    return dict(zip(colunas, linha, strict=True))


def montar_mensagem(con: duckdb.DuckDBPyConnection, url_dashboard: str | None = None) -> str:
    """Texto do resumo semanal em HTML (o formato que o Telegram aceita)."""
    s = semana(con)
    estoque = con.execute(
        "SELECT carros, valor_investido::DOUBLE, parados FROM analise.resumo_estoque"
    ).fetchone()
    linhas = [
        "<b>Resumo semanal da revenda</b>",
        f"Semana até {formatar_data(s['hoje'])}",
        "",
        f"<b>Vendas:</b> {contar(s['vendas'], 'carro vendido', 'carros vendidos')}"
        + comparar(s["vendas"], s["vendas_anterior"]),
        f"Faturamento de {formatar_moeda_curta(s['faturamento'])}"
        + comparar(s["faturamento"], s["faturamento_anterior"])
        + (
            f"; margem real de {formatar_moeda_curta(s['margem'])} "
            f"({formatar_pct(s['margem'] / s['faturamento'])} do valor de venda)."
            if s["faturamento"]
            else "."
        ),
        "",
        f"<b>Estoque em {formatar_data(s['hoje'])}:</b> {contar(estoque[0], 'carro', 'carros')}, "
        f"{formatar_moeda_curta(estoque[1] or 0)} investidos; "
        f"{contar(estoque[2], 'parado', 'parados')} há mais de 90 dias.",
    ]
    tarefas = tarefas_da_semana(con)
    if tarefas:
        linhas += ["", "<b>Para fazer esta semana</b>"]
        linhas += [f"• {html(tarefa.texto)}" for tarefa in tarefas]
    achados = [a for a in principais_achados(con) if a.tipo != "info"][:QTD_ACHADOS]
    if achados:
        linhas += ["", "<b>Onde está o dinheiro</b> (últimos 12 meses)"]
        linhas += [f"• <b>{html(a.tema)}: {html(a.valor)}</b> {html(a.texto)}" for a in achados]
    if url_dashboard:
        linhas += ["", f'<a href="{escape(url_dashboard)}">Abrir o painel</a>']
    return "\n".join(linhas)


def enviar(texto: str, token: str, chat_id: str) -> None:
    """Envia a mensagem pela API do Telegram (método sendMessage)."""
    resposta = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={
            "chat_id": chat_id,
            "text": texto,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        },
        timeout=30,
    )
    corpo = resposta.json() if resposta.content else {}
    if resposta.status_code != 200 or not corpo.get("ok"):
        # Não usamos raise_for_status(): a mensagem de erro dele traz a URL, que contém o token
        raise RuntimeError(
            f"Telegram recusou a mensagem (HTTP {resposta.status_code}): "
            f"{corpo.get('description', 'sem detalhes')}"
        )


def main() -> None:
    """Monta o resumo e envia, ou só mostra se pedido ou se faltar configuração."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Resumo semanal da revenda no Telegram.")
    parser.add_argument("--mostrar", action="store_true", help="só mostra, não envia")
    args = parser.parse_args()

    if not banco_atualizado():
        construir_banco()
    with duckdb.connect(CAMINHO_BANCO, read_only=True) as con:
        texto = montar_mensagem(con, os.environ.get("DASHBOARD_URL"))

    token = os.environ.get("TELEGRAM_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if args.mostrar or not (token and chat_id):
        if not args.mostrar:
            print("TELEGRAM_TOKEN/TELEGRAM_CHAT_ID não definidos: só mostrando a mensagem.\n")
        print(texto)
        return
    enviar(texto, token, chat_id)
    print("Resumo enviado ao Telegram.")


if __name__ == "__main__":
    main()
