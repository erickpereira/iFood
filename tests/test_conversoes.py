from decimal import Decimal

import pytest

from cozinha.conversoes import converter, eh_contavel, equivalencia_de
from cozinha.erros import ConversaoIndisponivel
from cozinha.unidades import CONTAGEM, MASSA, VOLUME, interpretar_medida


def _converter(nome, dimensao, quantidade, unidade, pendencia="", personalizada=None):
    return converter(nome, dimensao, pendencia, Decimal(str(quantidade)), interpretar_medida(unidade), equivalencia_de(nome, personalizada))


def test_metrica_na_mesma_grandeza_e_exata():
    resultado = _converter("Peito de frango", MASSA, "0.5", "kg")
    assert resultado.quantidade == 500
    assert not resultado.aproximada


def test_xicara_de_farinha_vira_gramas_e_avisa_que_e_aproximado():
    resultado = _converter("Farinha de trigo", MASSA, 2, "xícaras")
    assert resultado.quantidade == 240
    assert resultado.aproximada
    assert "120 g" in resultado.explicacao


def test_colher_usa_a_proporcao_da_xicara():
    # manteiga: 200 g por xícara de 240 ml; colher de sopa tem 15 ml
    assert _converter("Manteiga", MASSA, 2, "colheres de sopa").quantidade == Decimal(25)


def test_dente_de_alho_usa_peso_padrao_e_declara():
    resultado = _converter("Alho", MASSA, 3, "dentes")
    assert resultado.quantidade == 15
    assert resultado.aproximada
    assert "1 dente de Alho ≈ 5 g" == resultado.explicacao


def test_dente_de_alho_pode_ser_corrigido_pela_dona_maria():
    resultado = _converter("Alho", MASSA, 3, "dentes", personalizada={"pecas": {"dente": "8"}})
    assert resultado.quantidade == 24


def test_unidade_de_ingrediente_guardado_em_peso():
    assert _converter("Cebola", MASSA, 2, "un").quantidade == 300
    assert _converter("Cebola", MASSA, 2, "unidades").quantidade == 300


def test_ovo_em_unidades_e_exato():
    resultado = _converter("Ovos", CONTAGEM, 3, "un")
    assert resultado.quantidade == 3
    assert not resultado.aproximada


def test_medida_caseira_de_liquido():
    resultado = _converter("Leite integral", VOLUME, 1, "xícara")
    assert resultado.quantidade == 240
    assert resultado.aproximada


def test_peso_de_liquido_usa_a_densidade_aproximada():
    resultado = _converter("Leite integral", VOLUME, 247, "g")
    assert resultado.quantidade == 240
    assert resultado.aproximada


def test_peca_de_item_guardado_em_volume():
    # 1 caixa de creme de leite pesa 200 g; a xícara (240 ml) pesa 240 g
    assert _converter("Creme de leite", VOLUME, 1, "caixa").quantidade == 200


def test_embalagem_sem_tamanho_bloqueia_a_conversao():
    with pytest.raises(ConversaoIndisponivel) as erro:
        _converter("Cobertura de chocolate", CONTAGEM, 200, "g", pendencia="tamanho da embalagem desconhecido")
    assert erro.value.detalhes["motivo"] == "embalagem"
    assert "definir_embalagem" in erro.value.como_resolver


def test_embalagem_sem_tamanho_ainda_pode_ser_usada_inteira():
    assert _converter("Cobertura de chocolate", CONTAGEM, 1, "un", pendencia="tamanho da embalagem desconhecido").quantidade == 1


@pytest.mark.parametrize(
    "nome, dimensao, unidade",
    [
        ("Peito de frango", MASSA, "xícara"),  # sem equivalência por xícara
        ("Peito de frango", MASSA, "un"),  # sem peso por unidade
        ("Batata", MASSA, "xícara"),  # só há peso por unidade
        ("Ovos", CONTAGEM, "ml"),
        ("Ovos", CONTAGEM, "lata"),
    ],
)
def test_sem_equivalencia_nao_chuta(nome, dimensao, unidade):
    with pytest.raises(ConversaoIndisponivel) as erro:
        _converter(nome, dimensao, 1, unidade)
    assert erro.value.detalhes["motivo"] == "equivalencia"
    assert "definir_conversao" in erro.value.como_resolver


def test_correcao_da_xicara_substitui_a_tabela():
    assert _converter("Farinha de trigo", MASSA, 1, "xícara", personalizada={"g_por_xicara": "130"}).quantidade == 130


def test_a_chave_mais_especifica_vence():
    assert equivalencia_de("Leite ninho em pó").g_por_xicara == 110
    assert equivalencia_de("Leite integral").g_por_xicara == 247
    assert equivalencia_de("Farinha de mandioca").g_por_xicara == 150


def test_chave_casa_por_palavra_inteira():
    assert equivalencia_de("Sal").g_por_xicara == 290
    assert equivalencia_de("Salsinha (cheiro-verde)").g_por_xicara == 60
    assert equivalencia_de("Carne moída (patinho)") is None  # "caldo carne" exige as duas palavras


def test_contaveis():
    assert eh_contavel("Ovos")
    assert not eh_contavel("Cobertura de chocolate")
