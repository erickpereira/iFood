"""Perfil da cozinha da Dona Maria e viabilidade de cada receita.

A regra do desafio: ela não pode comprar ingrediente e descobrir depois que não consegue cozinhar.
Para isso, cada exigência de uma receita é confrontada com o que a Dona Maria respondeu, e o
resultado tem três estados, não dois:

- ``atendido``: ela disse que tem o utensílio, domina a técnica ou tem a condição;
- ``impedimento``: ela disse que não;
- ``desconhecido``: ninguém perguntou ainda.

É o terceiro estado que sustenta a elicitação. Uma receita só é viável quando não resta nada
desconhecido, então a falta de uma resposta nunca conta como "sim": ela vira uma pergunta a fazer.
Além das exigências de cada receita, existe um conjunto básico de respostas (fogão, tempo, gás,
energia e geladeira) que precisa estar preenchido para qualquer prato.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .unidades import normalizar

EQUIPAMENTO, TECNICA, CONDICAO = "equipamento", "tecnica", "condicao"

ATENDIDO, IMPEDIMENTO, DESCONHECIDO = "atendido", "impedimento", "desconhecido"

VIAVEL = "viavel"
INVIAVEL = "inviavel"
FALTA_PERGUNTAR = "falta_perguntar"
REQUISITOS_NAO_INFORMADOS = "requisitos_nao_informados"

_VAZIAS = frozenset(
    {"de", "da", "do", "das", "dos", "em", "e", "a", "o", "com", "na", "no", "nas", "nos", "para", "por", "ao", "um", "uma"}
)

# Nomes diferentes para a mesma coisa, já na forma de chave. Sem isso, "airfryer" registrado no
# perfil não atenderia a uma receita que pede "air fryer", e a pergunta seria feita de novo.
_SINONIMOS = {
    EQUIPAMENTO: {
        "airfryer": "air fryer",
        "fritadeira eletrica": "air fryer",
        "fritadeira sem oleo": "air fryer",
        "fritadeira air fryer": "air fryer",
        "microonda": "micro onda",
        "forno micro onda": "micro onda",
        "forno microonda": "micro onda",
        "pressao": "panela pressao",
        "cooktop": "fogao",
        "fogao gas": "fogao",
        "boca fogao": "fogao",
    },
    TECNICA: {
        "bechamel": "molho bechamel",
        "molho branco": "molho bechamel",
        "ponto da carne": "ponto carne",
        "massa caseira": "massa fresca",
    },
    CONDICAO: {
        "geladeira": "espaco geladeira",
        "refrigeracao": "espaco geladeira",
        "espaco refrigerador": "espaco geladeira",
        "energia": "energia eletrica",
        "eletricidade": "energia eletrica",
        "luz": "energia eletrica",
        "botijao": "gas",
        "botijao gas": "gas",
        "gas cozinha": "gas",
    },
}

# O mínimo que precisa estar respondido para qualquer prato: (chave, nome, pergunta sugerida).
CONDICOES_BASICAS = (
    ("gas", "gás", "Como a senhora cozinha: botijão ou gás encanado? Dá para contar com ele em preparos mais longos?"),
    (
        "energia eletrica",
        "energia elétrica",
        "A energia na sua casa é estável? Algo limita o uso de forno elétrico ou de outros aparelhos?",
    ),
    ("espaco geladeira", "espaço na geladeira", "Tem espaço na geladeira para guardar os ingredientes e os pratos prontos?"),
)
PERGUNTA_BOCAS = "Quantas bocas tem o seu fogão?"
PERGUNTA_TEMPO = "Quanto tempo, no máximo, a senhora consegue dedicar a um preparo, do começo ao fim?"


def chave(nome: str, tipo: str) -> str:
    """Forma canônica de um utensílio, técnica ou condição: sem acento, sem plural, com sinônimos unificados."""
    palavras = [p[:-1] if len(p) > 3 and p.endswith("s") else p for p in normalizar(nome).split() if p not in _VAZIAS]
    bruta = " ".join(palavras)
    return _SINONIMOS.get(tipo, {}).get(bruta, bruta)


@dataclass
class Fato:
    """Uma resposta da Dona Maria sobre a própria cozinha."""

    nome: str
    sim: bool
    detalhe: str = ""

    def como_dict(self) -> dict:
        return {"nome": self.nome, "sim": self.sim, "detalhe": self.detalhe}

    @classmethod
    def de_dict(cls, dados: dict) -> Fato:
        return cls(dados["nome"], bool(dados["sim"]), dados.get("detalhe", ""))


@dataclass
class PerfilCozinha:
    """O que já se sabe da cozinha. Tudo o que não está aqui é desconhecido, nunca presumido."""

    equipamentos: dict[str, Fato] = field(default_factory=dict)
    tecnicas: dict[str, Fato] = field(default_factory=dict)
    condicoes: dict[str, Fato] = field(default_factory=dict)
    bocas_do_fogao: int | None = None
    tempo_maximo_min: int | None = None

    def fatos(self, tipo: str) -> dict[str, Fato]:
        return {EQUIPAMENTO: self.equipamentos, TECNICA: self.tecnicas, CONDICAO: self.condicoes}[tipo]

    def registrar(self, tipo: str, nome: str, sim: bool, detalhe: str = "") -> None:
        self.fatos(tipo)[chave(nome, tipo)] = Fato(nome.strip(), bool(sim), detalhe.strip())

    def como_dict(self) -> dict:
        return {
            "equipamentos": {k: f.como_dict() for k, f in self.equipamentos.items()},
            "tecnicas": {k: f.como_dict() for k, f in self.tecnicas.items()},
            "condicoes": {k: f.como_dict() for k, f in self.condicoes.items()},
            "bocas_do_fogao": self.bocas_do_fogao,
            "tempo_maximo_min": self.tempo_maximo_min,
        }

    @classmethod
    def de_dict(cls, dados: dict) -> PerfilCozinha:
        def fatos(nome: str) -> dict[str, Fato]:
            return {k: Fato.de_dict(f) for k, f in dados.get(nome, {}).items()}

        return cls(fatos("equipamentos"), fatos("tecnicas"), fatos("condicoes"), dados.get("bocas_do_fogao"), dados.get("tempo_maximo_min"))


@dataclass
class Requisitos:
    """O que uma receita exige da cozinha e de quem cozinha."""

    equipamentos: list[str] = field(default_factory=list)
    tecnicas: list[str] = field(default_factory=list)
    condicoes: list[str] = field(default_factory=list)
    tempo_preparo_min: int = 0
    bocas_necessarias: int = 0

    def como_dict(self) -> dict:
        return {
            "equipamentos": self.equipamentos,
            "tecnicas": self.tecnicas,
            "condicoes": self.condicoes,
            "tempo_preparo_min": self.tempo_preparo_min,
            "bocas_necessarias": self.bocas_necessarias,
        }

    @classmethod
    def de_dict(cls, dados: dict) -> Requisitos:
        return cls(
            list(dados.get("equipamentos", [])),
            list(dados.get("tecnicas", [])),
            list(dados.get("condicoes", [])),
            int(dados.get("tempo_preparo_min", 0)),
            int(dados.get("bocas_necessarias", 0)),
        )


@dataclass
class Verificacao:
    tipo: str  # equipamento, tecnica, condicao, bocas ou tempo
    nome: str
    resultado: str  # atendido, impedimento ou desconhecido
    mensagem: str  # o que ela respondeu, o que impede, ou a pergunta a fazer

    def como_dict(self) -> dict:
        return {"tipo": self.tipo, "nome": self.nome, "resultado": self.resultado, "mensagem": self.mensagem}


@dataclass
class Viabilidade:
    status: str
    verificacoes: list[Verificacao] = field(default_factory=list)
    alertas: list[str] = field(default_factory=list)  # respostas negativas que não barram esta receita, mas pedem atenção

    @property
    def perguntas(self) -> list[str]:
        return [v.mensagem for v in self.verificacoes if v.resultado == DESCONHECIDO]

    @property
    def impedimentos(self) -> list[str]:
        return [v.mensagem for v in self.verificacoes if v.resultado == IMPEDIMENTO]


_PERGUNTAS = {
    EQUIPAMENTO: "A senhora tem {nome}?",
    TECNICA: "A senhora tem prática com {nome}?",
    CONDICAO: "A senhora consegue contar com {nome} na sua cozinha?",
}
_NEGATIVAS = {
    EQUIPAMENTO: "A receita exige {nome}, e a Dona Maria disse que não tem.",
    TECNICA: "A receita exige {nome}, e a Dona Maria disse que não domina.",
    CONDICAO: "A receita depende de {nome}, e a Dona Maria disse que não pode contar com isso.",
}


def _verificar_fato(perfil: PerfilCozinha, tipo: str, nome: str, pergunta: str = "") -> Verificacao:
    fato = perfil.fatos(tipo).get(chave(nome, tipo))
    if fato is None:
        return Verificacao(tipo, nome, DESCONHECIDO, pergunta or _PERGUNTAS[tipo].format(nome=nome))
    detalhe = f" ({fato.detalhe})" if fato.detalhe else ""
    if fato.sim:
        return Verificacao(tipo, nome, ATENDIDO, f"Ela confirmou{detalhe}.")
    return Verificacao(tipo, nome, IMPEDIMENTO, _NEGATIVAS[tipo].format(nome=nome) + detalhe)


def perguntas_basicas(perfil: PerfilCozinha) -> list[Verificacao]:
    """O que falta do conjunto básico, que vale para qualquer prato."""
    faltam = []
    if perfil.bocas_do_fogao is None:
        faltam.append(Verificacao("bocas", "bocas do fogão", DESCONHECIDO, PERGUNTA_BOCAS))
    if perfil.tempo_maximo_min is None:
        faltam.append(Verificacao("tempo", "tempo por preparo", DESCONHECIDO, PERGUNTA_TEMPO))
    for chave_basica, nome, pergunta in CONDICOES_BASICAS:
        if chave_basica not in perfil.condicoes:
            faltam.append(Verificacao(CONDICAO, nome, DESCONHECIDO, pergunta))
    return faltam


def avaliar(requisitos: Requisitos | None, perfil: PerfilCozinha) -> Viabilidade:
    """Confronta as exigências de uma receita com o perfil da cozinha."""
    if requisitos is None:
        return Viabilidade(REQUISITOS_NAO_INFORMADOS)

    verificacoes: list[Verificacao] = []
    alertas: list[str] = []

    # Fogão: a exigência é o número de bocas em uso ao mesmo tempo. "fogão" na lista de
    # equipamentos conta como pelo menos uma boca.
    pede_fogao = any(chave(nome, EQUIPAMENTO) == "fogao" for nome in requisitos.equipamentos)
    bocas = max(requisitos.bocas_necessarias, 1 if pede_fogao else 0)
    if perfil.bocas_do_fogao is None:
        verificacoes.append(Verificacao("bocas", "bocas do fogão", DESCONHECIDO, PERGUNTA_BOCAS))
    elif bocas > perfil.bocas_do_fogao:
        verificacoes.append(
            Verificacao(
                "bocas",
                "bocas do fogão",
                IMPEDIMENTO,
                f"A receita usa {bocas} boca(s) ao mesmo tempo e o fogão da Dona Maria tem {perfil.bocas_do_fogao}.",
            )
        )
    else:
        verificacoes.append(Verificacao("bocas", "bocas do fogão", ATENDIDO, f"Usa {bocas} de {perfil.bocas_do_fogao} boca(s)."))

    if perfil.tempo_maximo_min is None:
        verificacoes.append(Verificacao("tempo", "tempo por preparo", DESCONHECIDO, PERGUNTA_TEMPO))
    elif requisitos.tempo_preparo_min > perfil.tempo_maximo_min:
        verificacoes.append(
            Verificacao(
                "tempo",
                "tempo por preparo",
                IMPEDIMENTO,
                f"O preparo leva {requisitos.tempo_preparo_min} min e a Dona Maria tem até {perfil.tempo_maximo_min} min por preparo.",
            )
        )
    else:
        verificacoes.append(
            Verificacao(
                "tempo", "tempo por preparo", ATENDIDO, f"Leva {requisitos.tempo_preparo_min} de até {perfil.tempo_maximo_min} min."
            )
        )

    for nome in requisitos.equipamentos:
        if chave(nome, EQUIPAMENTO) != "fogao":
            verificacoes.append(_verificar_fato(perfil, EQUIPAMENTO, nome))
    for nome in requisitos.tecnicas:
        verificacoes.append(_verificar_fato(perfil, TECNICA, nome))

    exigidas = {chave(nome, CONDICAO): nome for nome in requisitos.condicoes}
    for chave_basica, nome, pergunta in CONDICOES_BASICAS:
        if chave_basica in exigidas:
            continue  # avaliada abaixo como exigência da receita
        fato = perfil.condicoes.get(chave_basica)
        if fato is None:
            verificacoes.append(Verificacao(CONDICAO, nome, DESCONHECIDO, pergunta))
        elif not fato.sim:
            detalhe = f" ({fato.detalhe})" if fato.detalhe else ""
            alertas.append(f"A Dona Maria disse que não pode contar com {nome}{detalhe}. Confirme com ela se isso atrapalha este prato.")
    basicas = {c: pergunta for c, _, pergunta in CONDICOES_BASICAS}
    for chave_exigida, nome in exigidas.items():
        verificacoes.append(_verificar_fato(perfil, CONDICAO, nome, basicas.get(chave_exigida, "")))

    resultados = {v.resultado for v in verificacoes}
    status = INVIAVEL if IMPEDIMENTO in resultados else FALTA_PERGUNTAR if DESCONHECIDO in resultados else VIAVEL
    return Viabilidade(status, verificacoes, alertas)
