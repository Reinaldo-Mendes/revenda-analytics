# Revenda Analytics

Projeto de portfólio: diagnóstico de dados para uma revenda **fictícia** de veículos seminovos
(uma "garagem"). Mostra a pequenas e médias revendas o que dá para descobrir com os dados que
elas já têm: quanto custa cada dia de carro parado, o que comprar, a margem real de cada venda,
quais portais trazem venda e quanto os bancos devolvem nos financiamentos.

> Todos os dados são gerados por script. Nenhum dado real de cliente entra neste repositório.

**Painel publicado:** https://revenda-analytics.streamlit.app/ (Streamlit Community Cloud, atualiza
a cada envio ao GitHub).

## Como rodar

```bash
uv sync                                  # cria o ambiente e instala as dependências
uv run python src/gerar_dados.py         # (opcional) regera os CSVs "sujos" em data/raw/
uv run python src/pipeline.py            # limpa os CSVs e monta data/revenda.duckdb
uv run streamlit run app/Home.py         # abre o dashboard em http://localhost:8501
uv run python src/bot_telegram.py --mostrar   # mostra o resumo semanal do bot
uv run ruff check .                      # lint
uv run pytest                            # testes
```

## Estrutura

```
data/raw/            # CSVs simulando a exportação "suja" do sistema da revenda
src/gerar_dados.py   # gera os CSVs brutos (semente fixa, 5 anos até DATA_FIM_PADRAO)
src/pipeline.py      # carrega os CSVs no DuckDB e executa src/sql/ em ordem
src/sql/             # 01_limpeza.sql (macros de limpeza), depois as métricas
src/diagnostico.py   # achados em texto, para o painel e o bot
src/periodo.py       # opções do seletor de período e textos ("nos últimos 12 meses")
src/enviados.py      # página Seus dados: CSVs enviados -> banco DuckDB em memória
src/formatacao.py    # R$, %, datas, km e dias no padrão brasileiro
src/bot_telegram.py  # resumo semanal no Telegram (GitHub Actions)
app/Home.py          # Streamlit: menu (st.navigation)
app/paginas/         # visão geral, marcas e modelos, estoque, compra, vendas e margem,
                     # funil e portais, vendedores, financiamento, dados brutos, seus dados
tests/
```

## Dados

Os CSVs de `data/raw/` ficam versionados, para ver como os dados chegam "sujos". O gerador simula a
revenda dia a dia (compra, preparação, anúncio, leads, vendas e financiamentos) com semente fixa
(`--seed`, padrão 42) e 5 anos de histórico, de 01/12/2021 a 07/12/2026 (`--data-fim`, aceita `hoje`).
Cada um dos 3 vendedores tem um perfil próprio (`PERFIS_VENDEDORES` em `src/gerar_dados.py`): tempo de
resposta aos leads, chance de fechar a proposta, desconto que costuma dar, se segura o preço de carro já
reduzido e se fecha com o banco que mais devolve à loja. É daí que vêm as diferenças da página Vendedores.
O modelo de dados e a definição de margem real estão em [docs/modelo_de_dados.md](docs/modelo_de_dados.md).

## Estado

Pronto: pipeline, formatação, componentes visuais, bot do Telegram (resumo semanal), o gerador de dados e o SQL de limpeza
e métricas (testado contra o gabarito do gerador e com conciliação: cada recorte soma o total).
Todas as páginas estão prontas, com o seletor de período (padrão: últimos 12 meses): Visão
geral, Marcas e modelos (o mix de vendas: marcas, modelos e categorias), Estoque, Compra,
Vendas e margem, Funil e portais, Vendedores (cada vendedor contra a equipe: ficha, evolução
mês a mês, funil, margem ajustada pelo mix de carros, desconto, financiamento, resposta por
horário, comissão e a lista da semana), Financiamento, Dados brutos e Seus dados. A página
Seus dados aceita os 12 CSVs no formato do modelo (4 obrigatórios) e monta o painel em memória,
sem gravar nada em disco.
