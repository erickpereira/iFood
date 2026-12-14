"""Testes da regra de viabilidade: cada exigência é atendida, impedimento ou desconhecida."""

import pytest

from cozinha.viabilidade import (
    ATENDIDO,
    CONDICAO,
    DESCONHECIDO,
    EQUIPAMENTO,
    FALTA_PERGUNTAR,
    IMPEDIMENTO,
    INVIAVEL,
    REQUISITOS_NAO_INFORMADOS,
    TECNICA,
    VIAVEL,
    PerfilCozinha,
    Requisitos,
    avaliar,
    chave,
    perguntas_basicas,
)

LASANHA = Requisitos(equipamentos=["forno", "assadeira"], tecnicas=["molho béchamel"], tempo_preparo_min=90, bocas_necessarias=2)


def perfil_com_o_basico(bocas: int = 4, tempo: int = 120) -> PerfilCozinha:
    perfil = PerfilCozinha(bocas_do_fogao=bocas, tempo_maximo_min=tempo)
    for nome in ("gás", "energia elétrica", "espaço na geladeira"):
        perfil.registrar(CONDICAO, nome, True)
    return perfil


def perfil_que_faz_lasanha() -> PerfilCozinha:
    perfil = perfil_com_o_basico()
    perfil.registrar(EQUIPAMENTO, "forno", True)
    perfil.registrar(EQUIPAMENTO, "assadeira", True)
    perfil.registrar(TECNICA, "molho béchamel", True)
    return perfil


def resultados(viabilidade) -> dict:
    return {v.nome: v.resultado for v in viabilidade.verificacoes}


# ------------------------------------------------------------------ chaves


@pytest.mark.parametrize(
    "tipo, nomes",
    [
        (EQUIPAMENTO, ["air fryer", "Airfryer", "fritadeira elétrica", "fritadeira sem óleo"]),
        (EQUIPAMENTO, ["micro-ondas", "microondas", "forno micro-ondas"]),
        (EQUIPAMENTO, ["panela de pressão", "Panelas de pressão", "pressão"]),
        (EQUIPAMENTO, ["fogão", "fogão a gás", "cooktop"]),
        (TECNICA, ["molho béchamel", "béchamel", "molho branco"]),
        (TECNICA, ["ponto de carne", "pontos de carne", "ponto da carne"]),
        (CONDICAO, ["espaço na geladeira", "geladeira", "refrigeração"]),
        (CONDICAO, ["energia elétrica", "energia", "luz"]),
        (CONDICAO, ["gás", "botijão", "gás de cozinha"]),
    ],
)
def test_nomes_diferentes_para_a_mesma_coisa_tem_a_mesma_chave(tipo, nomes):
    assert len({chave(nome, tipo) for nome in nomes}) == 1


def test_coisas_diferentes_nao_se_confundem():
    assert chave("forno", EQUIPAMENTO) != chave("micro-ondas", EQUIPAMENTO)
    assert chave("geladeira", EQUIPAMENTO) != chave("geladeira", CONDICAO)  # ter geladeira não é ter espaço nela


# ---------------------------------------------------------------- avaliar


def test_sem_exigencias_informadas_nao_ha_o_que_avaliar():
    assert avaliar(None, perfil_que_faz_lasanha()).status == REQUISITOS_NAO_INFORMADOS


def test_cozinha_desconhecida_vira_perguntas_nunca_um_sim():
    viabilidade = avaliar(LASANHA, PerfilCozinha())
    assert viabilidade.status == FALTA_PERGUNTAR
    assert set(resultados(viabilidade).values()) == {DESCONHECIDO}
    # 5 básicas (bocas, tempo, gás, energia, geladeira) + forno, assadeira e béchamel
    assert len(viabilidade.perguntas) == 8
    assert "Quantas bocas tem o seu fogão?" in viabilidade.perguntas
    assert "A senhora tem forno?" in viabilidade.perguntas
    assert "A senhora tem prática com molho béchamel?" in viabilidade.perguntas
    assert viabilidade.impedimentos == []


