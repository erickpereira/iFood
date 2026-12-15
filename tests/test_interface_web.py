"""Testes da interface web: a montagem do comando, a continuidade da conversa e o tratamento de falhas.

O Hermes é trocado por um comando de mentira que anota como foi chamado. Assim os testes exercitam o
subprocesso de verdade (argumentos, pasta de trabalho, relatório de uso, código de saída) sem gastar
uma chamada ao modelo. Os dois últimos testes sobem a página e conversam por ela; só rodam quando o
Gradio está instalado (``--with gradio``).
"""

from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

import pytest

import interface_web
from interface_web import Opcoes, comando, conferir_instalacao, responder

HERMES_DE_MENTIRA = '''#!{python}
"""Faz o papel do comando do Hermes: anota a chamada, grava o relatório de uso e responde."""
import json, os, sys, time
from pathlib import Path

aqui = Path(__file__).parent
argumentos = sys.argv[1:]
mensagem = next(a.split("=", 1)[1] for a in argumentos if a.startswith("--oneshot="))
retomada = argumentos[argumentos.index("--resume") + 1] if "--resume" in argumentos else ""
chamadas = aqui / "chamadas.jsonl"
numero = len(chamadas.read_text().splitlines()) + 1 if chamadas.exists() else 1
sessao = retomada or f"sessao-{{numero}}"
with chamadas.open("a") as arquivo:
    arquivo.write(json.dumps({{"argumentos": argumentos, "pasta": os.getcwd(), "sessao": sessao}}) + "\\n")
if "SEM RELATORIO" not in mensagem:
    Path(argumentos[argumentos.index("--usage-file") + 1]).write_text(json.dumps({{"session_id": sessao}}))
if "DEMORAR" in mensagem:
    time.sleep(30)
if "DEVAGAR" in mensagem:
    with (aqui / "ordem.txt").open("a") as ordem:
        ordem.write("entrou\\n")
    time.sleep(1.5)
    with (aqui / "ordem.txt").open("a") as ordem:
        ordem.write("saiu\\n")
if "FALHAR" in mensagem:
    print("\\x1b[31mcredencial recusada\\x1b[0m", file=sys.stderr)
    sys.exit(2)
if "CALAR" not in mensagem:
    print(f"\\x1b[1mresposta {{numero}}\\x1b[0m para: {{mensagem}}")
'''


@pytest.fixture
def hermes(tmp_path: Path) -> Path:
    """Comando de mentira, em uma pasta própria onde ele anota as chamadas recebidas."""
    pasta = tmp_path / "bin"
    pasta.mkdir()
    comando_falso = pasta / "hermes"
    comando_falso.write_text(HERMES_DE_MENTIRA.format(python=sys.executable), encoding="utf-8")
    comando_falso.chmod(comando_falso.stat().st_mode | stat.S_IXUSR)
    return comando_falso


@pytest.fixture
def opcoes(hermes: Path, tmp_path: Path) -> Opcoes:
    pasta = tmp_path / "cozinha"
    pasta.mkdir()
    return Opcoes(perfil="perfil-de-teste", pasta=pasta, hermes=str(hermes), limite=20)


def chamadas(hermes: Path) -> list[dict]:
    arquivo = hermes.parent / "chamadas.jsonl"
    return [json.loads(linha) for linha in arquivo.read_text().splitlines()] if arquivo.exists() else []


UMA_FALA = [{"role": "user", "content": "oi"}, {"role": "assistant", "content": "olá"}]


# ---------------------------------------------------------------- comando


def test_conversa_nova_nao_retoma_sessao_nenhuma(opcoes, tmp_path):
    linha = comando("Oi!", "", opcoes, tmp_path / "uso.json")
    assert linha[:3] == [opcoes.hermes, "-p", "perfil-de-teste"]
    assert "--resume" not in linha and "-c" not in linha
    assert linha[-1] == "--oneshot=Oi!"


def test_continuacao_retoma_a_sessao_pelo_identificador(opcoes, tmp_path):
    linha = comando("E o preço?", "local-abc", opcoes, tmp_path / "uso.json")
    assert linha[linha.index("--resume") + 1] == "local-abc"


def test_modelo_so_entra_no_comando_quando_foi_pedido(opcoes, tmp_path):
    assert "-m" not in comando("Oi!", "", opcoes, tmp_path / "uso.json")
    com_modelo = Opcoes(perfil="p", modelo="claude-haiku-5-5", hermes=opcoes.hermes)
    linha = comando("Oi!", "", com_modelo, tmp_path / "uso.json")
    assert linha[linha.index("-m") + 1] == "claude-haiku-5-5"


