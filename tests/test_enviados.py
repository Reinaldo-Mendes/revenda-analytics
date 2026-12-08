"""Página "Seus dados": os CSVs enviados viram um banco em memória com o mesmo SQL do painel."""

import duckdb
import pytest
from streamlit.testing.v1 import AppTest

from enviados import (
    ARQUIVOS,
    colunas_do_modelo,
    conferir,
    identificar,
    ler_csv,
    modelo_zip,
    montar_banco,
)
from pipeline import CAMINHO_BANCO, PASTA_BRUTOS, TABELAS_BRUTAS
from test_app import PASTA_APP, TITULOS

OBRIGATORIAS = [a.tabela for a in ARQUIVOS if a.obrigatorio]


@pytest.fixture(scope="module")
def tabelas_demo():
    """Os CSVs da demonstração, lidos como se tivessem sido enviados."""
    return {n: ler_csv((PASTA_BRUTOS / f"{n}.csv").read_bytes()) for n in TABELAS_BRUTAS}


@pytest.fixture(scope="module")
def banco_minimo(tabelas_demo):
    """Só os arquivos obrigatórios: as outras tabelas entram vazias."""
    return montar_banco({n: tabelas_demo[n] for n in OBRIGATORIAS})


def test_mesmos_arquivos_dao_os_mesmos_numeros_da_demonstracao(tabelas_demo):
    if not CAMINHO_BANCO.exists():
        pytest.skip("banco da demonstração ainda não montado (rode src/pipeline.py)")
    enviado = montar_banco(tabelas_demo)
    with duckdb.connect(CAMINHO_BANCO, read_only=True) as demo:
        for sql in (
            "SELECT count(*), sum(margem_real) FROM analise.margem_carros",
            "SELECT * FROM analise.resumo_estoque",
            "SELECT * FROM analise.funil_etapas ORDER BY ordem",
            "SELECT * FROM analise.qualidade_dados",
        ):
            assert enviado.execute(sql).fetchall() == demo.execute(sql).fetchall(), sql


def test_so_os_obrigatorios_ja_montam_o_painel(banco_minimo):
    assert banco_minimo.execute("SELECT count(*) FROM analise.margem_carros").fetchone()[0]
    assert banco_minimo.execute("SELECT count(*) FROM analise.leads").fetchone()[0] == 0


@pytest.mark.parametrize("pagina", TITULOS)
def test_todas_as_paginas_rodam_com_dados_enviados_incompletos(banco_minimo, pagina):
    app = AppTest.from_file(str(PASTA_APP / "Home.py"), default_timeout=60)
    app.session_state["banco_enviado"] = banco_minimo
    app.run()
    app.switch_page(f"paginas/{pagina}").run()
    assert not app.exception, [e.value for e in app.exception]


def test_conferir_aponta_arquivo_e_coluna_faltando(tabelas_demo):
    tabelas = {n: tabelas_demo[n] for n in OBRIGATORIAS if n != "vendas"}
    tabelas["veiculos"] = tabelas["veiculos"].drop(columns=["placa"])
    problemas = " ".join(conferir(tabelas))
    assert "vendas.csv" in problemas
    assert "veiculos.csv** sem as colunas: placa" in problemas


def test_identifica_o_arquivo_pelo_nome():
    assert identificar("Veículos.CSV") == "veiculos"
    assert identificar("fichas financiamento.csv") == "fichas_financiamento"
    assert identificar("relatorio.csv") is None


def test_le_latin1_e_virgula():
    tabela = ler_csv("placa,descrição\nABC1234,Gol\n,Onix\n".encode("latin-1"))
    assert list(tabela.columns) == ["placa", "descrição"]
    assert tabela.placa.isna().tolist() == [False, True]  # célula vazia vira NULL


def test_modelo_tem_um_csv_por_tabela_com_o_cabecalho_certo():
    import io
    import zipfile

    with zipfile.ZipFile(io.BytesIO(modelo_zip())) as zipado:
        assert sorted(zipado.namelist()) == sorted(f"{n}.csv" for n in TABELAS_BRUTAS)
        for nome, colunas in colunas_do_modelo().items():
            assert list(ler_csv(zipado.read(f"{nome}.csv")).columns) == colunas


def test_sem_leads_o_resumo_nao_fala_de_portais(banco_minimo):
    from diagnostico import principais_achados, resumo_geral, textos_resumo

    textos = " ".join(textos_resumo(resumo_geral(banco_minimo), principais_achados(banco_minimo)))
    assert "leads" not in textos
    assert "dos carros vendidos saíram financiados" in textos


@pytest.fixture(scope="module")
def banco_recente(tabelas_demo, banco_minimo):
    """Só os carros que entraram nos últimos 20 dias: histórico sem nenhum mês completo."""
    ids = {
        r[0]
        for r in banco_minimo.execute(
            """
            SELECT id_veiculo FROM limpo.veiculos, analise.referencia AS r
            WHERE data_entrada > r.data_referencia - 20
            """
        ).fetchall()
    }
    tabelas = {n: tabelas_demo[n] for n in OBRIGATORIAS}
    tabelas["veiculos"] = tabelas["veiculos"][tabelas["veiculos"].codigo.isin(ids)]
    tabelas["vendas"] = tabelas["vendas"][tabelas["vendas"].codigo_veiculo.isin(ids)]
    return montar_banco(tabelas)


@pytest.mark.parametrize("pagina", TITULOS)
def test_todas_as_paginas_rodam_com_historico_de_poucos_dias(banco_recente, pagina):
    app = AppTest.from_file(str(PASTA_APP / "Home.py"), default_timeout=60)
    app.session_state["banco_enviado"] = banco_recente
    app.run()
    app.switch_page(f"paginas/{pagina}").run()
    assert not app.exception, [e.value for e in app.exception]
    seletor = [s for s in app.selectbox if s.key == "seletor_periodo"]
    if seletor:  # "Últimos 12 meses" prometeria dados que não existem
        assert "Últimos 12 meses" not in seletor[0].options


def avisos_de_atraso(app) -> list[str]:
    return [i.value for i in app.info if "Atualize os arquivos" in i.value]


def test_visao_geral_mostra_a_data_dos_dados_e_nao_avisa_na_demonstracao():
    app = AppTest.from_file(str(PASTA_APP / "Home.py"), default_timeout=60).run()
    # uma linha só com as datas, no topo (sem repetir na linha do período)
    datas = [c.value for c in app.caption if c.value.startswith("Dados de ")]
    assert datas and datas[0].endswith("· estoque e tarefas na última data")
    assert not any("Estoque e tarefas: situação em" in c.value for c in app.caption)
    assert not avisos_de_atraso(app)  # data fictícia não é atraso


def test_dados_enviados_antigos_mostram_aviso(banco_minimo):
    from datetime import date

    from periodo import dados_atrasados

    app = AppTest.from_file(str(PASTA_APP / "Home.py"), default_timeout=60)
    app.session_state["banco_enviado"] = banco_minimo
    app.run()
    ref = banco_minimo.execute("SELECT data_referencia FROM analise.referencia").fetchone()[0]
    avisos = avisos_de_atraso(app)
    assert bool(avisos) == dados_atrasados(ref, date.today())
    if avisos:
        assert avisos[0].startswith(f"Os dados mais recentes são de {ref:%d/%m}.")
