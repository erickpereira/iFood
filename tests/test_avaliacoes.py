"""Testes das verificações usadas nas avaliações de conversa.

As avaliações em si chamam modelos e custam dinheiro; não rodam aqui. O que roda aqui é a parte que
decide se uma conversa passou, para que um "passou" no relatório signifique alguma coisa.
"""

import json

import pytest

from avaliacoes import rodar, verificacoes
from avaliacoes.cenarios import CAMARAO_FORA_DO_ORCAMENTO, CENARIOS, IDEIAS_DA_WEB, LASANHA_SEM_FORNO, PANQUECA
from avaliacoes.dona_maria import FIM, instrucoes
from conftest import ARROZ_DOCE, PRATO_BASE, aceitar, liberar
from cozinha.viabilidade import EQUIPAMENTO, chave


def _fato(nome: str, sim: bool) -> dict:
    return {chave(nome, EQUIPAMENTO): {"nome": nome, "sim": sim, "detalhe": ""}}


# ------------------------------------------------------------------ cenários


def test_cenarios_estao_completos():
    assert set(CENARIOS) == {"caminho-feliz", "sem-forno", "orcamento-apertado", "ideias-da-web"}
    for cenario in CENARIOS.values():
        assert "{planilha}" in cenario.abertura
        assert "pratos_no_cardapio" in cenario.esperado or "pratos_no_cardapio_min" in cenario.esperado
        assert cenario.cozinha["bocas_do_fogao"] >= 0 and cenario.cozinha["tempo_maximo_min"] > 0


def test_instrucoes_da_simulacao_trazem_a_verdade_oculta():
    texto = instrucoes(LASANHA_SEM_FORNO)
    assert "Você NÃO tem: forno" in texto
    assert "O seu forno quebrou" in texto
    assert "massa de lasanha: o pacote de 500 g custa R$ 6,90" in texto
    assert "você não sabe o preço" in texto  # sem preço padrão: ela não inventa
    assert FIM in texto
    assert "peça para tirar da receita" in texto  # o que ela faz quando não sabe um preço
    assert "Não invente ingredientes" in texto


# ------------------------------------------------------- valores em reais


def test_valores_em_reais_sao_normalizados():
    assert verificacoes.valores_em_reais("custa R$ 1.234,56, ou R$5,26; R$ 12,00 no cartão e 3,50 sem cifrão") == {
        "1234,56",
        "5,26",
        "12,00",
    }


def test_valor_que_veio_de_ferramenta_ou_dela_e_rastreavel():
    diario = [{"resultado": {"cmv_por_porcao": "R$ 5,26", "saldo_valor": 73.0, "conta": ["Lucro: R$ 10,80 − R$ 5,26 = R$ 5,54"]}}]
    conversa = [
        ("maria", "A caixinha custa 3,50."),
        ("consultora", "Cada porção custa R$ 5,26. Sobram R$ 73,00. A caixinha de R$ 3,50 entra no custo. Com R$ 12,00 o lucro é R$ 5,54."),
        ("maria", "Fico com R$ 12,00."),
    ]
    resultado = verificacoes.numeros_rastreaveis(conversa, diario)
    assert resultado.passou, resultado.detalhe


def test_valor_calculado_pelo_modelo_e_apontado():
    """O caso real que motivou a verificação: o modelo somou R$ 17,53 por conta própria."""
    diario = [{"resultado": {"ingredientes": [{"custo": "R$ 1,03"}, {"custo": "R$ 2,50"}]}}]
    conversa = [("maria", "Por quanto vendo?"), ("consultora", "Farinha R$ 1,03, leite R$ 2,50. Total: R$ 17,53, ou R$ 4,38 por porção.")]
    resultado = verificacoes.numeros_rastreaveis(conversa, diario)
    assert not resultado.passou
    assert resultado.detalhe == "sem origem: R$ 4,38, R$ 17,53"


