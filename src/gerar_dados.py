"""Gera os CSVs brutos (fictícios) da revenda, simulando a exportação "suja" do sistema da loja.

O processo tem duas fases:
1. `simular_dados`: simula a revenda dia a dia e cria dados limpos e coerentes (estoque,
   preparação, preços, leads, vendas, financiamentos). É o gabarito dos testes.
2. `aplicar_sujeira`: estraga os dados como um sistema real faria (placas em dois padrões,
   modelos com grafias diferentes, km digitada errada, datas mistas, custos sem veículo).

Uso:
    uv run python src/gerar_dados.py
    uv run python src/gerar_dados.py --seed 7 --data-fim 2026-06-30
    uv run python src/gerar_dados.py --data-fim hoje

Os CSVs ficam versionados no git; por isso a data final padrão é fixa (DATA_FIM_PADRAO).
Para "rejuvenescer" os dados, mude essa constante e gere de novo.

O modelo de dados está em docs/modelo_de_dados.md.
"""

from __future__ import annotations

import argparse
import math
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from faker import Faker

SEED_PADRAO = 42
DATA_FIM_PADRAO = date(2026, 12, 7)
# 5 anos de histórico, começando no dia 1º do mês: assim o primeiro mês é completo e só o mês
# atual (o da data final) fica parcial no painel.
MESES_HISTORICO = 60
DIAS_AQUECIMENTO = 180  # a simulação começa antes do histórico, para o estoque inicial ser realista
PASTA_SAIDA = Path(__file__).resolve().parent.parent / "data" / "raw"

# --------------------------------------------------------------------------------------
# Catálogo de modelos
# --------------------------------------------------------------------------------------

HATCH, SUV, PICAPE, SEDA_MEDIO = "Hatch compacto", "SUV compacto", "Picape", "Sedã médio"
AUTO, MANUAL, FLEX = "Automático", "Manual", "Flex"


@dataclass(frozen=True)
class Modelo:
    """Um modelo/versão do catálogo (parecido com um `record` do Java)."""

    id_modelo: str
    marca: str
    modelo: str
    motor: str
    versao: str
    categoria: str
    fipe_referencia: float  # FIPE do ano-modelo mais novo, em dez/2024
    ano_min: int
    ano_max: int
    cambio: str
    combustivel: str
    popularidade: float  # peso no sorteio das compras normais

    @property
    def descricao(self) -> str:
        """Nome padrão: 'HB20 1.0 Comfort'."""
        return f"{self.modelo} {self.motor} {self.versao}"


# fmt: off
# Uma linha por modelo (como uma tabela): formatação automática desligada só neste trecho.
_COLUNAS = ("id_modelo", "marca", "modelo", "motor", "versao", "categoria", "fipe_referencia",
            "ano_min", "ano_max", "cambio", "combustivel", "popularidade")
_LINHAS = (
    ("ONIX-LT", "Chevrolet", "Onix", "1.0", "LT", HATCH, 78_000, 2013, 2024, MANUAL, FLEX, 10),
    ("ONIX-PREMIER", "Chevrolet", "Onix", "1.0 Turbo", "Premier", HATCH, 98_000, 2020, 2024, AUTO, FLEX, 3),  # noqa: E501
    ("HB20-COMFORT", "Hyundai", "HB20", "1.0", "Comfort", HATCH, 76_000, 2013, 2024, MANUAL, FLEX, 10),  # noqa: E501
    ("HB20-PLATINUM", "Hyundai", "HB20", "1.0 Turbo", "Platinum", HATCH, 99_000, 2020, 2024, AUTO, FLEX, 3),  # noqa: E501
    ("GOL-MPI", "Volkswagen", "Gol", "1.0", "MPI", HATCH, 62_000, 2012, 2023, MANUAL, FLEX, 8),
    ("ARGO-DRIVE", "Fiat", "Argo", "1.0", "Drive", HATCH, 76_000, 2018, 2024, MANUAL, FLEX, 7),
    ("POLO-MPI", "Volkswagen", "Polo", "1.0", "MPI", HATCH, 82_000, 2018, 2024, MANUAL, FLEX, 5),
    ("KWID-ZEN", "Renault", "Kwid", "1.0", "Zen", HATCH, 64_000, 2018, 2024, MANUAL, FLEX, 5),
    ("MOBI-LIKE", "Fiat", "Mobi", "1.0", "Like", HATCH, 62_000, 2017, 2024, MANUAL, FLEX, 5),
    ("TCROSS-COMFORTLINE", "Volkswagen", "T-Cross", "200 TSI", "Comfortline", SUV, 128_000, 2020, 2024, AUTO, FLEX, 5),  # noqa: E501
    ("CRETA-ACTION", "Hyundai", "Creta", "1.6", "Action", SUV, 108_000, 2017, 2024, AUTO, FLEX, 4),
    ("RENEGADE-LONGITUDE", "Jeep", "Renegade", "1.8", "Longitude", SUV, 112_000, 2016, 2022, AUTO, FLEX, 4),  # noqa: E501
    ("TRACKER-LT", "Chevrolet", "Tracker", "1.0 Turbo", "LT", SUV, 118_000, 2021, 2024, AUTO, FLEX, 4),  # noqa: E501
    ("NIVUS-COMFORTLINE", "Volkswagen", "Nivus", "200 TSI", "Comfortline", SUV, 115_000, 2021, 2024, AUTO, FLEX, 3),  # noqa: E501
    ("STRADA-FREEDOM", "Fiat", "Strada", "1.3", "Freedom", PICAPE, 105_000, 2014, 2024, MANUAL, FLEX, 7),  # noqa: E501
    ("SAVEIRO-ROBUST", "Volkswagen", "Saveiro", "1.6", "Robust", PICAPE, 88_000, 2014, 2023, MANUAL, FLEX, 4),  # noqa: E501
    ("TORO-VOLCANO", "Fiat", "Toro", "2.0 Diesel", "Volcano", PICAPE, 178_000, 2017, 2024, AUTO, "Diesel", 1.5),  # noqa: E501
    ("COROLLA-XEI", "Toyota", "Corolla", "2.0", "XEi", SEDA_MEDIO, 160_000, 2012, 2024, AUTO, FLEX, 1.5),  # noqa: E501
    ("CIVIC-EXL", "Honda", "Civic", "2.0", "EXL", SEDA_MEDIO, 135_000, 2012, 2021, AUTO, FLEX, 1.5),
)
# fmt: on
CATALOGO: tuple[Modelo, ...] = tuple(
    Modelo(**dict(zip(_COLUNAS, linha, strict=True))) for linha in _LINHAS
)
POR_ID = {m.id_modelo: m for m in CATALOGO}
PESOS_CATALOGO = np.array([m.popularidade for m in CATALOGO]) / sum(
    m.popularidade for m in CATALOGO
)
# Modelos que a revenda compra "fora do perfil": caros, que giram devagar nesta cidade
MODELOS_LENTOS = ("COROLLA-XEI", "CIVIC-EXL", "TORO-VOLCANO")

# --------------------------------------------------------------------------------------
# Parâmetros do negócio
# --------------------------------------------------------------------------------------