def test_mensagem_comecada_por_hifen_nao_vira_opcao_do_comando(opcoes, tmp_path):
    linha = comando("- 2 ovos\n- 200 g de farinha", "", opcoes, tmp_path / "uso.json")
    assert linha[-1] == "--oneshot=- 2 ovos\n- 200 g de farinha"
    assert not any(argumento.startswith("- ") for argumento in linha)


# -------------------------------------------------------------- responder


def test_primeira_rodada_devolve_a_resposta_e_a_sessao_aberta(opcoes, hermes):
    resposta, sessao = responder("Oi, sou a Dona Maria!", [], "", opcoes)
    assert resposta == "resposta 1 para: Oi, sou a Dona Maria!"  # sem os códigos de cor do terminal
    assert sessao == "sessao-1"
    assert "--resume" not in chamadas(hermes)[0]["argumentos"]


def test_segunda_rodada_continua_a_mesma_sessao(opcoes, hermes):
    _, sessao = responder("Oi!", [], "", opcoes)
    resposta, sessao_depois = responder("Tenho forno.", UMA_FALA, sessao, opcoes)
    segunda = chamadas(hermes)[1]["argumentos"]
    assert segunda[segunda.index("--resume") + 1] == "sessao-1"
    assert sessao_depois == "sessao-1"
    assert resposta.startswith("resposta 2")


def test_tela_vazia_abre_sessao_nova_mesmo_com_sessao_guardada(opcoes, hermes):
    _, sessao = responder("Oi de novo!", [], "sessao-antiga", opcoes)
    assert "--resume" not in chamadas(hermes)[0]["argumentos"]
    assert sessao == "sessao-1"


def test_o_agente_roda_na_pasta_da_planilha(opcoes, hermes):
    responder("Oi!", [], "", opcoes)
    assert Path(chamadas(hermes)[0]["pasta"]) == opcoes.pasta


def test_falha_vira_fala_com_o_motivo_e_mantem_a_sessao(opcoes):
    resposta, sessao = responder("FALHAR agora", UMA_FALA, "sessao-7", opcoes)
    assert "não conseguiu responder (código 2)" in resposta
    assert "credencial recusada" in resposta and "\x1b" not in resposta
    assert sessao == "sessao-7"


def test_falha_na_primeira_rodada_nao_guarda_sessao(opcoes, hermes):
    _, sessao = responder("FALHAR agora", [], "", opcoes)
    assert sessao == ""
    responder("Oi!", UMA_FALA, sessao, opcoes)  # a tela já mostra a falha, mas não há o que retomar
    assert "--resume" not in chamadas(hermes)[1]["argumentos"]


def test_resposta_vazia_e_tratada_como_falha(opcoes):
    resposta, sessao = responder("CALAR", UMA_FALA, "sessao-7", opcoes)
    assert "não conseguiu responder" in resposta
    assert sessao == "sessao-7"


def test_sem_relatorio_de_uso_a_sessao_anterior_continua_valendo(opcoes):
    resposta, sessao = responder("SEM RELATORIO", UMA_FALA, "sessao-7", opcoes)
    assert resposta.startswith("resposta 1")
    assert sessao == "sessao-7"


def test_espera_tem_limite(opcoes, hermes):
    com_pressa = Opcoes(perfil="p", pasta=opcoes.pasta, hermes=str(hermes), limite=1)
    resposta, sessao = responder("DEMORAR", UMA_FALA, "sessao-7", com_pressa)
    assert "não respondeu em 1 segundos" in resposta
    assert sessao == "sessao-7"


def test_comando_ausente_e_explicado_sem_excecao(opcoes, tmp_path):
    sem_hermes = Opcoes(perfil="p", pasta=opcoes.pasta, hermes=str(tmp_path / "nao-existe"))
    resposta, sessao = responder("Oi!", [], "", sem_hermes)
    assert "Não encontrei o comando do Hermes" in resposta
    assert sessao == ""


# ---------------------------------------------------- conferir_instalacao


