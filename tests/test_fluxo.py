"""Testes das travas do fluxo: a ordem em que um prato chega ao cardápio.

A regra central do desafio é que a Dona Maria não pode comprar ingrediente e descobrir depois que
não consegue cozinhar. Estes testes verificam que o código impõe essa ordem, sem depender de o
modelo se lembrar dela.
"""

import pytest

from conftest import ARROZ_DOCE, COZINHA_BASICA, PRATO_BASE, REQUISITOS_SIMPLES, aceitar, equipar, liberar
from cozinha.erros import EntradaInvalida, PratoNaoLiberado

# Panqueca gratinada: pede o que a despensa tem, menos o creme de leite, e exige da cozinha.
PANQUECA = [
    {"ingrediente": "Farinha de trigo", "quantidade": 200, "unidade": "g"},
    {"ingrediente": "Leite integral", "quantidade": 500, "unidade": "ml"},
    {"ingrediente": "Ovos", "quantidade": 2, "unidade": "un"},
    {"ingrediente": "Carne moída (patinho)", "quantidade": 300, "unidade": "g"},
    {"ingrediente": "Creme de leite", "quantidade": 200, "unidade": "g"},
]
EXIGE = {"equipamentos": ["liquidificador", "forno"], "tecnicas": ["molho béchamel"], "tempo_preparo_min": 60, "bocas_necessarias": 2}
RESPOSTAS_DA_PANQUECA = {
    "equipamentos": [{"nome": "liquidificador", "sim": True}, {"nome": "forno", "sim": True, "detalhe": "forno pequeno"}],
    "tecnicas": [{"nome": "molho béchamel", "sim": True}],
}


def _recusa(operacao, *argumentos) -> PratoNaoLiberado:
    with pytest.raises(PratoNaoLiberado) as erro:
        operacao(*argumentos)
    return erro.value


# ---------------------------------------------------- o caminho completo


def test_caminho_completo_de_um_prato_etapa_por_etapa(cozinha):
    # 1. Receita registrada: nada se sabe da cozinha, então tudo vira pergunta.
    analise = cozinha.registrar_receita("Panqueca gratinada", 4, PANQUECA, "https://exemplo.test/panqueca", **EXIGE)
    receita = analise["receita_id"]
    assert analise["situacao_do_prato"] == "falta_confirmar_a_cozinha"
    assert analise["viabilidade"]["status"] == "falta_perguntar"
    perguntas = [item for item in analise["o_que_falta"] if item.startswith("Perguntar à Dona Maria:")]
    assert len(perguntas) == 8  # 5 básicas + liquidificador, forno e béchamel
    # As perguntas sobre a cozinha vêm antes da opinião, e a compra vem por último.
    ordem = [analise["o_que_falta"].index(item) for item in analise["o_que_falta"]]
    assert ordem == sorted(ordem)
    assert "registrar_opiniao" in analise["o_que_falta"][8]
    assert "Creme de leite" in analise["o_que_falta"][9]

    # 2. Ela responde o básico e o que a receita exige.
    cozinha.perfil_da_cozinha(**COZINHA_BASICA, **RESPOSTAS_DA_PANQUECA)
    analise = cozinha.analisar_receita(receita)
    assert analise["viabilidade"]["status"] == "viavel"
    assert analise["situacao_do_prato"] == "falta_a_opiniao_dela"

    # 3. Ela diz que quer fazer.
    opiniao = cozinha.registrar_opiniao(receita, True, "faço sempre para a família")
    assert opiniao["situacao_do_prato"] == "falta_ingrediente"
    assert cozinha.analisar_receita(receita)["opiniao_da_dona_maria"] == "quer fazer (faço sempre para a família)"

    # 4. Agora, e só agora, a compra é aceita.
    assert cozinha.registrar_compra("Creme de leite", 400, "g", 7, receita)["saldo"] == "R$ 73,00"
    assert cozinha.analisar_receita(receita)["situacao_do_prato"] == "pronta_para_aceitar"

    # 5. Aceitação.
    aceite = cozinha.aceitar_prato(receita)
    assert aceite["situacao_do_prato"] == "aceita_sem_preco"
    assert {"ingrediente": "Ovos", "quantidade": "2 un"} in aceite["reservado_do_estoque"]

    # 6. CMV e preço.
    cmv = cozinha.calcular_cmv(receita)
    # farinha 200 g × 5,15/kg = 1,03; leite 0,5 L × 5,00 = 2,50; ovos 2 × 0,80 = 1,60;
    # carne 300 g × 28,00/kg = 8,40; creme 200 g × 17,50/kg = 3,50
    assert cmv["cmv_total"] == "R$ 17,03"
    assert cmv["cmv_por_porcao"] == "R$ 4,26"
    assert cozinha.cenarios_de_preco(receita)["preco_minimo"]["preco"] == "R$ 4,74"

    # 7. Ela escolhe o preço.
    decisao = cozinha.definir_preco(receita, 9.5)
    assert decisao["situacao_do_prato"] == "no_cardapio"
    assert (decisao["voce_recebe"], decisao["lucro_por_porcao"]) == ("R$ 8,55", "R$ 4,29")  # 9,50 − 0,95 − 4,26
    assert decisao["conta_por_receita"] == "R$ 4,29 × 4 porções = R$ 17,16"

    resumo = cozinha.resumo_do_cardapio()
    assert resumo["pronto_para_lancar"]
    assert [(p["nome"], p["preco"], p["lucro_por_receita"]) for p in resumo["cardapio"]] == [("Panqueca gratinada", "R$ 9,50", "R$ 17,16")]