# Vendas: mais em março, julho e dezembro; janeiro e fevereiro mais fracos
SAZONAL = {1: 0.636, 2: 0.82, 3: 1.26, 4: 1.0, 5: 0.935, 6: 1.0,
           7: 1.234, 8: 0.935, 9: 0.935, 10: 1.0, 11: 1.0, 12: 1.325}  # fmt: skip

ORIGEM_DIRETA, ORIGEM_TROCA, ORIGEM_LEILAO, ORIGEM_CONSIGNACAO = (
    "Compra direta",
    "Troca na venda",
    "Leilão",
    "Consignação",
)
ORIGENS_COMPRA = (ORIGEM_DIRETA, ORIGEM_LEILAO, ORIGEM_CONSIGNACAO)
PESOS_ORIGENS_COMPRA = (0.60, 0.25, 0.15)
# Quanto a loja paga em relação à FIPE, por origem
FAIXA_COMPRA = {ORIGEM_DIRETA: (0.80, 0.88), ORIGEM_LEILAO: (0.68, 0.78)}
TAXA_FORA_DO_PERFIL = 0.11  # compras de carros que giram devagar, pagos perto da FIPE

# Giro: leads por dia que um carro anunciado recebe, conforme o grupo de giro
LEADS_POR_DIA = {"rapido": 1.55, "medio": 0.35, "lento": 0.14}
VENDA_BALCAO_POR_DIA = 0.004  # chance diária de venda sem lead (indicação, cliente que passou)
MARCOS_REDUCAO = (30, 50, 70, 95, 125, 160)  # dias de anúncio em que a loja revê o preço
TEIMOSIA_DIAS = 100  # o dono "teimoso" só aceita reduzir depois de tantos dias de anúncio

# Preparação: tipo -> (fornecedores, chance normal, chance em carro de leilão, faixa de valor)
PREPARACAO = {
    "Higienização": (("Lava Jato Brilho",), 1.0, 1.0, (250, 450)),
    "Documentação": (("Despachante Central",), 1.0, 1.0, (350, 950)),
    "Mecânica": (("Auto Mecânica Serrana", "Oficina do Toninho"), 0.55, 0.85, (300, 3500)),
    "Pneus": (("Pneus Rodovia", "Center Pneus Alta"), 0.22, 0.40, (1100, 2900)),
    "Funilaria": (("Funilaria Irmãos Prado", "Lataria Bom Jesus"), 0.30, 0.60, (400, 3200)),
    "Pintura": (("Pintura Arte Car", "Funilaria Irmãos Prado"), 0.25, 0.50, (500, 3800)),
}
TAXA_CUSTO_SEM_VINCULO = 0.04  # lançamentos com placa em branco ou digitada errada

# Plano de estoque (floor plan): banco -> taxa de juros mensal
PLANO_ESTOQUE = {"Banco Horizonte": 0.0159, "Banco Serra Azul": 0.0179}
TAXA_CARROS_NO_PLANO = 0.45
PCT_FINANCIADO_PLANO = 0.70  # o banco financia 70% do valor de compra

# Financiamento ao cliente: banco -> (chance de aprovar a ficha, retorno pago à revenda)
BANCOS_VAREJO = {
    "Banco Horizonte": (0.70, 0.030),
    "Financeira Atlas": (0.62, 0.025),
    "Banco Serra Azul": (0.55, 0.020),
}


@dataclass(frozen=True)
class Portal:
    """Portal de anúncios: participação nos leads, chance de visita e custo mensal."""

    id_portal: str
    nome: str
    tipo_cobranca: str
    participacao: float
    chance_visita: float
    custo_mensal: tuple[float, float]  # faixa (fixa quando os dois valores são iguais)


PORTAIS = (
    Portal("P1", "Webmotors", "Plano mensal", 0.33, 0.30, (2_900, 2_900)),
    Portal("P2", "OLX", "Plano mensal", 0.38, 0.20, (1_290, 1_290)),
    # caro e com pouca visita: o achado "portal caro que vende pouco"
    Portal("P3", "iCarros", "Plano mensal", 0.09, 0.15, (2_390, 2_390)),
    Portal("P4", "Instagram", "Impulsionamento", 0.20, 0.24, (500, 1_100)),
)
PESOS_PORTAIS = np.array([p.participacao for p in PORTAIS])


@dataclass(frozen=True)
class Vendedor:
    """Perfil de atendimento de cada vendedor (o nome vem do Faker)."""

    id_vendedor: str
    mediana_resposta_min: float
    chance_sem_resposta: float
    chance_fechar: float  # proposta -> venda
    chance_esquecer_financiamento: float  # ficha aprovada, mas a venda sai à vista
    pct_comissao: float
    data_admissao: date
    desconto_max: float  # desconto na negociação: até este % do preço anunciado
    chance_sem_desconto: float  # fecha pelo preço anunciado
    chance_segurar_reduzido: float  # carro que já teve o preço reduzido: não dá mais desconto
    chance_melhor_banco: float  # com mais de um banco aprovado, fecha com o de maior retorno


PERFIS_VENDEDORES = (
    # segura o preço: pouco desconto, quase nunca em carro já reduzido; escolhe bem o banco
    Vendedor("V1", 8, 0.02, 0.44, 0.08, 0.010, date(2019, 3, 11), 0.035, 0.25, 0.50, 0.95),
    # responde rápido, mas dá desconto alto, até em carro que já teve o preço reduzido
    Vendedor("V2", 12, 0.03, 0.38, 0.12, 0.010, date(2021, 8, 2), 0.060, 0.10, 0.10, 0.85),
    # demora a responder e deixa financiamento na mesa: o achado "vendedor que demora";
    # também nem sempre fecha com o banco que mais devolve à loja
    Vendedor("V3", 190, 0.14, 0.32, 0.35, 0.010, date(2023, 5, 15), 0.040, 0.20, 0.25, 0.60),
)

ETAPAS = ("Lead", "Atendimento", "Visita", "Proposta", "Venda")
CORES = ("Branco", "Prata", "Preto", "Cinza", "Vermelho", "Azul")
PESOS_CORES = (0.30, 0.25, 0.18, 0.15, 0.07, 0.05)
# Horário dos contatos: mais à noite, quando o cliente pesquisa no celular
HORAS_LEAD = np.arange(7, 23)
PESOS_HORAS = np.array([1, 3, 5, 6, 6, 4, 4, 5, 5, 5, 4, 5, 6, 6, 4, 2], dtype=float)
PESOS_HORAS /= PESOS_HORAS.sum()


# --------------------------------------------------------------------------------------
# Utilitários
# --------------------------------------------------------------------------------------