def test_conferencia_aponta_o_que_falta(opcoes, tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert "perfil 'perfil-de-teste' não está instalado" in conferir_instalacao(opcoes)
    (tmp_path / ".hermes" / "profiles" / "perfil-de-teste").mkdir(parents=True)
    assert conferir_instalacao(opcoes) is None
    assert "não existe" in conferir_instalacao(Opcoes(perfil="perfil-de-teste", pasta=tmp_path / "sumiu", hermes=opcoes.hermes))
    assert "Não encontrei o comando" in conferir_instalacao(Opcoes(perfil="perfil-de-teste", hermes=str(tmp_path / "nao-existe")))


def test_sem_perfil_instalado_a_pagina_nao_sobe(opcoes, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(interface_web, "HERMES", opcoes.hermes)
    monkeypatch.setattr(interface_web, "criar_interface", lambda _: pytest.fail("a página não deveria ser montada"))
    assert interface_web.principal(["--perfil", "nao-instalado", "--sem-navegador"]) == 1
    assert "não está instalado" in capsys.readouterr().err


# ------------------------------------------------- a página, com o Gradio


@pytest.fixture
def interface(opcoes):
    pytest.importorskip("gradio")
    return interface_web.criar_interface(opcoes)


@pytest.fixture
def pagina(interface):
    """Sobe a página em uma porta livre e devolve o endereço dela."""
    _, endereco, _ = interface.launch(server_name="127.0.0.1", server_port=None, prevent_thread_lock=True, quiet=True)
    yield endereco
    interface.close()


def texto(fala: dict) -> str:
    """Texto de uma fala no formato em que a página guarda a conversa (uma lista de blocos)."""
    return "".join(bloco["text"] for bloco in fala["content"])


def retomadas(hermes: Path) -> list[str | None]:
    """Para cada chamada recebida pelo comando de mentira, a sessão que ela mandou retomar."""
    return [c["argumentos"][c["argumentos"].index("--resume") + 1] if "--resume" in c["argumentos"] else None for c in chamadas(hermes)]


def test_pela_pagina_a_segunda_mensagem_continua_a_conversa(pagina, hermes):
    from gradio_client import Client

    aba = Client(pagina, verbose=False)
    _, conversa = aba.predict("Oi, sou a Dona Maria!", [], api_name="/conversa")
    assert [fala["role"] for fala in conversa] == ["user", "assistant"]
    assert texto(conversa[0]) == "Oi, sou a Dona Maria!"
    assert texto(conversa[1]) == "resposta 1 para: Oi, sou a Dona Maria!"
    _, conversa = aba.predict("Tenho forno.", conversa, api_name="/conversa")
    assert len(conversa) == 4 and texto(conversa[3]).startswith("resposta 2")
    assert retomadas(hermes) == [None, "sessao-1"]


def test_cada_aba_do_navegador_tem_a_sua_sessao(pagina, hermes):
    from gradio_client import Client

    uma, outra = Client(pagina, verbose=False), Client(pagina, verbose=False)
    _, conversa = uma.predict("Oi!", [], api_name="/conversa")
    outra.predict("Oi!", [], api_name="/conversa")
    uma.predict("Continuando.", conversa, api_name="/conversa")
    assert retomadas(hermes) == [None, None, "sessao-1"]


def test_limpar_a_conversa_abre_sessao_nova(pagina, hermes):
    from gradio_client import Client

    aba = Client(pagina, verbose=False)
    aba.predict("Oi!", [], api_name="/conversa")
    aba.predict(api_name="/nova_conversa")
    aba.predict("Oi de novo!", [], api_name="/conversa")
    assert retomadas(hermes) == [None, None]


def test_duas_abas_ao_mesmo_tempo_sao_atendidas_uma_de_cada_vez(pagina, hermes):
    """O estado do cardápio é um arquivo só por perfil: duas rodadas simultâneas poderiam se atropelar."""
    from gradio_client import Client

    pedidos = [Client(pagina, verbose=False).submit("DEVAGAR", [], api_name="/conversa") for _ in range(2)]
    for pedido in pedidos:
        pedido.result(timeout=30)
    assert (hermes.parent / "ordem.txt").read_text().split() == ["entrou", "saiu", "entrou", "saiu"]


def test_mensagem_em_branco_nao_chama_o_agente(pagina, hermes):
    from gradio_client import Client

    _, conversa = Client(pagina, verbose=False).predict("   ", [], api_name="/conversa")
    assert conversa == []
    assert chamadas(hermes) == []


def test_a_caixa_volta_a_aceitar_texto_depois_da_resposta(pagina):
    from gradio_client import Client

    caixa, _ = Client(pagina, verbose=False).predict("FALHAR agora", [], api_name="/conversa")
    assert caixa["interactive"] is True and caixa["value"] == ""


def test_a_pagina_nao_oferece_refazer_nem_desfazer_uma_rodada(interface):
    """Refazer mandaria a mesma fala de novo a uma sessão que já a recebeu, e a compra poderia ser registrada duas vezes."""
    eventos = {evento for dependencia in interface.get_config_file()["dependencies"] for _, evento in dependencia["targets"]}
    assert {"submit", "clear"} <= eventos
    assert not eventos & {"retry", "undo", "edit"}
