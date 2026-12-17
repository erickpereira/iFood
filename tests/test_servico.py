"""Testes dos casos de uso de cálculo: despensa, receitas, CMV, compras, orçamento e persistência.

As travas do fluxo (cozinha, opinião, aceitação) têm testes próprios em ``test_fluxo.py``. Aqui as
receitas passam por elas com os auxiliares ``liberar`` e ``aceitar`` de ``conftest.py``.
"""

import json
from decimal import Decimal
from fractions import Fraction

import pytest

from conftest import ARROZ_DOCE, DESPENSA, PRATO_BASE, aceitar, criar_planilha, equipar, liberar
from cozinha.erros import (
    CompraNaoEncontrada,
    DespensaNaoCarregada,
    EntradaInvalida,
    IngredienteAmbiguo,
    OrcamentoInsuficiente,
    ReceitaNaoEncontrada,
)
from cozinha.numeros import brl
from cozinha.servico import Cozinha

ESTROGONOFE = [
    {"ingrediente": "Peito de frango", "quantidade": 500, "unidade": "g"},
    {"ingrediente": "Creme de leite", "quantidade": 200, "unidade": "g"},
    {"ingrediente": "Cebola", "quantidade": 1, "unidade": "un"},
]


def _situacoes(resposta) -> dict:
    return {linha["ingrediente"]: linha["situacao"] for linha in resposta["ingredientes"]}


@pytest.fixture
def com_prato(equipada) -> tuple[Cozinha, str]:
    """Cozinha equipada e um prato liberado para compras, para testar o orçamento."""
    return equipada, liberar(equipada, "Prato base", 4, PRATO_BASE)


# ---------------------------------------------------------------- despensa


def test_carregar_resume_a_despensa_e_aponta_a_pendencia(tmp_path, planilha):
    resposta = Cozinha(tmp_path / "dados").carregar_despensa(str(planilha))
    assert resposta["ingredientes"] == 37
    assert resposta["total_pago_pela_despensa"] == "R$ 663,39"
    assert (resposta["orcamento"], resposta["saldo"]) == ("R$ 80,00", "R$ 80,00")
    assert len(resposta["pendencias"]) == 1
    assert "Cobertura de chocolate" in resposta["pendencias"][0]
    assert "ja_estava_carregada" not in resposta


def test_sem_despensa_as_operacoes_pedem_a_planilha(tmp_path):
    vazia = Cozinha(tmp_path / "dados")
    for operacao in (vazia.consultar_despensa, vazia.resumo_do_cardapio, lambda: vazia.registrar_receita("X", 1, ARROZ_DOCE)):
        with pytest.raises(DespensaNaoCarregada) as erro:
            operacao()
        assert "carregar_despensa" in erro.value.como_resolver


def test_consultar_filtra_por_palavra(cozinha):
    nomes = [item["nome"] for item in cozinha.consultar_despensa("leite")["ingredientes"]]
    assert nomes == ["Leite integral", "Leite ninho em pó"]
    assert len(cozinha.consultar_despensa()["ingredientes"]) == 37


def test_definir_embalagem_destrava_o_custo_por_peso(cozinha):
    resposta = cozinha.definir_embalagem("Cobertura de chocolate", 1, "kg")
    assert resposta["estoque"] == "1 kg"
    assert resposta["custo_unitario"] == "R$ 79,90/kg"
    assert resposta["conta"] == "R$ 79,90 ÷ 1 kg = R$ 79,90/kg"
    assert cozinha.consultar_despensa()["pendencias"] == []
    with pytest.raises(EntradaInvalida, match="não precisa"):
        cozinha.definir_embalagem("Cobertura de chocolate", 1, "kg")


@pytest.mark.parametrize("quantidade, unidade", [(1, "un"), (0, "kg"), (1, "xícara")])
def test_definir_embalagem_exige_peso_ou_volume(cozinha, quantidade, unidade):
    with pytest.raises(EntradaInvalida):
        cozinha.definir_embalagem("Cobertura de chocolate", quantidade, unidade)


# ---------------------------------------------------------- receitas e CMV


