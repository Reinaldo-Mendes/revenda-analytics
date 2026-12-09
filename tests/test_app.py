"""Smoke test do dashboard: cada página precisa rodar sem erro.

AppTest executa o app do Streamlit sem navegador (como um teste de integração). O teste abre o
ponto de entrada (Home.py, que monta o menu) e navega para cada página, como um usuário faria.
"""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

PASTA_APP = Path(__file__).resolve().parent.parent / "app"
TITULOS = {
    "visao_geral.py": "Visão geral",
    "marcas_modelos.py": "Marcas e modelos",
    "estoque.py": "Estoque",
    "compra.py": "Compra",
    "vendas_margem.py": "Vendas e margem",
    "funil_portais.py": "Funil e portais",
    "vendedores.py": "Vendedores",
    "financiamento.py": "Financiamento",
    "dados_brutos.py": "Dados brutos",
    "seus_dados.py": "Seus dados",
}


def test_todas_as_paginas_estao_no_teste():
    assert set(TITULOS) == {p.name for p in (PASTA_APP / "paginas").glob("*.py")}


def test_todas_as_paginas_estao_no_menu():
    from componentes import PAGINAS

    assert {Path(caminho).name for caminho, _, _ in PAGINAS.values()} == set(TITULOS)


@pytest.mark.parametrize(("pagina", "titulo"), TITULOS.items())
def test_pagina_roda_sem_erro(pagina, titulo):
    app = AppTest.from_file(str(PASTA_APP / "Home.py"), default_timeout=60).run()
    app.switch_page(f"paginas/{pagina}").run()
    assert not app.exception, [e.value for e in app.exception]
    assert app.title[0].value == titulo  # confirma que trocou mesmo de página


def test_visao_geral_e_a_pagina_inicial():
    app = AppTest.from_file(str(PASTA_APP / "Home.py"), default_timeout=60).run()
    assert not app.exception, [e.value for e in app.exception]
    assert app.title[0].value == "Visão geral"


def test_seus_dados_avisa_sobre_terceiros_e_dados_pessoais():
    app = AppTest.from_file(str(PASTA_APP / "Home.py"), default_timeout=60).run()
    app.switch_page("paginas/seus_dados.py").run()
    aviso = app.info[0].value
    assert "serviço de terceiros" in aviso
    assert "só na memória" in aviso
    for dado_pessoal in ("nome", "CPF", "telefone", "e-mail"):
        assert dado_pessoal in aviso


def resumo(app) -> str:
    """Texto do resumo do negócio (a primeira lista em markdown da Visão geral)."""
    return next(m.value for m in app.markdown if m.value.startswith("- **Vendas:**"))


@pytest.mark.parametrize("rotulo", ["Ano passado (2025)", "Histórico completo (desde dez/2021)"])
def test_trocar_o_periodo_muda_o_resumo_e_vale_nas_outras_paginas(rotulo):
    app = AppTest.from_file(str(PASTA_APP / "Home.py"), default_timeout=60).run()
    assert "nos últimos 12 meses" in resumo(app)
    app.selectbox(key="seletor_periodo").set_value(rotulo).run()
    assert not app.exception, [e.value for e in app.exception]
    texto = "em 2025" if "2025" in rotulo else "desde dez/2021"
    assert texto in resumo(app)
    # outra página e volta: a escolha continua (o widget é restaurado do session_state)
    app.switch_page("paginas/estoque.py").run()
    app.switch_page("paginas/visao_geral.py").run()
    assert app.selectbox(key="seletor_periodo").value == rotulo
    assert texto in resumo(app)


def test_periodo_personalizado():
    app = AppTest.from_file(str(PASTA_APP / "Home.py"), default_timeout=60).run()
    app.selectbox(key="seletor_periodo").set_value("Escolher as datas").run()
    from datetime import date

    app.date_input(key="seletor_datas").set_value((date(2026, 3, 1), date(2026, 5, 31))).run()
    assert not app.exception, [e.value for e in app.exception]
    assert "de 01/03/2026 a 31/05/2026" in resumo(app)


def test_estoque_mostra_as_mesmas_tarefas_da_visao_geral():
    """As abas de ação do Estoque contam os mesmos carros das tarefas da Visão geral."""
    app = AppTest.from_file(str(PASTA_APP / "Home.py"), default_timeout=60).run()
    tarefas = [link.label for link in app.get("page_link")]
    app.switch_page("paginas/estoque.py").run()
    assert not app.exception, [e.value for e in app.exception]
    abas = [aba.label for aba in app.tabs]
    reduzir = next(a for a in abas if a.startswith("Baixar o preço"))
    decidir = next(a for a in abas if a.startswith("Decidir o destino"))
    n_reduzir = reduzir.split("(")[1].rstrip(")")
    n_decidir = decidir.split("(")[1].rstrip(")")
    assert any(t.startswith(f"Baixar o preço de {n_reduzir} ") for t in tarefas)
    assert any(t.startswith(f"Decidir o destino de {n_decidir} ") for t in tarefas)