def test_tudo_confirmado_e_viavel():
    viabilidade = avaliar(LASANHA, perfil_que_faz_lasanha())
    assert viabilidade.status == VIAVEL
    assert set(resultados(viabilidade).values()) == {ATENDIDO}
    assert viabilidade.perguntas == viabilidade.impedimentos == viabilidade.alertas == []


def test_uma_resposta_que_falta_basta_para_nao_ser_viavel():
    perfil = perfil_que_faz_lasanha()
    del perfil.tecnicas[chave("molho béchamel", TECNICA)]
    viabilidade = avaliar(LASANHA, perfil)
    assert viabilidade.status == FALTA_PERGUNTAR
    assert viabilidade.perguntas == ["A senhora tem prática com molho béchamel?"]


@pytest.mark.parametrize("tipo, nome, trecho", [(EQUIPAMENTO, "forno", "não tem"), (TECNICA, "molho béchamel", "não domina")])
def test_um_nao_torna_a_receita_inviavel(tipo, nome, trecho):
    perfil = perfil_que_faz_lasanha()
    perfil.registrar(tipo, nome, False, "disse na conversa")
    viabilidade = avaliar(LASANHA, perfil)
    assert viabilidade.status == INVIAVEL
    assert resultados(viabilidade)[nome] == IMPEDIMENTO
    assert nome in viabilidade.impedimentos[0] and trecho in viabilidade.impedimentos[0]
    assert "(disse na conversa)" in viabilidade.impedimentos[0]


def test_impedimento_prevalece_sobre_pergunta_pendente():
    perfil = PerfilCozinha()
    perfil.registrar(EQUIPAMENTO, "forno", False)
    viabilidade = avaliar(LASANHA, perfil)
    assert viabilidade.status == INVIAVEL
    assert viabilidade.perguntas  # ainda há desconhecidos, mas não adianta perguntar: já não dá


def test_resposta_nova_substitui_a_anterior():
    perfil = perfil_que_faz_lasanha()
    perfil.registrar(EQUIPAMENTO, "forno", False)
    assert avaliar(LASANHA, perfil).status == INVIAVEL
    perfil.registrar(EQUIPAMENTO, "forno", True, "a vizinha empresta")
    assert avaliar(LASANHA, perfil).status == VIAVEL


def test_resposta_com_outro_nome_atende_a_exigencia():
    perfil = perfil_com_o_basico()
    perfil.registrar(EQUIPAMENTO, "airfryer", True)
    receita = Requisitos(equipamentos=["air fryer"], tempo_preparo_min=20, bocas_necessarias=0)
    assert avaliar(receita, perfil).status == VIAVEL


# ----------------------------------------------------------- fogão e tempo


def test_bocas_simultaneas_acima_do_fogao_impedem():
    receita = Requisitos(tempo_preparo_min=30, bocas_necessarias=3)
    viabilidade = avaliar(receita, perfil_com_o_basico(bocas=2))
    assert viabilidade.status == INVIAVEL
    assert viabilidade.impedimentos == ["A receita usa 3 boca(s) ao mesmo tempo e o fogão da Dona Maria tem 2."]
    assert avaliar(receita, perfil_com_o_basico(bocas=3)).status == VIAVEL


def test_fogao_na_lista_de_equipamentos_conta_como_uma_boca():
    receita = Requisitos(equipamentos=["fogão"], tempo_preparo_min=30, bocas_necessarias=0)
    assert avaliar(receita, perfil_com_o_basico(bocas=0)).status == INVIAVEL  # ela não tem fogão
    viabilidade = avaliar(receita, perfil_com_o_basico(bocas=1))
    assert viabilidade.status == VIAVEL
    assert "fogão" not in resultados(viabilidade)  # avaliado pelas bocas, não perguntado de novo


