from decimal import Decimal

import pytest

from cozinha.erros import EntradaInvalida, UnidadeDesconhecida
from cozinha.numeros import brl, centavos, centavos_acima, dec, numero, percentual
from cozinha.unidades import (
    CONTAGEM,
    MASSA,
    VOLUME,
    formatar_quantidade,
    interpretar_medida,
    interpretar_unidade_planilha,
    normalizar,
    raizes,
)

# ---------------------------------------------------------------- números


def test_dec_nao_herda_ruido_de_ponto_flutuante():
    assert dec(79.90000000000001) == Decimal("79.9")
    assert dec(0.1) + dec(0.2) == Decimal("0.3")


@pytest.mark.parametrize("entrada, esperado", [("12,90", "12.90"), ("R$ 1.234,56", "1234.56"), ("7.5", "7.5"), (3, "3")])
def test_dec_aceita_formato_brasileiro(entrada, esperado):
    assert dec(entrada) == Decimal(esperado)


@pytest.mark.parametrize("entrada", [None, True, "abc", float("nan"), float("inf")])
def test_dec_recusa_o_que_nao_e_numero(entrada):
    with pytest.raises(EntradaInvalida):
        dec(entrada)


def test_arredondamentos_de_centavos():
    # Meio centavo sobe sempre. No "arredondamento bancário" (meio para o par), 2,765 viraria
    # 2,76 e 0,125 viraria 0,12; são esses os casos que distinguem os dois modos.
    assert centavos("2.765") == Decimal("2.77")
    assert centavos("0.125") == Decimal("0.13")
    assert centavos("2.775") == Decimal("2.78")
    assert centavos("2.774") == Decimal("2.77")
    assert centavos_acima("11.1111") == Decimal("11.12")
    assert centavos_acima("10.00") == Decimal("10.00")


def test_formatacao_em_portugues():
    assert brl(Decimal("1234.5")) == "R$ 1.234,50"
    assert brl(Decimal("-0.5")) == "-R$ 0,50"
    assert brl(0) == "R$ 0,00"
    assert numero(Decimal("1500.50")) == "1.500,5"
    assert numero(Decimal("370")) == "370"
    assert percentual(Decimal("0.30")) == "30%"
    assert percentual(Decimal("0.3333")) == "33,3%"


# --------------------------------------------------------------- unidades


def test_normalizar_tira_acentos_e_pontuacao():
    assert normalizar("Açafrão em pó (cúrcuma)") == "acafrao em po curcuma"
    assert raizes("Ovos") == raizes("ovo")
    assert raizes("Peito de frango") == {"peito", "frango"}


@pytest.mark.parametrize(
    "texto, dimensao, fator, embalagem",
    [
        ("kg", MASSA, 1000, ""),
        ("L", VOLUME, 1000, ""),
        ("un", CONTAGEM, 1, ""),
        ("un 500g", MASSA, 500, "un"),
        ("un 400g", MASSA, 400, "un"),
        ("balde 2kg", MASSA, 2000, "balde"),
        ("un 500ml", VOLUME, 500, "un"),
        ("un 100ml", VOLUME, 100, "un"),
        ("pote 1,5 L", VOLUME, 1500, "pote"),
    ],
)
def test_unidades_da_planilha(texto, dimensao, fator, embalagem):
    unidade = interpretar_unidade_planilha(texto)
    assert (unidade.dimensao, unidade.fator, unidade.embalagem) == (dimensao, Decimal(fator), embalagem)


@pytest.mark.parametrize("texto", ["", None, "saco", "un grande", "500"])
def test_unidade_da_planilha_desconhecida(texto):
    with pytest.raises(UnidadeDesconhecida):
        interpretar_unidade_planilha(texto)


@pytest.mark.parametrize(
    "texto, tipo, nome",
    [
        ("xícaras", "caseira", "xícara"),
        ("xícara (chá)", "caseira", "xícara"),
        ("colheres de sopa", "caseira", "colher de sopa"),
        ("c. sopa", "caseira", "colher de sopa"),
        ("Colher de Chá", "caseira", "colher de chá"),
        ("dentes", "peca", "dente"),
        ("maço", "peca", "maço"),
        ("gramas", "metrica", "g"),
        ("Litros", "metrica", "L"),
        ("unidades", "metrica", "un"),
        ("", "metrica", "un"),
        ("a gosto", "a_gosto", "a gosto"),
        ("q.b.", "a_gosto", "a gosto"),
    ],
)
def test_medidas_de_receita(texto, tipo, nome):
    medida = interpretar_medida(texto)
    assert (medida.tipo, medida.nome) == (tipo, nome)


def test_medida_desconhecida_diz_quais_sao_aceitas():
    with pytest.raises(UnidadeDesconhecida) as erro:
        interpretar_medida("punhado")
    assert "xícara" in erro.value.como_resolver


def test_formatar_quantidade_escolhe_a_escala():
    assert formatar_quantidade(Decimal(370), MASSA) == "370 g"
    assert formatar_quantidade(Decimal(1500), MASSA) == "1,5 kg"
    assert formatar_quantidade(Decimal(200), VOLUME) == "200 ml"
    assert formatar_quantidade(Decimal(2000), VOLUME) == "2 L"
    assert formatar_quantidade(Decimal(3), CONTAGEM) == "3 un"