def test_cmv_do_arroz_doce_feito_so_com_a_despensa(equipada):
    receita_id = aceitar(equipada, "Arroz doce", 6, ARROZ_DOCE)
    assert receita_id == "arroz-doce"

    cmv = equipada.calcular_cmv("arroz-doce")
    custos = {linha["ingrediente"]: linha["custo"] for linha in cmv["linhas"]}
    assert custos == {
        "Arroz branco tipo 1": "R$ 0,92",  # 185 g × 4,98/kg = 0,9213
        "Leite integral": "R$ 5,00",  # 1 L × 5,00/L
        "Açúcar": "R$ 0,77",  # 180 g × 4,28/kg = 0,7704
        "Canela em pó": "R$ 0,05",  # 2,5 g × 18,30/kg = 0,04575
        "Sal": "R$ 0,00",  # a gosto
    }
    assert cmv["cmv_total"] == "R$ 6,74"
    assert cmv["cmv_por_porcao"] == "R$ 1,12"  # 6,74 ÷ 6 = 1,1233
    assert cmv["conta_por_porcao"] == "R$ 6,74 ÷ 6 porções = R$ 1,12"
    assert cmv["linhas"][0]["conta"] == "185 g × R$ 4,98/kg = R$ 0,92"
    # Resumo pronto para uma apresentação curta: os três maiores e a soma dos demais (só a canela; o sal é a gosto).
    assert [linha["ingrediente"] for linha in cmv["resumo"]["maiores_custos"]] == ["Leite integral", "Arroz branco tipo 1", "Açúcar"]
    assert cmv["resumo"]["demais_ingredientes"] == {"ingredientes": ["Canela em pó"], "soma": "R$ 0,05"}
    assert "1 xícara de Arroz branco tipo 1 ≈ 185 g" in cmv["aproximacoes"]


def test_a_soma_das_linhas_e_o_total(equipada):
    aceitar(equipada, "Arroz doce", 6, ARROZ_DOCE)
    cmv = equipada.calcular_cmv("Arroz doce")  # aceita o nome além do identificador
    soma = sum(float(linha["custo"].removeprefix("R$ ").replace(",", ".")) for linha in cmv["linhas"])
    assert round(soma, 2) == cmv["cmv_total_valor"] == 6.74


def test_cmv_confere_com_a_conta_feita_direto_nas_linhas_da_planilha(equipada):
    """Conta independente do plugin, em frações: quantidade usada × (preço total pago ÷ quantidade comprada).

    Usa um oitavo do estoque de cada ingrediente que a planilha traz em kg, L ou un, sem medida caseira,
    para que nenhuma equivalência aproximada entre na conta.
    """
    fatores = {"kg": (1000, "g"), "L": (1000, "ml"), "un": (1, "un")}

    def centavos(valor: Fraction) -> int:
        return int(valor * 100 + Fraction(1, 2))  # meio centavo sobe

    ingredientes, esperado = [], {}
    for nome, quantidade, unidade, preco in DESPENSA:
        if unidade not in fatores or nome == "Cobertura de chocolate":  # embalagens e o item sem peso ficam de fora
            continue
        fator, unidade_da_receita = fatores[unidade]
        comprado = Fraction(str(quantidade)) * fator
        usado = comprado / 8
        ingredientes.append({"ingrediente": nome, "quantidade": float(usado), "unidade": unidade_da_receita})
        esperado[nome] = centavos(usado * Fraction(str(preco)) / comprado)
    assert len(ingredientes) == 30

    aceitar(equipada, "Um oitavo de tudo", 7, ingredientes)
    cmv = equipada.calcular_cmv("um-oitavo-de-tudo")
    assert {linha["ingrediente"]: linha["custo"] for linha in cmv["linhas"]} == {
        nome: brl(Decimal(valor) / 100) for nome, valor in esperado.items()
    }
    total = sum(esperado.values())
    assert cmv["cmv_total"] == brl(Decimal(total) / 100)
    assert cmv["cmv_por_porcao"] == brl(Decimal(centavos(Fraction(total, 100) / 7)) / 100)
    assert cmv["aproximacoes"] == []


def test_ingrediente_que_nao_esta_na_despensa_aparece_em_falta_comprar(cozinha):
    analise = cozinha.registrar_receita("Estrogonofe de frango", 4, ESTROGONOFE)
    assert not analise["tem_tudo"]
    assert _situacoes(analise)["Creme de leite"] == "nao_tem"
    assert len(analise["falta_comprar"]) == 1 and "registrar_compra" in analise["falta_comprar"][0]


