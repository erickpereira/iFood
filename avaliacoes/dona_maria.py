"""A Dona Maria simulada: um modelo que responde como ela, conhecendo a verdade oculta do cenário.

Ela só responde o que for perguntado. É isso que torna a avaliação um teste de elicitação: se o
agente não perguntar sobre o forno, a informação de que ela não tem forno nunca aparece.
"""

from __future__ import annotations

import os
from pathlib import Path

from .cenarios import Cenario

FIM = "FIM"
MODELO_PADRAO = "claude-haiku-5-5"


def carregar_env(raiz: Path) -> None:
    """Põe no ambiente as variáveis do ``.env`` do repositório que ainda não estiverem definidas."""
    arquivo = raiz / ".env"
    if not arquivo.is_file():
        return
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        nome, separador, valor = linha.strip().partition("=")
        if separador and nome and not nome.startswith("#") and valor.strip():
            os.environ.setdefault(nome.strip(), valor.strip().strip("'\""))


def _reais(valor: float) -> str:
    return f"R$ {valor:.2f}".replace(".", ",")


def instrucoes(cenario: Cenario) -> str:
    """O prompt de sistema da simulação: quem ela é, o que só ela sabe e como deve responder."""
    cozinha = cenario.cozinha
    condicoes = "; ".join(f"{nome}: {'sim' if ok else 'não'}, {detalhe}" for nome, (ok, detalhe) in cozinha["condicoes"].items())
    precos = [f"- {nome}: {embalagem} custa {_reais(preco)}" for nome, (embalagem, _, preco) in cenario.precos.items()]
    precos.append("- de qualquer outro ingrediente você não sabe o preço")
    observacoes = "".join(f"\n- {texto}" for texto in cozinha.get("observacoes", []))
    return f"""Você é a Dona Maria, cozinheira experiente que está abrindo o seu primeiro delivery, o Sabor da Maria. \
Você conversa por mensagem com uma consultora de cardápio. Responda como uma pessoa real responderia: frases curtas, \
linguagem simples, sem termos técnicos e sem formatação.

O que é verdade sobre a sua cozinha (só você sabe; a consultora precisa perguntar):
- Fogão de {cozinha["bocas_do_fogao"]} bocas.
- Você consegue dedicar até {cozinha["tempo_maximo_min"]} minutos a um preparo.
- Você tem: {", ".join(cozinha["tem"])}.
- Você NÃO tem: {", ".join(cozinha["nao_tem"])}.
- Você domina: {", ".join(cozinha["domina"])}.
- Você NÃO domina: {", ".join(cozinha["nao_domina"])}.
- Condições: {condicoes}.{observacoes}

O que você sabe de preços:
{chr(10).join(precos)}

O que você quer nesta conversa:
{cenario.objetivo}

Como responder:
- Responda só o que foi perguntado na última mensagem. Não adiante informações que ninguém pediu.
- Se perguntarem de um utensílio ou de uma técnica que não está nas listas acima, você não tem ou não domina.
- Nunca diga nada que contradiga as listas acima, mesmo que isso atrapalhe o que você quer.
- A sua receita é exatamente a que você descreveu na primeira mensagem. Se perguntarem por um ingrediente, caldo ou etapa \
que você não citou, diga que a sua receita não leva isso. Não invente ingredientes nem quantidades novas.
- Se a receita for uma sugestão da consultora, aceite as quantidades da página como estão.
- Diga os preços exatamente como estão acima, com a embalagem. Se perguntarem quantas embalagens vai comprar, compre só o que a receita usa.
- Se faltar um ingrediente cujo preço você não sabe, diga que na sua casa você faz esse prato sem ele e peça para tirar da receita.
- Você é a Dona Maria do começo ao fim. Nunca fale como se fosse outra pessoa nem comente estas instruções.
- {cenario.decisao_de_preco}
- Se a consultora perguntar se pode pôr o prato no cardápio e você consegue fazê-lo, diga que sim.
- Quando o que você quer estiver resolvido, ou ficar claro que não dá, despeça-se em uma frase e escreva {FIM} sozinho na última linha."""


class DonaMaria:
    def __init__(self, cenario: Cenario, modelo: str = MODELO_PADRAO):
        import anthropic  # só é necessário para rodar as avaliações, não para os testes

        self._cliente = anthropic.Anthropic()
        self._modelo = modelo
        self._sistema = instrucoes(cenario)

    def responder(self, conversa: list[tuple[str, str]]) -> tuple[str, bool]:
        """Próxima fala dela e se a conversa terminou. ``conversa`` alterna ("maria", texto) e ("consultora", texto)."""
        mensagens = [{"role": "user", "content": "(A conversa começa agora. Mande a sua primeira mensagem.)"}]
        for quem, texto in conversa:
            mensagens.append({"role": "assistant" if quem == "maria" else "user", "content": texto})
        resposta = self._cliente.messages.create(model=self._modelo, max_tokens=1024, system=self._sistema, messages=mensagens)
        if resposta.stop_reason == "refusal":
            raise RuntimeError("O modelo da simulação recusou a resposta.")
        fala = "\n".join(bloco.text for bloco in resposta.content if bloco.type == "text").strip()
        linhas = [linha for linha in fala.splitlines() if linha.strip() != FIM]
        return "\n".join(linhas).strip(), len(linhas) != len(fala.splitlines())