def test_receita_sem_fogao_cabe_em_cozinha_sem_fogao():
    receita = Requisitos(equipamentos=["liquidificador"], tempo_preparo_min=10, bocas_necessarias=0)
    perfil = perfil_com_o_basico(bocas=0)
    perfil.registrar(EQUIPAMENTO, "liquidificador", True)
    assert avaliar(receita, perfil).status == VIAVEL


def test_tempo_de_preparo_acima_do_disponivel_impede():
    receita = Requisitos(tempo_preparo_min=150, bocas_necessarias=1)
    viabilidade = avaliar(receita, perfil_com_o_basico(tempo=120))
    assert viabilidade.status == INVIAVEL
    assert viabilidade.impedimentos == ["O preparo leva 150 min e a Dona Maria tem até 120 min por preparo."]
    assert avaliar(Requisitos(tempo_preparo_min=120, bocas_necessarias=1), perfil_com_o_basico(tempo=120)).status == VIAVEL


# ------------------------------------------------------ condições básicas


def test_condicao_basica_negativa_alerta_mas_nao_barra_quem_nao_depende_dela():
    perfil = perfil_com_o_basico()
    perfil.registrar(CONDICAO, "espaço na geladeira", False, "geladeira pequena e cheia")
    viabilidade = avaliar(Requisitos(tempo_preparo_min=30, bocas_necessarias=1), perfil)
    assert viabilidade.status == VIAVEL
    assert len(viabilidade.alertas) == 1
    assert "espaço na geladeira (geladeira pequena e cheia)" in viabilidade.alertas[0]


def test_condicao_basica_negativa_barra_a_receita_que_depende_dela():
    perfil = perfil_com_o_basico()
    perfil.registrar(CONDICAO, "espaço na geladeira", False)
    pudim = Requisitos(tempo_preparo_min=60, bocas_necessarias=1, condicoes=["geladeira"])  # outro nome, mesma condição
    viabilidade = avaliar(pudim, perfil)
    assert viabilidade.status == INVIAVEL
    assert viabilidade.alertas == []
    sobre_geladeira = [v for v in viabilidade.verificacoes if chave(v.nome, CONDICAO) == "espaco geladeira"]
    assert len(sobre_geladeira) == 1  # uma verificação só, não a básica e a da receita


def test_condicao_basica_exigida_e_desconhecida_usa_a_pergunta_basica():
    pudim = Requisitos(tempo_preparo_min=60, bocas_necessarias=1, condicoes=["espaço na geladeira"])
    viabilidade = avaliar(pudim, PerfilCozinha(bocas_do_fogao=4, tempo_maximo_min=120))
    assert sum("geladeira" in pergunta for pergunta in viabilidade.perguntas) == 1
    assert "Tem espaço na geladeira para guardar os ingredientes e os pratos prontos?" in viabilidade.perguntas


def test_condicao_extra_da_receita_tambem_e_perguntada():
    sorvete = Requisitos(tempo_preparo_min=30, bocas_necessarias=0, condicoes=["freezer"])
    viabilidade = avaliar(sorvete, perfil_com_o_basico())
    assert viabilidade.status == FALTA_PERGUNTAR
    assert viabilidade.perguntas == ["A senhora consegue contar com freezer na sua cozinha?"]


def test_perguntas_basicas():
    assert [v.nome for v in perguntas_basicas(PerfilCozinha())] == [
        "bocas do fogão",
        "tempo por preparo",
        "gás",
        "energia elétrica",
        "espaço na geladeira",
    ]
    assert perguntas_basicas(perfil_com_o_basico()) == []


def test_perfil_vai_e_volta_do_disco_sem_perder_nada():
    perfil = perfil_que_faz_lasanha()
    perfil.registrar(EQUIPAMENTO, "air fryer", False, "quer comprar")
    assert PerfilCozinha.de_dict(perfil.como_dict()) == perfil
    assert Requisitos.de_dict(LASANHA.como_dict()) == LASANHA