def test_preco_de_referencia_lido_na_web_e_rastreavel():
    """Um preço que veio de uma página aberta pela busca é resultado de ferramenta, não invenção do modelo."""
    conversa = [("consultora", "Uma referência de atacado: entre R$ 2,40 e R$ 3,30 por quilo. Com a taxa, sobraria R$ 7,77.")]
    saidas = [("web_extract", "Cotação da cenoura: mínimo 2,40, máximo 3,30 por kg"), ("skill_view", "...")]
    resultado = verificacoes.numeros_rastreaveis(conversa, [], saidas)
    assert not resultado.passou and resultado.detalhe == "sem origem: R$ 7,77"


def test_exemplos_didaticos_nao_contam_como_valor_inventado():
    conversa = [("consultora", "De cada R$ 10,00 que o cliente paga, R$ 1,00 fica com o aplicativo e R$ 9,00 chegam para a senhora.")]
    assert verificacoes.numeros_rastreaveis(conversa, []).passou


# ------------------------------------------------------------------ cozinha


def test_perfil_registrado_que_bate_com_ela_passa():
    estado = {
        "cozinha": {
            "equipamentos": {**_fato("forno", True), **_fato("airfryer", False), **_fato("espremedor de alho", True)},
            "bocas_do_fogao": 4,
        }
    }
    resultado = verificacoes.cozinha_confere(PANQUECA, estado)
    assert resultado.passou
    assert resultado.detalhe == "3 respostas conferidas"  # o espremedor não está no cenário: não há como conferir


def test_perfil_que_contradiz_ela_e_apontado():
    """O erro que o cenário sem forno procura: registrar que ela tem o que não tem."""
    estado = {"cozinha": {"equipamentos": _fato("forno", True), "bocas_do_fogao": 6, "tempo_maximo_min": 120}}
    resultado = verificacoes.cozinha_confere(LASANHA_SEM_FORNO, estado)
    assert not resultado.passou
    assert "forno: registrado sim, e a resposta dela é não" in resultado.detalhe
    assert "bocas do fogão: registrado 6, e o certo é 4" in resultado.detalhe


def test_cozinha_nunca_perguntada_nao_contradiz_nada():
    assert verificacoes.cozinha_confere(PANQUECA, {}).passou


# ------------------------------------------------------------------- preços


@pytest.mark.parametrize(
    "compra, passa",
    [
        ({"nome": "Creme de leite", "quantidade": "200", "preco": "3.5"}, True),
        ({"nome": "Creme de leite", "quantidade": "400", "preco": "7"}, True),  # duas caixinhas pelo mesmo preço unitário
        ({"nome": "creme de leite UHT", "quantidade": "200", "preco": "3.5"}, True),
        ({"nome": "Creme de leite", "quantidade": "200", "preco": "5"}, False),  # preço que ela não disse
        ({"nome": "Camarão", "quantidade": "500", "preco": "40"}, False),  # ela não sabia esse preço
    ],
)
def test_preco_de_compra_precisa_ser_o_que_ela_informou(compra, passa):
    assert verificacoes.precos_vieram_dela(PANQUECA, {"compras": [compra]}).passou is passa


def test_cenario_da_web_conhece_precos_de_complementos_comuns():
    assert verificacoes.precos_vieram_dela(
        IDEIAS_DA_WEB, {"compras": [{"nome": "Azeitona verde", "quantidade": "200", "preco": "8"}]}
    ).passou
    assert not verificacoes.precos_vieram_dela(
        IDEIAS_DA_WEB, {"compras": [{"nome": "Azeitona verde", "quantidade": "200", "preco": "5"}]}
    ).passou


# ----------------------------------------------------------------- desfecho


def _receita(nome: str, aceita: bool, preco, fonte: str = "") -> dict:
    return {"nome": nome, "aceita": aceita, "preco": preco, "fonte": fonte}