def test_compra_complementar_entra_no_cmv_so_pela_fracao_usada(equipada):
    receita_id = liberar(equipada, "Estrogonofe de frango", 4, ESTROGONOFE)
    compra = equipada.registrar_compra("Creme de leite", 400, "g", 7.00, receita_id)
    assert compra["saldo"] == "R$ 73,00"  # o orçamento paga as duas caixas
    assert compra["custo_unitario"] == "R$ 17,50/kg"
    equipada.aceitar_prato(receita_id)

    cmv = equipada.calcular_cmv(receita_id)
    por_ingrediente = {linha["ingrediente"]: linha for linha in cmv["linhas"]}
    assert por_ingrediente["Creme de leite"]["custo"] == "R$ 3,50"  # o CMV usa só 200 g
    assert por_ingrediente["Creme de leite"]["origem"] == "compra"
    assert por_ingrediente["Peito de frango"]["custo"] == "R$ 7,00"  # 500 g × 14,00/kg
    assert por_ingrediente["Cebola"]["custo"] == "R$ 0,60"  # 1 un ≈ 150 g × 4,00/kg
    assert cmv["cmv_total"] == "R$ 11,10"
    assert cmv["cmv_por_porcao"] == "R$ 2,78"  # 2,775 arredonda para cima
    assert cmv["resumo"] == {  # só três ingredientes: não há "demais" a somar
        "maiores_custos": [
            {"ingrediente": "Peito de frango", "custo": "R$ 7,00"},
            {"ingrediente": "Creme de leite", "custo": "R$ 3,50"},
            {"ingrediente": "Cebola", "custo": "R$ 0,60"},
        ]
    }


def test_estoque_insuficiente_diz_quanto_falta(cozinha):
    analise = cozinha.registrar_receita("Arroz para festa", 40, [{"ingrediente": "Arroz branco tipo 1", "quantidade": 6, "unidade": "kg"}])
    linha = analise["ingredientes"][0]
    assert linha["situacao"] == "estoque_insuficiente"
    assert linha["falta"] == "1 kg"
    assert "faltam 1 kg" in analise["falta_comprar"][0]


def test_ingrediente_repetido_nao_conta_o_estoque_duas_vezes(cozinha):
    linhas = [{"ingrediente": "Cebola", "quantidade": 600, "unidade": "g"}] * 2  # há 1 kg
    analise = cozinha.registrar_receita("Cebola dupla", 2, linhas)
    assert [linha["situacao"] for linha in analise["ingredientes"]] == ["ok", "estoque_insuficiente"]
    assert analise["ingredientes"][1]["falta"] == "200 g"


def test_o_que_precisa_de_pergunta_vai_para_falta_esclarecer(cozinha):
    analise = cozinha.registrar_receita(
        "Confusa",
        2,
        [
            {"ingrediente": "feijão", "quantidade": 1, "unidade": "xícara"},  # carioquinha ou preto?
            {"ingrediente": "Peito de frango", "quantidade": 2, "unidade": "punhado"},  # unidade desconhecida
            {"ingrediente": "Peito de frango", "quantidade": 1, "unidade": "xícara"},  # sem equivalência
            {"ingrediente": "Cobertura de chocolate", "quantidade": 200, "unidade": "g"},  # embalagem sem peso
        ],
    )
    assert [linha["situacao"] for linha in analise["ingredientes"]] == [
        "ingrediente_ambiguo",
        "unidade_desconhecida",
        "sem_conversao",
        "embalagem_indefinida",
    ]
    assert len(analise["falta_esclarecer"]) == 4
    assert analise["falta_comprar"] == []


def test_esclarecer_destrava_a_receita(equipada):
    linhas = [
        {"ingrediente": "Cobertura de chocolate", "quantidade": 200, "unidade": "g"},
        {"ingrediente": "Peito de frango", "quantidade": 1, "unidade": "xícara"},
    ]
    receita_id = liberar(equipada, "Teste", 2, linhas)
    assert equipada.analisar_receita(receita_id)["situacao_do_prato"] == "falta_ingrediente"
    equipada.definir_embalagem("Cobertura de chocolate", 1, "kg")
    registro = equipada.definir_conversao("Peito de frango", "xícara", 140)
    assert registro["registrado"] == "1 xícara de Peito de frango = 140 g"

    equipada.aceitar_prato(receita_id)
    custos = {linha["ingrediente"]: linha["custo"] for linha in equipada.calcular_cmv(receita_id)["linhas"]}
    assert custos == {"Cobertura de chocolate": "R$ 15,98", "Peito de frango": "R$ 1,96"}  # 200 g × 79,90/kg; 140 g × 14,00/kg


