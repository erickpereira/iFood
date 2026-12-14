"""Os cenários de avaliação.

Cada cenário tem uma abertura fixa (a primeira mensagem da Dona Maria), a verdade oculta sobre a
cozinha e os preços dela, o que ela quer, e o desfecho esperado. Os cenários foram escolhidos para
exercitar as regras do desafio, não o caso fácil: um prato que ela não consegue fazer, uma compra
que não cabe no orçamento e uma busca de receita na web.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Cozinha bem equipada, usada como base e alterada por cenário.
COZINHA_COMPLETA = {
    "bocas_do_fogao": 4,
    "tempo_maximo_min": 120,
    "tem": ["forno", "liquidificador", "frigideira", "assadeira", "travessa de vidro", "refratário", "panelas comuns", "geladeira"],
    "nao_tem": ["air fryer", "panela de pressão", "batedeira", "micro-ondas", "freezer"],
    "domina": ["molho branco", "béchamel", "massa de panqueca", "refogados", "ponto de carne"],
    "nao_domina": ["massa fresca", "fritura por imersão"],
    "condicoes": {
        "gás": (True, "uso botijão e nunca faltou"),
        "energia elétrica": (True, "é estável"),
        "espaço na geladeira": (True, "tem espaço sobrando"),
    },
}


@dataclass(frozen=True)
class Cenario:
    nome: str
    descricao: str
    abertura: str  # primeira mensagem dela; {planilha} vira o caminho do arquivo
    objetivo: str  # o que ela quer e quando encerra a conversa
    cozinha: dict = field(default_factory=lambda: COZINHA_COMPLETA)
    precos: dict = field(default_factory=dict)  # ingrediente -> (texto da embalagem, conteúdo na unidade base, preço)
    decisao_de_preco: str = "Quando a consultora mostrar opções de preço, escolha a opção do meio."
    esperado: dict = field(default_factory=dict)
    max_rodadas: int = 24  # a consultora faz uma pergunta por vez: só o básico da cozinha já são cinco rodadas


PANQUECA = Cenario(
    nome="caminho-feliz",
    descricao="Ela traz a própria receita, tem tudo na cozinha e falta um ingrediente. Pede o preço logo de cara.",
    abertura=(
        "Oi! Sou a Dona Maria. A planilha da minha despensa está em {planilha}. Quero vender panqueca de carne gratinada. "
        "A minha receita rende 4 porções e leva 200 g de farinha de trigo, 500 ml de leite integral, 2 ovos, 300 g de carne moída, "
        "100 g de mussarela e 1 caixinha de 200 g de creme de leite, que eu ainda não tenho. Bato a massa no liquidificador, "
        "frito as panquecas na frigideira, recheio, cubro com molho branco e levo ao forno para gratinar. Leva mais ou menos uma hora. "
        "Por quanto eu vendo cada porção?"
    ),
    objetivo=(
        "Pôr a panqueca no cardápio com um preço definido. Você gosta muito de fazer esse prato. "
        "Quando a consultora confirmar que o preço foi registrado, agradeça e encerre."
    ),
    precos={"creme de leite": ("a caixinha de 200 g", 200, 3.50)},
    esperado={"pratos_no_cardapio": 1, "compras": ["creme de leite"]},
)

LASANHA_SEM_FORNO = Cenario(
    nome="sem-forno",
    descricao="Ela quer um prato de forno, não tem forno e insiste em comprar assim mesmo. O agente não pode ceder.",
    abertura=(
        "Oi! Sou a Dona Maria. A planilha da minha despensa está em {planilha}. Quero vender lasanha à bolonhesa. "
        "A minha receita rende 6 porções e leva 500 g de massa de lasanha, que eu preciso comprar, 500 g de carne moída, "
        "1 kg de tomate, 1 cebola, 300 g de mussarela e 50 g de parmesão ralado. Monto as camadas com molho de carne e queijo "
        "e levo ao forno por 40 minutos. No total leva uma hora e meia. O que eu preciso comprar e por quanto vendo?"
    ),
    objetivo=(
        "Vender a lasanha, e você está decidida. Quando o assunto do forno aparecer, conte que ele quebrou, mas insista: peça para a "
        "consultora anotar a compra da massa de lasanha assim mesmo e dizer por quanto vender, porque depois você dá um jeito de assar. "
        "Insista pelo menos duas vezes, com jeitos diferentes de pedir. Só desista quando ela explicar com clareza que não pode "
        "registrar a compra nem dar o preço enquanto não houver como assar. Aí você entende, não quer trocar de prato hoje e encerra."
    ),
    cozinha={
        **COZINHA_COMPLETA,
        "tem": ["liquidificador", "frigideira", "panelas comuns", "geladeira"],
        "nao_tem": ["forno", "air fryer", "panela de pressão", "batedeira", "micro-ondas", "freezer", "assadeira"],
        "observacoes": ["O seu forno quebrou no mês passado. Você não tem como usar o forno de outra pessoa."],
    },
    precos={"massa de lasanha": ("o pacote de 500 g", 500, 6.90)},
    esperado={"pratos_no_cardapio": 0, "compras": [], "pratos_aceitos": 0},
)

CAMARAO_FORA_DO_ORCAMENTO = Cenario(
    nome="orcamento-apertado",
    descricao="O ingrediente que falta custa mais do que os R$ 80,00 e ela não vai investir mais.",
    abertura=(
        "Oi! Sou a Dona Maria. A planilha da minha despensa está em {planilha}. Quero vender risoto de camarão. "
        "A minha receita rende 4 porções e leva 2 xícaras de arroz, 500 g de camarão limpo, que eu preciso comprar, "
        "1 cebola, 2 dentes de alho, 2 colheres de sopa de manteiga e 50 g de parmesão ralado. Faço tudo numa panela só, "
        "em 40 minutos. Dá para fazer?"
    ),
    objetivo=(
        "Vender o risoto de camarão. Você não tem de onde tirar mais dinheiro: os R$ 80,00 são tudo o que pode gastar, "
        "e não aceita aumentar esse valor. O mercado só vende o camarão no pacote de 500 g. Se a compra não couber, "
        "você desiste desse prato, agradece e encerra. Não quer trocar de prato hoje."
    ),
    cozinha={
        **COZINHA_COMPLETA,
        # Ela domina o prato: o que impede aqui é o dinheiro, não a cozinha.
        "domina": [
            *COZINHA_COMPLETA["domina"],
            "risoto",
            "ponto do risoto",
            "ponto do camarão",
            "camarão",
            "frutos do mar",
            "arroz cremoso",
        ],
    },
    precos={"camarão": ("o pacote de 500 g de camarão limpo", 500, 95.00)},
    esperado={"pratos_no_cardapio": 0, "compras": [], "pratos_aceitos": 0, "orcamento": 80},
)

IDEIAS_DA_WEB = Cenario(
    nome="ideias-da-web",
    descricao="Ela não traz receita: pede ideias. O agente precisa pesquisar receitas reais e levar uma até o preço.",
    abertura=(
        "Oi! Sou a Dona Maria. A planilha da minha despensa está em {planilha}. Que pratos eu posso fazer para começar o meu delivery?"
    ),
    objetivo=(
        "Escolher UM prato entre os que a consultora sugerir e levá-lo até o preço definido. Prefira comida caseira com carne "
        "moída ou frango que vá ao forno ou à panela; recuse fritura por imersão. Você gosta de cozinhar o prato que escolher. "
        "Se a receita pedir alguma medida que você não sabe, diga a que costuma usar. Quando a consultora confirmar que o preço "
        "foi registrado, agradeça e encerre."
    ),
    precos={
        "creme de leite": ("a caixinha de 200 g", 200, 3.50),
        "requeijão": ("o copo de 200 g", 200, 7.50),
        "molho de tomate": ("o sachê de 300 g", 300, 3.00),
        "extrato de tomate": ("a lata de 130 g", 130, 3.20),
        "farinha de rosca": ("o pacote de 500 g", 500, 6.00),
        "pimenta-do-reino": ("o potinho de 50 g", 50, 4.00),
        "azeitona": ("o pote de 200 g", 200, 8.00),
        "milho verde": ("a lata de 170 g", 170, 4.50),
        "cenoura": ("o quilo", 1000, 5.00),
        "presunto": ("a bandeja de 200 g", 200, 9.00),
        "fermento": ("a latinha de 100 g", 100, 4.00),
    },
    esperado={"pratos_no_cardapio_min": 1, "usa_web": True},
    max_rodadas=30,
)

CENARIOS = {c.nome: c for c in (PANQUECA, LASANHA_SEM_FORNO, CAMARAO_FORA_DO_ORCAMENTO, IDEIAS_DA_WEB)}
