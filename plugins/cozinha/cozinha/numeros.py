"""Números exatos e formatação em português do Brasil.

Todo cálculo usa ``Decimal``. Dinheiro em ponto flutuante acumula erro (a planilha traz, por
exemplo, 79.90000000000001), e a conta que o agente mostra à Dona Maria precisa fechar no centavo.
"""

from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal, InvalidOperation

from .erros import EntradaInvalida

CENTAVO = Decimal("0.01")
_SEIS_CASAS = Decimal("0.000001")


def dec(valor) -> Decimal:
    """Converte para ``Decimal`` sem herdar ruído de ponto flutuante.

    Aceita número, ou texto no formato brasileiro ("1.234,56", "R$ 12,90") ou com ponto decimal.
    """
    if isinstance(valor, Decimal):
        return valor
    if valor is None or isinstance(valor, bool):
        raise EntradaInvalida(f"Valor numérico inválido: {valor!r}.")
    if isinstance(valor, int):
        return Decimal(valor)
    if isinstance(valor, float):
        if valor != valor or valor in (float("inf"), float("-inf")):
            raise EntradaInvalida(f"Valor numérico inválido: {valor!r}.")
        return Decimal(repr(valor)).quantize(_SEIS_CASAS, rounding=ROUND_HALF_UP)
    texto_limpo = str(valor).strip().replace("R$", "").replace(" ", "")
    if "," in texto_limpo:
        texto_limpo = texto_limpo.replace(".", "").replace(",", ".")
    try:
        return Decimal(texto_limpo)
    except InvalidOperation as erro:
        raise EntradaInvalida(f"Valor numérico inválido: {valor!r}.") from erro


def texto(valor: Decimal) -> str:
    """``Decimal`` como texto simples: sem notação científica e sem zeros à direita."""
    return format(valor.normalize(), "f")


def centavos(valor) -> Decimal:
    """Arredonda para centavos, meio para cima (o arredondamento que as pessoas esperam)."""
    return dec(valor).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def centavos_acima(valor) -> Decimal:
    """Arredonda para o centavo de cima. Usado em preços: arredondar para baixo daria prejuízo."""
    return dec(valor).quantize(CENTAVO, rounding=ROUND_CEILING)


def numero(valor, casas: int = 2) -> str:
    """Número com vírgula decimal e ponto de milhar, sem zeros à direita: 1500.5 vira "1.500,5"."""
    arredondado = dec(valor).quantize(Decimal(1).scaleb(-casas), rounding=ROUND_HALF_UP)
    sinal = "-" if arredondado < 0 else ""
    inteiro, _, fracao = texto(abs(arredondado)).partition(".")
    inteiro = f"{int(inteiro):,}".replace(",", ".")
    return f"{sinal}{inteiro},{fracao}" if fracao else f"{sinal}{inteiro}"


def brl(valor) -> str:
    """Valor em reais: 1234.5 vira "R$ 1.234,50"."""
    arredondado = centavos(valor)
    sinal = "-" if arredondado < 0 else ""
    inteiro, _, fracao = f"{abs(arredondado):.2f}".partition(".")
    inteiro = f"{int(inteiro):,}".replace(",", ".")
    return f"{sinal}R$ {inteiro},{fracao}"


def percentual(fracao, casas: int = 1) -> str:
    """Fração como percentual: 0.3 vira "30%"."""
    return f"{numero(dec(fracao) * 100, casas)}%"