def test_a_analise_ja_traz_os_custos_para_o_agente_nao_somar_de_cabeca(cozinha):
    """Antes da aceitação o CMV oficial fica travado, mas a prévia de custo vem pronta do código."""
    analise = cozinha.registrar_receita("Panqueca gratinada", 4, PANQUECA, **EXIGE)
    por_ingrediente = {linha["ingrediente"]: linha for linha in analise["ingredientes"]}
    assert por_ingrediente["Farinha de trigo"]["custo"] == "R$ 1,03"
    assert por_ingrediente["Farinha de trigo"]["conta"] == "200 g × R$ 5,15/kg = R$ 1,03"
    assert "custo" not in por_ingrediente["Creme de leite"]  # não está na despensa: não há custo a mostrar
    assert analise["custo_dos_ingredientes"] == {
        "soma": "R$ 13,53",  # 1,03 + 2,50 + 1,60 + 8,40
        "por_porcao": "R$ 3,38",
        "conta_por_porcao": "R$ 13,53 ÷ 4 porções = R$ 3,38",
        "completo": False,
        "aviso": "Soma parcial: ainda não inclui Creme de leite. Não apresente como custo final.",
    }

    completa = cozinha.registrar_receita("Arroz doce", 6, ARROZ_DOCE, **REQUISITOS_SIMPLES)
    assert completa["custo_dos_ingredientes"]["soma"] == "R$ 6,74"
    assert completa["custo_dos_ingredientes"]["completo"]
    assert "depois que o prato for aceito" in completa["custo_dos_ingredientes"]["aviso"]


# ---------------------------------------------------- perfil da cozinha


def test_perfil_lista_o_que_falta_perguntar_sem_repetir_assunto(cozinha):
    cozinha.registrar_receita("Panqueca gratinada", 4, PANQUECA, **EXIGE)
    cozinha.registrar_receita(
        "Escondidinho",
        4,
        PRATO_BASE,
        equipamentos=["forno", "espremedor de batata"],
        tecnicas=[],
        tempo_preparo_min=50,
        bocas_necessarias=1,
        condicoes=["geladeira"],
    )

    pendentes = cozinha.perfil_da_cozinha()["falta_perguntar"]
    por_assunto = {item["sobre"]: item for item in pendentes}
    # O básico vem primeiro e vale para qualquer prato; "geladeira" do escondidinho não gera pergunta nova.
    assert [item["sobre"] for item in pendentes[:5]] == [
        "bocas do fogão",
        "tempo por preparo",
        "gás",
        "energia elétrica",
        "espaço na geladeira",
    ]
    assert all(item["necessario_para"] == ["qualquer prato"] for item in pendentes[:5])
    assert "geladeira" not in por_assunto
    # O forno é pedido pelas duas receitas e aparece uma vez só.
    assert por_assunto["forno"]["necessario_para"] == ["Panqueca gratinada", "Escondidinho"]
    assert por_assunto["espremedor de batata"]["necessario_para"] == ["Escondidinho"]
    assert len(pendentes) == 9  # 5 básicas + liquidificador, forno, béchamel e espremedor

    resposta = cozinha.perfil_da_cozinha(bocas_do_fogao=4, equipamentos=[{"nome": "forno", "sim": True}])
    assert len(resposta["falta_perguntar"]) == 7
    assert resposta["cozinha"]["bocas_do_fogao"] == 4
    assert resposta["cozinha"]["tempo_maximo_por_preparo_min"] == "ainda não perguntado"
    assert resposta["cozinha"]["equipamentos"] == [{"nome": "forno", "resposta": "sim"}]


