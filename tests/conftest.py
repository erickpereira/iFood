"""Dados e fixtures dos testes.

A despensa de exemplo fica em ``despensa_exemplo.py``, compartilhada com as avaliações de conversa.
"""

from pathlib import Path

import pytest

from cozinha.servico import Cozinha
from despensa_exemplo import DESPENSA, criar_planilha  # noqa: F401  (reexportados para os testes)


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
