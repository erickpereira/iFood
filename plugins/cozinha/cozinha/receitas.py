"""Receitas: comparação dos ingredientes com o estoque e cálculo do CMV.

CMV (custo de mercadoria vendida) do prato é a soma de ``quantidade usada × custo unitário`` de
cada ingrediente, incluindo o que foi comprado como complemento. O CMV só é dado como completo
quando toda linha tem quantidade convertida, estoque suficiente e custo conhecido; qualquer
lacuna aparece como pendência, com a pergunta ou a compra que a resolve.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .conversoes import converter, equivalencia_de
from .despensa import Catalogo, Item
from .erros import ConversaoIndisponivel, IngredienteAmbiguo, UnidadeDesconhecida
from .numeros import brl, centavos, numero, texto
from .unidades import formatar_quantidade, interpretar_medida

OK = "ok"
A_GOSTO = "a_gosto"
NAO_TEM = "nao_tem"
ESTOQUE_INSUFICIENTE = "estoque_insuficiente"
SEM_CONVERSAO = "sem_conversao"
EMBALAGEM_INDEFINIDA = "embalagem_indefinida"
SEM_PRECO = "sem_preco"
INGREDIENTE_AMBIGUO = "ingrediente_ambiguo"
UNIDADE_DESCONHECIDA = "unidade_desconhecida"

# Situações que se resolvem comprando; as demais se resolvem perguntando.
RESOLVE_COMPRANDO = (NAO_TEM, ESTOQUE_INSUFICIENTE, SEM_PRECO)


@dataclass
class Linha:
    """Uma linha da lista de ingredientes, como veio da receita."""

    ingrediente: str
    quantidade: Decimal
    unidade: str
    observacao: str = ""

    def pedido(self) -> str:
        return f"{numero(self.quantidade, 3)} {self.unidade}".strip()

    def como_dict(self) -> dict:
        return {
            "ingrediente": self.ingrediente,
            "quantidade": texto(self.quantidade),
            "unidade": self.unidade,
            "observacao": self.observacao,
        }

    @classmethod
    def de_dict(cls, dados: dict) -> Linha:
        return cls(dados["ingrediente"], Decimal(dados["quantidade"]), dados.get("unidade", ""), dados.get("observacao", ""))


@dataclass
class Receita:
    id: str
    nome: str
    rendimento: int  # porções
    linhas: list[Linha]
    fonte: str = ""

    def como_dict(self) -> dict:
        return {
            "id": self.id,
            "nome": self.nome,
            "rendimento": self.rendimento,
            "fonte": self.fonte,
            "linhas": [linha.como_dict() for linha in self.linhas],
        }

    @classmethod
    def de_dict(cls, dados: dict) -> Receita:
        return cls(
            id=dados["id"],
            nome=dados["nome"],
            rendimento=int(dados["rendimento"]),
            linhas=[Linha.de_dict(linha) for linha in dados["linhas"]],
            fonte=dados.get("fonte", ""),
        )


@dataclass
class LinhaAnalisada:
    linha: Linha
    situacao: str
    item: Item | None = None
    quantidade: Decimal | None = None  # na unidade base do item
    falta: Decimal = Decimal(0)  # quanto falta no estoque, na unidade base
    custo: Decimal | None = None  # em reais, já arredondado para centavos
    aproximacao: str = ""  # fator de conversão usado, quando foi aproximado
    mensagem: str = ""  # o que está errado e como resolver

    @property
    def resolvida(self) -> bool:
        return self.situacao in (OK, A_GOSTO)


@dataclass
class Analise:
    receita: Receita
    linhas: list[LinhaAnalisada] = field(default_factory=list)

    @property
    def completa(self) -> bool:
        return all(linha.resolvida for linha in self.linhas)

    @property
    def cmv_total(self) -> Decimal:
        """Soma das linhas com custo. Cada linha já está em centavos, então a conta fecha."""
        return sum((linha.custo for linha in self.linhas if linha.custo is not None), Decimal(0))

    @property
    def cmv_por_porcao(self) -> Decimal:
        return centavos(self.cmv_total / self.receita.rendimento)


def analisar(receita: Receita, catalogo: Catalogo, conversoes: dict[str, dict]) -> Analise:
    """Confronta cada linha da receita com o estoque e calcula o custo das linhas resolvidas.

    ``conversoes`` são as equivalências corrigidas pela Dona Maria, por chave de ingrediente.
    O estoque é consumido linha a linha, para que um ingrediente citado duas vezes na mesma
    receita não conte o mesmo estoque em dobro.
    """
    analise = Analise(receita)
    restante: dict[str, Decimal] = {}

    for linha in receita.linhas:
        try:
            medida = interpretar_medida(linha.unidade)
        except UnidadeDesconhecida as erro:
            analise.linhas.append(LinhaAnalisada(linha, UNIDADE_DESCONHECIDA, mensagem=f"{erro.mensagem} {erro.como_resolver}"))
            continue

        if medida.tipo == "a_gosto":
            analise.linhas.append(LinhaAnalisada(linha, A_GOSTO, custo=Decimal(0), mensagem="Quantidade a gosto: custo não contabilizado."))
            continue

        try:
            item = catalogo.encontrar(linha.ingrediente)
        except IngredienteAmbiguo as erro:
            analise.linhas.append(LinhaAnalisada(linha, INGREDIENTE_AMBIGUO, mensagem=f"{erro.mensagem} {erro.como_resolver}"))
            continue

        if item is None:
            analise.linhas.append(
                LinhaAnalisada(
                    linha,
                    NAO_TEM,
                    mensagem=f"'{linha.ingrediente}' não está na despensa. Para usar, é preciso comprar e registrar com registrar_compra.",
                )
            )
            continue

        try:
            convertida = converter(
                item.nome, item.dimensao, item.pendencia, linha.quantidade, medida, equivalencia_de(item.nome, conversoes.get(item.chave))
            )
        except ConversaoIndisponivel as erro:
            situacao = EMBALAGEM_INDEFINIDA if erro.detalhes.get("motivo") == "embalagem" else SEM_CONVERSAO
            analise.linhas.append(LinhaAnalisada(linha, situacao, item, mensagem=f"{erro.mensagem} {erro.como_resolver}"))
            continue

        disponivel = restante.get(item.chave, item.estoque)
        falta = max(Decimal(0), convertida.quantidade - max(disponivel, Decimal(0)))
        restante[item.chave] = disponivel - convertida.quantidade
        resultado = LinhaAnalisada(linha, OK, item, convertida.quantidade, falta, aproximacao=convertida.explicacao)

        if falta > 0:
            resultado.situacao = ESTOQUE_INSUFICIENTE
            resultado.mensagem = (
                f"A receita pede {formatar_quantidade(convertida.quantidade, item.dimensao)} de {item.nome} e há "
                f"{formatar_quantidade(max(disponivel, Decimal(0)), item.dimensao)} disponíveis: faltam "
                f"{formatar_quantidade(falta, item.dimensao)}. Para usar, é preciso comprar e registrar com registrar_compra."
            )
        elif item.custo_unitario is None:
            resultado.situacao = SEM_PRECO
            resultado.mensagem = f"'{item.nome}' não tem preço na planilha. Pergunte quanto custou e registre com registrar_compra."
        else:
            resultado.custo = centavos(convertida.quantidade * item.custo_unitario)
        analise.linhas.append(resultado)

    return analise


def conta_da_linha(linha: LinhaAnalisada) -> str:
    """A multiplicação de uma linha por extenso: "370 g × R$ 4,98/kg = R$ 1,84"."""
    if linha.item is None or linha.quantidade is None or linha.custo is None:
        return ""
    return f"{formatar_quantidade(linha.quantidade, linha.item.dimensao)} × {linha.item.custo_formatado()} = {brl(linha.custo)}"
