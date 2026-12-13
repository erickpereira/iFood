"""Conversão das medidas de receita para a unidade do estoque.

Converter "2 xícaras de farinha" em gramas exige saber quanto pesa uma xícara de farinha, e
"3 dentes de alho" exige um peso por dente. Esses números são aproximações usuais de cozinha,
não medidas exatas: xícaras variam, dentes de alho variam. Por isso:

- toda conversão feita com a tabela sai marcada como aproximada e explica o fator usado, para o
  agente poder dizer à Dona Maria qual suposição fez;
- a Dona Maria pode corrigir qualquer fator (``definir_conversao`` no serviço), e a correção
  passa a valer no lugar da tabela;
- quando não há equivalência conhecida, a conversão falha com uma pergunta a fazer. Nada é
  chutado em silêncio.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .erros import ConversaoIndisponivel
from .numeros import dec, numero
from .unidades import CONTAGEM, MASSA, ML_POR_XICARA, VOLUME, Medida, nome_da_peca, raizes


@dataclass(frozen=True)
class Equivalencia:
    """Quanto pesa um ingrediente por xícara (240 ml) e por peça."""

    chave: str = ""
    g_por_xicara: Decimal | None = None
    pecas: dict[str, Decimal] = field(default_factory=dict)  # "unidade", "dente", "maco" em gramas
    contavel: bool = False  # vendido e usado por unidade (ovo), sem precisar de peso


def _e(chave: str, xicara=None, contavel: bool = False, **pecas) -> Equivalencia:
    return Equivalencia(
        chave=chave,
        g_por_xicara=dec(xicara) if xicara is not None else None,
        pecas={nome: dec(gramas) for nome, gramas in pecas.items()},
        contavel=contavel,
    )


# Aproximações usuais de cozinha. A chave casa com o nome do ingrediente por palavras inteiras;
# quando mais de uma chave casa, vale a mais específica ("leite ninho" antes de "leite").
TABELA: tuple[Equivalencia, ...] = (
    # grãos, farinhas e açúcar
    _e("arroz", 185),
    _e("feijao", 190),
    _e("farinha trigo", 120),
    _e("farinha mandioca", 150),
    _e("fuba", 140),
    _e("polenta", 140),
    _e("acucar", 180),
    _e("macarrao", pacote=500),
    _e("fermento", 190),  # 1 colher de chá ≈ 4 g
    # laticínios e gorduras
    _e("leite ninho", 110),
    _e("leite po", 110),
    _e("leite condensado", 305, lata=395, caixa=395),
    _e("creme leite", 240, caixa=200, caixinha=200, lata=300),
    _e("leite", 247),
    _e("manteiga", 200),
    _e("chantilly", 240),
    _e("parmesao", 90),
    _e("mussarela", 110, fatia=20),
    _e("oleo", 220),
    _e("azeite", 220),
    _e("aceto", 250),
    # temperos
    _e("sal", 290),  # 1 colher de chá ≈ 6 g
    _e("canela", 120),  # 1 colher de chá ≈ 2,5 g
    _e("acafrao", 145),  # 1 colher de chá ≈ 3 g
    _e("pimenta reino", 110),
    _e("caldo carne", 215, tablete=9.5, cubo=9.5),
    _e("alcaparra", 145),  # 1 colher de sopa ≈ 9 g
    _e("salsinha", 60, maco=50),
    _e("extrato tomate", 260),
    _e("molho tomate", 250, sache=300),
    # hortaliças
    _e("alho", 240, dente=5, cabeca=50),  # dente médio; 1 colher de chá picado ≈ 5 g
    _e("cebola", 160, unidade=150),
    _e("tomate", 180, unidade=130),
    _e("batata", unidade=170),
    _e("couve", 70, folha=30, maco=300),
    # carnes e outros
    _e("bacon", 150, fatia=15),
    _e("amendoa", 90),
    _e("ovo", contavel=True, unidade=50),
    _e("limao", contavel=True),
)


def _da_tabela(nome_ingrediente: str) -> Equivalencia | None:
    palavras = raizes(nome_ingrediente)
    candidatas = [e for e in TABELA if raizes(e.chave) <= palavras]
    if not candidatas:
        return None
    return max(candidatas, key=lambda e: (len(raizes(e.chave)), len(e.chave)))


def equivalencia_de(nome_ingrediente: str, personalizada: dict | None = None) -> Equivalencia | None:
    """Equivalência de um ingrediente: a da tabela, com as correções da Dona Maria por cima."""
    base = _da_tabela(nome_ingrediente)
    if not personalizada:
        return base
    xicara = personalizada.get("g_por_xicara")
    return Equivalencia(
        chave=base.chave if base else "",
        g_por_xicara=dec(xicara) if xicara is not None else (base.g_por_xicara if base else None),
        pecas={**(base.pecas if base else {}), **{n: dec(g) for n, g in personalizada.get("pecas", {}).items()}},
        contavel=base.contavel if base else False,
    )


def eh_contavel(nome_ingrediente: str) -> bool:
    """Ingrediente que faz sentido em unidades sem peso, como ovo."""
    base = _da_tabela(nome_ingrediente)
    return bool(base and base.contavel)


@dataclass(frozen=True)
class Convertida:
    quantidade: Decimal  # na unidade base do item
    aproximada: bool = False
    explicacao: str = ""  # fator usado, para o agente repassar


_PERGUNTAR = "Pergunte à Dona Maria e registre a resposta com definir_conversao."


def converter(nome: str, dimensao: str, pendencia: str, quantidade: Decimal, medida: Medida, eq: Equivalencia | None) -> Convertida:
    """Converte ``quantidade`` de ``medida`` para a unidade base de um item do estoque.

    ``nome``, ``dimensao`` e ``pendencia`` descrevem o item. Levanta ``ConversaoIndisponivel``
    quando falta o tamanho da embalagem ou uma equivalência.
    """
    por_unidade = medida.tipo == "metrica" and medida.dimensao == CONTAGEM
    if pendencia and not por_unidade:
        raise ConversaoIndisponivel(
            f"'{nome}' está na planilha em unidades, sem peso nem volume, e a receita pede em {medida.nome}.",
            como_resolver="Pergunte à Dona Maria o tamanho da embalagem e registre com definir_embalagem.",
            motivo="embalagem",
        )

    xicara = eq.g_por_xicara if eq else None

    if medida.tipo == "metrica" and medida.dimensao == dimensao:
        return Convertida(quantidade * medida.fator)

    if medida.tipo == "metrica" and {medida.dimensao, dimensao} == {MASSA, VOLUME}:
        if xicara is None:
            raise ConversaoIndisponivel(
                f"Não sei converter entre peso e volume de '{nome}'.",
                como_resolver=f"Quanto pesa 1 xícara de {nome}? {_PERGUNTAR}",
                motivo="equivalencia",
            )
        valor = quantidade * medida.fator
        convertido = valor * xicara / ML_POR_XICARA if dimensao == MASSA else valor * ML_POR_XICARA / xicara
        return Convertida(convertido, True, f"1 xícara (240 ml) de {nome} ≈ {numero(xicara, 1)} g")

    if medida.tipo == "caseira":
        mililitros = quantidade * medida.fator
        if dimensao == VOLUME:
            return Convertida(mililitros, True, f"1 {medida.nome} = {numero(medida.fator, 1)} ml")
        if dimensao == MASSA and xicara is not None:
            gramas_por_medida = medida.fator * xicara / ML_POR_XICARA
            return Convertida(
                quantidade * gramas_por_medida,
                True,
                f"1 {medida.nome} de {nome} ≈ {numero(gramas_por_medida, 1)} g",
            )
        raise ConversaoIndisponivel(
            f"Não sei quanto pesa 1 {medida.nome} de '{nome}'.",
            como_resolver=_PERGUNTAR,
            motivo="equivalencia",
        )

    # Daqui em diante a receita pede por peça ("3 dentes", "1 lata") ou por unidade de algo
    # que o estoque guarda em peso ("2 cebolas"), ou em peso algo que o estoque guarda em unidades.
    peca = nome_da_peca(medida)
    peso = eq.pecas.get(peca) if eq else None

    if dimensao == CONTAGEM:
        if medida.tipo == "metrica" and medida.dimensao == MASSA and eq and eq.pecas.get("unidade"):
            unidade = eq.pecas["unidade"]
            return Convertida(quantidade * medida.fator / unidade, True, f"1 unidade de {nome} ≈ {numero(unidade, 1)} g")
        raise ConversaoIndisponivel(
            f"'{nome}' está no estoque em unidades e a receita pede em {medida.nome}.",
            como_resolver=f"Quanto pesa 1 unidade de {nome}? {_PERGUNTAR}",
            motivo="equivalencia",
        )

    if peso is None:
        raise ConversaoIndisponivel(
            f"Não sei quanto pesa 1 {medida.nome if medida.tipo == 'peca' else 'unidade'} de '{nome}'.",
            como_resolver=_PERGUNTAR,
            motivo="equivalencia",
        )
    gramas = quantidade * peso
    rotulo = medida.nome if medida.tipo == "peca" else "unidade"
    explicacao = f"1 {rotulo} de {nome} ≈ {numero(peso, 1)} g"
    if dimensao == MASSA:
        return Convertida(gramas, True, explicacao)
    if xicara is None:
        raise ConversaoIndisponivel(
            f"Não sei converter entre peso e volume de '{nome}'.",
            como_resolver=f"Quanto pesa 1 xícara de {nome}? {_PERGUNTAR}",
            motivo="equivalencia",
        )
    return Convertida(gramas * ML_POR_XICARA / xicara, True, explicacao)