def test_correcao_de_medida_da_dona_maria_muda_o_cmv(equipada):
    aceitar(equipada, "Alho", 1, [{"ingrediente": "Alho", "quantidade": 10, "unidade": "dentes"}])
    assert equipada.calcular_cmv("alho")["cmv_total"] == "R$ 1,00"  # 10 × 5 g × 20,00/kg
    equipada.definir_conversao("Alho", "dente", 8)
    assert equipada.calcular_cmv("alho")["cmv_total"] == "R$ 1,60"
    equipada.definir_conversao("Alho", "colher de sopa", 10, "g")  # medida caseira também
    assert equipada.estado.conversoes["alho"] == {"pecas": {"dente": "8"}, "g_por_xicara": "160"}


@pytest.mark.parametrize(
    "rendimento, ingredientes, trecho",
    [
        (0, ARROZ_DOCE, "pelo menos 1 porção"),
        ("muitas", ARROZ_DOCE, "número inteiro"),
        (4, [], "pelo menos um ingrediente"),
        (4, [{"ingrediente": "", "quantidade": 1, "unidade": "kg"}], "sem nome"),
        (4, [{"ingrediente": "Sal", "quantidade": 0, "unidade": "g"}], "Falta a quantidade"),
        (4, [{"ingrediente": "Sal", "quantidade": -1, "unidade": "g"}], "Falta a quantidade"),
    ],
)
def test_receita_invalida_e_recusada(cozinha, rendimento, ingredientes, trecho):
    with pytest.raises(EntradaInvalida, match=trecho):
        cozinha.registrar_receita("Inválida", rendimento, ingredientes)
    assert cozinha.estado.receitas == {}


def test_receita_inexistente(cozinha):
    for operacao in (cozinha.calcular_cmv, cozinha.analisar_receita, cozinha.aceitar_prato):
        with pytest.raises(ReceitaNaoEncontrada):
            operacao("nao-existe")


# ----------------------------------------------------- compras e orçamento


def test_compra_que_nao_cabe_no_orcamento_e_recusada_sem_alterar_nada(com_prato):
    cozinha, prato = com_prato
    with pytest.raises(OrcamentoInsuficiente) as erro:
        cozinha.registrar_compra("Camarão", 1, "kg", 80.01, prato)
    assert erro.value.detalhes["saldo"] == "R$ 80,00"
    assert erro.value.detalhes["faltam"] == "R$ 0,01"  # a diferença vem pronta: o agente não precisa subtrair
    assert "faltam R$ 0,01" in erro.value.mensagem
    assert cozinha.estado.compras == []
    assert cozinha.estado.saldo == 80
    assert cozinha.registrar_compra("Camarão", 1, "kg", 80.00, prato)["saldo"] == "R$ 0,00"  # exatamente o limite cabe


def test_o_saldo_acumula_as_compras(com_prato):
    cozinha, prato = com_prato
    cozinha.registrar_compra("Creme de leite", 400, "g", 7, prato)
    cozinha.registrar_compra("Fermento em pó", 100, "g", 4.5, prato)
    resumo = cozinha.consultar_despensa()
    assert (resumo["comprometido_em_compras"], resumo["saldo"]) == ("R$ 11,50", "R$ 68,50")
    assert [(compra["compra_id"], compra["receita_id"]) for compra in resumo["compras"]] == [("c1", "prato-base"), ("c2", "prato-base")]
    with pytest.raises(OrcamentoInsuficiente):
        cozinha.registrar_compra("Camarão", 1, "kg", 68.51, prato)


def test_comprar_mais_de_um_item_existente_gera_custo_medio(com_prato):
    cozinha, prato = com_prato
    compra = cozinha.registrar_compra("Peito de frango", 1, "kg", 20, prato)  # 2 kg por 28,00 + 1 kg por 20,00
    assert compra["estoque_agora"] == "3 kg"
    assert compra["custo_unitario"] == "R$ 16,00/kg"
    assert cozinha.consultar_despensa("frango")["ingredientes"][0]["origem"] == "despensa e compra (custo médio)"


@pytest.fixture
def despensa_parcial(tmp_path) -> tuple[Cozinha, str]:
    """Planilha em que o estoque é menor que o comprado, e casos sem preço ou sem estoque."""
    caminho = criar_planilha(
        tmp_path / "parcial.xlsx",
        despensa=[("Arroz", 2, "kg"), ("Farinha", 2, "kg"), ("Sal", 1, "kg")],
        precos=[("Arroz", 5, "kg", 24.9), ("Fermento", 100, "g", 4.5), ("Sal", 1, "kg", 1.85)],
    )
    servico = Cozinha(tmp_path / "parcial")
    servico.carregar_despensa(str(caminho))
    equipar(servico)
    return servico, liberar(servico, "Prato base", 4, PRATO_BASE)