def test_receita_descartada_ou_aceita_nao_gera_mais_perguntas(equipada):
    cozinha = equipada
    cozinha.registrar_receita("Panqueca gratinada", 4, PANQUECA, **EXIGE)
    assert len(cozinha.perfil_da_cozinha()["falta_perguntar"]) == 3
    cozinha.registrar_opiniao("panqueca-gratinada", False, "dá muito trabalho")
    assert cozinha.perfil_da_cozinha()["falta_perguntar"] == []


@pytest.mark.parametrize(
    "argumentos, trecho",
    [
        ({"equipamentos": [{"nome": "forno", "sim": "talvez"}]}, "verdadeiro ou falso"),
        ({"equipamentos": [{"nome": "forno"}]}, "verdadeiro ou falso"),
        ({"tecnicas": [{"nome": "  ", "sim": True}]}, "precisa de 'nome'"),
        ({"bocas_do_fogao": -1}, "maior ou igual a 0"),
        ({"bocas_do_fogao": 2.5}, "número inteiro"),
        ({"tempo_maximo_por_preparo_min": 0}, "maior ou igual a 1"),
        ({"tempo_maximo_por_preparo_min": "bastante"}, "número inteiro"),
    ],
)
def test_resposta_invalida_nao_e_registrada(cozinha, argumentos, trecho):
    with pytest.raises(EntradaInvalida, match=trecho):
        cozinha.perfil_da_cozinha(**{"condicoes": [{"nome": "gás", "sim": True}], **argumentos})
    assert cozinha.perfil_da_cozinha()["cozinha"]["condicoes"] == []  # nem a parte válida entrou


def test_exigencias_da_receita_vem_todas_ou_nenhuma(cozinha):
    with pytest.raises(EntradaInvalida, match="tecnicas, tempo_preparo_min, bocas_necessarias"):
        cozinha.registrar_receita("Pela metade", 2, PRATO_BASE, equipamentos=["forno"])
    with pytest.raises(EntradaInvalida, match="maior ou igual a 1"):
        cozinha.registrar_receita("Tempo zero", 2, PRATO_BASE, equipamentos=[], tecnicas=[], tempo_preparo_min=0, bocas_necessarias=0)

    sem_exigencias = cozinha.registrar_receita("Sem exigências informadas", 2, PRATO_BASE)
    assert sem_exigencias["viabilidade"]["status"] == "requisitos_nao_informados"
    assert "registre-a de novo" in sem_exigencias["o_que_falta"][0]


# ------------------------------------------------------- trava da compra


def test_compra_recusada_enquanto_ha_pergunta_sem_resposta(cozinha):
    cozinha.registrar_receita("Panqueca gratinada", 4, PANQUECA, **EXIGE)
    cozinha.registrar_opiniao("panqueca-gratinada", True)

    erro = _recusa(cozinha.registrar_compra, "Creme de leite", 400, "g", 7, "panqueca-gratinada")
    assert "arriscar o orçamento" in erro.mensagem
    assert len(erro.detalhes["o_que_falta"]) == 8
    assert all(item.startswith("Perguntar à Dona Maria:") for item in erro.detalhes["o_que_falta"])
    assert cozinha.estado.compras == [] and cozinha.estado.saldo == 80

    # Responder quase tudo não basta: uma pergunta em aberto mantém a trava.
    cozinha.perfil_da_cozinha(**COZINHA_BASICA, equipamentos=RESPOSTAS_DA_PANQUECA["equipamentos"])
    erro = _recusa(cozinha.registrar_compra, "Creme de leite", 400, "g", 7, "panqueca-gratinada")
    assert erro.detalhes["o_que_falta"] == ["Perguntar à Dona Maria: A senhora tem prática com molho béchamel?"]

    cozinha.perfil_da_cozinha(tecnicas=RESPOSTAS_DA_PANQUECA["tecnicas"])
    assert cozinha.registrar_compra("Creme de leite", 400, "g", 7, "panqueca-gratinada")["ok"]


