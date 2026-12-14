"""Erros de domínio.

Quem lê estes erros é o agente, no meio de uma conversa. Por isso cada um carrega, além da
mensagem, o que fazer em seguida (``como_resolver``): em geral, qual pergunta fazer à Dona Maria
ou qual ferramenta chamar.
"""

from __future__ import annotations


class ErroCozinha(Exception):
    def __init__(self, mensagem: str, como_resolver: str = "", **detalhes):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.como_resolver = como_resolver
        self.detalhes = detalhes

    def como_dict(self) -> dict:
        saida: dict = {"ok": False, "erro": type(self).__name__, "mensagem": self.mensagem}
        if self.como_resolver:
            saida["como_resolver"] = self.como_resolver
        saida.update(self.detalhes)
        return saida


class EntradaInvalida(ErroCozinha):
    """Um argumento não faz sentido (número negativo, margem impossível, texto vazio)."""


class PlanilhaInvalida(ErroCozinha):
    """O arquivo não existe, não é um xlsx ou não tem as abas e colunas esperadas."""


class DespensaNaoCarregada(ErroCozinha):
    """Uma operação precisa da despensa e a planilha ainda não foi carregada."""


class IngredienteNaoEncontrado(ErroCozinha):
    """O nome não corresponde a nenhum item da despensa nem das compras."""


class IngredienteAmbiguo(ErroCozinha):
    """O nome corresponde a mais de um item (por exemplo "feijão" com dois feijões na despensa)."""


class UnidadeDesconhecida(ErroCozinha):
    """A unidade de medida não é reconhecida."""


class ConversaoIndisponivel(ErroCozinha):
    """Falta um dado para converter a medida da receita na unidade do estoque."""


class OrcamentoInsuficiente(ErroCozinha):
    """A compra não cabe no saldo do orçamento para complementos."""


class ReceitaNaoEncontrada(ErroCozinha):
    """O identificador não corresponde a nenhuma receita registrada."""


class CompraNaoEncontrada(ErroCozinha):
    """O identificador não corresponde a nenhuma compra registrada."""


class CmvIncompleto(ErroCozinha):
    """Algum ingrediente da receita ainda não tem quantidade ou custo definidos."""


class PratoNaoLiberado(ErroCozinha):
    """Uma trava do fluxo: falta opinião, viabilidade ou ingrediente para a operação pedida."""