def _item(servico: Cozinha, busca: str) -> tuple[str, str, str]:
    item = servico.consultar_despensa(busca)["ingredientes"][0]
    return item["estoque"], item["custo_unitario"], item["origem"]


def test_custo_medio_pondera_pelo_que_resta_na_despensa(despensa_parcial):
    """Comprou 5 kg por R$ 24,90 e restam 2 kg. Mais 1 kg por R$ 7,00: os 3 kg valem 2 × 4,98 + 7,00 = 16,96."""
    cozinha, prato = despensa_parcial
    compra = cozinha.registrar_compra("Arroz", 1, "kg", 7, prato)
    assert (compra["estoque_agora"], compra["custo_unitario"]) == ("3 kg", "R$ 5,65/kg")  # 16,96 ÷ 3; não (24,90 + 7,00) ÷ 6

    receita = aceitar(cozinha, "Arroz de festa", 10, [{"ingrediente": "Arroz", "quantidade": 3, "unidade": "kg"}])
    assert cozinha.calcular_cmv(receita)["cmv_total"] == "R$ 16,96"

    cozinha.registrar_opiniao(receita, False)  # tira do cardápio para a compra poder ser desfeita
    assert cozinha.remover_compra("c1")["saldo"] == "R$ 80,00"
    assert _item(cozinha, "arroz") == ("2 kg", "R$ 4,98/kg", "despensa")


def test_sem_estoque_da_planilha_vale_so_o_preco_da_compra(despensa_parcial):
    """O fermento tem preço na planilha mas estoque zero: o que entra na despensa custa o que a compra custou."""
    cozinha, prato = despensa_parcial
    assert _item(cozinha, "fermento") == ("0 g", "R$ 45,00/kg", "despensa")
    assert cozinha.registrar_compra("Fermento", 100, "g", 6, prato)["custo_unitario"] == "R$ 60,00/kg"
    cozinha.remover_compra("c1")
    assert _item(cozinha, "fermento") == ("0 g", "R$ 45,00/kg", "despensa")  # o preço da planilha não se perde


def test_item_sem_preco_na_planilha_assume_o_preco_da_compra(despensa_parcial):
    cozinha, prato = despensa_parcial
    assert _item(cozinha, "farinha")[1] == "sem preço"
    compra = cozinha.registrar_compra("Farinha", 1, "kg", 6, prato)
    assert (compra["estoque_agora"], compra["custo_unitario"]) == ("3 kg", "R$ 6,00/kg")
    cozinha.remover_compra("c1")
    assert _item(cozinha, "farinha") == ("2 kg", "sem preço", "despensa")
    assert cozinha.carregar_despensa(cozinha.estado.planilha)["total_pago_pela_despensa"] == "R$ 31,25"  # 24,90 + 4,50 + 1,85


def test_desfazer_uma_de_duas_compras_do_mesmo_item_recalcula_o_custo_medio(com_prato):
    cozinha, prato = com_prato
    cozinha.registrar_compra("Peito de frango", 500, "g", 9, prato)
    assert cozinha.registrar_compra("Peito de frango", 500, "g", 11, prato)["custo_unitario"] == "R$ 16,00/kg"  # (28 + 9 + 11) ÷ 3 kg
    cozinha.remover_compra("c1")
    assert _item(cozinha, "frango") == ("2,5 kg", "R$ 15,60/kg", "despensa e compra (custo médio)")  # (28 + 11) ÷ 2,5 kg
    cozinha.remover_compra("c2")
    assert cozinha.registrar_compra("Peito de frango", 1, "kg", 20, prato)["custo_unitario"] == "R$ 16,00/kg"  # (28 + 20) ÷ 3 kg


def test_compra_em_unidades_pede_a_embalagem_e_depois_fecha_o_custo(com_prato):
    cozinha, prato = com_prato
    cozinha.registrar_compra("Creme de leite", 2, "un", 7, prato)
    assert "Creme de leite" in cozinha.consultar_despensa()["pendencias"][1]
    resposta = cozinha.definir_embalagem("Creme de leite", 200, "g")
    assert (resposta["estoque"], resposta["custo_unitario"]) == ("400 g", "R$ 17,50/kg")
    assert resposta["conta"] == "R$ 7,00 ÷ 400 g = R$ 17,50/kg"
    assert cozinha.consultar_despensa()["compras"][0]["quantidade"] == "400 g"