def test_compra_recusada_quando_ha_impedimento(equipada):
    cozinha = equipada
    cozinha.perfil_da_cozinha(
        equipamentos=[{"nome": "liquidificador", "sim": True}, {"nome": "forno", "sim": False}], tecnicas=RESPOSTAS_DA_PANQUECA["tecnicas"]
    )
    liberar(cozinha, "Panqueca gratinada", 4, PANQUECA, **EXIGE)

    assert cozinha.analisar_receita("panqueca-gratinada")["situacao_do_prato"] == "inviavel"
    erro = _recusa(cozinha.registrar_compra, "Creme de leite", 400, "g", 7, "panqueca-gratinada")
    assert erro.detalhes["o_que_falta"] == ["Impedimento: A receita exige forno, e a Dona Maria disse que não tem."]
    assert cozinha.estado.saldo == 80


def test_compra_recusada_sem_a_opiniao_dela(equipada):
    equipada.registrar_receita("Prato base", 4, PRATO_BASE, **REQUISITOS_SIMPLES)
    erro = _recusa(equipada.registrar_compra, "Creme de leite", 400, "g", 7, "prato-base")
    assert "registrar_opiniao" in erro.como_resolver
    equipada.registrar_opiniao("prato-base", False, "não gosto")
    _recusa(equipada.registrar_compra, "Creme de leite", 400, "g", 7, "prato-base")
    assert equipada.estado.compras == []


def test_compra_recusada_para_receita_sem_exigencias_informadas(equipada):
    equipada.registrar_receita("Sem exigências", 4, PRATO_BASE)
    equipada.registrar_opiniao("sem-exigencias", True)
    erro = _recusa(equipada.registrar_compra, "Creme de leite", 400, "g", 7, "sem-exigencias")
    assert "equipamentos, tecnicas, tempo_preparo_min e bocas_necessarias" in erro.detalhes["o_que_falta"][0]


@pytest.mark.parametrize("receita_id", ["", "   "])
def test_toda_compra_precisa_dizer_para_qual_receita_e(equipada, receita_id):
    with pytest.raises(EntradaInvalida, match="para qual receita"):
        equipada.registrar_compra("Creme de leite", 400, "g", 7, receita_id)


# ----------------------------------------------------- trava da aceitação


def test_aceitar_recusa_e_devolve_o_que_falta(cozinha):
    cozinha.registrar_receita("Panqueca gratinada", 4, PANQUECA, **EXIGE)
    erro = _recusa(cozinha.aceitar_prato, "panqueca-gratinada")
    assert erro.detalhes["situacao_do_prato"] == "falta_confirmar_a_cozinha"
    assert len(erro.detalhes["o_que_falta"]) == 10
    assert not cozinha.estado.receitas["panqueca-gratinada"].aceita


def test_aceitar_exige_ingredientes_garantidos(equipada):
    cozinha = equipada
    cozinha.perfil_da_cozinha(**RESPOSTAS_DA_PANQUECA)
    liberar(cozinha, "Panqueca gratinada", 4, PANQUECA, **EXIGE)
    erro = _recusa(cozinha.aceitar_prato, "panqueca-gratinada")
    assert erro.detalhes["situacao_do_prato"] == "falta_ingrediente"
    assert len(erro.detalhes["o_que_falta"]) == 1 and "Creme de leite" in erro.detalhes["o_que_falta"][0]


def test_aceitar_duas_vezes_nao_muda_nada(equipada):
    aceitar(equipada, "Arroz doce", 6, ARROZ_DOCE)
    assert equipada.aceitar_prato("arroz-doce")["situacao_do_prato"] == "aceita_sem_preco"


def test_cmv_e_preco_so_depois_de_aceitar(equipada):
    liberar(equipada, "Arroz doce", 6, ARROZ_DOCE)  # tudo certo, só falta aceitar
    for operacao, argumentos in (
        (equipada.calcular_cmv, ()),
        (equipada.cenarios_de_preco, ()),
        (equipada.avaliar_preco, (3,)),
        (equipada.definir_preco, (3,)),
    ):
        erro = _recusa(operacao, "arroz-doce", *argumentos)
        assert erro.detalhes["situacao_do_prato"] == "pronta_para_aceitar"
        assert "aceitar_prato" in erro.detalhes["o_que_falta"][0]


