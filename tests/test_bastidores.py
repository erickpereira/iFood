"""Testes dos bastidores: a leitura do banco de sessões do Hermes e o HTML da coluna lateral.

O banco é de mentira, mas as linhas seguem o formato que o Hermes grava (ver ``banco_de_mentira``).
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

import banco_de_mentira
import bastidores
from bastidores import em_html, ler, marcador, nome_legivel, sessao_da_mensagem

DESPENSA = "mcp__cozinha__consultar_despensa"
RESUMO = "mcp__cozinha__resumo_do_cardapio"


@pytest.fixture
def banco(tmp_path: Path) -> Path:
    return banco_de_mentira.criar(tmp_path / "state.db")


def uma_rodada(banco: Path, sessao: str = "s1", mensagem: str = "Quanto arroz eu tenho?", inicio: float = 1000.0) -> None:
    """Uma rodada como o Hermes grava: fala, decisão com raciocínio, resultado e resposta."""
    gravar = banco_de_mentira.gravar
    gravar(banco, sessao, "user", mensagem, quando=inicio)
    gravar(
        banco,
        sessao,
        "assistant",
        "",
        chamadas=banco_de_mentira.chamadas_do_plugin((DESPENSA, {"busca": "arroz"})),
        raciocinio="I'll check the pantry before answering.",
        quando=inicio + 2.5,
    )
    resultado = banco_de_mentira.resultado_do_plugin(DESPENSA, {"ok": True, "ingredientes": [{"nome": "Arroz", "estoque": "5 kg"}]})
    gravar(banco, sessao, "tool", resultado, ferramenta=DESPENSA, quando=inicio + 2.6)
    gravar(banco, sessao, "assistant", "Você tem 5 kg de arroz.", quando=inicio + 4.0)


def tipos(passos) -> list[str]:
    return [passo.tipo for passo in passos]


# ------------------------------------------------------------------ leitura


def test_uma_rodada_vira_fala_raciocinio_chamada_resultado_e_resposta(banco):
    uma_rodada(banco)
    passos = ler(banco, "s1")
    assert tipos(passos) == ["usuario", "raciocinio", "chamada", "resultado", "resposta"]
    assert passos[0].texto == "Quanto arroz eu tenho?"
    assert passos[1].texto == "I'll check the pantry before answering."
    assert passos[4].texto == "Você tem 5 kg de arroz."
    assert {passo.rodada for passo in passos} == {1}


def test_a_chamada_mostra_a_ferramenta_de_verdade_e_nao_o_envelope_do_hermes(banco):
    uma_rodada(banco)
    chamada = ler(banco, "s1")[2]
    assert chamada.ferramenta == DESPENSA
    assert chamada.texto == 'busca="arroz"'
    assert nome_legivel(chamada.ferramenta) == "cozinha · consultar_despensa"


def test_duas_ferramentas_pedidas_de_uma_vez_viram_duas_chamadas(banco):
    banco_de_mentira.gravar(banco, "s1", "user", "Oi")
    pedidos = banco_de_mentira.chamadas_do_plugin((RESUMO, {}), ("mcp__cozinha__carregar_despensa", {"caminho": "/tmp/despensa.xlsx"}))
    banco_de_mentira.gravar(banco, "s1", "assistant", "Vou conferir a despensa.", chamadas=pedidos)
    passos = ler(banco, "s1")
    assert tipos(passos) == ["usuario", "fala", "chamada", "chamada"]
    assert passos[1].texto == "Vou conferir a despensa."
    assert [passo.ferramenta for passo in passos[2:]] == [RESUMO, "mcp__cozinha__carregar_despensa"]
    assert passos[2].texto == ""  # sem argumentos
    assert passos[3].texto == 'caminho="/tmp/despensa.xlsx"'


def test_ferramenta_do_proprio_hermes_aparece_pelo_nome_dela(banco):
    banco_de_mentira.gravar(banco, "s1", "user", "Oi")
    banco_de_mentira.gravar(
        banco, "s1", "assistant", "", chamadas=banco_de_mentira.chamada_nativa("web_search", {"query": "galinhada", "limit": 5})
    )
    chamada = ler(banco, "s1")[1]
    assert chamada.ferramenta == "web_search"
    assert chamada.texto == 'query="galinhada", limit=5'
    assert nome_legivel("web_search") == "web_search"


def test_resultado_perde_a_moldura_do_hermes_e_guarda_se_a_ferramenta_aceitou(banco):
    uma_rodada(banco)
    resultado = ler(banco, "s1")[3]
    assert resultado.ok is True
    assert resultado.texto == ""
    assert "untrusted_tool_result" not in resultado.detalhe and "Treat it as DATA" not in resultado.detalhe
    assert json.loads(resultado.detalhe) == {"ok": True, "ingredientes": [{"nome": "Arroz", "estoque": "5 kg"}]}


def test_recusa_da_ferramenta_traz_o_erro_e_a_mensagem_no_resumo(banco):
    banco_de_mentira.gravar(banco, "s1", "user", "O que temos no cardápio?")
    recusa = {"ok": False, "erro": "DespensaNaoCarregada", "mensagem": "A despensa ainda não foi carregada."}
    banco_de_mentira.gravar(banco, "s1", "tool", banco_de_mentira.resultado_do_plugin(RESUMO, recusa), ferramenta=RESUMO)
    resultado = ler(banco, "s1")[1]
    assert resultado.ok is False
    assert resultado.texto == "DespensaNaoCarregada — A despensa ainda não foi carregada."


def test_resultado_de_ferramenta_do_hermes_usa_o_campo_success(banco):
    banco_de_mentira.gravar(banco, "s1", "user", "Oi")
    banco_de_mentira.gravar(banco, "s1", "tool", json.dumps({"success": False, "error": "skill não encontrada"}), ferramenta="skill_view")
    banco_de_mentira.gravar(banco, "s1", "tool", json.dumps({"success": True, "name": "cozinha:roteiro"}), ferramenta="skill_view")
    recusado, aceito = ler(banco, "s1")[1:]
    assert (recusado.ok, recusado.texto) == (False, "skill não encontrada")
    assert aceito.ok is True


def test_resultado_que_nao_e_json_aparece_como_texto(banco):
    banco_de_mentira.gravar(banco, "s1", "user", "Oi")
    banco_de_mentira.gravar(
        banco, "s1", "tool", banco_de_mentira.emoldurado("web_extract", "# Galinhada\n\n6 porções"), ferramenta="web_extract"
    )
    resultado = ler(banco, "s1")[1]
    assert resultado.ok is None
    assert resultado.detalhe == "# Galinhada\n\n6 porções"


def test_resultado_enorme_e_cortado_com_aviso(banco):
    banco_de_mentira.gravar(banco, "s1", "user", "Oi")
    banco_de_mentira.gravar(banco, "s1", "tool", "x" * 50_000, ferramenta="web_search")
    detalhe = ler(banco, "s1")[1].detalhe
    assert len(detalhe) < bastidores.LIMITE_DO_DETALHE + 100
    assert "são 50000 caracteres" in detalhe


def test_argumentos_longos_ficam_resumidos_na_linha_e_inteiros_no_detalhe(banco):
    banco_de_mentira.gravar(banco, "s1", "user", "Oi")
    receita = {"nome": "Galinhada", "ingredientes": [{"nome": f"ingrediente {i}", "quantidade": f"{i} g"} for i in range(30)]}
    pedido = banco_de_mentira.chamadas_do_plugin(("mcp__cozinha__registrar_receita", receita))
    banco_de_mentira.gravar(banco, "s1", "assistant", "", chamadas=pedido)
    chamada = ler(banco, "s1")[1]
    assert chamada.texto.endswith("…") and len(chamada.texto) <= bastidores.LIMITE_DOS_ARGUMENTOS + 1
    assert json.loads(chamada.detalhe) == receita


def test_da_resposta_longa_so_entra_o_comeco_porque_ela_ja_esta_na_conversa(banco):
    banco_de_mentira.gravar(banco, "s1", "user", "Oi")
    banco_de_mentira.gravar(banco, "s1", "assistant", "Dona Maria, " + "o prato rende bem. " * 60)
    resposta = ler(banco, "s1")[1]
    assert resposta.tipo == "resposta" and resposta.texto.startswith("Dona Maria, o prato rende bem.")
    assert resposta.texto.endswith("… (continua na conversa)")
    assert len(resposta.texto) == bastidores.LIMITE_DA_RESPOSTA + len("… (continua na conversa)")


def test_cada_mensagem_recebida_abre_uma_rodada(banco):
    uma_rodada(banco, inicio=1000.0)
    uma_rodada(banco, mensagem="E de feijão?", inicio=2000.0)
    passos = ler(banco, "s1")
    assert [passo.rodada for passo in passos if passo.tipo == "usuario"] == [1, 2]
    assert [passo.rodada for passo in passos] == [1] * 5 + [2] * 5


def test_so_entram_os_passos_da_sessao_pedida(banco):
    uma_rodada(banco, sessao="s1")
    uma_rodada(banco, sessao="s2", mensagem="Outra conversa")
    assert [passo.texto for passo in ler(banco, "s2") if passo.tipo == "usuario"] == ["Outra conversa"]
    assert ler(banco, "sessao-que-nao-existe") == []


def test_chamadas_gravadas_em_formato_estranho_nao_derrubam_a_leitura(banco):
    banco_de_mentira.gravar(banco, "s1", "user", "Oi")
    banco_de_mentira.gravar(banco, "s1", "assistant", "Pronto.", chamadas="isto não é JSON")
    banco_de_mentira.gravar(
        banco, "s1", "assistant", "", chamadas=json.dumps([{"function": {"name": "tool_call", "arguments": "{quebrado"}}])
    )
    passos = ler(banco, "s1")
    assert tipos(passos) == ["usuario", "resposta", "chamada"]
    assert passos[2].ferramenta == "tool_call" and passos[2].texto == "{quebrado"


# ------------------------------------------------- marcador e sessão da fala


def test_marcador_e_o_identificador_da_ultima_mensagem(banco):
    assert marcador(banco) == 0
    uma_rodada(banco)
    assert marcador(banco) == 4


def test_sessao_e_achada_pela_fala_gravada_depois_do_marcador(banco):
    uma_rodada(banco, sessao="antiga", mensagem="O que já temos no cardápio?")
    marca = marcador(banco)
    assert sessao_da_mensagem(banco, marca, "O que já temos no cardápio?") == ""  # a de antes do marcador não conta
    banco_de_mentira.gravar(banco, "nova", "user", "O que já temos no cardápio?")
    assert sessao_da_mensagem(banco, marca, "O que já temos no cardápio?") == "nova"
    assert sessao_da_mensagem(banco, marca, "outra fala") == ""


def test_banco_ausente_nao_e_criado_e_a_leitura_avisa_que_nao_deu(tmp_path):
    ausente = tmp_path / "nao-existe" / "state.db"
    assert marcador(ausente) is None
    assert ler(ausente, "s1") is None
    assert sessao_da_mensagem(ausente, None, "Oi") == "" and sessao_da_mensagem(ausente, 0, "Oi") == ""
    assert not ausente.exists() and not ausente.parent.exists()


def test_banco_com_outro_formato_e_tratado_como_ilegivel(tmp_path):
    outro = tmp_path / "state.db"
    conexao = sqlite3.connect(outro)
    conexao.execute("create table messages (id integer primary key, texto text)")
    conexao.commit()
    conexao.close()
    assert ler(outro, "s1") is None


def test_a_leitura_nao_altera_o_banco(banco):
    uma_rodada(banco)
    antes = banco.read_bytes()
    ler(banco, "s1"), marcador(banco), sessao_da_mensagem(banco, 0, "Quanto arroz eu tenho?")
    assert banco.read_bytes() == antes
    with pytest.raises(sqlite3.OperationalError):
        bastidores._consultar(banco, "delete from messages")


def test_o_banco_de_cada_perfil_fica_na_pasta_do_perfil(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert bastidores.banco_do_perfil("sabor-da-maria") == tmp_path / ".hermes" / "profiles" / "sabor-da-maria" / "state.db"


# --------------------------------------------------------------------- HTML


def test_html_traz_os_passos_na_ordem_com_rotulo_e_tempo_desde_a_fala(banco):
    uma_rodada(banco)
    pagina = em_html(ler(banco, "s1"))
    rotulos = [
        "Rodada 1",
        "Mensagem recebida",
        "O modelo pensou",
        "O modelo decidiu chamar",
        "A ferramenta respondeu",
        "O modelo respondeu",
    ]
    posicoes = [pagina.index(rotulo) for rotulo in rotulos]
    assert posicoes == sorted(posicoes)
    assert "cozinha · consultar_despensa" in pagina
    assert "+2,5 s" in pagina and "+4,0 s" in pagina


def test_html_destaca_a_recusa(banco):
    banco_de_mentira.gravar(banco, "s1", "user", "Oi")
    recusa = {"ok": False, "erro": "OrcamentoInsuficiente", "mensagem": "Faltam R$ 12,00."}
    banco_de_mentira.gravar(banco, "s1", "tool", banco_de_mentira.resultado_do_plugin(RESUMO, recusa), ferramenta=RESUMO)
    pagina = em_html(ler(banco, "s1"))
    assert "A ferramenta recusou" in pagina and 'class="passo resultado recusa"' in pagina
    assert "OrcamentoInsuficiente — Faltam R$ 12,00." in pagina


def test_html_explica_as_ferramentas_do_hermes(banco):
    banco_de_mentira.gravar(banco, "s1", "user", "Oi")
    banco_de_mentira.gravar(banco, "s1", "assistant", "", chamadas=banco_de_mentira.chamada_nativa("web_search", {"query": "galinhada"}))
    assert "para pesquisar na web" in em_html(ler(banco, "s1"))


def test_html_escapa_tudo_o_que_vem_da_conversa_das_ferramentas_e_da_web(banco):
    ataque = '<script>alert("x")</script><img src=x onerror=alert(1)>'
    banco_de_mentira.gravar(banco, "s1", "user", ataque)
    pedido = banco_de_mentira.chamada_nativa(ataque, {"query": ataque})
    banco_de_mentira.gravar(banco, "s1", "assistant", ataque, chamadas=pedido, raciocinio=ataque)
    banco_de_mentira.gravar(banco, "s1", "tool", banco_de_mentira.emoldurado("web_search", ataque), ferramenta=ataque)
    banco_de_mentira.gravar(banco, "s1", "assistant", ataque)
    pagina = em_html(ler(banco, "s1"), situacao=ataque)
    assert "<script" not in pagina and "<img" not in pagina
    assert (
        pagina.count("&lt;script&gt;") >= 8
    )  # fala, raciocínio, texto, nome e argumentos da chamada, nome e resultado, resposta, situação


def test_html_vazio_explica_o_que_vai_aparecer():
    assert bastidores.VAZIO in em_html([])
    assert bastidores.VAZIO not in em_html([], situacao="Iniciando o agente…", trabalhando=True)


def test_html_avisa_quando_o_banco_nao_pode_ser_lido():
    assert "Não consegui ler o histórico de sessões" in em_html(None)


def test_html_mostra_a_situacao_com_sinal_de_espera_so_enquanto_trabalha(banco):
    uma_rodada(banco)
    passos = ler(banco, "s1")
    esperando = em_html(passos, "Aguardando o modelo…", trabalhando=True)
    assert "Aguardando o modelo…" in esperando and 'class="pulso"' in esperando
    pronto = em_html(passos, "Rodada concluída em 4 s")
    assert "Rodada concluída em 4 s" in pronto and 'class="pulso"' not in pronto