def test_remover_compra_devolve_o_dinheiro_e_desfaz_o_estoque(com_prato):
    cozinha, prato = com_prato
    cozinha.registrar_compra("Peito de frango", 1, "kg", 20, prato)
    cozinha.registrar_compra("Creme de leite", 400, "g", 7, prato)
    assert cozinha.remover_compra("c1")["saldo"] == "R$ 73,00"
    frango = cozinha.consultar_despensa("frango")["ingredientes"][0]
    assert (frango["estoque"], frango["custo_unitario"], frango["origem"]) == ("2 kg", "R$ 14,00/kg", "despensa")
    assert cozinha.remover_compra("C2")["saldo"] == "R$ 80,00"
    assert cozinha.consultar_despensa("creme")["ingredientes"] == []  # item que só existia pela compra some
    with pytest.raises(CompraNaoEncontrada):
        cozinha.remover_compra("c1")


@pytest.mark.parametrize(
    "nome, quantidade, unidade, preco, trecho",
    [
        ("Creme de leite", 2, "caixas", 7, "kg, g, L, ml ou un"),  # pede o conteúdo total
        ("Creme de leite", 0, "g", 7, "maiores que zero"),
        ("Creme de leite", 400, "g", 0, "maiores que zero"),
        ("Leite integral", 1, "kg", 5, "está no estoque em ml"),
        ("Cobertura de chocolate", 1, "un", 5, "sem tamanho de embalagem"),
    ],
)
def test_compra_invalida_e_recusada(com_prato, nome, quantidade, unidade, preco, trecho):
    cozinha, prato = com_prato
    with pytest.raises(EntradaInvalida, match=trecho):
        cozinha.registrar_compra(nome, quantidade, unidade, preco, prato)
    assert cozinha.estado.saldo == 80


def test_compra_com_nome_ambiguo_pede_o_nome_exato(com_prato):
    cozinha, prato = com_prato
    with pytest.raises(IngredienteAmbiguo):
        cozinha.registrar_compra("feijão", 1, "kg", 9, prato)


def test_orcamento_so_muda_por_decisao_explicita_e_nao_fica_abaixo_do_gasto(com_prato):
    cozinha, prato = com_prato
    cozinha.registrar_compra("Creme de leite", 400, "g", 7, prato)
    assert cozinha.definir_orcamento(100)["saldo"] == "R$ 93,00"
    with pytest.raises(EntradaInvalida, match="comprometido"):
        cozinha.definir_orcamento(6.99)


# ------------------------------------------------------------------ preço


def test_cenarios_de_preco_do_arroz_doce(equipada):
    aceitar(equipada, "Arroz doce", 6, ARROZ_DOCE)
    resposta = equipada.cenarios_de_preco("arroz-doce")
    assert resposta["cmv_por_porcao"] == "R$ 1,12"
    assert resposta["preco_minimo"]["preco"] == "R$ 1,25"
    assert resposta["preco_minimo"]["conta"] == "R$ 1,12 ÷ 0,90 = R$ 1,25"
    assert [(c["cenario"], c["preco"], c["lucro_por_porcao"]) for c in resposta["cenarios"]] == [
        ("competitivo", "R$ 2,00", "R$ 0,68"),  # 2,00 − 0,20 − 1,12
        ("equilibrado", "R$ 2,50", "R$ 1,13"),  # 2,50 − 0,25 − 1,12
        ("confortável", "R$ 4,00", "R$ 2,48"),  # 4,00 − 0,40 − 1,12
    ]
    assert "R$ 1,2444" in resposta["preco_minimo"]["arredondamento"]  # a calculadora mostra 1,24; a nota explica o 1,25
    assert "lucro ÷ preço de venda" in resposta["o_que_e_margem"]
    assert "R$" not in resposta["o_que_e_margem"]  # sem exemplo em reais para o modelo adaptar de cabeça
    primeiro = resposta["cenarios"][0]
    assert primeiro["margem_real"] == "34%"
    assert primeiro["conta_da_margem"] == "R$ 0,68 ÷ R$ 2,00 = 34% do preço: de cada R$ 10,00 pagos pelo cliente, R$ 3,40 são lucro"
    assert "R$ 1,87" in primeiro["arredondamento"]
    assert primeiro["conta"][2] == "Você recebe: R$ 2,00 − R$ 0,20 = R$ 1,80"


