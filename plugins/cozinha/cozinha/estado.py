"""Estado da consultoria, guardado em um arquivo JSON.

É a memória estruturada do agente: despensa já normalizada, compras, orçamento, receitas, o
perfil da cozinha e as correções de medida que a Dona Maria fez. Fica em disco para a conversa poder ser retomada em
outra sessão sem recarregar nem recalcular nada, e fica fora da janela de contexto do modelo,
que só recebe os números que pedir.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from .despensa import Item
from .numeros import texto
from .receitas import Receita
from .viabilidade import PerfilCozinha

VERSAO = 3  # 3: as compras deixaram de ser somadas à linha da planilha de cada item
ORCAMENTO_PADRAO = Decimal("80.00")  # orçamento para complementos informado no enunciado


@dataclass
class Compra:
    """Uma compra complementar, já debitada do orçamento."""

    id: str
    chave: str  # chave do item do estoque que ela abasteceu
    nome: str
    quantidade: Decimal  # na unidade base
    dimensao: str
    preco: Decimal
    receita_id: str = ""

    def como_dict(self) -> dict:
        return {
            "id": self.id,
            "chave": self.chave,
            "nome": self.nome,
            "quantidade": texto(self.quantidade),
            "dimensao": self.dimensao,
            "preco": texto(self.preco),
            "receita_id": self.receita_id,
        }

    @classmethod
    def de_dict(cls, dados: dict) -> Compra:
        return cls(
            id=dados["id"],
            chave=dados["chave"],
            nome=dados["nome"],
            quantidade=Decimal(dados["quantidade"]),
            dimensao=dados["dimensao"],
            preco=Decimal(dados["preco"]),
            receita_id=dados.get("receita_id", ""),
        )


@dataclass
class Estado:
    planilha: str = ""
    planilha_hash: str = ""  # SHA-256 do arquivo carregado, para reconhecer a mesma planilha
    itens: list[Item] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    orcamento: Decimal = ORCAMENTO_PADRAO
    compras: list[Compra] = field(default_factory=list)
    receitas: dict[str, Receita] = field(default_factory=dict)
    conversoes: dict[str, dict] = field(default_factory=dict)  # correções de medida, por chave de item
    cozinha: PerfilCozinha = field(default_factory=PerfilCozinha)  # o que a Dona Maria já respondeu
    proxima_compra: int = 1

    @property
    def comprometido(self) -> Decimal:
        return sum((compra.preco for compra in self.compras), Decimal(0))

    @property
    def saldo(self) -> Decimal:
        return self.orcamento - self.comprometido

    def como_dict(self) -> dict:
        return {
            "versao": VERSAO,
            "planilha": self.planilha,
            "planilha_hash": self.planilha_hash,
            "itens": [item.como_dict() for item in self.itens],
            "avisos": self.avisos,
            "orcamento": texto(self.orcamento),
            "compras": [compra.como_dict() for compra in self.compras],
            "receitas": {chave: receita.como_dict() for chave, receita in self.receitas.items()},
            "conversoes": self.conversoes,
            "cozinha": self.cozinha.como_dict(),
            "proxima_compra": self.proxima_compra,
        }

    @classmethod
    def de_dict(cls, dados: dict) -> Estado:
        estado = cls._ler(dados)
        if int(dados.get("versao", 1)) < 3:
            estado._separar_compras_da_planilha()
        return estado

    def _separar_compras_da_planilha(self) -> None:
        """Converte um estado antigo, em que cada compra era somada à linha da planilha do item.

        Com as duas coisas juntas, o custo médio ponderava pela quantidade comprada na planilha,
        e não pelo que restava dela na despensa.
        """
        por_chave = {item.chave: item for item in self.itens}
        for compra in self.compras:
            item = por_chave.get(compra.chave)
            if item is None:
                continue
            item.complemento += compra.quantidade
            item.pago_no_complemento += compra.preco
            item.comprado -= compra.quantidade
            item.preco_pago = (item.preco_pago or Decimal(0)) - compra.preco
            if item.comprado <= 0:
                item.comprado, item.preco_pago = Decimal(0), None

    @classmethod
    def _ler(cls, dados: dict) -> Estado:
        return cls(
            planilha=dados.get("planilha", ""),
            planilha_hash=dados.get("planilha_hash", ""),
            itens=[Item.de_dict(item) for item in dados.get("itens", [])],
            avisos=list(dados.get("avisos", [])),
            orcamento=Decimal(dados.get("orcamento", texto(ORCAMENTO_PADRAO))),
            compras=[Compra.de_dict(compra) for compra in dados.get("compras", [])],
            receitas={chave: Receita.de_dict(receita) for chave, receita in dados.get("receitas", {}).items()},
            conversoes=dict(dados.get("conversoes", {})),
            cozinha=PerfilCozinha.de_dict(dados.get("cozinha", {})),
            proxima_compra=int(dados.get("proxima_compra", 1)),
        )


def carregar(arquivo: Path) -> Estado:
    """Lê o estado do disco. Arquivo ausente ou ilegível resulta em estado novo, não em erro:
    recarregar a planilha reconstrói tudo, e travar o servidor por causa disso seria pior."""
    try:
        return Estado.de_dict(json.loads(arquivo.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError):
        return Estado()


def salvar(estado: Estado, arquivo: Path) -> None:
    """Grava de forma atômica: escreve em um temporário e troca, para nunca deixar JSON pela metade."""
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    descritor, temporario = tempfile.mkstemp(dir=arquivo.parent, prefix=".estado-", suffix=".tmp")
    try:
        with os.fdopen(descritor, "w", encoding="utf-8") as saida:
            json.dump(estado.como_dict(), saida, ensure_ascii=False, indent=2)
        os.replace(temporario, arquivo)
    except BaseException:
        Path(temporario).unlink(missing_ok=True)
        raise
