"""Testes do envio ao Telegram, sem rede: o `requests.post` é trocado por um falso (mock)."""

from types import SimpleNamespace

import pytest

import bot_telegram
from bot_telegram import LIMITE_TELEGRAM, comparar, enviar, montar_mensagem

TOKEN_FALSO = "123456:TOKEN-DE-TESTE"


def test_comparar():
    assert comparar(110, 100) == " (▲ 10,0% vs semana anterior)"
    assert comparar(90, 100) == " (▼ 10,0% vs semana anterior)"
    assert comparar(50, 0) == ""


def test_mensagem_dentro_do_limite_e_com_link(con):
    texto = montar_mensagem(con, "https://exemplo.streamlit.app/?a=1&b=2")
    assert len(texto) <= LIMITE_TELEGRAM
    assert "&amp;" in texto  # o link é escapado para o HTML do Telegram
    assert "**" not in texto  # o negrito do painel virou <b>
    assert "em construção" not in texto


def test_mensagem_usa_os_mesmos_numeros_do_painel(con):
    from diagnostico import tarefas_da_semana

    s = bot_telegram.semana(con)
    vendas = con.execute(
        """
        SELECT count(*) FROM analise.margem_carros_historico, analise.referencia AS r
        WHERE data_venda > r.data_referencia - 7 AND data_venda <= r.data_referencia
        """
    ).fetchone()[0]
    assert s["vendas"] == vendas
    texto = montar_mensagem(con)
    for tarefa in tarefas_da_semana(con):
        assert tarefa.texto in texto


def test_html_escapa_e_converte_negrito():
    assert bot_telegram.html("**A & B** <x>") == "<b>A &amp; B</b> &lt;x&gt;"


def resposta_falsa(status: int, corpo: dict):
    """Imita o objeto de resposta do `requests`."""
    return SimpleNamespace(status_code=status, content=b"x", json=lambda: corpo)


def test_enviar_ok(monkeypatch):
    chamadas = []
    monkeypatch.setattr(
        bot_telegram.requests,
        "post",
        lambda url, json, timeout: chamadas.append(json) or resposta_falsa(200, {"ok": True}),
    )
    enviar("oi", TOKEN_FALSO, "42")
    assert chamadas[0]["chat_id"] == "42"
    assert chamadas[0]["parse_mode"] == "HTML"


def test_erro_do_telegram_nao_vaza_o_token(monkeypatch):
    monkeypatch.setattr(
        bot_telegram.requests,
        "post",
        lambda url, json, timeout: resposta_falsa(
            401, {"ok": False, "description": "Unauthorized"}
        ),
    )
    with pytest.raises(RuntimeError) as erro:
        enviar("oi", TOKEN_FALSO, "42")
    assert "Unauthorized" in str(erro.value)
    assert TOKEN_FALSO not in str(erro.value)