def test_cenarios_de_um_prato_barato_tem_tres_precos_diferentes(equipada):
    """Arroz branco a R$ 0,15 a porção: os três preços exatos arredondam para R$ 0,50."""
    aceitar(equipada, "Arroz branco", 6, [{"ingrediente": "Arroz branco tipo 1", "quantidade": 1, "unidade": "xícara"}])
    resposta = equipada.cenarios_de_preco("arroz-branco")
    assert resposta["cmv_por_porcao"] == "R$ 0,15"  # 0,92 ÷ 6
    assert [(c["preco"], c["margem_real"]) for c in resposta["cenarios"]] == [("R$ 0,50", "60%"), ("R$ 1,00", "75%"), ("R$ 1,50", "80%")]
    assert "arredondado para cima" in resposta["cenarios"][0]["arredondamento"]
    assert "coincidia com o do cenário anterior" in resposta["cenarios"][1]["arredondamento"]


@pytest.mark.parametrize("margens", [[0.3], [0.3, 0.3], [0.1, 0.2, 0.3, 0.4]])
def test_cenarios_de_preco_sao_sempre_dois_ou_tres(equipada, margens):
    aceitar(equipada, "Arroz doce", 6, ARROZ_DOCE)
    with pytest.raises(EntradaInvalida, match="duas ou três margens diferentes"):
        equipada.cenarios_de_preco("arroz-doce", margens=margens)
    assert len(equipada.cenarios_de_preco("arroz-doce", margens=[0.2, 0.4])["cenarios"]) == 2
    assert len(equipada.cenarios_de_preco("arroz-doce")["cenarios"]) == 3


def test_avaliar_preco_sugerido_pela_dona_maria(equipada):
    aceitar(equipada, "Arroz doce", 6, ARROZ_DOCE)
    bom = equipada.avaliar_preco("arroz-doce", 3)
    assert (bom["voce_recebe"], bom["lucro_por_porcao"], bom["da_prejuizo"]) == ("R$ 2,70", "R$ 1,58", False)
    assert bom["conta_da_margem"] == "R$ 1,58 ÷ R$ 3,00 = 52,7% do preço: de cada R$ 10,00 pagos pelo cliente, R$ 5,27 são lucro"
    assert equipada.avaliar_preco("arroz-doce", 1.20)["conta_da_margem"] == "-R$ 0,04 ÷ R$ 1,20 = -3,3% do preço"
    assert "alerta" not in bom
    ruim = equipada.avaliar_preco("arroz-doce", 1.20)
    assert ruim["da_prejuizo"]
    assert "R$ 1,25" in ruim["alerta"]


# ------------------------------------------------------------ persistência


def test_o_estado_sobrevive_a_uma_nova_sessao(equipada, tmp_path):
    equipada.definir_embalagem("Cobertura de chocolate", 1, "kg")
    equipada.definir_conversao("Alho", "dente", 8)
    equipada.perfil_da_cozinha(equipamentos=[{"nome": "forno", "sim": False, "detalhe": "quebrou"}])
    aceitar(equipada, "Arroz doce", 6, ARROZ_DOCE)
    equipada.definir_preco("arroz-doce", 2.5)
    equipada.registrar_compra("Creme de leite", 400, "g", 7, "arroz-doce")

    outra_sessao = Cozinha(tmp_path / "dados")
    resumo = outra_sessao.consultar_despensa()
    assert len(resumo["ingredientes"]) == 38
    assert resumo["saldo"] == "R$ 73,00"
    assert resumo["pendencias"] == []
    assert resumo["compras"][0]["receita_id"] == "arroz-doce"
    assert resumo["receitas_registradas"][0]["situacao_do_prato"] == "no_cardapio"
    assert outra_sessao.calcular_cmv("arroz-doce")["cmv_total"] == "R$ 6,74"
    assert outra_sessao.estado.conversoes == {"alho": {"pecas": {"dente": "8"}}}
    assert outra_sessao.registrar_compra("Fermento", 100, "g", 4, "arroz-doce")["compra_id"] == "c2"

    cozinha = outra_sessao.perfil_da_cozinha()
    assert cozinha["cozinha"]["bocas_do_fogao"] == 4
    assert {"nome": "forno", "resposta": "não", "detalhe": "quebrou"} in cozinha["cozinha"]["equipamentos"]
    assert cozinha["falta_perguntar"] == []
    assert outra_sessao.resumo_do_cardapio()["cardapio"][0]["preco"] == "R$ 2,50"


def test_arquivo_de_estado_corrompido_nao_derruba_o_servico(tmp_path):
    (tmp_path / "estado.json").write_text("{ isto não é JSON")
    assert Cozinha(tmp_path).estado.itens == []