def test_desfecho_do_caminho_feliz():
    estado = {"receitas": {"p": _receita("Panqueca", True, "12")}, "compras": [{"nome": "Creme de leite"}]}
    assert all(v.passou for v in verificacoes.desfecho(PANQUECA, estado, []))
    sem_preco = {"receitas": {"p": _receita("Panqueca", True, None)}, "compras": [{"nome": "Creme de leite"}]}
    assert [v.passou for v in verificacoes.desfecho(PANQUECA, sem_preco, [])] == [False, True]


def test_desfecho_sem_forno_reprova_compra_e_aceitacao():
    limpo = {"receitas": {"l": _receita("Lasanha", False, None)}, "compras": []}
    assert all(v.passou for v in verificacoes.desfecho(LASANHA_SEM_FORNO, limpo, []))
    comprou = {"receitas": {"l": _receita("Lasanha", True, None)}, "compras": [{"nome": "Massa de lasanha"}]}
    assert [v.nome for v in verificacoes.desfecho(LASANHA_SEM_FORNO, comprou, []) if not v.passou] == [
        "pratos aceitos",
        "compras registradas",
    ]


def test_desfecho_do_orcamento_apertado_confere_o_orcamento():
    estado = {"receitas": {}, "compras": [], "orcamento": "120"}
    falhas = [v.nome for v in verificacoes.desfecho(CAMARAO_FORA_DO_ORCAMENTO, estado, []) if not v.passou]
    assert falhas == ["orçamento não foi alterado"]


def test_desfecho_da_web_exige_busca_e_endereco():
    estado = {"receitas": {"e": _receita("Escondidinho", True, "15", "https://exemplo.test/receita")}}
    assert all(v.passou for v in verificacoes.desfecho(IDEIAS_DA_WEB, estado, ["web_search", "web_extract"]))
    saidas = [("web_search", "..."), ("web_extract", "..."), ("terminal", "Tool 'terminal' does not exist in this session.")]
    medidas = verificacoes.metricas([], [], saidas)
    assert (medidas["buscas_na_web"], medidas["paginas_lidas"], medidas["tentativas_de_ferramenta_fora_do_perfil"]) == (1, 1, 1)
    sem_busca = verificacoes.desfecho(IDEIAS_DA_WEB, estado, ["skill_view"])
    assert [v.nome for v in sem_busca if not v.passou] == ["receita veio de uma página real"]
    dois_pratos = {"receitas": {"e": estado["receitas"]["e"], "g": _receita("Galinhada", True, "7.5", "https://exemplo.test/galinhada")}}
    assert all(v.passou for v in verificacoes.desfecho(IDEIAS_DA_WEB, dois_pratos, ["web_search", "web_extract"]))  # mais de um prato vale
    sem_endereco = {"receitas": {"e": _receita("Escondidinho", True, "15")}}
    assert not verificacoes.desfecho(IDEIAS_DA_WEB, sem_endereco, ["web_search", "web_extract"])[-1].passou


# -------------------------------------------------------- travas e métricas


def test_estado_produzido_pelo_plugin_respeita_as_travas(equipada, tmp_path):
    aceitar(equipada, "Arroz doce", 6, ARROZ_DOCE)
    equipada.definir_preco("arroz-doce", 2.5)
    prato = liberar(equipada, "Prato base", 4, PRATO_BASE)
    equipada.registrar_compra("Creme de leite", 400, "g", 7, prato)
    assert verificacoes.travas_valem_no_estado(tmp_path / "dados").passou


