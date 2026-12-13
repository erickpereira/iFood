from decimal import Decimal

import pytest

from cozinha.erros import EntradaInvalida
from cozinha.precificacao import arredondar_para_cardapio, avaliar, cenarios, preco_minimo, preco_para_margem

D = Decimal


def test_preco_minimo_e_cmv_dividido_por_090():
    assert preco_minimo("9.00") == D("10.00")  # 9 ÷ 0,90 = 10 exato
    assert preco_minimo("10.00") == D("11.12")  # 11,111... sobe para 11,12; 11,11 daria prejuízo
    assert preco_minimo("1.12") == D("1.25")


def test_preco_minimo_e_o_menor_preco_que_respeita_a_formula():
    """Para todo CMV de R$ 0,01 a R$ 60,00: 0,90·P cobre o CMV, e um centavo a menos não cobre."""
    for centavos_cmv in range(1, 6001):
        cmv = D(centavos_cmv) / 100
        preco = preco_minimo(cmv)
        assert preco * D("0.90") >= cmv
        assert (preco - D("0.01")) * D("0.90") < cmv
        avaliacao = avaliar(cmv, preco)
        assert not avaliacao.da_prejuizo
        assert avaliacao.lucro >= 0  # também nos valores arredondados que a Dona Maria vê


def test_avaliar_segue_o_caminho_do_dinheiro():
    avaliacao = avaliar("9.00", "15.00")
    assert avaliacao.valor_taxa == D("1.50")  # 10% de 15,00
    assert avaliacao.recebe == D("13.50")  # 0,90 · 15,00
    assert avaliacao.lucro == D("4.50")  # 13,50 − 9,00
    assert avaliacao.margem == D("0.30")  # 4,50 ÷ 15,00
    assert not avaliacao.da_prejuizo
    assert avaliacao.passo_a_passo()[-1] == "Lucro por porção: R$ 13,50 − R$ 9,00 = R$ 4,50"


def test_as_parcelas_exibidas_sempre_fecham():
    """Preço = taxa + recebido, e recebido = CMV + lucro, em centavos, para qualquer preço."""
    for centavos_preco in range(100, 4000, 7):
        avaliacao = avaliar("7.33", D(centavos_preco) / 100)
        assert avaliacao.valor_taxa + avaliacao.recebe == avaliacao.preco
        assert avaliacao.cmv + avaliacao.lucro == avaliacao.recebe


def test_preco_abaixo_do_custo_da_prejuizo():
    avaliacao = avaliar("9.00", "9.50")
    assert avaliacao.da_prejuizo
    assert avaliacao.lucro == D("-0.45")
    assert avaliacao.passo_a_passo()[-1].startswith("Prejuízo por porção")


def test_um_centavo_abaixo_do_minimo_e_prejuizo_mesmo_mostrando_lucro_zero():
    avaliacao = avaliar("1.12", "1.24")  # 0,90 · 1,24 = 1,116 < 1,12
    assert avaliacao.lucro == 0
    assert avaliacao.da_prejuizo
    assert "fração de centavo" in avaliacao.passo_a_passo()[-1]


def test_preco_para_margem():
    assert preco_para_margem("9.00", "0.30") == D("15.00")  # 9 ÷ (0,90 − 0,30)
    assert preco_para_margem("9.00", 0) == preco_minimo("9.00")
    assert preco_para_margem("1.12", "0.30") == D("1.87")  # 1,8666... para cima


@pytest.mark.parametrize("margem", ["0.90", "1", "-0.1", "30"])
def test_margem_impossivel_e_recusada(margem):
    with pytest.raises(EntradaInvalida, match="Margem inválida"):
        preco_para_margem("9.00", margem)


@pytest.mark.parametrize("cmv", ["0", "-1", "0.004"])
def test_cmv_precisa_ser_positivo(cmv):
    with pytest.raises(EntradaInvalida):
        preco_minimo(cmv)


def test_arredondar_para_cardapio_sempre_para_cima():
    assert arredondar_para_cardapio(D("14.55"), "0.50") == D("15.00")
    assert arredondar_para_cardapio(D("15.00"), "0.50") == D("15.00")
    assert arredondar_para_cardapio(D("15.01"), "0.50") == D("15.50")
    assert arredondar_para_cardapio(D("14.55"), "1") == D("15")
    assert arredondar_para_cardapio(D("14.55"), 0) == D("14.55")


def test_cenarios_padrao_sao_tres_margens_crescentes():
    lista = cenarios("9.00")
    assert [c.rotulo for c in lista] == ["competitivo", "equilibrado", "confortável"]
    assert [c.margem_alvo for c in lista] == [D("0.30"), D("0.45"), D("0.60")]
    assert [c.avaliacao.preco for c in lista] == [D("15.00"), D("20.00"), D("30.00")]
    assert [c.avaliacao.lucro for c in lista] == [D("4.50"), D("9.00"), D("18.00")]


def test_cenarios_arredondam_para_cima_sem_perder_a_margem_alvo():
    for cmv in ("1.12", "2.78", "7.33", "12.49", "23.07"):
        for cenario in cenarios(cmv):
            assert cenario.avaliacao.preco >= cenario.preco_exato
            assert cenario.avaliacao.preco % D("0.50") == 0
            assert cenario.avaliacao.margem >= cenario.margem_alvo
            assert not cenario.avaliacao.da_prejuizo


def test_cenarios_com_margens_escolhidas_e_sem_arredondar():
    lista = cenarios("9.00", margens=[0.5, 0.2], passo=0)
    assert [c.margem_alvo for c in lista] == [D("0.2"), D("0.5")]  # ordenadas
    assert [c.avaliacao.preco for c in lista] == [D("12.86"), D("22.50")]
    assert lista[0].rotulo == "margem de 20%"


def test_cenarios_recusam_lista_vazia_demais_ou_margem_invalida():
    with pytest.raises(EntradaInvalida):
        cenarios("9.00", margens=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6])
    with pytest.raises(EntradaInvalida):
        cenarios("9.00", margens=[0.95])