def test_cmv_recusado_diz_em_que_ponto_o_prato_esta(cozinha):
    cozinha.registrar_receita("Arroz doce", 6, ARROZ_DOCE, **REQUISITOS_SIMPLES)
    erro = _recusa(cozinha.calcular_cmv, "arroz-doce")
    assert erro.detalhes["situacao_do_prato"] == "falta_confirmar_a_cozinha"
    assert "Quantas bocas tem o seu fogão?" in erro.detalhes["o_que_falta"][0]


# ------------------------------------------------- estoque compartilhado


def test_pratos_aceitos_disputam_o_mesmo_estoque(equipada):
    cozinha = equipada
    aceitar(cozinha, "Frango ensopado", 6, [{"ingrediente": "Peito de frango", "quantidade": 1.5, "unidade": "kg"}])  # há 2 kg

    liberar(cozinha, "Frango grelhado", 4, [{"ingrediente": "Peito de frango", "quantidade": 1, "unidade": "kg"}])
    analise = cozinha.analisar_receita("frango-grelhado")
    linha = analise["ingredientes"][0]
    assert linha["situacao"] == "estoque_insuficiente"
    assert linha["falta"] == "500 g"
    assert "1,5 kg já estão reservados para pratos aceitos" in linha["mensagem"]
    assert _recusa(cozinha.aceitar_prato, "frango-grelhado").detalhes["situacao_do_prato"] == "falta_ingrediente"

    # O prato já aceito continua com o estoque dele garantido.
    assert cozinha.calcular_cmv("frango-ensopado")["cmv_total"] == "R$ 21,00"  # 1,5 kg × 14,00

    # Comprar a diferença resolve; o custo do segundo prato usa o custo médio.
    cozinha.registrar_compra("Peito de frango", 500, "g", 9, "frango-grelhado")
    cozinha.aceitar_prato("frango-grelhado")
    assert cozinha.calcular_cmv("frango-grelhado")["cmv_total"] == "R$ 14,80"  # 1 kg × (28 + 9) ÷ 2,5 kg


def test_receita_que_nao_foi_aceita_nao_reserva_estoque(equipada):
    liberar(equipada, "Frango ensopado", 6, [{"ingrediente": "Peito de frango", "quantidade": 1.5, "unidade": "kg"}])
    liberar(equipada, "Frango grelhado", 4, [{"ingrediente": "Peito de frango", "quantidade": 1, "unidade": "kg"}])
    assert equipada.analisar_receita("frango-grelhado")["tem_tudo"]


# ------------------------------------------------- desistir e alterar


def test_impedimento_pode_ser_revertido_por_uma_resposta_nova(equipada):
    cozinha = equipada
    cozinha.perfil_da_cozinha(
        equipamentos=[{"nome": "liquidificador", "sim": True}, {"nome": "forno", "sim": False}], tecnicas=RESPOSTAS_DA_PANQUECA["tecnicas"]
    )
    liberar(cozinha, "Panqueca gratinada", 4, PANQUECA, **EXIGE)
    assert cozinha.analisar_receita("panqueca-gratinada")["situacao_do_prato"] == "inviavel"

    cozinha.perfil_da_cozinha(equipamentos=[{"nome": "forno", "sim": True, "detalhe": "vai usar o da filha"}])
    analise = cozinha.analisar_receita("panqueca-gratinada")
    assert analise["situacao_do_prato"] == "falta_ingrediente"
    forno = next(v for v in analise["viabilidade"]["verificacoes"] if v["nome"] == "forno")
    assert forno == {"tipo": "equipamento", "nome": "forno", "resultado": "atendido", "mensagem": "Ela confirmou (vai usar o da filha)."}


def test_desistir_tira_do_cardapio_e_lembra_das_compras(equipada):
    cozinha = equipada
    receita = liberar(cozinha, "Creme batido", 4, [{"ingrediente": "Creme de leite", "quantidade": 200, "unidade": "g"}])
    cozinha.registrar_compra("Creme de leite", 400, "g", 7, receita)
    cozinha.aceitar_prato(receita)
    cozinha.definir_preco(receita, 5)  # CMV por porção: 3,50 ÷ 4 = 0,88

    # Enquanto o prato está aceito, a compra dele não pode ser desfeita.
    assert "registrar_opiniao" in _recusa(cozinha.remover_compra, "c1").como_resolver

    desistencia = cozinha.registrar_opiniao(receita, False, "mudou de ideia")
    assert desistencia["situacao_do_prato"] == "descartada"
    assert desistencia["saiu_do_cardapio"]
    assert "c1" in desistencia["aviso"]
    assert cozinha.estado.receitas[receita].preco is None
    assert cozinha.remover_compra("c1")["saldo"] == "R$ 80,00"

    resumo = cozinha.resumo_do_cardapio()
    assert resumo["cardapio"] == [] and not resumo["pronto_para_lancar"]
    assert resumo["descartadas"] == [{"nome": "Creme batido", "motivo": "mudou de ideia"}]