def subtrair_meses(d: date, meses: int) -> date:
    """Volta `meses` meses a partir de `d` (ajusta o dia para meses mais curtos)."""
    ano, mes = divmod(d.year * 12 + d.month - 1 - meses, 12)
    mes += 1
    ultimo_dia = (date(ano + mes // 12, mes % 12 + 1, 1) - timedelta(days=1)).day
    return date(ano, mes, min(d.day, ultimo_dia))


def remover_acentos(texto: str) -> str:
    """'José' -> 'Jose'."""
    normalizado = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in normalizado if not unicodedata.combining(c))


def primeiro_do_mes(d: date) -> date:
    """date(2026, 3, 17) -> date(2026, 3, 1)."""
    return d.replace(day=1)


def proximo_dia_util(d: date) -> date:
    """A loja fecha no domingo: empurra para segunda."""
    return d + timedelta(days=1) if d.weekday() == 6 else d


def arredondar(valor: float, passo: int) -> float:
    """Arredonda para o múltiplo de `passo` mais próximo (negociação em valores redondos)."""
    return float(round(valor / passo) * passo)


def preco_de_vitrine(valor: float) -> float:
    """74.312 -> 73.900: anúncio sempre termina em 900."""
    return float(round(valor / 1000) * 1000 - 100)


# --------------------------------------------------------------------------------------
# Simulação
# --------------------------------------------------------------------------------------


@dataclass
class Carro:
    """Estado de um carro durante a simulação (mutável, como um objeto de domínio em Java)."""

    id_veiculo: str
    modelo: Modelo
    ano_fabricacao: int
    ano_modelo: int
    km: int
    placa: str
    cor: str
    data_entrada: date
    origem: str
    valor_compra: float | None
    valor_repasse: float | None
    fora_do_perfil: bool
    avaliacao_generosa: bool
    grupo_giro: str
    data_anuncio: date
    preco_atual: float
    nunca_reduz: bool
    reduzido: bool = False  # já teve o preço reduzido no anúncio
    plano: dict | None = None
    venda: dict | None = None  # preenchida quando um cliente fecha (o carro fica reservado)
    troca: dict | None = None  # carro que o cliente dá na troca, entra na data da venda
    data_venda: date | None = None


@dataclass
class DadosSimulados:
    """Tabelas limpas, antes da sujeira. Datas como `date`, valores como float."""

    tabelas: dict[str, pd.DataFrame]  # nome da tabela (igual a pipeline.TABELAS_BRUTAS) -> dados
    data_inicio: date
    data_fim: date


@dataclass
class Simulador:
    """Simula a revenda dia a dia: compra, prepara, anuncia, atende leads e vende."""

    seed: int
    fim: date
    inicio: date = field(init=False)
    rng: np.random.Generator = field(init=False)
    estoque: list[Carro] = field(default_factory=list)
    carros: list[Carro] = field(default_factory=list)
    placas: set[str] = field(default_factory=set)
    custos: list[dict] = field(default_factory=list)
    precos: list[dict] = field(default_factory=list)
    leads: list[dict] = field(default_factory=list)
    vendas: list[dict] = field(default_factory=list)
    fichas: list[dict] = field(default_factory=list)
    _fipe: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.rng = np.random.default_rng(self.seed)
        # sorteios do estilo de cada vendedor (desconto, banco) numa sequência à parte: mudar
        # um perfil de vendedor não muda o resto dos dados (estoque, leads, vendas por mês)
        self.rng_vendedores = np.random.default_rng([self.seed, 2])
        self.inicio = primeiro_do_mes(subtrair_meses(self.fim, MESES_HISTORICO))
        self.inicio_simulacao = self.inicio - timedelta(days=DIAS_AQUECIMENTO)
        # cada modelo/ano tem um "humor de mercado" fixo de até 3% para cima ou para baixo
        self.ajuste_fipe = {
            (m.id_modelo, ano): float(self.rng.uniform(0.97, 1.03))
            for m in CATALOGO
            for ano in range(m.ano_min, m.ano_max + 1)
        }

    # ---------------------------------------------------------------- FIPE e sorteios

    def fipe(self, modelo: Modelo, ano_modelo: int, d: date) -> float:
        """Valor FIPE do modelo/ano no mês de `d`: cai 7% por ano de idade e 0,4% por mês."""
        chave = (modelo.id_modelo, ano_modelo, d.year, d.month)
        if chave not in self._fipe:
            meses = (d.year - 2024) * 12 + d.month - 12  # meses desde dez/2024
            valor = (
                modelo.fipe_referencia
                * 0.93 ** (modelo.ano_max - ano_modelo)
                * (1 - 0.004 * meses)
                * self.ajuste_fipe[(modelo.id_modelo, ano_modelo)]
            )
            self._fipe[chave] = float(round(valor))
        return self._fipe[chave]

    def sortear_ano(self, modelo: Modelo, d: date, idade_media: float) -> int:
        """Ano-modelo, mais provável perto de `idade_media` anos de uso."""
        anos = np.arange(modelo.ano_min, min(modelo.ano_max, d.year) + 1)
        pesos = np.exp(-(((d.year - anos) - idade_media) ** 2) / 10)
        return int(self.rng.choice(anos, p=pesos / pesos.sum()))

    def sortear_modelo(self) -> Modelo:
        """Modelo pelo peso de popularidade."""
        return CATALOGO[self.rng.choice(len(CATALOGO), p=PESOS_CATALOGO)]

    def sortear_km(self, ano_fabricacao: int, d: date, km_anual: float | None = None) -> int:
        """Quilometragem coerente com a idade do carro."""
        idade = max(0.25, (d - date(ano_fabricacao, 7, 1)).days / 365.25)
        if km_anual is None:
            km_anual = float(np.clip(self.rng.normal(13_000, 3_500), 5_000, 25_000))
        return int(round(idade * km_anual, -1))

    def nova_placa(self, ano_fabricacao: int) -> str:
        """Placa única: padrão antigo (ABC1234) ou Mercosul (ABC1D23), sem formatação."""
        letras = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        while True:
            prefixo = "".join(self.rng.choice(list(letras), 3))
            if ano_fabricacao <= 2018 and self.rng.random() < 0.7:
                placa = f"{prefixo}{self.rng.integers(0, 10_000):04d}"
            else:
                d1, d2 = self.rng.integers(0, 10), self.rng.integers(0, 100)
                placa = f"{prefixo}{d1}{self.rng.choice(list(letras))}{d2:02d}"
            if placa not in self.placas:
                self.placas.add(placa)
                return placa

    def fator_preco(self, carro: Carro, d: date) -> float:
        """Carro anunciado caro em relação à FIPE recebe menos contatos."""
        razao = carro.preco_atual / self.fipe(carro.modelo, carro.ano_modelo, d)
        return float(np.clip(math.exp(-7 * (razao - 1.05)), 0.25, 2.5))

    @staticmethod
    def grupo_giro(modelo: Modelo, fipe: float, idade: int, km: int) -> str:
        """Regra de giro do CLAUDE.md: populares e SUVs rápidos; médios e caros devagar."""
        if modelo.categoria == SEDA_MEDIO or fipe > 120_000 or (idade >= 11 and km > 140_000):
            return "lento"
        if idade > 8 or km > 100_000:  # carro mais velho ou rodado demora mais
            return "medio"
        if modelo.categoria == SUV or (modelo.categoria == HATCH and fipe <= 80_000):
            return "rapido"
        return "medio"

    # ---------------------------------------------------------------- entrada de carros

    def alvo_estoque(self, d: date) -> int:
        """Estoque desejado: a loja se abastece uns 15 dias antes dos meses fortes."""
        return round(42 + 9 * (SAZONAL[(d + timedelta(days=15)).month] - 0.636) / 0.689)

    def comprar(self, d: date) -> None:
        """Compra carros quando o estoque está abaixo do alvo (a loja não compra no domingo)."""
        if d.weekday() == 6:
            return
        falta = max(0, self.alvo_estoque(d) - len(self.estoque))
        for _ in range(self.rng.poisson(falta / 4)):
            self.comprar_carro(d)

    def comprar_carro(self, d: date) -> None:
        """Compra direta, leilão ou consignação; uma parte fora do perfil de giro."""
        origem = str(self.rng.choice(ORIGENS_COMPRA, p=PESOS_ORIGENS_COMPRA))
        fora = origem != ORIGEM_CONSIGNACAO and self.rng.random() < TAXA_FORA_DO_PERFIL
        km_anual = None
        if fora and self.rng.random() < 0.6:  # caro e de nicho
            modelo = POR_ID[str(self.rng.choice(MODELOS_LENTOS))]
            ano = self.sortear_ano(modelo, d, idade_media=2)
        elif fora:  # velho e rodado
            modelo = self.sortear_modelo()
            # min(): com 5 anos de histórico, um modelo lançado há pouco ainda não tem ano velho
            ano = min(modelo.ano_min + int(self.rng.integers(0, 2)), d.year)
            km_anual = float(self.rng.uniform(20_000, 26_000))
        else:
            modelo = self.sortear_modelo()
            ano = self.sortear_ano(modelo, d, idade_media=5)
        fipe = self.fipe(modelo, ano, d)
        compra = repasse = None
        if origem == ORIGEM_CONSIGNACAO:
            repasse = arredondar(fipe * self.rng.uniform(0.88, 0.94), 500)
        else:
            faixa = (0.93, 1.00) if fora else FAIXA_COMPRA[origem]
            compra = arredondar(fipe * self.rng.uniform(*faixa), 100)
        self.registrar_carro(d, modelo, ano, origem, compra, repasse, fora, False, km_anual)

    def registrar_carro(
        self,
        d: date,
        modelo: Modelo,
        ano_modelo: int,
        origem: str,
        compra: float | None,
        repasse: float | None,
        fora: bool,
        generosa: bool,
        km_anual: float | None = None,
    ) -> Carro:
        """Coloca o carro no estoque: preparação, anúncio e plano de estoque."""
        ano_fab = ano_modelo - 1 if ano_modelo > 2012 and self.rng.random() < 0.35 else ano_modelo
        km = self.sortear_km(ano_fab, d, km_anual)
        fipe = self.fipe(modelo, ano_modelo, d)
        carro = Carro(
            id_veiculo=f"E{len(self.carros) + 1:05d}",
            modelo=modelo,
            ano_fabricacao=ano_fab,
            ano_modelo=ano_modelo,
            km=km,
            placa=self.nova_placa(ano_fab),
            cor=str(self.rng.choice(CORES, p=PESOS_CORES)),
            data_entrada=d,
            origem=origem,
            valor_compra=compra,
            valor_repasse=repasse,
            fora_do_perfil=fora,
            avaliacao_generosa=generosa,
            grupo_giro=self.grupo_giro(modelo, fipe, d.year - ano_modelo, km),
            data_anuncio=d,
            preco_atual=0.0,
            nunca_reduz=bool(self.rng.random() < 0.30),
        )
        custo_total = self.preparar(carro)
        margem_pedida = self.rng.uniform(1.06, 1.12) if fora else self.rng.uniform(1.03, 1.09)
        preco = preco_de_vitrine(self.fipe(modelo, ano_modelo, carro.data_anuncio) * margem_pedida)
        piso = (compra or repasse) + custo_total
        carro.preco_atual = max(preco, preco_de_vitrine(piso * 1.06 + 500))
        self.precos.append(
            {
                "id_veiculo": carro.id_veiculo,
                "data_inicio": carro.data_anuncio,
                "preco_anunciado": carro.preco_atual,
            }
        )
        if compra is not None and self.rng.random() < TAXA_CARROS_NO_PLANO:
            banco = str(self.rng.choice(list(PLANO_ESTOQUE)))
            carro.plano = {
                "id_veiculo": carro.id_veiculo,
                "banco": banco,
                "data_inicio": d,
                "data_quitacao": None,
                "valor_financiado": round(compra * PCT_FINANCIADO_PLANO, 2),
                "taxa_mensal": PLANO_ESTOQUE[banco],
            }
        self.carros.append(carro)
        self.estoque.append(carro)
        return carro

    def preparar(self, carro: Carro) -> float:
        """Lança os custos de preparação e define quando o carro vai para o anúncio."""
        leilao = carro.origem == ORIGEM_LEILAO
        ultimo_servico = carro.data_entrada + timedelta(days=2)
        total = 0.0
        for tipo, (fornecedores, chance, chance_leilao, (minimo, maximo)) in PREPARACAO.items():
            if carro.origem == ORIGEM_CONSIGNACAO and tipo != "Higienização":
                continue  # na consignação, o resto é por conta do dono
            if self.rng.random() >= (chance_leilao if leilao else chance):
                continue
            dias = int(self.rng.integers(1, 16 if tipo == "Documentação" else 11))
            data = carro.data_entrada + timedelta(days=dias)
            valor = round(float(self.rng.uniform(minimo, maximo)), 2)
            total += valor
            if tipo != "Documentação":  # a transferência corre em paralelo ao anúncio
                ultimo_servico = max(ultimo_servico, data)
            self.custos.append(
                {
                    "id_custo": f"C{len(self.custos) + 1:06d}",
                    "id_veiculo": carro.id_veiculo,
                    "placa": carro.placa,
                    "data": data,
                    "tipo": tipo,
                    "fornecedor": str(self.rng.choice(fornecedores)),
                    "valor": valor,
                    "sem_vinculo": bool(self.rng.random() < TAXA_CUSTO_SEM_VINCULO),
                }
            )
        carro.data_anuncio = ultimo_servico + timedelta(days=int(self.rng.integers(1, 4)))
        return total

    # ---------------------------------------------------------------- dia a dia do anúncio

    def reduzir_preco(self, carro: Carro, d: date) -> None:
        """Nos marcos de dias anunciado (e depois a cada 30), a loja às vezes reduz o preço.

        Parte dos carros tem dono "teimoso": não reduz nos primeiros TEIMOSIA_DIAS dias.
        """
        dias = (d - carro.data_anuncio).days
        marco = dias in MARCOS_REDUCAO or (dias > MARCOS_REDUCAO[-1] and dias % 30 == 0)
        if not marco or (carro.nunca_reduz and dias < TEIMOSIA_DIAS):
            return
        if self.rng.random() >= 0.7:
            return
        novo = preco_de_vitrine(carro.preco_atual * (1 - self.rng.uniform(0.02, 0.05)))
        piso = (carro.valor_compra or carro.valor_repasse) * 1.02
        if piso <= novo < carro.preco_atual:
            carro.preco_atual = novo
            carro.reduzido = True
            self.precos.append(
                {"id_veiculo": carro.id_veiculo, "data_inicio": d, "preco_anunciado": novo}
            )

    def gerar_leads(self, carro: Carro, d: date) -> None:
        """Contatos do dia para um carro anunciado."""
        taxa = LEADS_POR_DIA[carro.grupo_giro] * self.fator_preco(carro, d) * SAZONAL[d.month]
        for _ in range(self.rng.poisson(taxa)):
            if carro.venda is not None:
                return
            self.novo_lead(d, carro)

    def gerar_leads_genericos(self, d: date) -> None:
        """Interessado que pergunta "tem SUV até 90 mil?", sem carro específico."""
        for _ in range(self.rng.poisson(0.6)):
            self.novo_lead(d, None)

    def tempo_resposta(self, vendedor: Vendedor, momento: datetime) -> datetime | None:
        """Quando o vendedor responde; lead da noite só é visto na manhã seguinte."""
        if self.rng.random() < vendedor.chance_sem_resposta:
            return None
        inicio = momento
        if momento.hour >= 20:
            inicio = datetime.combine(momento.date() + timedelta(days=1), time(8, 0))
        elif momento.hour < 8:
            inicio = datetime.combine(momento.date(), time(8, 0))
        minutos = self.rng.lognormal(math.log(vendedor.mediana_resposta_min), 0.9)
        return inicio + timedelta(minutes=round(float(minutos)))

    @staticmethod
    def chance_atendimento(minutos: float) -> float:
        """Quanto mais demora a resposta, menos o cliente continua a conversa."""
        if minutos <= 30:
            return 0.88
        if minutos <= 120:
            return 0.75
        if minutos <= 480:
            return 0.55
        return 0.35

    def novo_lead(self, d: date, carro: Carro | None) -> None:
        """Cria um lead e o leva pelo funil até onde ele chegar."""
        rng = self.rng
        if carro is None:
            portal = PORTAIS[3] if rng.random() < 0.6 else PORTAIS[1]
        else:
            portal = PORTAIS[rng.choice(len(PORTAIS), p=PESOS_PORTAIS)]
        vendedor = PERFIS_VENDEDORES[rng.integers(len(PERFIS_VENDEDORES))]
        momento = datetime.combine(d, time(int(rng.choice(HORAS_LEAD, p=PESOS_HORAS)), 0))
        momento += timedelta(minutes=int(rng.integers(0, 60)))
        lead = {
            "id_lead": f"L{len(self.leads) + 1:06d}",
            "data_hora_lead": momento,
            "id_portal": portal.id_portal,
            "id_veiculo": carro.id_veiculo if carro else None,
            "id_vendedor": vendedor.id_vendedor,
            "data_hora_primeira_resposta": None,
            "etapa_final": "Lead",
            "data_visita": None,
            "data_proposta": None,
            "valor_proposta": None,
            "motivo_perda": None,
        }
        self.leads.append(lead)
        fim = datetime.combine(self.fim, time(23, 59))

        resposta = self.tempo_resposta(vendedor, momento)
        if resposta is None:
            lead["motivo_perda"] = "Sem resposta da loja"
            return
        if resposta > fim:
            return  # ainda em andamento no último dia do histórico
        lead["data_hora_primeira_resposta"] = resposta
        minutos = (resposta - momento).total_seconds() / 60
        if rng.random() >= self.chance_atendimento(minutos):
            lead["motivo_perda"] = "Cliente não respondeu"
            return

        lead["etapa_final"] = "Atendimento"
        chance_visita = portal.chance_visita * (0.35 if carro is None else 1.0)
        if rng.random() >= chance_visita:
            lead["motivo_perda"] = str(
                rng.choice(["Parou de responder", "Só pesquisando", "Comprou em outro lugar"])
            )
            return
        data_visita = proximo_dia_util(resposta.date() + timedelta(days=int(rng.integers(1, 7))))
        if data_visita > self.fim:
            return
        if carro is not None and carro.venda is not None:
            lead["motivo_perda"] = "Carro vendido para outro cliente"
            return
        lead["etapa_final"], lead["data_visita"] = "Visita", data_visita
        if carro is None:
            lead["motivo_perda"] = "Não achou o carro que queria"
            return
        if rng.random() >= 0.55:
            lead["motivo_perda"] = str(
                rng.choice(["Preço", "Não gostou do carro", "Comprou em outro lugar"])
            )
            return

        data_proposta = data_visita + timedelta(days=int(rng.choice([0, 0, 1, 2])))
        if data_proposta > self.fim:
            return
        lead["etapa_final"], lead["data_proposta"] = "Proposta", data_proposta
        negocio = self.negociar(carro, data_proposta, vendedor)
        lead["valor_proposta"] = negocio["valor_venda"]

        aprovados = []
        if negocio["quer_financiar"]:
            bancos = rng.choice(list(BANCOS_VAREJO), int(rng.integers(1, 4)), replace=False)
            for banco in bancos:
                aprovada = bool(rng.random() < BANCOS_VAREJO[str(banco)][0])
                self.fichas.append(
                    {
                        "id_ficha": f"F{len(self.fichas) + 1:05d}",
                        "id_lead": lead["id_lead"],
                        "banco": str(banco),
                        "data_envio": data_proposta,
                        "status": "Aprovada" if aprovada else "Recusada",
                        "valor_solicitado": negocio["valor_financiado"],
                    }
                )
                if aprovada:
                    aprovados.append(str(banco))

        fecha = rng.random() < vendedor.chance_fechar
        if negocio["quer_financiar"] and not aprovados and rng.random() < 0.7:
            fecha = False
            lead["motivo_perda"] = "Crédito recusado"
        if not fecha:
            lead["valor_proposta"] = arredondar(
                negocio["valor_venda"] * rng.uniform(0.88, 0.96), 100
            )
            lead["motivo_perda"] = lead["motivo_perda"] or str(
                rng.choice(["Preço", "Comprou em outro lugar", "Desistiu da compra"])
            )
            return
        data_venda = proximo_dia_util(data_proposta + timedelta(days=int(rng.integers(0, 4))))
        if data_venda > self.fim:
            return  # em negociação no fim do histórico
        banco = None
        if aprovados and rng.random() >= vendedor.chance_esquecer_financiamento:
            melhor = max(aprovados, key=lambda b: BANCOS_VAREJO[b][1])  # o de maior retorno
            outros = [b for b in aprovados if b != melhor]
            if outros and self.rng_vendedores.random() >= vendedor.chance_melhor_banco:
                banco = str(self.rng_vendedores.choice(outros))  # fechou com outro aprovado
            else:
                banco = melhor
        lead["etapa_final"] = "Venda"
        self.reservar(carro, data_venda, lead["id_lead"], vendedor, negocio, banco)

    def negociar(self, carro: Carro, d: date, vendedor: Vendedor) -> dict:
        """Valor fechado (com o desconto do perfil do vendedor), troca e quanto financiar."""
        rng = self.rng
        sorteio = rng.random()  # da sequência principal, como antes: o resto não muda
        estilo = self.rng_vendedores
        sem_desconto = estilo.random() < vendedor.chance_sem_desconto or (
            carro.reduzido and estilo.random() < vendedor.chance_segurar_reduzido
        )
        desconto = 0.0 if sem_desconto else sorteio * vendedor.desconto_max
        valor = arredondar(carro.preco_atual * (1 - desconto), 100)
        troca = None
        if rng.random() < 0.30:
            modelo = self.sortear_modelo()
            ano = self.sortear_ano(modelo, d, idade_media=8)
            generosa = bool(rng.random() < 0.15)  # avaliação acima do que o carro vale
            faixa = (0.94, 1.02) if generosa else (0.84, 0.92)
            avaliacao = arredondar(self.fipe(modelo, ano, d) * rng.uniform(*faixa), 500)
            troca = {"modelo": modelo, "ano": ano, "avaliacao": avaliacao, "generosa": generosa}
        entrada = arredondar(valor * rng.uniform(0.10, 0.35), 500)
        financiar = valor - entrada - (troca["avaliacao"] if troca else 0)
        quer = bool(rng.random() < 0.8 and financiar >= 8_000)
        return {
            "valor_venda": valor,
            "troca": troca,
            "quer_financiar": quer,
            "valor_financiado": round(financiar, 2) if quer else None,
        }

    def tentar_venda_balcao(self, carro: Carro, d: date) -> None:
        """Venda sem lead de portal: indicação ou cliente que passou na frente da loja."""
        if d.weekday() == 6:
            return
        chance = VENDA_BALCAO_POR_DIA * self.fator_preco(carro, d) * SAZONAL[d.month]
        if self.rng.random() >= chance:
            return
        vendedor = PERFIS_VENDEDORES[self.rng.integers(len(PERFIS_VENDEDORES))]
        negocio = self.negociar(carro, d, vendedor)
        banco = None
        if negocio["quer_financiar"] and self.rng.random() < 0.75:
            banco = str(self.rng.choice(list(BANCOS_VAREJO)))
        self.reservar(carro, d, None, vendedor, negocio, banco)

    def reservar(
        self,
        carro: Carro,
        data_venda: date,
        id_lead: str | None,
        vendedor: Vendedor,
        negocio: dict,
        banco: str | None,
    ) -> None:
        """Fecha a venda: o carro sai do anúncio e deixa o estoque na data da venda."""
        troca = negocio["troca"]
        financiado = negocio["valor_financiado"] if banco else None
        if banco and financiado is None:  # venda de balcão: calcula agora
            financiado = round(negocio["valor_venda"] * 0.6, 2)
        carro.troca = troca
        carro.venda = {
            "id_venda": None,
            "id_veiculo": carro.id_veiculo,
            "id_lead": id_lead,
            "id_vendedor": vendedor.id_vendedor,
            "data_venda": data_venda,
            "valor_venda": negocio["valor_venda"],
            "forma_pagamento": "Financiado" if banco else "À vista",
            "banco_financiamento": banco,
            "valor_financiado_cliente": financiado,
            "retorno_banco": round(financiado * BANCOS_VAREJO[banco][1], 2) if banco else None,
            "id_veiculo_troca": None,
            "valor_avaliacao_troca": troca["avaliacao"] if troca else None,
        }
        self.vendas.append(carro.venda)

    def concluir_vendas(self, d: date) -> None:
        """Carros com venda marcada para hoje saem do estoque; o carro da troca entra."""
        # "<=": a venda de balcão é fechada no próprio dia, depois desta rotina já ter rodado
        for carro in [c for c in self.estoque if c.venda and c.venda["data_venda"] <= d]:
            self.estoque.remove(carro)
            carro.data_venda = data = carro.venda["data_venda"]
            if carro.plano:
                carro.plano["data_quitacao"] = data
            if carro.troca:
                t = carro.troca
                novo = self.registrar_carro(
                    data,
                    t["modelo"],
                    t["ano"],
                    ORIGEM_TROCA,
                    t["avaliacao"],
                    None,
                    False,
                    t["generosa"],
                )
                carro.venda["id_veiculo_troca"] = novo.id_veiculo

    def executar(self) -> None:
        """Roda a simulação do primeiro dia do aquecimento até a data final."""
        d = self.inicio_simulacao
        while d <= self.fim:
            self.concluir_vendas(d)
            self.comprar(d)
            for carro in list(self.estoque):
                if carro.venda is not None or d < carro.data_anuncio:
                    continue
                self.reduzir_preco(carro, d)
                self.gerar_leads(carro, d)
                if carro.venda is None:
                    self.tentar_venda_balcao(carro, d)
            self.gerar_leads_genericos(d)
            d += timedelta(days=1)
        # venda de balcão fechada no último dia: a rotina do dia já tinha rodado
        self.concluir_vendas(self.fim)


def montar_tabelas(sim: Simulador) -> dict[str, pd.DataFrame]:
    """Converte o estado da simulação nas tabelas do modelo, só com o que cabe no histórico.

    Ficam os carros vendidos dentro do histórico ou ainda em estoque (mesmo os que entraram no
    aquecimento) e tudo ligado a eles; leads e vendas de antes do histórico saem.
    """
    carros = [c for c in sim.carros if c.data_venda is None or c.data_venda >= sim.inicio]
    ids = {c.id_veiculo for c in carros}
    veiculos = pd.DataFrame(
        {
            "id_veiculo": c.id_veiculo,
            "placa": c.placa,
            "id_modelo": c.modelo.id_modelo,
            "descricao": c.modelo.descricao,
            "ano_fabricacao": c.ano_fabricacao,
            "ano_modelo": c.ano_modelo,
            "km": c.km,
            "cor": c.cor,
            "cambio": c.modelo.cambio,
            "combustivel": c.modelo.combustivel,
            "data_entrada": c.data_entrada,
            "origem": c.origem,
            "valor_compra": c.valor_compra,
            "valor_repasse_consignacao": c.valor_repasse,
            # só no gabarito (não vão para o CSV):
            "data_anuncio": c.data_anuncio if c.data_anuncio <= sim.fim else None,
            "data_venda": c.data_venda,
            "grupo_giro": c.grupo_giro,
            "fora_do_perfil": c.fora_do_perfil,
            "avaliacao_generosa": c.avaliacao_generosa,
        }
        for c in carros
    )

    vendas = pd.DataFrame(
        [v for v in sim.vendas if v["id_veiculo"] in ids and v["data_venda"] >= sim.inicio]
    )
    vendas = vendas.sort_values(["data_venda", "id_veiculo"], ignore_index=True)
    vendas["id_venda"] = [f"VD{i + 1:05d}" for i in range(len(vendas))]
    # a troca de uma venda só existe se o carro que entrou também ficou no histórico
    vendas.loc[~vendas.id_veiculo_troca.isin(ids), "id_veiculo_troca"] = None

    leads_venda = set(vendas.id_lead.dropna())
    leads = pd.DataFrame(sim.leads)
    leads = leads[
        (leads.data_hora_lead.dt.date >= sim.inicio) | leads.id_lead.isin(leads_venda)
    ].reset_index(drop=True)
    fichas = pd.DataFrame(sim.fichas)
    fichas = fichas[fichas.id_lead.isin(set(leads.id_lead))].reset_index(drop=True)

    # custos e anúncios marcados para depois do último dia ainda não aconteceram
    custos = pd.DataFrame(sim.custos)
    custos = custos[custos.id_veiculo.isin(ids) & (custos.data <= sim.fim)].reset_index(drop=True)
    precos = pd.DataFrame(sim.precos)
    precos = precos[precos.id_veiculo.isin(ids) & (precos.data_inicio <= sim.fim)]
    precos = precos.reset_index(drop=True)
    plano = pd.DataFrame([c.plano for c in carros if c.plano])

    meses = pd.date_range(primeiro_do_mes(sim.inicio), sim.fim, freq="MS").date
    investimento = pd.DataFrame(
        {
            "id_portal": p.id_portal,
            "mes": m,
            "valor": arredondar(sim.rng.uniform(*p.custo_mensal), 10)
            * 1.06 ** (m.year - DATA_FIM_PADRAO.year),  # os portais reajustam 6% ao ano
        }
        for m in meses
        for p in PORTAIS
    )
    investimento["valor"] = investimento.valor.round(2)

    meses_fipe = pd.date_range(
        primeiro_do_mes(min(c.data_entrada for c in carros)), sim.fim, freq="MS"
    ).date
    fipe = pd.DataFrame(
        {
            "id_modelo": m.id_modelo,
            "ano_modelo": ano,
            "mes_referencia": mes,
            "valor_fipe": sim.fipe(m, ano, mes),
        }
        for m in CATALOGO
        for ano in range(m.ano_min, m.ano_max + 1)
        for mes in meses_fipe
    )

    fake = Faker("pt_BR")
    fake.seed_instance(sim.seed)
    vendedores = pd.DataFrame(
        {
            "id_vendedor": v.id_vendedor,
            "nome": f"{fake.first_name()} {fake.last_name()}",
            "data_admissao": v.data_admissao,
            "pct_comissao": v.pct_comissao,
        }
        for v in PERFIS_VENDEDORES
    )
    portais = pd.DataFrame(
        {"id_portal": p.id_portal, "nome": p.nome, "tipo_cobranca": p.tipo_cobranca}
        for p in PORTAIS
    )
    modelos = pd.DataFrame(
        {
            "id_modelo": m.id_modelo,
            "marca": m.marca,
            "modelo": m.modelo,
            "motor": m.motor,
            "versao": m.versao,
            "categoria": m.categoria,
            "cambio": m.cambio,
            "combustivel": m.combustivel,
        }
        for m in CATALOGO
    )
    return {
        "modelos": modelos,
        "fipe": fipe,
        "veiculos": veiculos,
        "custos_preparacao": custos,
        "historico_precos": precos,
        "plano_estoque": plano,
        "vendedores": vendedores,
        "portais": portais,
        "investimento_portais": investimento,
        "leads": leads,
        "vendas": vendas,
        "fichas_financiamento": fichas,
    }


def simular_dados(seed: int = SEED_PADRAO, data_fim: date = DATA_FIM_PADRAO) -> DadosSimulados:
    """Cria os dados limpos da revenda."""
    sim = Simulador(seed=seed, fim=data_fim)
    sim.executar()
    return DadosSimulados(montar_tabelas(sim), sim.inicio, data_fim)


# --------------------------------------------------------------------------------------
# Sujeira do sistema da loja
# --------------------------------------------------------------------------------------


def formatar_data_suja(d: date | None, rng: np.random.Generator) -> str:
    """Mistura formatos de data como acontece em exportações de sistemas diferentes."""
    if d is None or pd.isna(d):
        return ""
    formato = rng.choice(
        ["%d/%m/%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%m-%Y"], p=[0.70, 0.18, 0.07, 0.05]
    )
    return d.strftime(formato)


def formatar_data_hora_suja(momento: datetime | None, rng: np.random.Generator) -> str:
    """'07/12/2026 14:35' na maioria; '2026-12-07 14:35:00' quando vem de outra tela."""
    if momento is None or pd.isna(momento):
        return ""
    formato = "%d/%m/%Y %H:%M" if rng.random() < 0.75 else "%Y-%m-%d %H:%M:%S"
    return momento.strftime(formato)


def formatar_decimal_br(valor: float) -> str:
    """1234.5 -> '1234,50' (decimal com vírgula, padrão de sistema brasileiro)."""
    return f"{valor:.2f}".replace(".", ",")


def formatar_moeda_br(valor: float) -> str:
    """1234.5 -> 'R$ 1.234,50'."""
    texto = f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


def formatar_valor_sujo(valor: float | None, rng: np.random.Generator) -> str:
    """Valor em R$ ora com símbolo e milhar ('R$ 1.234,50'), ora só com vírgula ('1234,50')."""
    if valor is None or pd.isna(valor):
        return ""
    return formatar_moeda_br(valor) if rng.random() < 0.6 else formatar_decimal_br(valor)


def sujar_placa(placa: str, rng: np.random.Generator) -> str:
    """Cada um digita a placa de um jeito: com traço, espaço ou em minúsculas."""
    formatos = [placa, f"{placa[:3]}-{placa[3:]}", f"{placa[:3]} {placa[3:]}", placa.lower()]
    pesos = [0.35, 0.40, 0.10, 0.15] if placa[4].isdigit() else [0.60, 0.15, 0.10, 0.15]
    return formatos[rng.choice(len(formatos), p=pesos)]


def estragar_placa(placa: str, rng: np.random.Generator, existentes: set[str]) -> str:
    """Placa em branco ou com um caractere trocado (não bate com nenhum carro)."""
    if rng.random() < 0.4:
        return ""
    while True:
        posicao = int(rng.integers(0, 7))
        trocas = "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if posicao < 3 else "0123456789"
        errada = placa[:posicao] + str(rng.choice(list(trocas))) + placa[posicao + 1 :]
        if errada not in existentes:
            return sujar_placa(errada, rng)


def variar_descricao(modelo: Modelo, rng: np.random.Generator) -> str:
    """Grafias diferentes do mesmo modelo: 'HB20 1.0 Comfort', 'Hb20 Comfort 1.0', 'HB20 1,0...'.

    Todas têm as mesmas palavras (ignorando maiúsculas, a marca e vírgula/ponto no motor): é o
    que permite à limpeza reconhecer o modelo.
    """
    partes = [modelo.modelo, modelo.motor, modelo.versao]
    if rng.random() < 0.30:
        partes = [modelo.modelo, modelo.versao, modelo.motor]
    if rng.random() < 0.15:
        partes = [modelo.marca, *partes]
    texto = " ".join(partes)
    sorteio = rng.random()
    if sorteio < 0.15:
        texto = texto.upper()
    elif sorteio < 0.30:
        texto = texto.title()
    elif sorteio < 0.38:
        texto = texto.lower()
    if rng.random() < 0.10:
        texto = texto.replace("1.", "1,").replace("2.", "2,")
    if rng.random() < 0.08:
        texto = texto.replace(" ", "  ", 1)
    return texto


def sujar_km(km: int, rng: np.random.Generator) -> str:
    """Km às vezes com um zero a mais ou um dígito a menos; com ou sem ponto de milhar."""
    sorteio = rng.random()
    if sorteio < 0.025:
        km *= 10
    elif sorteio < 0.035:
        km //= 10
    return f"{km:,}".replace(",", ".") if rng.random() < 0.4 else str(km)


def sujar_ano(fabricacao: int, modelo: int, rng: np.random.Generator) -> str:
    """'2019/2020' (fabricação/modelo); às vezes '19/20' ou só '2020' quando são iguais."""
    if fabricacao == modelo and rng.random() < 0.5:
        return str(modelo)
    if rng.random() < 0.12:
        return f"{fabricacao % 100:02d}/{modelo % 100:02d}"
    return f"{fabricacao}/{modelo}"


def sujar_texto(valor: str, rng: np.random.Generator, variantes: dict[str, list[str]]) -> str:
    """Troca o texto por uma das grafias alternativas (ou mantém)."""
    opcoes = [valor, *variantes.get(valor, [])]
    return opcoes[rng.integers(len(opcoes))] if rng.random() < 0.35 else valor


VARIANTES_ORIGEM = {
    ORIGEM_DIRETA: ["COMPRA", "compra direta"],
    ORIGEM_TROCA: ["Troca", "TROCA"],
    ORIGEM_LEILAO: ["Leilao", "LEILÃO"],
    ORIGEM_CONSIGNACAO: ["Consignado", "consignação"],
}
VARIANTES_PORTAL = {
    "Webmotors": ["WEBMOTORS", "webmotors", "Web Motors"],
    "OLX": ["Olx", "olx"],
    "iCarros": ["ICARROS", "icarros"],
    "Instagram": ["Insta", "INSTAGRAM", "instagram"],
}
VARIANTES_PAGAMENTO = {"À vista": ["A vista", "AVISTA"], "Financiado": ["Financiamento", "FINANC."]}


def aplicar_sujeira(dados: DadosSimulados, seed: int = SEED_PADRAO) -> dict[str, pd.DataFrame]:
    """Converte as tabelas limpas no formato 'sujo' que sai do sistema da loja."""
    rng = np.random.default_rng(seed + 1)
    t = dados.tabelas
    data = lambda s: [formatar_data_suja(v, rng) for v in s]  # noqa: E731
    valor = lambda s: [formatar_valor_sujo(v, rng) for v in s]  # noqa: E731

    v = t["veiculos"]
    veiculos = pd.DataFrame(
        {
            "codigo": v.id_veiculo,
            "placa": [sujar_placa(p, rng) for p in v.placa],
            "descricao": [variar_descricao(POR_ID[m], rng) for m in v.id_modelo],
            "ano": [
                sujar_ano(f, m, rng) for f, m in zip(v.ano_fabricacao, v.ano_modelo, strict=True)
            ],
            "km": [sujar_km(k, rng) for k in v.km],
            "cor": v.cor,
            "cambio": v.cambio,
            "combustivel": v.combustivel,
            "data_entrada": data(v.data_entrada),
            "origem": [sujar_texto(o, rng, VARIANTES_ORIGEM) for o in v.origem],
            "valor_compra": valor(v.valor_compra),
            "valor_repasse_consignacao": valor(v.valor_repasse_consignacao),
        }
    )

    c = t["custos_preparacao"]
    placas = set(v.placa)
    custos = pd.DataFrame(
        {
            "id_custo": c.id_custo,
            "placa": [
                estragar_placa(p, rng, placas) if sem else sujar_placa(p, rng)
                for p, sem in zip(c.placa, c.sem_vinculo, strict=True)
            ],
            "data": data(c.data),
            "tipo": [x.upper() if rng.random() < 0.2 else x for x in c.tipo],
            "fornecedor": c.fornecedor,
            "valor": valor(c.valor),
        }
    )

    h = t["historico_precos"]
    precos = pd.DataFrame(
        {
            "codigo_veiculo": h.id_veiculo,
            "data": data(h.data_inicio),
            "preco": valor(h.preco_anunciado),
        }
    )
    p = t["plano_estoque"]
    plano = pd.DataFrame(
        {
            "codigo_veiculo": p.id_veiculo,
            "banco": p.banco,
            "data_inicio": data(p.data_inicio),
            "data_quitacao": data(p.data_quitacao),
            "valor_financiado": valor(p.valor_financiado),
            "taxa_mensal": [f"{x * 100:.2f}%".replace(".", ",") for x in p.taxa_mensal],
        }
    )
    nomes_portais = dict(zip(t["portais"].id_portal, t["portais"].nome, strict=True))
    i = t["investimento_portais"]
    investimento = pd.DataFrame(
        {
            "portal": [nomes_portais[x] for x in i.id_portal],
            "mes": [m.strftime("%m/%Y") for m in i.mes],
            "valor": valor(i.valor),
        }
    )
    ld = t["leads"]
    leads = pd.DataFrame(
        {
            "id_lead": ld.id_lead,
            "data_hora": [formatar_data_hora_suja(x, rng) for x in ld.data_hora_lead],
            "portal": [sujar_texto(nomes_portais[x], rng, VARIANTES_PORTAL) for x in ld.id_portal],
            "codigo_veiculo": ld.id_veiculo,
            "id_vendedor": ld.id_vendedor,
            "data_hora_resposta": [
                formatar_data_hora_suja(x, rng) for x in ld.data_hora_primeira_resposta
            ],
            "etapa": ld.etapa_final,
            "data_visita": data(ld.data_visita),
            "data_proposta": data(ld.data_proposta),
            "valor_proposta": valor(ld.valor_proposta),
            "motivo_perda": ld.motivo_perda,
        }
    )
    vd = t["vendas"]
    vendas = pd.DataFrame(
        {
            "id_venda": vd.id_venda,
            "codigo_veiculo": vd.id_veiculo,
            "id_lead": vd.id_lead,
            "id_vendedor": vd.id_vendedor,
            "data_venda": data(vd.data_venda),
            "valor_venda": valor(vd.valor_venda),
            "forma_pagamento": [
                sujar_texto(x, rng, VARIANTES_PAGAMENTO) for x in vd.forma_pagamento
            ],
            "banco": vd.banco_financiamento,
            "valor_financiado": valor(vd.valor_financiado_cliente),
            "retorno_banco": valor(vd.retorno_banco),
            "codigo_veiculo_troca": vd.id_veiculo_troca,
            "valor_avaliacao_troca": valor(vd.valor_avaliacao_troca),
        }
    )
    f = t["fichas_financiamento"]
    fichas = pd.DataFrame(
        {
            "id_ficha": f.id_ficha,
            "id_lead": f.id_lead,
            "banco": f.banco,
            "data_envio": data(f.data_envio),
            "status": f.status,
            "valor_solicitado": valor(f.valor_solicitado),
        }
    )
    return {
        # tabelas de referência: vêm limpas (cadastros e tabela FIPE)
        "modelos": t["modelos"],
        "fipe": t["fipe"],
        "vendedores": t["vendedores"],
        "portais": t["portais"],
        # exportações do sistema da loja
        "veiculos": veiculos,
        "custos_preparacao": custos,
        "historico_precos": precos,
        "plano_estoque": plano,
        "investimento_portais": investimento,
        "leads": leads,
        "vendas": vendas,
        "fichas_financiamento": fichas,
    }


def salvar_csvs(tabelas: dict[str, pd.DataFrame], pasta: Path = PASTA_SAIDA) -> None:
    """Grava cada tabela como CSV com ';' (padrão de Excel no Brasil)."""
    pasta.mkdir(parents=True, exist_ok=True)
    for nome, df in tabelas.items():
        caminho = pasta / f"{nome}.csv"
        df.to_csv(caminho, sep=";", index=False, encoding="utf-8-sig", lineterminator="\r\n")
        print(f"  {caminho.name:<26} {len(df):>7} linhas")


def main() -> None:
    """Ponto de entrada da linha de comando."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # acentos corretos no terminal do Windows
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=SEED_PADRAO)
    parser.add_argument(
        "--data-fim",
        type=lambda t: date.today() if t == "hoje" else date.fromisoformat(t),
        default=DATA_FIM_PADRAO,
        help=f"último dia do histórico (aaaa-mm-dd ou 'hoje'); padrão: {DATA_FIM_PADRAO}",
    )
    args = parser.parse_args()
    dados = simular_dados(args.seed, args.data_fim)
    print(f"Período: {dados.data_inicio:%d/%m/%Y} a {dados.data_fim:%d/%m/%Y}")
    salvar_csvs(aplicar_sujeira(dados, args.seed))


if __name__ == "__main__":
    main()
