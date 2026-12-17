"""Preço de venda no delivery.

A plataforma fica com 10% do preço. Se o preço é ``P``, a Dona Maria recebe ``0,90·P``:

- preço mínimo para não perder dinheiro: ``P ≥ CMV ÷ 0,90``
- lucro: ``0,90·P − CMV``

Margem, aqui, é sempre **lucro ÷ preço de venda**: de cada real que o cliente paga, quanto sobra
depois da taxa e dos ingredientes. Para atingir uma margem ``m``, ``P = CMV ÷ (0,90 − m)``.
O lucro calculado desconta só ingredientes e taxa; embalagem, gás e trabalho ficam de fora.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal

from .erros import EntradaInvalida
from .numeros import CENTAVO, brl, centavos, centavos_acima, dec, numero, percentual

TAXA_PLATAFORMA = Decimal("0.10")
MARGENS_PADRAO = (Decimal("0.30"), Decimal("0.45"), Decimal("0.60"))
ROTULOS_PADRAO = ("competitivo", "equilibrado", "confortável")
PASSO_PADRAO = Decimal("0.50")  # preços de cardápio terminam em ,00 ou ,50

AVISO_CUSTOS = "O lucro desconta só os ingredientes e a taxa da plataforma. Embalagem, gás e o seu tempo ainda saem desse valor."
# Sem exemplo numérico de propósito: um exemplo genérico aqui foi adaptado de cabeça pelo modelo a um
# cenário ("cerca de R$ 4,60"). O número de cada cenário vem pronto em ``Avaliacao.conta_da_margem``.
O_QUE_E_MARGEM = (
    "Margem é a parte do preço que sobra para a senhora depois da taxa da plataforma e dos ingredientes: lucro ÷ preço de venda."
)


@dataclass(frozen=True)
class Avaliacao:
    """O que acontece com um preço de venda: quanto vai para cada lado."""

    preco: Decimal
    cmv: Decimal
    taxa: Decimal  # fração, 0.10
    valor_taxa: Decimal
    recebe: Decimal
    lucro: Decimal

    @property
    def margem(self) -> Decimal:
        """Lucro ÷ preço de venda."""
        return self.lucro / self.preco

    @property
    def da_prejuizo(self) -> bool:
        """A condição do enunciado, sem arredondar: há prejuízo quando ``(1 − taxa)·P < CMV``.

        Os valores exibidos são arredondados para centavos, então um preço um centavo abaixo do
        mínimo pode mostrar lucro de R$ 0,00 e ainda assim dar prejuízo por fração de centavo.
        """
        return self.preco * (1 - self.taxa) < self.cmv

    def passo_a_passo(self) -> list[str]:
        """A conta por extenso, na ordem em que o dinheiro anda."""
        linhas = [
            f"Preço no aplicativo: {brl(self.preco)}",
            f"Taxa da plataforma ({percentual(self.taxa)}): {brl(self.preco)} × {percentual(self.taxa)} = {brl(self.valor_taxa)}",
            f"Você recebe: {brl(self.preco)} − {brl(self.valor_taxa)} = {brl(self.recebe)}",
            f"Ingredientes (CMV): {brl(self.cmv)}",
        ]
        rotulo = "Prejuízo" if self.lucro < 0 else "Lucro"
        linhas.append(f"{rotulo} por porção: {brl(self.recebe)} − {brl(self.cmv)} = {brl(self.lucro)}")
        if self.da_prejuizo and self.lucro >= 0:
            linhas.append("Por fração de centavo, este preço ainda fica abaixo do mínimo que cobre os ingredientes.")
        return linhas

    def conta_da_margem(self) -> str:
        """A margem por extenso e em reais: de cada R$ 10,00 pagos pelo cliente, quanto é lucro."""
        conta = f"{brl(self.lucro)} ÷ {brl(self.preco)} = {percentual(self.margem)} do preço"
        if self.lucro <= 0:
            return conta
        return f"{conta}: de cada R$ 10,00 pagos pelo cliente, {brl(self.margem * 10)} são lucro"


def _validar_cmv(cmv) -> Decimal:
    valor = centavos(cmv)
    if valor <= 0:
        raise EntradaInvalida("O CMV precisa ser maior que zero para calcular preço.")
    return valor


def avaliar(cmv, preco, taxa: Decimal = TAXA_PLATAFORMA) -> Avaliacao:
    """Avalia um preço qualquer, inclusive um que a Dona Maria proponha."""
    custo = _validar_cmv(cmv)
    valor = centavos(preco)
    if valor <= 0:
        raise EntradaInvalida("O preço de venda precisa ser maior que zero.")
    valor_taxa = centavos(valor * taxa)
    recebe = valor - valor_taxa
    return Avaliacao(valor, custo, taxa, valor_taxa, recebe, recebe - custo)


def preco_minimo(cmv, taxa: Decimal = TAXA_PLATAFORMA) -> Decimal:
    """Menor preço que não dá prejuízo: ``CMV ÷ (1 − taxa)``, arredondado para o centavo de cima.

    Arredondar para cima é o que garante ``(1 − taxa)·P ≥ CMV``; para baixo, o preço "mínimo"
    daria prejuízo de fração de centavo por porção.
    """
    return centavos_acima(_validar_cmv(cmv) / (1 - taxa))


def conta_do_preco_minimo(cmv, taxa: Decimal = TAXA_PLATAFORMA) -> dict:
    """O preço mínimo com a divisão por extenso e, quando ela não dá centavos exatos, o porquê de subir."""
    custo = _validar_cmv(cmv)
    exato = custo / (1 - taxa)
    minimo = preco_minimo(custo, taxa)
    fica = f"{1 - taxa:.2f}".replace(".", ",")
    saida = {"preco": minimo, "conta": f"{brl(custo)} ÷ {fica} = {brl(minimo)}"}
    if exato != minimo:
        saida["arredondamento"] = (
            f"A divisão dá R$ {numero(exato, 4)}. O mínimo é o centavo de cima, {brl(minimo)}: "
            f"com {brl(minimo - CENTAVO)}, o que a senhora recebe já não cobre os ingredientes."
        )
    return saida


def preco_para_margem(cmv, margem, taxa: Decimal = TAXA_PLATAFORMA) -> Decimal:
    """Preço que deixa ``margem`` (lucro ÷ preço) depois da taxa: ``CMV ÷ (1 − taxa − margem)``."""
    custo = _validar_cmv(cmv)
    alvo = dec(margem)
    teto = 1 - taxa
    if not 0 <= alvo < teto:
        raise EntradaInvalida(
            f"Margem inválida: {margem}. Informe uma fração entre 0 e {teto} (0.30 significa 30% do preço).",
            como_resolver=f"Com taxa de {percentual(taxa)}, a margem sobre o preço fica sempre abaixo de {percentual(teto)}.",
        )
    return centavos_acima(custo / (teto - alvo))


def arredondar_para_cardapio(preco: Decimal, passo) -> Decimal:
    """Sobe o preço até o próximo múltiplo de ``passo`` (0.50 leva 14,55 a 15,00). Passo 0 não arredonda."""
    degrau = dec(passo)
    if degrau < 0:
        raise EntradaInvalida("O arredondamento não pode ser negativo.")
    if degrau == 0:
        return preco
    return (preco / degrau).to_integral_value(rounding=ROUND_CEILING) * degrau


@dataclass(frozen=True)
class Cenario:
    rotulo: str
    margem_alvo: Decimal
    preco_exato: Decimal  # antes do arredondamento de cardápio
    avaliacao: Avaliacao  # do preço arredondado, que é o proposto
    afastado: bool = False  # arredondado, o preço coincidia com o do cenário anterior e subiu um passo


def cenarios(cmv, margens=None, taxa: Decimal = TAXA_PLATAFORMA, passo=PASSO_PADRAO) -> list[Cenario]:
    """Monta dois ou três cenários de preço, um por margem alvo, do mais barato ao mais caro.

    São sempre dois ou três, com margens e preços diferentes: é o que dá para comparar. O preço
    proposto é arredondado para cima no passo de cardápio. Quando o custo é baixo, dois cenários
    podem cair no mesmo preço arredondado; nesse caso o segundo sobe mais um passo, para a Dona
    Maria não receber o mesmo preço com dois nomes. Subir o preço só aumenta a margem. Com passos
    múltiplos de R$ 0,10 a taxa de 10% é exata em centavos, e a margem real nunca fica abaixo do alvo.
    """
    alvos = sorted({dec(m) for m in margens}) if margens else list(MARGENS_PADRAO)
    if not 2 <= len(alvos) <= 3:
        raise EntradaInvalida(
            "Informe duas ou três margens diferentes.",
            como_resolver="Dois ou três preços se comparam bem. Para conferir um preço específico, use avaliar_preco.",
        )
    rotulos = ROTULOS_PADRAO if len(alvos) == len(ROTULOS_PADRAO) else tuple(f"margem de {percentual(m)}" for m in alvos)
    degrau = dec(passo) if dec(passo) > 0 else CENTAVO
    saida: list[Cenario] = []
    for rotulo, alvo in zip(rotulos, alvos, strict=True):
        exato = preco_para_margem(cmv, alvo, taxa)
        proposto = arredondar_para_cardapio(exato, passo)
        afastado = bool(saida) and proposto <= saida[-1].avaliacao.preco
        if afastado:
            proposto = saida[-1].avaliacao.preco + degrau
        saida.append(Cenario(rotulo, alvo, exato, avaliar(cmv, proposto, taxa), afastado))
    return saida