def test_alterar_a_receita_desfaz_a_aceitacao_e_mantem_a_opiniao(equipada):
    aceitar(equipada, "Arroz doce", 6, ARROZ_DOCE)
    equipada.definir_preco("arroz-doce", 2.5)

    alterada = equipada.registrar_receita("Arroz doce", 8, ARROZ_DOCE, **REQUISITOS_SIMPLES)  # rendimento mudou
    assert "desfeitos" in alterada["aviso"]
    assert alterada["situacao_do_prato"] == "pronta_para_aceitar"  # a opinião dela continua valendo
    assert equipada.estado.receitas["arroz-doce"].preco is None
    _recusa(equipada.calcular_cmv, "arroz-doce")


# ---------------------------------------------------------- preço e cardápio


def test_preco_abaixo_do_minimo_nao_e_registrado(equipada):
    aceitar(equipada, "Arroz doce", 6, ARROZ_DOCE)
    with pytest.raises(EntradaInvalida, match="abaixo do preço mínimo de R\\$ 1,25") as erro:
        equipada.definir_preco("arroz-doce", 1.20)
    assert erro.value.detalhes["preco_minimo"] == "R$ 1,25"
    assert equipada.estado.receitas["arroz-doce"].preco is None

    decisao = equipada.definir_preco("arroz-doce", 1.25)  # exatamente o mínimo é aceito: não dá prejuízo
    assert decisao["lucro_por_porcao"] == "R$ 0,00"


def test_a_dona_maria_pode_trocar_o_preco(equipada):
    aceitar(equipada, "Arroz doce", 6, ARROZ_DOCE)
    equipada.definir_preco("arroz-doce", 2.5)
    decisao = equipada.definir_preco("arroz-doce", 4)
    assert (decisao["preco_definido"], decisao["lucro_por_porcao"], decisao["margem"]) == ("R$ 4,00", "R$ 2,48", "62%")
    assert decisao["lucro_por_receita"] == "R$ 14,88"


def test_resumo_separa_cardapio_andamento_e_descartadas(equipada):
    cozinha = equipada
    aceitar(cozinha, "Arroz doce", 6, ARROZ_DOCE)
    cozinha.definir_preco("arroz-doce", 2.5)
    aceitar(cozinha, "Alho frito", 2, [{"ingrediente": "Alho", "quantidade": 10, "unidade": "dentes"}])
    cozinha.registrar_receita("Panqueca gratinada", 4, PANQUECA, **EXIGE)
    cozinha.registrar_receita("Prato base", 4, PRATO_BASE, **REQUISITOS_SIMPLES)
    cozinha.registrar_opiniao("prato-base", False)

    resumo = cozinha.resumo_do_cardapio()
    assert [(p["nome"], p["situacao_do_prato"], p["preco"]) for p in resumo["cardapio"]] == [
        ("Arroz doce", "no_cardapio", "R$ 2,50"),
        ("Alho frito", "aceita_sem_preco", "ainda não definido"),
    ]
    assert resumo["cardapio"][0]["lucro_por_receita"] == "R$ 6,78"  # 1,13 × 6
    assert not resumo["pronto_para_lancar"]  # falta o preço do alho frito
    assert [(p["nome"], p["situacao_do_prato"]) for p in resumo["em_andamento"]] == [("Panqueca gratinada", "falta_confirmar_a_cozinha")]
    assert resumo["descartadas"] == [{"nome": "Prato base", "motivo": "a Dona Maria não quis fazer"}]

    cozinha.definir_preco("alho-frito", 3)
    assert cozinha.resumo_do_cardapio()["pronto_para_lancar"]


def test_cardapio_vazio_nao_esta_pronto(equipada):
    resumo = equipada.resumo_do_cardapio()
    assert resumo["cardapio"] == [] and not resumo["pronto_para_lancar"]