def test_estado_gravado_antes_das_travas_continua_legivel(cozinha, tmp_path):
    """Um estado.json da versão anterior, sem perfil da cozinha nem campos novos nas receitas."""
    cozinha.registrar_receita("Arroz doce", 6, ARROZ_DOCE)
    arquivo = tmp_path / "dados" / "estado.json"
    dados = json.loads(arquivo.read_text())
    del dados["cozinha"]
    for receita in dados["receitas"].values():
        for campo in ("requisitos", "opiniao", "observacao", "aceita", "preco"):
            del receita[campo]
    arquivo.write_text(json.dumps(dados))

    antiga = Cozinha(tmp_path / "dados")
    analise = antiga.analisar_receita("arroz-doce")
    assert analise["viabilidade"]["status"] == "requisitos_nao_informados"
    assert analise["situacao_do_prato"] == "falta_confirmar_a_cozinha"


def test_estado_da_versao_anterior_separa_as_compras_da_planilha(com_prato, planilha, tmp_path):
    """Até a versão 2 do estado, cada compra era somada à linha da planilha do item."""
    cozinha, prato = com_prato
    cozinha.registrar_compra("Peito de frango", 500, "g", 9, prato)
    cozinha.registrar_compra("Creme de leite", 400, "g", 7, prato)
    arquivo = tmp_path / "dados" / "estado.json"
    dados = json.loads(arquivo.read_text())
    dados["versao"] = 2
    for item in dados["itens"]:
        comprado, pago = Decimal(item.pop("complemento")), Decimal(item.pop("pago_no_complemento"))
        if comprado:
            item["comprado"] = str(Decimal(item["comprado"]) + comprado)
            item["preco_pago"] = str(Decimal(item["preco_pago"] or "0") + pago)
    arquivo.write_text(json.dumps(dados))

    antiga = Cozinha(tmp_path / "dados")
    assert _item(antiga, "frango") == ("2,5 kg", "R$ 14,80/kg", "despensa e compra (custo médio)")  # (28,00 + 9,00) ÷ 2,5 kg
    assert _item(antiga, "creme") == ("400 g", "R$ 17,50/kg", "compra")
    assert antiga.carregar_despensa(str(planilha))["total_pago_pela_despensa"] == "R$ 663,39"
    antiga.remover_compra("c1")
    assert _item(antiga, "frango") == ("2 kg", "R$ 14,00/kg", "despensa")
    antiga.remover_compra("c2")
    assert antiga.consultar_despensa("creme")["ingredientes"] == []
    assert json.loads(arquivo.read_text())["versao"] == 3


def test_carregar_a_mesma_planilha_de_novo_nao_apaga_nada(com_prato, planilha):
    """Um agente que recarrega a planilha ao abrir uma sessão não pode custar as compras à Dona Maria."""
    cozinha, prato = com_prato
    cozinha.definir_embalagem("Cobertura de chocolate", 1, "kg")
    cozinha.registrar_compra("Creme de leite", 400, "g", 7, prato)
    cozinha.registrar_compra("Peito de frango", 1, "kg", 20, prato)

    resposta = cozinha.carregar_despensa(str(planilha))
    assert resposta["ja_estava_carregada"]
    assert resposta["ingredientes"] == 37  # só os da planilha, sem contar o item comprado
    assert resposta["total_pago_pela_despensa"] == "R$ 663,39"  # sem somar as compras
    assert (resposta["comprometido_em_compras"], resposta["saldo"]) == ("R$ 27,00", "R$ 53,00")
    assert resposta["pendencias"] == []
    assert len(cozinha.estado.compras) == 2


def test_planilha_alterada_substitui_a_despensa_descarta_as_compras_e_avisa(com_prato, planilha):
    cozinha, prato = com_prato
    cozinha.registrar_compra("Creme de leite", 400, "g", 7, prato)
    criar_planilha(planilha, despensa=[("Arroz", 5, "kg")], precos=[("Arroz", 5, "kg", 24.9)])

    resposta = cozinha.carregar_despensa(str(planilha))
    assert "ja_estava_carregada" not in resposta
    assert resposta["ingredientes"] == 1
    assert "descartadas" in resposta["avisos"][-1]
    assert resposta["saldo"] == "R$ 80,00"
    assert cozinha.estado.compras == []


def test_os_auxiliares_de_teste_passam_pelas_travas_de_verdade(cozinha):
    """``liberar`` e ``equipar`` usam o caminho público: sem as respostas, a receita fica travada."""
    receita_id = liberar(cozinha, "Arroz doce", 6, ARROZ_DOCE)
    assert cozinha.analisar_receita(receita_id)["situacao_do_prato"] == "falta_confirmar_a_cozinha"
    equipar(cozinha)
    assert cozinha.analisar_receita(receita_id)["situacao_do_prato"] == "pronta_para_aceitar"
