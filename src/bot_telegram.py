"""Envia o resumo semanal da revenda para um chat do Telegram.

Configuração (variáveis de ambiente; no GitHub Actions elas vêm dos Secrets):
    TELEGRAM_TOKEN    token do bot, dado pelo @BotFather
    TELEGRAM_CHAT_ID  id do chat que recebe a mensagem
    DASHBOARD_URL     (opcional) link do dashboard, incluído no fim da mensagem

Uso:
    uv run python src/bot_telegram.py              # envia (ou só mostra, se faltar token)
    uv run python src/bot_telegram.py --mostrar    # só mostra a mensagem, nunca envia

Estado: o envio está pronto; o conteúdo da mensagem chega junto com o diagnóstico.
"""

from __future__ import annotations

import argparse
import os
import sys
from html import escape

import duckdb
import requests

from formatacao import formatar_pct
from pipeline import CAMINHO_BANCO, banco_atualizado, construir_banco

LIMITE_TELEGRAM = 4096  # tamanho máximo de uma mensagem (conferido nos testes)


def comparar(atual: float, anterior: float) -> str:
    """Variação contra a semana anterior, com seta: ' (▲ 10,0% vs semana anterior)'."""
    if not anterior:
        return ""
    variacao = atual / anterior - 1
    seta = "▲" if variacao >= 0 else "▼"
    return f" ({seta} {formatar_pct(abs(variacao))} vs semana anterior)"


def montar_mensagem(con: duckdb.DuckDBPyConnection, url_dashboard: str | None = None) -> str:
    """Texto do resumo semanal em HTML (o formato que o Telegram aceita)."""
    linhas = ["<b>Resumo semanal da revenda</b>", "", "Conteúdo em construção."]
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
