"""Dados e fixtures dos testes.

A despensa abaixo reproduz a planilha ``despensa_dona_maria.xlsx`` do desafio (37 ingredientes).
Os testes montam um arquivo .xlsx a partir dela, para não depender de um arquivo externo.
"""

from pathlib import Path

import pytest
from openpyxl import Workbook

from cozinha.servico import Cozinha

# (ingrediente, quantidade, unidade, preço total pago). Na planilha original o estoque é igual
# à quantidade comprada em todas as linhas.
DESPENSA = [
    ("Arroz branco tipo 1", 5, "kg", 24.9),
    ("Feijão carioquinha", 3, "kg", 27),
    ("Feijão preto", 1, "kg", 9.6),
    ("Peito de frango", 2, "kg", 28),
    ("Carne moída (patinho)", 1.5, "kg", 42),
    ("Carne de panela (acém)", 1, "kg", 23.2),
    ("Miolo de alcatra", 0.8, "kg", 34),
    ("Bacon", 0.5, "kg", 11.95),
    ("Ovos", 30, "un", 24),
    ("Farinha de trigo", 2, "kg", 10.3),
    ("Farinha de mandioca", 1, "kg", 8.6),
    ("Macarrão espaguete", 1, "kg", 13.99),
    ("Polenta (fubá)", 1, "kg", 10),
    ("Batata", 3, "kg", 18),
    ("Queijo mussarela", 0.5, "kg", 20),
    ("Queijo parmesão ralado", 0.2, "kg", 8.58),
    ("Tomate", 2, "kg", 16),
    ("Cebola", 1, "kg", 4),
    ("Alho", 0.3, "kg", 6),
    ("Óleo de soja", 1, "L", 9),
    ("Manteiga", 0.5, "kg", 20),
    ("Sal", 1, "kg", 1.85),
    ("Açúcar", 1, "kg", 4.28),
    ("Leite integral", 2, "L", 10),
    ("Couve", 0.5, "kg", 6),
    ("Salsinha (cheiro-verde)", 0.1, "kg", 2.1),
    ("Caldo de carne (tempero)", 0.2, "kg", 1.42),
    ("Açafrão em pó (cúrcuma)", 0.2, "kg", 2.16),
    ("Alcaparras", 1, "balde 2kg", 82),
    ("Amêndoa fatiada", 0.3, "kg", 18),
    ("Chantilly", 1, "un 500g", 23.67),
    ("Leite ninho em pó", 1, "un 400g", 15.18),
    ("Cobertura de chocolate", 1, "un", 79.90000000000001),  # ruído de ponto flutuante do original
    ("Azeite de oliva extra virgem", 1, "un 500ml", 30.99),
    ("Aceto balsâmico", 1, "un 500ml", 12.99),
    ("Canela em pó", 0.1, "kg", 1.83),
    ("Adoçante líquido", 1, "un 100ml", 1.9),
]


def criar_planilha(caminho: Path, despensa=None, precos=None) -> Path:
    """Grava um .xlsx no formato do desafio. ``despensa``: (nome, qtd, unidade); ``precos``:
    (nome, qtd, unidade, preço). Sem argumentos, usa a despensa completa."""
    if despensa is None:
        despensa = [(nome, qtd, unidade) for nome, qtd, unidade, _ in DESPENSA]
    if precos is None:
        precos = DESPENSA
    arquivo = Workbook()
    aba = arquivo.active
    aba.title = "Despensa"
    aba.append(["Ingrediente", "Quantidade em estoque", "Unidade"])
    for linha in despensa:
        aba.append(list(linha))
    aba = arquivo.create_sheet("Precos")
    aba.append(["Ingrediente", "Quantidade comprada", "Unidade", "Preço total pago (R$)"])
    for linha in precos:
        aba.append(list(linha))
    arquivo.save(caminho)
    return caminho


@pytest.fixture
def planilha(tmp_path) -> Path:
    return criar_planilha(tmp_path / "despensa.xlsx")


@pytest.fixture
def cozinha(tmp_path, planilha) -> Cozinha:
    """Serviço com a despensa completa já carregada e nada perguntado sobre a cozinha."""
    servico = Cozinha(tmp_path / "dados")
    servico.carregar_despensa(str(planilha))
    return servico


# O conjunto básico de respostas que qualquer prato exige, todas favoráveis.
COZINHA_BASICA = {
    "bocas_do_fogao": 4,
    "tempo_maximo_por_preparo_min": 120,
    "condicoes": [
        {"nome": "gás", "sim": True},
        {"nome": "energia elétrica", "sim": True},
        {"nome": "espaço na geladeira", "sim": True},
    ],
}

# Exigências de uma receita simples de fogão.
REQUISITOS_SIMPLES = {"equipamentos": ["panela"], "tecnicas": [], "tempo_preparo_min": 40, "bocas_necessarias": 1}

PRATO_BASE = [{"ingrediente": "Sal", "quantidade": 1, "unidade": "g"}]


def equipar(servico: Cozinha, **outras_respostas) -> None:
    """Responde o básico e confirma a panela, como a Dona Maria faria."""
    servico.perfil_da_cozinha(**{**COZINHA_BASICA, "equipamentos": [{"nome": "panela", "sim": True}], **outras_respostas})


def liberar(servico: Cozinha, nome: str, rendimento: int, ingredientes: list, **requisitos) -> str:
    """Registra a receita e a opinião favorável: a partir daqui já se pode comprar para ela."""
    analise = servico.registrar_receita(nome, rendimento, ingredientes, **(requisitos or REQUISITOS_SIMPLES))
    servico.registrar_opiniao(analise["receita_id"], True)
    return analise["receita_id"]


def aceitar(servico: Cozinha, nome: str, rendimento: int, ingredientes: list, **requisitos) -> str:
    """Leva a receita até a aceitação. Falha se faltar ingrediente."""
    receita_id = liberar(servico, nome, rendimento, ingredientes, **requisitos)
    servico.aceitar_prato(receita_id)
    return receita_id


@pytest.fixture
def equipada(cozinha) -> Cozinha:
    """Despensa carregada e cozinha com o básico respondido."""
    equipar(cozinha)
    return cozinha


ARROZ_DOCE = [
    {"ingrediente": "Arroz branco tipo 1", "quantidade": 1, "unidade": "xícara"},
    {"ingrediente": "Leite integral", "quantidade": 1, "unidade": "L"},
    {"ingrediente": "Açúcar", "quantidade": 1, "unidade": "xícara"},
    {"ingrediente": "Canela em pó", "quantidade": 1, "unidade": "colher de chá"},
    {"ingrediente": "Sal", "quantidade": 0, "unidade": "a gosto"},
]