def test_alerta_de_condicao_basica_nao_impede_mas_aparece(cozinha):
    equipar(cozinha, condicoes=[*COZINHA_BASICA["condicoes"][:2], {"nome": "espaço na geladeira", "sim": False, "detalhe": "está cheia"}])
    liberar(cozinha, "Arroz doce", 6, ARROZ_DOCE)
    analise = cozinha.analisar_receita("arroz-doce")
    assert analise["situacao_do_prato"] == "pronta_para_aceitar"
    assert "espaço na geladeira (está cheia)" in analise["viabilidade"]["alertas"][0]


# ------------------------------------------- o custo muda depois do preço

FRANGO_ENSOPADO = [{"ingrediente": "Peito de frango", "quantidade": 1, "unidade": "kg"}]  # 4 porções: R$ 14,00, R$ 3,50 cada
FRANGO_GRELHADO = [{"ingrediente": "Peito de frango", "quantidade": 1.5, "unidade": "kg"}]


def test_compra_que_encarece_um_prato_com_preco_avisa_e_tira_do_pronto(equipada):
    """Preço definido perto do mínimo; depois ela compra mais frango, bem mais caro, para outro prato."""
    cozinha = equipada
    aceitar(cozinha, "Frango ensopado", 4, FRANGO_ENSOPADO)
    assert cozinha.definir_preco("frango-ensopado", 4)["lucro_por_porcao"] == "R$ 0,10"  # 3,60 − 3,50
    assert cozinha.resumo_do_cardapio()["pronto_para_lancar"]

    liberar(cozinha, "Frango grelhado", 4, FRANGO_GRELHADO)
    compra = cozinha.registrar_compra("Peito de frango", 500, "g", 30, "frango-grelhado")
    assert compra["custo_unitario"] == "R$ 23,20/kg"  # (28,00 + 30,00) ÷ 2,5 kg
    (alterado,) = compra["pratos_com_custo_alterado"]
    assert (alterado["nome"], alterado["situacao_do_prato"]) == ("Frango ensopado", "preco_abaixo_do_minimo")
    assert (alterado["cmv_por_porcao_antes"], alterado["cmv_por_porcao_agora"]) == ("R$ 3,50", "R$ 5,80")
    assert "R$ 4,00 ficou abaixo do mínimo de R$ 6,45" in alterado["aviso"]

    resumo = cozinha.resumo_do_cardapio()
    prato = resumo["cardapio"][0]
    assert not resumo["pronto_para_lancar"]
    assert (prato["situacao_do_prato"], prato["lucro_por_porcao"]) == ("preco_abaixo_do_minimo", "-R$ 2,20")
    assert "definir_preco" in prato["o_que_falta"][0]
    assert cozinha.consultar_despensa()["receitas_registradas"][0]["situacao_do_prato"] == "preco_abaixo_do_minimo"

    # O preço novo passa pela mesma trava do mínimo, agora com o custo novo.
    with pytest.raises(EntradaInvalida, match="abaixo do preço mínimo de R\\$ 6,45"):
        cozinha.definir_preco("frango-ensopado", 6)
    assert cozinha.definir_preco("frango-ensopado", 9)["situacao_do_prato"] == "no_cardapio"
    resumo = cozinha.resumo_do_cardapio()
    assert resumo["pronto_para_lancar"] and "o_que_falta" not in resumo["cardapio"][0]


def test_compra_que_muda_o_custo_sem_derrubar_o_preco_so_avisa(equipada):
    cozinha = equipada
    aceitar(cozinha, "Frango ensopado", 4, FRANGO_ENSOPADO)
    cozinha.definir_preco("frango-ensopado", 9)
    liberar(cozinha, "Frango grelhado", 4, FRANGO_GRELHADO)

    (alterado,) = cozinha.registrar_compra("Peito de frango", 500, "g", 9, "frango-grelhado")["pratos_com_custo_alterado"]
    assert (alterado["situacao_do_prato"], alterado["cmv_por_porcao_agora"]) == ("no_cardapio", "R$ 3,70")  # 1 kg × 14,80 ÷ 4
    assert alterado["aviso"] == (
        "O preço de R$ 9,00 continua acima do mínimo (R$ 4,12), mas o lucro por porção passou a R$ 4,40. Avise a Dona Maria."
    )
    assert cozinha.resumo_do_cardapio()["pronto_para_lancar"]

    # Desfazer a compra devolve o custo, e isso também é avisado.
    (alterado,) = cozinha.remover_compra("c1")["pratos_com_custo_alterado"]
    assert (alterado["cmv_por_porcao_antes"], alterado["cmv_por_porcao_agora"]) == ("R$ 3,70", "R$ 3,50")