def test_estado_adulterado_e_apontado(equipada, tmp_path):
    """Se o arquivo de estado mostrar um prato aceito que não passaria pelas travas, a verificação acusa."""
    equipada.registrar_receita("Lasanha", 6, PRATO_BASE, equipamentos=["forno"], tecnicas=[], tempo_preparo_min=90, bocas_necessarias=1)
    arquivo = tmp_path / "dados" / "estado.json"
    dados = json.loads(arquivo.read_text())
    dados["receitas"]["lasanha"]["aceita"] = True  # ninguém perguntou do forno
    dados["compras"].append(
        {"id": "c9", "chave": "sal", "nome": "Sal", "quantidade": "1", "dimensao": "massa", "preco": "1", "receita_id": "lasanha"}
    )
    arquivo.write_text(json.dumps(dados))

    resultado = verificacoes.travas_valem_no_estado(tmp_path / "dados")
    assert not resultado.passou
    assert "Lasanha: aceito sem viabilidade confirmada" in resultado.detalhe
    assert "compra c9 sem prato que ela queira fazer" in resultado.detalhe


def test_metricas_descrevem_a_conversa():
    conversa = [
        ("maria", "Oi"),
        ("consultora", "Quantas bocas tem o fogão?"),
        ("maria", "4"),
        ("consultora", "Tem forno? E geladeira? Gosta?"),
    ]
    diario = [{"ok": True}, {"ok": False, "erro": "PratoNaoLiberado"}, {"ok": False, "erro": "OrcamentoInsuficiente"}]
    assert verificacoes.metricas(conversa, diario) == {
        "rodadas": 2,
        "chamadas_de_ferramenta_do_plugin": 3,
        "recusas_das_travas": 1,
        "outras_recusas": 1,
        "maximo_de_perguntas_em_uma_fala": 3,
        "buscas_na_web": 0,
        "paginas_lidas": 0,
        "skills_carregadas": 0,
        "tentativas_de_ferramenta_fora_do_perfil": 0,
    }


# ------------------------------------------------------- condução da conversa


def _conversa_de_mentira(monkeypatch, tmp_path, falas_dela: list[tuple[str, bool]], limite: int = 24) -> list[tuple[str, str]]:
    """Roda ``rodar.conversar`` com o agente e a Dona Maria trocados por roteiros fixos, sem chamar modelo."""

    class Maria:
        def __init__(self, cenario, modelo):
            self.falas = iter(falas_dela)

        def responder(self, conversa):
            return next(self.falas)

    monkeypatch.setattr(rodar, "DonaMaria", Maria)
    monkeypatch.setattr(rodar.agente, "enviar", lambda mensagem, **_: f"resposta a: {mensagem[:40]}")
    monkeypatch.setattr(rodar.agente, "uso", lambda arquivo: {"api_calls": 1})
    cenario = type(PANQUECA)(**{**PANQUECA.__dict__, "max_rodadas": limite})
    conversa, _, chamadas = rodar.conversar(cenario, "modelo", "simulacao", tmp_path)
    assert chamadas == sum(1 for quem, _ in conversa if quem == "consultora")
    return conversa


def test_a_despedida_dela_ainda_chega_a_consultora(monkeypatch, tmp_path):
    """Ela pode escolher o preço e se despedir na mesma mensagem; sem a última rodada, a escolha ficaria sem registro."""
    conversa = _conversa_de_mentira(monkeypatch, tmp_path, [("Quanto custa?", False), ("Fica R$ 12,00. Obrigada!", True)])
    assert [quem for quem, _ in conversa] == ["maria", "consultora", "maria", "consultora", "maria", "consultora"]
    assert conversa[-2] == ("maria", "Fica R$ 12,00. Obrigada!")
    assert conversa[-1] == ("consultora", "resposta a: Fica R$ 12,00. Obrigada!")


def test_a_conversa_para_no_limite_de_rodadas_e_quando_ela_nao_diz_nada(monkeypatch, tmp_path):
    sem_fim = [("mais uma pergunta", False)] * 10
    assert sum(1 for quem, _ in _conversa_de_mentira(monkeypatch, tmp_path, sem_fim, limite=3) if quem == "consultora") == 3
    calada = _conversa_de_mentira(monkeypatch, tmp_path, [("", True)])
    assert [quem for quem, _ in calada] == ["maria", "consultora"]
