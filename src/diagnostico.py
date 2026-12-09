"""Resumos e "achados" do diagnóstico, em texto pronto para o dashboard e o bot.

Cada função recebe uma conexão DuckDB aberta e lê as views do schema `analise`. Os números vêm
das mesmas views que as páginas de detalhe mostram: um conceito, um nome, um número.

Períodos:
- achados e resumo do negócio: o período escolhido no painel (`analise.periodo`; padrão:
  últimos 12 meses), o mesmo das páginas de detalhe. O impacto em R$ é anualizado só para
  ordenar os cartões. O resumo compara com o período anterior equivalente;
- estoque, carros parados e tarefas da semana: a situação de hoje (não dependem do período);
- KPIs (indicadores-chave): último mês completo contra o mesmo mês do ano anterior, por causa
  da sazonalidade (comparar dezembro com novembro enganaria).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import duckdb

import periodo as per
from formatacao import (
    formatar_data,
    formatar_moeda,
    formatar_moeda_curta,
    formatar_numero,
    formatar_pct,
)


def consultar_linha(con: duckdb.DuckDBPyConnection, sql: str) -> dict:
    """Primeira linha de uma consulta como dicionário {coluna: valor}."""
    cursor = con.execute(sql)
    colunas = [c[0] for c in cursor.description]
    linha = cursor.fetchone()
    return dict(zip(colunas, linha, strict=True)) if linha else {}


def consultar_linhas(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict]:
    """Todas as linhas de uma consulta como lista de dicionários."""
    cursor = con.execute(sql)
    colunas = [c[0] for c in cursor.description]
    return [dict(zip(colunas, linha, strict=True)) for linha in cursor.fetchall()]


@dataclass(frozen=True)
class Achado:
    """Um achado do diagnóstico, pronto para virar cartão (parecido com um `record` do Java).

    tipo: 'alerta' (dinheiro perdido ou parado), 'oportunidade' (dinheiro a ganhar),
    'estimativa' (potencial estimado a partir de uma hipótese, dita no texto) ou 'info'
    (contexto). impacto: valor em R$ por ano, usado só para ordenar. outra_pagina: um segundo
    link opcional, (chave da página, rótulo), quando o detalhe também está em outra página.
    """

    tema: str
    valor: str
    texto: str
    tipo: str
    pagina: str
    impacto: float = 0.0
    outra_pagina: tuple[str, str] | None = None


@dataclass(frozen=True)
class Tarefa:
    """Uma ação para a semana, com a página onde estão os detalhes e o ícone do link."""

    texto: str
    pagina: str
    icone: str


def ordenar_por_impacto(achados: list[Achado]) -> list[Achado]:
    """Maior impacto em R$ primeiro; os de contexto ('info') sempre por último."""
    return sorted(achados, key=lambda a: (a.tipo == "info", -a.impacto))


def juntar(itens: list[str]) -> str:
    """['a', 'b', 'c'] -> 'a, b e c'."""
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1]


def junto(valor: str) -> str:
    """'R$ 43,3 mil' com espaços que não quebram: o valor nunca fica partido entre duas linhas."""
    return valor.replace(" ", " ")


def contar(qtd: int, singular: str, plural: str) -> str:
    """(1, 'carro', 'carros') -> '1 carro'; (10, ...) -> '10 carros'."""
    return f"{formatar_numero(qtd)} {singular if qtd == 1 else plural}"


QTD_MODELOS_RESUMO = 3  # os modelos que mais vendem, no resumo do negócio


# --- Período ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Periodo:
    """Período em análise (o escolhido no painel) e o histórico em volta dele."""

    inicio: date
    fim: date
    inicio_historico: date
    referencia: date

    @property
    def anos(self) -> float:
        """Tamanho do período em anos, para anualizar o impacto (3 meses = 0,25)."""
        return ((self.fim - self.inicio).days + 1) / 365

    @property
    def texto(self) -> str:
        """'nos últimos 12 meses', 'em 2025', 'desde dez/2021'..."""
        return per.descrever(self.inicio, self.fim, self.inicio_historico, self.referencia)


def em_um_ano(p: Periodo) -> str:
    """' (estimativa)' quando o período não tem um ano: o valor por ano foi proporcionalizado."""
    return "" if abs(p.anos - 1) < 0.01 else " (estimativa)"


def periodo(con: duckdb.DuckDBPyConnection) -> Periodo:
    """O período escolhido, lido de `analise.periodo` (o mesmo que as views usam)."""
    r = consultar_linha(
        con,
        """
        SELECT p.inicio, p.fim, r.data_inicio, r.data_referencia
        FROM analise.periodo AS p, analise.referencia AS r
        """,
    )
    return Periodo(r["inicio"], r["fim"], r["data_inicio"], r["data_referencia"])


# --- Resumo do negócio e KPIs -------------------------------------------------------------


def resumo_geral(con: duckdb.DuckDBPyConnection) -> dict:
    """Vendas do período escolhido contra o período anterior equivalente, e o estoque de hoje.

    Se o período anterior começa antes do histórico, `vendas_anterior` é None (não há com o
    que comparar).
    """
    p = periodo(con)
    a_inicio, a_fim = per.anterior(p.inicio, p.fim)
    vendas = consultar_linha(
        con,
        f"""
        WITH vendas AS (
            SELECT
                *,
                CASE
                    WHEN data_venda BETWEEN DATE '{p.inicio}' AND DATE '{p.fim}' THEN 'atual'
                    WHEN data_venda BETWEEN DATE '{a_inicio}' AND DATE '{a_fim}' THEN 'anterior'
                END AS periodo
            FROM analise.margem_carros_historico
        )
        SELECT
            count(*) FILTER (WHERE periodo = 'atual') AS vendas,
            sum(valor_venda) FILTER (WHERE periodo = 'atual')::DOUBLE AS faturamento,
            sum(margem_real) FILTER (WHERE periodo = 'atual')::DOUBLE AS margem,
            count(*) FILTER (WHERE periodo = 'anterior') AS vendas_anterior,
            count(*) FILTER (WHERE periodo = 'atual' AND forma_pagamento = 'Financiado')
                AS financiadas,
            -- mesma conta do funil: só lead que existe no cadastro de leads conta como portal
            count(*) FILTER (
                WHERE periodo = 'atual' AND id_lead IN (SELECT id_lead FROM limpo.leads)
            ) AS de_portais,
            median(dias_em_estoque) FILTER (WHERE periodo = 'atual') AS dias_mediana
        FROM vendas
        """,
    )
    if a_inicio < p.inicio_historico:  # o período anterior não cabe inteiro no histórico
        vendas["vendas_anterior"] = None
    vendas["texto_periodo"] = p.texto
    vendas["data_referencia"] = p.referencia
    vendas["texto_anterior"] = per.descrever_anterior(p.inicio, p.fim)
    estoque = consultar_linha(
        con,
        """
        SELECT carros, valor_investido::DOUBLE AS valor_investido, idade_mediana, parados,
            parados_no_plano
        FROM analise.resumo_estoque
        """,
    )
    mix = consultar_linha(  # o que a loja vende (página Marcas e modelos), no mesmo período
        con,
        f"""
        SELECT
            (SELECT count(*) FROM analise.vendas_por_marca) AS marcas,
            (SELECT count(*) FROM analise.vendas_por_modelo) AS modelos,
            (SELECT list(nome ORDER BY vendas DESC, nome)[1:{QTD_MODELOS_RESUMO}]
             FROM analise.vendas_por_modelo) AS mais_vendidos,
            (SELECT sum(pct_vendas) FROM (
                SELECT pct_vendas FROM analise.vendas_por_modelo
                ORDER BY vendas DESC, nome LIMIT {QTD_MODELOS_RESUMO}
            )) AS pct_mais_vendidos
        """,
    )
    return vendas | estoque | mix  # junta os dicionários, como putAll() de um Map em Java


def resumo_meses(con: duckdb.DuckDBPyConnection, qtd_historico: int = 12) -> dict:
    """Último mês completo, o mês de comparação e os últimos meses completos (minigráficos).

    Sem nenhum mês completo nos dados, "atual" vem como None.

    A comparação é com o mesmo mês do ano anterior; sem ele no histórico, com o mês anterior.
    """
    meses = consultar_linhas(
        con,
        """
        SELECT mes, vendas, faturamento::DOUBLE AS faturamento,
            margem_real::DOUBLE AS margem_real, pct_margem_real
        FROM analise.vendas_mensais
        WHERE mes_completo
        ORDER BY mes
        """,
    )
    if not meses:  # dados enviados com menos de um mês completo
        return {"atual": None, "comparacao": None, "historico": []}
    atual = meses[-1]
    ano_antes = atual["mes"].replace(year=atual["mes"].year - 1)
    mesmo_mes = [m for m in meses if m["mes"] == ano_antes]
    comparacao = mesmo_mes[0] if mesmo_mes else (meses[-2] if len(meses) > 1 else None)
    return {"atual": atual, "comparacao": comparacao, "historico": meses[-qtd_historico:]}


def textos_resumo(geral: dict, achados: list[Achado], qtd_achados: int = 3) -> list[str]:
    """Frases curtas do resumo do negócio (markdown), para o dono ler em 30 segundos."""
    vendidos = geral["vendas"]
    crescimento = ""
    if geral["vendas_anterior"]:
        v = vendidos / geral["vendas_anterior"] - 1
        crescimento = (
            f", {formatar_pct(abs(v), 0)} {'a mais' if v >= 0 else 'a menos'} que "
            + geral["texto_anterior"]
        )
    textos = []
    if vendidos:
        textos += [
            f"**Vendas:** {contar(vendidos, 'carro vendido', 'carros vendidos')} "
            f"{geral['texto_periodo']} ({junto(formatar_moeda_curta(geral['faturamento']))})"
            f"{crescimento}. Sobraram {junto(formatar_moeda_curta(geral['margem']))} de margem "
            f"real ({formatar_pct(geral['margem'] / geral['faturamento'])} do valor de venda), "
            "já descontados preparação, juros do plano de estoque e comissão.",
            "**Como vendem:** "
            + (
                f"{formatar_pct(geral['de_portais'] / vendidos, 0)} dos carros vendidos vieram "
                "de leads (contatos) de portais e "
                if geral["de_portais"]
                else ""  # sem leads nos dados: nada a dizer sobre portais
            )
            + f"{formatar_pct(geral['financiadas'] / vendidos, 0)} "
            + (
                "saíram financiados. "
                if geral["de_portais"]
                else "dos carros vendidos saíram financiados. "
            )
            + f"Metade saiu em até {contar(round(geral['dias_mediana']), 'dia', 'dias')} no "
            "pátio.",
            f"**O que vende:** {contar(geral['modelos'], 'modelo', 'modelos')} de "
            f"{contar(geral['marcas'], 'marca', 'marcas')}"
            + (
                f"; {juntar(geral['mais_vendidos'])} somam "
                f"{formatar_pct(geral['pct_mais_vendidos'], 0)} dos carros vendidos."
                if geral["modelos"] > QTD_MODELOS_RESUMO
                else "."
            ),
        ]
    no_plano = geral["parados_no_plano"]
    textos.append(
        f"**Estoque em {formatar_data(geral['data_referencia'])}:** "
        f"{contar(geral['carros'], 'carro', 'carros')}, "
        f"{junto(formatar_moeda_curta(geral['valor_investido']))} investidos. Metade está no "
        f"pátio há até {contar(round(geral['idade_mediana']), 'dia', 'dias')}; "
        f"{contar(geral['parados'], 'está parado', 'estão parados')} há mais de 90 dias"
        + (f" ({formatar_numero(no_plano)} deles financiados)." if no_plano else ".")
    )
    prioridades = [a for a in achados if a.tipo != "info"][:qtd_achados]
    if prioridades:
        itens = [f"{a.tema.lower()} ({junto(a.valor)})" for a in prioridades]
        textos.append(f"**Onde agir primeiro:** {juntar(itens)}. Detalhes nos cartões abaixo.")
    return textos


# --- Para fazer esta semana ---------------------------------------------------------------


def tarefas_da_semana(con: duckdb.DuckDBPyConnection) -> list[Tarefa]:
    """Ações concretas, cada uma com a página onde está a lista de carros ou clientes."""
    n = consultar_linha(
        con,
        """
        SELECT
            (SELECT carros_com_reducao_sugerida FROM analise.resumo_estoque) AS reduzir,
            (SELECT carros_decidir_destino FROM analise.resumo_estoque) AS com_prejuizo,
            -- a mesma lista da página Vendedores (lista da semana, com filtro por vendedor)
            (SELECT count(*) FROM analise.vendedores_pendencias
             WHERE pendencia = 'Lead sem resposta') AS leads_sem_resposta,
            (SELECT count(*) FROM analise.credito_aprovado_recente) AS credito_aprovado
        """,
    )
    tarefas = []
    if n["reduzir"]:
        tarefas.append(
            Tarefa(
                f"Baixar o preço de {contar(n['reduzir'], 'carro', 'carros')} que estão "
                "envelhecendo (preço sugerido na página Estoque)",
                "estoque",
                ":material/sell:",
            )
        )
    if n["com_prejuizo"]:
        tarefas.append(
            Tarefa(
                "Decidir o destino de "
                + contar(n["com_prejuizo"], "carro parado que já dá", "carros parados que já dão")
                + " prejuízo no preço anunciado",
                "estoque",
                ":material/car_crash:",
            )
        )
    if n["leads_sem_resposta"]:
        tarefas.append(
            Tarefa(
                f"Responder {contar(n['leads_sem_resposta'], 'lead', 'leads')} dos últimos 7 dias "
                "que ninguém respondeu",
                "vendedores",
                ":material/mark_chat_unread:",
            )
        )
    if n["credito_aprovado"]:
        tarefas.append(
            Tarefa(
                f"Ligar para {contar(n['credito_aprovado'], 'cliente', 'clientes')} com "
                "financiamento aprovado nos últimos 30 dias que ainda não compraram",
                "vendedores",
                ":material/call:",
            )
        )
    return tarefas


# --- Achados --------------------------------------------------------------------------------


def achado_estoque_parado(con: duckdb.DuckDBPyConnection) -> Achado | None:
    """Carros com mais de 90 dias: perda estimada por ano (prejuízo + custo de cada dia).

    Perda = prejuízo dos que já dão prejuízo pelo preço anunciado + (juros do plano de estoque
    + rendimento perdido) por dia × 365. Mesmo número da página Estoque (resumo_estoque).
    """
    e = consultar_linha(
        con,
        """
        SELECT parados, parados_no_plano,
            valor_investido_parados::DOUBLE AS investido,
            custo_dia_juros_parados::DOUBLE AS juros_dia,
            custo_dia_parados::DOUBLE AS custo_dia,
            carros_decidir_destino AS com_prejuizo,
            prejuizo_parados::DOUBLE AS prejuizo,
            perda_anual_parados::DOUBLE AS perda
        FROM analise.resumo_estoque
        """,
    )
    if not e["parados"]:
        return None
    texto = "por ano de perda estimada"
    if e["com_prejuizo"]:
        quem = (
            "do carro que já dá"
            if e["com_prejuizo"] == 1
            else f"dos {formatar_numero(e['com_prejuizo'])} carros que já dão"
        )
        texto += (
            f": {junto(formatar_moeda_curta(e['prejuizo']))} {quem} prejuízo pelo preço "
            "anunciado, mais"
        )
    else:
        texto += ":"
    texto += (
        f" {junto(formatar_moeda(e['custo_dia'], 0))} por dia de juros e rendimento perdido, "
        f"se continuarem no pátio. São {junto(formatar_moeda_curta(e['investido']))} investidos "
        f"em {contar(e['parados'], 'carro', 'carros')} com mais de 90 dias"
    )
    if e["parados_no_plano"]:
        texto += (
            f" ({formatar_numero(e['parados_no_plano'])} no plano de estoque, pagando "
            f"{junto(formatar_moeda(e['juros_dia']))} de juros por dia)"
        )
    texto += ". Quanto antes saírem, menor a perda."
    return Achado(
        "Carros parados",
        formatar_moeda_curta(e["perda"]),
        texto,
        "alerta",
        "estoque",
        e["perda"],
    )


def achado_resposta_lenta(con: duckdb.DuckDBPyConnection, fracao: float = 0.5) -> Achado | None:
    """Leads respondidos depois de 1 hora (ou nunca) viram menos venda: potencial estimado.

    É uma correlação, não prova de causa: lead respondido tarde pode ser também um lead menos
    interessado, de outro horário ou de outro modelo. Por isso:
    - a diferença de conversão é medida dentro de cada portal (o público de cada portal é
      diferente) e somada: leads lentos do portal × (conversão rápida − lenta do portal);
    - só uma `fracao` (metade) dessa diferença é atribuída à demora, e o texto diz isso.
    """
    p = periodo(con)
    r = consultar_linha(
        con,
        """
        WITH por_vendedor AS (  -- lead lento: a mesma coluna de analise.leads
            SELECT vendedor, avg(resposta_lenta::INT) AS pct_lentos
            FROM analise.leads GROUP BY vendedor ORDER BY pct_lentos DESC LIMIT 1
        )
        SELECT
            c.leads,
            c.leads_lentos AS lentos,
            c.conversao_rapidos AS conv_rapidos,
            c.conversao_lentos AS conv_lentos,
            (SELECT sum(vendas_de_diferenca) FROM analise.conversao_resposta_por_portal)
                AS diferenca_por_portal,
            (SELECT avg(margem_real)::DOUBLE FROM analise.margem_carros
             WHERE id_lead IS NOT NULL) AS margem_media,
            (SELECT vendedor FROM por_vendedor) AS pior_vendedor,
            (SELECT pct_lentos FROM por_vendedor) AS pct_pior_vendedor
        FROM analise.conversao_por_resposta AS c
        """,
    )
    if not r["lentos"] or r["conv_rapidos"] is None or r["conv_lentos"] >= r["conv_rapidos"]:
        return None
    diferenca = float(r["diferenca_por_portal"] or 0)
    if diferenca <= 0:  # dentro dos portais, a resposta rápida não converte mais
        return None
    vendas_a_mais = fracao * diferenca / p.anos
    impacto = vendas_a_mais * r["margem_media"]
    return Achado(
        "Resposta lenta aos leads",
        formatar_moeda_curta(impacto),
        f"por ano de margem real. {formatar_pct(r['lentos'] / r['leads'], 0)} dos leads "
        f"{p.texto} foram respondidos depois de 1 hora ou ficaram sem resposta. Viraram venda "
        f"em {formatar_pct(r['conv_lentos'])} dos casos, contra "
        f"{formatar_pct(r['conv_rapidos'])} dos respondidos em até 1 hora. Comparando só "
        "leads do mesmo portal: se "
        f"{'metade' if fracao == 0.5 else formatar_pct(fracao, 0)} da diferença de conversão "
        "vier da demora na resposta, seriam cerca de "
        f"{contar(round(vendas_a_mais), 'venda', 'vendas')} a mais por ano. "
        f"{r['pior_vendedor']} deixa {formatar_pct(r['pct_pior_vendedor'], 0)} dos seus "
        "leads passarem de 1 hora sem resposta.",
        "estimativa",
        "funil_portais",
        impacto,
        outra_pagina=("vendedores", "Ver cada vendedor"),
    )


def achado_modelos_a_evitar(con: duckdb.DuckDBPyConnection) -> Achado | None:
    """Modelos marcados como 'Evitar' na página Compra: quanto de margem deixam de dar.

    A classificação é a da página (lucro por dia relativo ao da loja); o impacto em R$ é a
    margem que faltou para chegarem à margem % da loja toda.
    """
    p = periodo(con)
    modelos = consultar_linhas(
        con,
        """
        SELECT c.descricao, c.dias_mediana, c.pct_margem_real, c.em_estoque,
            c.lucro_por_dia, m.faturamento::DOUBLE AS faturamento
        FROM analise.compra_por_modelo AS c
        JOIN analise.margem_por_modelo AS m USING (descricao)
        WHERE c.recomendacao = 'Evitar'
        ORDER BY c.pct_margem_real
        """,
    )
    if not modelos:
        return None
    loja = consultar_linha(
        con,
        """
        SELECT sum(margem_real) / sum(valor_venda) AS pct, median(dias_em_estoque) AS dias,
            (SELECT lucro_por_dia_loja FROM analise.referencia_compra) AS lucro_por_dia
        FROM analise.margem_carros
        """,
    )
    pct_loja = float(loja["pct"])
    impacto = (
        sum(m["faturamento"] * max(pct_loja - m["pct_margem_real"], 0) for m in modelos) / p.anos
    )
    em_estoque = sum(m["em_estoque"] for m in modelos)
    nomes = juntar([m["descricao"] for m in modelos])
    dias = juntar([formatar_numero(m["dias_mediana"]) for m in modelos])
    pcts = juntar([formatar_pct(m["pct_margem_real"]) for m in modelos])
    por_dia = juntar([junto(formatar_moeda(m["lucro_por_dia"], 0)) for m in modelos])
    texto = (
        f"por ano de margem real se o dinheiro dessas vendas tivesse a margem média da loja "
        f"({formatar_pct(pct_loja)} do valor de venda), por exemplo comprando modelos que "
        f"giram melhor no lugar deles. {nomes} deixaram {por_dia} por dia no pátio, contra "
        f"{junto(formatar_moeda(loja['lucro_por_dia'], 0))} na loja toda: levaram, em mediana, "
        f"{dias} dias para vender e deixaram {pcts} do valor de venda ({p.texto}; a loja toda: "
        f"{formatar_numero(loja['dias'])} dias em mediana)."
    )
    if em_estoque:
        texto += (
            f" Em {formatar_data(p.referencia)} havia "
            f"{contar(em_estoque, 'carro', 'carros')} desses modelos no pátio."
        )
    return Achado(
        "Modelos que não compensam",
        formatar_moeda_curta(impacto),
        texto,
        "estimativa",
        "compra",
        impacto,
    )


def achado_preparacao_sem_carro(con: duckdb.DuckDBPyConnection) -> Achado | None:
    """Custos de preparação sem placa válida: não entram na margem de nenhum carro."""
    p = periodo(con)
    r = consultar_linha(
        con,
        """
        SELECT lancamentos_sem_carro AS qtd, preparacao_sem_carro::DOUBLE AS valor
        FROM analise.resultado_periodo
        """,
    )
    if not r["qtd"]:
        return None
    impacto = r["valor"] / p.anos
    return Achado(
        "Preparação sem carro",
        formatar_moeda_curta(impacto),
        f"por ano{em_um_ano(p)} de preparação lançada com placa em branco ou errada: "
        f"{junto(formatar_moeda_curta(r['valor']))} em "
        f"{contar(r['qtd'], 'lançamento', 'lançamentos')} {p.texto}. Esse custo não entra na "
        "margem de nenhum carro: a margem dos carros parece maior que o resultado da loja. "
        "Conferir com os fornecedores.",
        "alerta",
        "vendas_margem",
        impacto,
    )


def achado_credito_aprovado(con: duckdb.DuckDBPyConnection) -> Achado | None:
    """Clientes com financiamento aprovado que pagaram à vista: retorno do banco perdido."""
    p = periodo(con)
    r = consultar_linha(
        con,
        """
        SELECT
            count(*) FILTER (WHERE situacao = 'Comprou à vista') AS a_vista,
            sum(retorno_estimado) FILTER (WHERE situacao = 'Comprou à vista')::DOUBLE
                AS retorno_a_vista,
            count(*) FILTER (WHERE situacao = 'Não comprou') AS nao_compraram
        FROM analise.oportunidades_perdidas
        """,
    )
    if not r["a_vista"]:
        return None
    impacto = r["retorno_a_vista"] / p.anos
    texto = (
        f"por ano{em_um_ano(p)} de retorno do banco ficaram na mesa: "
        f"{junto(formatar_moeda_curta(r['retorno_a_vista']))} {p.texto}, de "
        f"{contar(r['a_vista'], 'cliente que tinha', 'clientes que tinham')} financiamento "
        "aprovado e pagaram à vista."
    )
    if r["nao_compraram"]:
        texto += (
            f" Outros {formatar_numero(r['nao_compraram'])} tiveram o crédito aprovado e não "
            "compraram."
        )
    return Achado(
        "Crédito aprovado não usado",
        formatar_moeda_curta(impacto),
        texto,
        "oportunidade",
        "financiamento",
        impacto,
    )


def achado_portal_caro(con: duckdb.DuckDBPyConnection, vezes: float = 2.0) -> Achado | None:
    """Portal cujo custo por venda passa de `vezes` o custo médio dos outros portais."""
    p = periodo(con)
    portais = consultar_linhas(
        con,
        """
        SELECT portal, vendas, investimento::DOUBLE AS investimento
        FROM analise.funil_portais
        WHERE investimento > 0
        """,
    )
    if len(portais) < 2:
        return None

    def custo_por_venda(p: dict) -> float:
        """Sem venda, o custo por venda é infinito (todo o investimento sem retorno)."""
        return p["investimento"] / p["vendas"] if p["vendas"] else float("inf")

    pior = max(portais, key=custo_por_venda)
    outros = [x for x in portais if x is not pior]
    vendas_outros = sum(x["vendas"] for x in outros)
    if not vendas_outros:
        return None
    custo_outros = sum(x["investimento"] for x in outros) / vendas_outros
    if custo_por_venda(pior) < vezes * custo_outros:
        return None
    # economia por ano se as vendas do portal custassem o mesmo que nos outros portais
    impacto = (pior["investimento"] - pior["vendas"] * custo_outros) / p.anos
    custo = (
        f"cada venda vinda dele custou {junto(formatar_moeda(custo_por_venda(pior), 0))}"
        if pior["vendas"]
        else "não veio nenhuma venda dele"
    )
    return Achado(
        f"Portal caro: {pior['portal']}",
        formatar_moeda_curta(impacto),
        f"por ano sobrariam se as vendas do {pior['portal']} custassem o mesmo que nos outros "
        f"portais. {custo[0].upper() + custo[1:]} {p.texto} "
        f"({junto(formatar_moeda_curta(pior['investimento']))} investidos, "
        f"{contar(pior['vendas'], 'venda', 'vendas')}), contra "
        f"{junto(formatar_moeda(custo_outros, 0))} na média dos outros portais.",
        "oportunidade",
        "funil_portais",
        impacto,
    )


def modelos_ate_metade(vendas: list[int]) -> int:
    """Quantos modelos, do que mais vende para o que menos vende, somam metade das vendas.

    Mesma conta na página Marcas e modelos e no cartão da Visão geral.
    """
    total, acumulado = sum(vendas), 0
    for qtd, v in enumerate(vendas, start=1):
        acumulado += v
        if acumulado >= total / 2:
            return qtd
    return len(vendas)


def achado_o_que_mais_vende(con: duckdb.DuckDBPyConnection) -> Achado | None:
    """Contexto: a marca que mais vende, a concentração nos modelos e quem mais deixa margem."""
    p = periodo(con)
    marca = consultar_linha(con, "SELECT * FROM analise.vendas_por_marca LIMIT 1")
    if not marca:
        return None
    modelos = consultar_linhas(
        con,
        "SELECT nome, vendas, margem_real::DOUBLE AS margem_real FROM analise.vendas_por_modelo",
    )
    melhor = max(modelos, key=lambda m: m["margem_real"])
    metade = modelos_ate_metade([m["vendas"] for m in modelos])
    return Achado(
        "O que mais vende",
        marca["marca"],
        f"vendeu {contar(marca['vendas'], 'carro', 'carros')} {p.texto} "
        f"({formatar_pct(marca['pct_vendas'], 0)} dos carros vendidos). Metade das vendas veio "
        f"de {formatar_numero(metade)} dos {contar(len(modelos), 'modelo', 'modelos')}; o que "
        f"mais deixou margem real foi o {melhor['nome']} "
        f"({junto(formatar_moeda_curta(melhor['margem_real']))} no total).",
        "info",
        "marcas_modelos",
    )


def achado_financiadas(con: duckdb.DuckDBPyConnection) -> Achado | None:
    """Contexto: quanto das vendas sai financiado e quanto o banco devolve."""
    p = periodo(con)
    r = consultar_linha(con, "SELECT * FROM analise.financiamento_resumo")
    if not r["vendas_financiadas"]:
        return None
    return Achado(
        "Vendas financiadas",
        formatar_pct(r["pct_vendas_financiadas"], 0),
        f"dos carros vendidos {p.texto} saíram financiados. O banco devolveu, em média, "
        f"{junto(formatar_moeda(r['retorno_medio'], 0))} por venda financiada.",
        "info",
        "financiamento",
    )


def achado_melhor_giro(con: duckdb.DuckDBPyConnection) -> Achado | None:
    """Contexto: o modelo que mais deixa margem por dia no pátio."""
    r = consultar_linha(
        con,
        """
        SELECT descricao, dias_mediana, pct_margem_real, lucro_por_dia,
            (SELECT lucro_por_dia_loja FROM analise.referencia_compra) AS lucro_por_dia_loja
        FROM analise.compra_por_modelo
        WHERE recomendacao = 'Comprar'
        ORDER BY lucro_por_dia DESC
        LIMIT 1
        """,
    )
    if not r:
        return None
    return Achado(
        "Melhor compra",
        r["descricao"],
        f"vende, em mediana, em {formatar_numero(r['dias_mediana'])} dias e deixa "
        f"{formatar_pct(r['pct_margem_real'])} do valor de venda de margem real: "
        f"{junto(formatar_moeda(r['lucro_por_dia'], 0))} por dia no pátio, o maior entre os "
        f"modelos marcados como Comprar (a loja toda: "
        f"{junto(formatar_moeda(r['lucro_por_dia_loja'], 0))} por dia).",
        "info",
        "compra",
    )


def principais_achados(con: duckdb.DuckDBPyConnection) -> list[Achado]:
    """Todos os achados com dados, do maior impacto em R$ para o menor; contexto no fim."""
    funcoes = (
        achado_estoque_parado,
        achado_resposta_lenta,
        achado_modelos_a_evitar,
        achado_preparacao_sem_carro,
        achado_credito_aprovado,
        achado_portal_caro,
        achado_o_que_mais_vende,
        achado_financiadas,
        achado_melhor_giro,
    )
    achados = [funcao(con) for funcao in funcoes]
    return ordenar_por_impacto([a for a in achados if a is not None])