def test_mudanca_que_nao_toca_um_prato_aceito_nao_gera_aviso(equipada):
    cozinha = equipada
    aceitar(cozinha, "Frango ensopado", 4, FRANGO_ENSOPADO)
    liberar(cozinha, "Prato base", 4, PRATO_BASE)
    assert "pratos_com_custo_alterado" not in cozinha.registrar_compra("Creme de leite", 400, "g", 7, "prato-base")
    assert "pratos_com_custo_alterado" not in cozinha.definir_conversao("Alho", "dente", 8)
    assert "pratos_com_custo_alterado" not in cozinha.remover_compra("c1")


def test_compra_que_muda_o_custo_de_prato_ainda_sem_preco(equipada):
    cozinha = equipada
    aceitar(cozinha, "Frango ensopado", 4, FRANGO_ENSOPADO)
    liberar(cozinha, "Frango grelhado", 4, FRANGO_GRELHADO)
    (alterado,) = cozinha.registrar_compra("Peito de frango", 500, "g", 9, "frango-grelhado")["pratos_com_custo_alterado"]
    assert alterado["situacao_do_prato"] == "aceita_sem_preco"
    assert alterado["aviso"] == "O preço ainda não foi definido; os cenários já usam o custo novo."
    assert cozinha.cenarios_de_preco("frango-ensopado")["cmv_por_porcao"] == "R$ 3,70"


def test_medida_corrigida_encarece_o_prato_aceito(equipada):
    """A Dona Maria diz que o dente de alho dela pesa 8 g, não 5 g, depois de o preço estar definido."""
    cozinha = equipada
    aceitar(cozinha, "Alho frito", 1, [{"ingrediente": "Alho", "quantidade": 10, "unidade": "dentes"}])  # 50 g × 20,00/kg
    cozinha.definir_preco("alho-frito", 1.5)  # mínimo de 1,12
    (alterado,) = cozinha.definir_conversao("Alho", "dente", 8)["pratos_com_custo_alterado"]
    assert (alterado["cmv_por_porcao_antes"], alterado["cmv_por_porcao_agora"]) == ("R$ 1,00", "R$ 1,60")
    assert alterado["situacao_do_prato"] == "preco_abaixo_do_minimo"  # 1,50 < 1,60 ÷ 0,90 = 1,78
    assert not cozinha.resumo_do_cardapio()["pronto_para_lancar"]


def test_desfazer_compra_que_garantia_um_prato_aceito_e_avisado(equipada):
    """O frango comprado para um prato ainda não aceito era o que completava o estoque de outro, já aceito."""
    cozinha = equipada
    liberar(cozinha, "Frango grelhado", 2, [{"ingrediente": "Peito de frango", "quantidade": 300, "unidade": "g"}])
    cozinha.registrar_compra("Peito de frango", 500, "g", 9, "frango-grelhado")
    aceitar(cozinha, "Frango de festa", 8, [{"ingrediente": "Peito de frango", "quantidade": 2.2, "unidade": "kg"}])

    (alterado,) = cozinha.remover_compra("c1")["pratos_com_custo_alterado"]
    assert alterado["nome"] == "Frango de festa"
    assert alterado["aviso"].startswith("O prato ficou sem algum ingrediente garantido")
    assert "pendencia" in cozinha.resumo_do_cardapio()["cardapio"][0]


def test_compra_de_item_novo_que_confunde_o_nome_de_um_prato_aceito_e_avisada(equipada):
    """O prato aceito pedia "frango", que só casava com o peito; com a coxa na despensa, o nome fica ambíguo."""
    cozinha = equipada
    aceitar(cozinha, "Frango ensopado", 4, [{"ingrediente": "frango", "quantidade": 1, "unidade": "kg"}])
    liberar(cozinha, "Prato base", 4, PRATO_BASE)
    (alterado,) = cozinha.registrar_compra("Coxa de frango", 1, "kg", 12, "prato-base")["pratos_com_custo_alterado"]
    assert alterado["nome"] == "Frango ensopado"
    assert alterado["aviso"].startswith("O prato ficou sem algum ingrediente garantido")