def test_compra_mostra_o_maximo_da_troca_e_avisa_poucos_dados():
    app = AppTest.from_file(str(PASTA_APP / "Home.py"), default_timeout=60).run()
    app.switch_page("paginas/compra.py").run()
    assert not app.exception, [e.value for e in app.exception]
    assert any(m.label.startswith("Pagar no máximo") for m in app.metric)
    app.selectbox(key="seletor_periodo").set_value("Últimos 3 meses").run()
    assert not app.exception, [e.value for e in app.exception]
    # um modelo com poucas vendas nos 3 meses (qual é depende do sorteio dos dados fictícios)
    avisos = []
    for modelo in app.selectbox(key="troca_modelo").options:
        app.selectbox(key="troca_modelo").set_value(modelo).run()
        assert not app.exception, [e.value for e in app.exception]
        avisos = [w.value for w in app.warning if w.value.startswith("Só ")]
        if avisos:
            break
    assert avisos, "nenhum modelo avisou poucos dados nos últimos 3 meses"


def test_vendas_e_margem_concilia_resultado_e_roda_em_periodo_curto():
    app = AppTest.from_file(str(PASTA_APP / "Home.py"), default_timeout=60).run()
    app.switch_page("paginas/vendas_margem.py").run()
    assert not app.exception, [e.value for e in app.exception]
    rotulos = [m.label for m in app.metric]
    assert rotulos == ["Carros vendidos", "Faturamento", "Margem real", "Resultado do período"]
    app.selectbox(key="seletor_periodo").set_value("Últimos 3 meses").run()
    assert not app.exception, [e.value for e in app.exception]


def test_funil_e_portais_roda_em_varios_periodos():
    app = AppTest.from_file(str(PASTA_APP / "Home.py"), default_timeout=60).run()
    app.switch_page("paginas/funil_portais.py").run()
    assert not app.exception, [e.value for e in app.exception]
    assert [m.label for m in app.metric][0] == "Leads"
    app.selectbox(key="seletor_periodo").set_value("Últimos 3 meses").run()
    assert not app.exception, [e.value for e in app.exception]


def test_financiamento_lista_os_mesmos_clientes_da_tarefa_em_qualquer_periodo():
    """A lista 'Para ligar' é de hoje: bate com a tarefa da Visão geral mesmo em outro período."""
    app = AppTest.from_file(str(PASTA_APP / "Home.py"), default_timeout=60).run()
    tarefa = next(
        link.label for link in app.get("page_link") if link.label.startswith("Ligar para")
    )
    n = int(tarefa.split()[2])
    app.switch_page("paginas/financiamento.py").run()
    app.selectbox(key="seletor_periodo").set_value("Ano passado (2025)").run()
    assert not app.exception, [e.value for e in app.exception]
    assert any(c.value.startswith(f"{n} clientes, do contato") for c in app.caption)


def test_datas_escolhidas_continuam_valendo_ao_trocar_de_pagina():
    """Escolher as datas e ir de uma página com seletor para outra não volta aos 12 meses."""
    from datetime import date

    app = AppTest.from_file(str(PASTA_APP / "Home.py"), default_timeout=60).run()
    app.selectbox(key="seletor_periodo").set_value("Escolher as datas").run()
    app.date_input(key="seletor_datas").set_value((date(2025, 12, 1), date(2025, 12, 20))).run()
    for pagina in ("vendas_margem.py", "compra.py", "estoque.py", "funil_portais.py"):
        app.switch_page(f"paginas/{pagina}").run()
        assert not app.exception, [e.value for e in app.exception]
    app.switch_page("paginas/visao_geral.py").run()
    assert app.selectbox(key="seletor_periodo").value == "Escolher as datas"
    assert app.date_input(key="seletor_datas").value == (date(2025, 12, 1), date(2025, 12, 20))
    assert "de 01/12/2025 a 20/12/2025" in resumo(app)
    # e uma opção pronta escolhida depois também passa de página em página
    app.selectbox(key="seletor_periodo").set_value("Últimos 3 meses").run()
    app.switch_page("paginas/vendas_margem.py").run()
    app.switch_page("paginas/visao_geral.py").run()
    assert "nos últimos 3 meses" in resumo(app)


def test_funil_e_visao_geral_mostram_a_mesma_conversao_dos_leads_lentos():
    """Lead lento = depois de 1 hora ou sem resposta: o mesmo % no Funil e na Visão geral."""
    import re

    app = AppTest.from_file(str(PASTA_APP / "Home.py"), default_timeout=60).run()
    cartao = next(m.value for m in app.markdown if "foram respondidos depois de 1 hora" in m.value)
    lentos, rapidos = re.search(r"venda em ([\d,]+%) dos casos, contra ([\d,]+%)", cartao).groups()
    app.switch_page("paginas/funil_portais.py").run()
    frase = next(c.value for c in app.caption if c.value.startswith("Respondidos em até 1 hora"))
    assert frase.startswith(
        f"Respondidos em até 1 hora: {rapidos} viraram venda. Depois de 1 hora ou sem "
        f"resposta: {lentos}."
    )
