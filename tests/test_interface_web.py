"""Testes da interface web: a montagem do comando, a continuidade da conversa, os bastidores, o reinício e as falhas.

O Hermes é trocado por um comando de mentira que anota como foi chamado. Assim os testes exercitam o
subprocesso de verdade (argumentos, pasta de trabalho, relatório de uso, código de saída) sem gastar
uma chamada ao modelo. Quando o teste cria o banco de sessões de mentira, o comando também grava nele
as mensagens da rodada, como o Hermes faz, e é daí que a página tira os bastidores. Os testes do fim do
arquivo sobem a página e conversam por ela; só rodam quando o Gradio está instalado (``--with gradio``).
"""

from __future__ import annotations

import json
import stat
import sys
import time
from pathlib import Path

import pytest

import banco_de_mentira
import bastidores
import interface_web
from interface_web import Opcoes, acompanhar, comando, conferir_instalacao, reiniciar_atendimento, responder

PASTA_DO_PERFIL_DE_VERDADE = interface_web.pasta_do_perfil

HERMES_DE_MENTIRA = '''#!{python}
"""Faz o papel do comando do Hermes: anota a chamada, grava o relatório de uso e responde."""
import json, os, sys, time
from pathlib import Path

aqui = Path(__file__).parent
argumentos = sys.argv[1:]
if argumentos[:2] == ["gateway", "stop"]:
    # Parada do processo de apoio: anota se o estado ainda existia e em que ordem ela veio em relação às rodadas.
    estado = list((aqui / "perfil" / "plugin-data").glob("agent-plugin-cozinha-*/estado.json"))
    rodada_viva = False
    if (aqui / "rodada.pid").exists():
        try:
            os.kill(int((aqui / "rodada.pid").read_text()), 0)
            rodada_viva = True
        except ProcessLookupError:
            pass
    registro = {{"argumentos": argumentos, "estado_existia": bool(estado), "rodada_viva": rodada_viva}}
    with (aqui / "paradas.jsonl").open("a") as arquivo:
        arquivo.write(json.dumps(registro) + "\\n")
    with (aqui / "ordem.txt").open("a") as ordem:
        ordem.write("parou\\n")
    if (aqui / "parada-lenta").exists():
        time.sleep(30)
    if (aqui / "parada-falha").exists():
        print("\\x1b[31mnão foi possível parar\\x1b[0m", file=sys.stderr)
        sys.exit(1)
    print("Stopped gateway for this profile")
    sys.exit(0)
(aqui / "rodada.pid").write_text(str(os.getpid()))
mensagem = next(a.split("=", 1)[1] for a in argumentos if a.startswith("--oneshot="))
retomada = argumentos[argumentos.index("--resume") + 1] if "--resume" in argumentos else ""
chamadas = aqui / "chamadas.jsonl"
numero = len(chamadas.read_text().splitlines()) + 1 if chamadas.exists() else 1
sessao = retomada or f"sessao-{{numero}}"
with chamadas.open("a") as arquivo:
    arquivo.write(json.dumps({{"argumentos": argumentos, "pasta": os.getcwd(), "sessao": sessao}}) + "\\n")
if "SEM RELATORIO" not in mensagem:
    relatorio = {{"session_id": sessao, "api_calls": 2, "estimated_cost_usd": 0.0031}}
    Path(argumentos[argumentos.index("--usage-file") + 1]).write_text(json.dumps(relatorio))

banco, roteiro = aqui / "state.db", aqui / "roteiro.json"
def gravar(papel, conteudo=None, chamadas=None, ferramenta=None, raciocinio=None):
    """Grava a mensagem no banco de sessões de mentira, quando o teste o criou."""
    if banco.exists():
        import sqlite3
        conexao = sqlite3.connect(banco)
        conexao.execute(
            "insert into messages (session_id, role, content, tool_calls, tool_name, timestamp, reasoning) values (?, ?, ?, ?, ?, ?, ?)",
            (sessao, papel, conteudo, chamadas, ferramenta, time.time(), raciocinio),
        )
        conexao.commit()
        conexao.close()
        if "PASSO A PASSO" in mensagem:
            time.sleep(0.5)

gravar("user", mensagem)
for linha in json.loads(roteiro.read_text()) if roteiro.exists() else []:
    gravar(*linha)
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
    gravar("assistant", f"resposta {{numero}} para: {{mensagem}}")
'''
DESPENSA = "mcp__cozinha__consultar_despensa"
# O que o comando de mentira grava entre a fala e a resposta: uma decisão do modelo e o resultado da ferramenta.
ROTEIRO = [
    [
        "assistant",
        "",
        banco_de_mentira.chamadas_do_plugin((DESPENSA, {"busca": "arroz"})),
        None,
        "Vou olhar a despensa antes de responder.",
    ],
    ["tool", banco_de_mentira.resultado_do_plugin(DESPENSA, {"ok": True, "estoque": "5 kg"}), None, DESPENSA, None],
]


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
def opcoes(hermes: Path, tmp_path: Path, monkeypatch) -> Opcoes:
    pasta = tmp_path / "cozinha"
    pasta.mkdir()
    # Os bastidores procuram o banco de sessões ao lado do comando de mentira, nunca na pasta real do Hermes.
    monkeypatch.setattr(bastidores, "banco_do_perfil", lambda perfil: hermes.parent / "state.db")
    # O mesmo vale para o reinício: nenhum teste alcança um perfil de verdade.
    monkeypatch.setattr(interface_web, "pasta_do_perfil", lambda perfil: hermes.parent / "perfil")
    monkeypatch.setattr(interface_web, "INTERVALO", 0.1)
    return Opcoes(perfil="perfil-de-teste", pasta=pasta, hermes=str(hermes), limite=20)


@pytest.fixture
def banco(hermes: Path) -> Path:
    """Banco de sessões de mentira; com ele criado, o comando de mentira grava as mensagens de cada rodada."""
    (hermes.parent / "roteiro.json").write_text(json.dumps(ROTEIRO), encoding="utf-8")
    return banco_de_mentira.criar(hermes.parent / "state.db")


DADOS_DO_PLUGIN = "plugin-data/agent-plugin-cozinha-abc123"
# O que um atendimento deixa gravado no perfil, e que o reinício apaga.
DO_ATENDIMENTO = {f"{DADOS_DO_PLUGIN}/estado.json", f"{DADOS_DO_PLUGIN}/diario.jsonl", "memories/MEMORY.md", "memories/USER.md"}
# O que mora no mesmo perfil e não é do atendimento.
DO_PERFIL = {
    f"{DADOS_DO_PLUGIN}/anotacao.txt",
    "plugin-data/outro-plugin/estado.json",
    "memories/rascunho.txt",
    "state.db",
    "config.yaml",
    ".env",
    "SOUL.md",
}


@pytest.fixture
def perfil(hermes: Path) -> Path:
    """Perfil de mentira, ao lado do comando de mentira, com um atendimento gravado."""
    pasta = hermes.parent / "perfil"
    for caminho in DO_ATENDIMENTO | DO_PERFIL:
        (pasta / caminho).parent.mkdir(parents=True, exist_ok=True)
        (pasta / caminho).write_text("conteúdo", encoding="utf-8")
    return pasta


def arquivos(pasta: Path) -> set[str]:
    return {str(arquivo.relative_to(pasta)) for arquivo in pasta.rglob("*") if arquivo.is_file()}


def paradas(hermes: Path) -> list[dict]:
    arquivo = hermes.parent / "paradas.jsonl"
    return [json.loads(linha) for linha in arquivo.read_text().splitlines()] if arquivo.exists() else []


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


def test_o_esforco_de_raciocinio_vai_no_comando_para_o_resumo_aparecer_nos_bastidores(opcoes, tmp_path):
    linha = comando("Oi!", "", opcoes, tmp_path / "uso.json")
    assert linha[linha.index("--reasoning") + 1] == "medium"
    sem_esforco = Opcoes(perfil="p", hermes=opcoes.hermes, raciocinio=None)
    assert "--reasoning" not in comando("Oi!", "", sem_esforco, tmp_path / "uso.json")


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


# ------------------------------------------------------------- acompanhar


def tipos(andamento) -> list[str]:
    return [passo.tipo for passo in andamento.passos]


def test_os_passos_aparecem_enquanto_a_rodada_acontece(opcoes, banco):
    retratos = list(acompanhar("PASSO A PASSO", [], "", opcoes))
    assert all(retrato.resposta is None for retrato in retratos[:-1])
    quantos = [len(retrato.passos) for retrato in retratos]
    assert quantos == sorted(quantos)  # só cresce
    assert len(set(quantos[:-1])) >= 3  # vazio, a fala, a decisão... antes de a resposta chegar
    final = retratos[-1]
    assert tipos(final) == ["usuario", "raciocinio", "chamada", "resultado", "resposta"]
    assert final.resposta == "resposta 1 para: PASSO A PASSO" and final.sessao == "sessao-1"


def test_a_situacao_diz_o_que_a_rodada_esta_esperando(opcoes, banco):
    por_ultimo_passo = {}
    for retrato in acompanhar("PASSO A PASSO", [], "", opcoes):
        if retrato.resposta is None:
            por_ultimo_passo[tipos(retrato)[-1] if retrato.passos else None] = retrato.situacao
    assert por_ultimo_passo[None] == "Iniciando o agente…"
    assert por_ultimo_passo["usuario"] == "Aguardando o modelo…"
    assert por_ultimo_passo["chamada"] == "Aguardando a ferramenta…"
    assert por_ultimo_passo["resultado"] == "Aguardando o modelo…"


def test_o_ultimo_retrato_resume_a_rodada_com_o_relatorio_de_uso(opcoes, banco):
    *_, final = acompanhar("Oi!", [], "", opcoes)
    assert final.situacao.startswith("Rodada concluída em ")
    assert final.situacao.endswith("2 chamadas ao modelo nesta rodada · custo estimado da conversa até aqui: US$ 0,0031")


def test_a_segunda_rodada_mostra_a_conversa_inteira_desde_o_primeiro_retrato(opcoes, banco):
    *_, primeira = acompanhar("Oi!", [], "", opcoes)
    retratos = list(acompanhar("Tenho forno.", UMA_FALA, primeira.sessao, opcoes))
    assert tipos(retratos[0]) == tipos(primeira)  # a rodada anterior continua à vista enquanto a nova começa
    assert retratos[0].situacao == "Iniciando o agente…"
    assert [passo.rodada for passo in retratos[-1].passos] == [1] * 5 + [2] * 5


def test_conversa_nova_nao_mostra_passos_de_outra_sessao_com_a_mesma_fala(opcoes, banco):
    banco_de_mentira.gravar(banco, "sessao-de-ontem", "user", "PASSO A PASSO")
    banco_de_mentira.gravar(banco, "sessao-de-ontem", "assistant", "resposta de ontem")
    for retrato in acompanhar("PASSO A PASSO", [], "", opcoes):
        assert all(passo.texto != "resposta de ontem" for passo in retrato.passos)
    assert [passo.rodada for passo in retrato.passos] == [1] * 5


def test_tela_vazia_esquece_os_bastidores_da_conversa_anterior(opcoes, banco):
    *_, primeira = acompanhar("Oi!", [], "", opcoes)
    retratos = list(acompanhar("Oi de novo!", [], primeira.sessao, opcoes))
    assert retratos[0].passos == []
    assert [passo.texto for passo in retratos[-1].passos if passo.tipo == "usuario"] == ["Oi de novo!"]


def test_sem_banco_de_sessoes_a_conversa_funciona_e_os_bastidores_avisam(opcoes):
    retratos = list(acompanhar("Oi!", [], "", opcoes))
    assert all(retrato.passos is None for retrato in retratos)
    assert retratos[-1].resposta == "resposta 1 para: Oi!" and retratos[-1].sessao == "sessao-1"


def test_falha_mostra_os_passos_gravados_ate_ela(opcoes, banco):
    *_, final = acompanhar("FALHAR agora", [], "", opcoes)
    assert "não conseguiu responder (código 2)" in final.resposta
    assert tipos(final) == ["usuario", "raciocinio", "chamada", "resultado"]
    assert final.situacao == "A rodada terminou com falha."


def test_abandonar_o_acompanhamento_encerra_o_comando(opcoes, hermes):
    """Aba fechada ou pedido cancelado: uma rodada órfã poderia correr junto com a seguinte."""
    ordem = hermes.parent / "ordem.txt"
    retratos = acompanhar("DEVAGAR", [], "", opcoes)
    for _ in retratos:
        if ordem.exists():
            break
    retratos.close()
    time.sleep(2)  # o comando de mentira escreveria "saiu" 1,5 s depois de "entrou"
    assert ordem.read_text().split() == ["entrou"]


def test_estourar_o_limite_tambem_encerra_o_comando(opcoes, hermes):
    com_pressa = Opcoes(perfil="p", pasta=opcoes.pasta, hermes=str(hermes), limite=1)
    resposta, _ = responder("DEVAGAR", [], "", com_pressa)
    assert "não respondeu em 1 segundos" in resposta
    time.sleep(1)
    assert (hermes.parent / "ordem.txt").read_text().split() == ["entrou"]


# ------------------------------------------------- reiniciar o atendimento


def test_reiniciar_para_o_processo_de_apoio_e_so_depois_apaga(opcoes, hermes, perfil):
    """O servidor de cálculo guarda o estado em memória: apagado o arquivo com ele ligado, o estado antigo voltaria."""
    resultado = reiniciar_atendimento(opcoes)
    assert resultado.feito
    (parada,) = paradas(hermes)
    assert parada["argumentos"] == ["gateway", "stop"] and parada["estado_existia"]
    assert set(resultado.apagados) == DO_ATENDIMENTO
    assert "Atendimento reiniciado" in resultado.mensagem and "4 arquivos" in resultado.mensagem


def test_reiniciar_encerra_antes_a_rodada_que_ficou_em_andamento(opcoes, hermes, perfil):
    """A rodada interrompida pela página leva até meio segundo para encerrar o comando; o reinício não espera por isso."""
    ordem = hermes.parent / "ordem.txt"
    retratos = acompanhar("DEVAGAR", [], "", opcoes)
    for _ in retratos:
        if ordem.exists():
            break
    assert reiniciar_atendimento(opcoes).feito  # ninguém fechou a rodada: é o reinício que encerra o comando dela
    (parada,) = paradas(hermes)
    assert parada["rodada_viva"] is False and parada["estado_existia"]
    retratos.close()
    time.sleep(2)  # o comando de mentira escreveria "saiu" 1,5 s depois de "entrou"
    assert ordem.read_text().split() == ["entrou", "parou"]
    assert interface_web.encerrar_rodadas() == 0  # e não sobra nada registrado como em andamento


def test_reiniciar_apaga_so_o_que_e_do_atendimento(opcoes, perfil):
    """Sessões, configuração, credenciais, dados de outro plugin e arquivos de nome parecido ficam onde estão."""
    assert arquivos(perfil) == DO_ATENDIMENTO | DO_PERFIL
    reiniciar_atendimento(opcoes)
    assert arquivos(perfil) == DO_PERFIL


def test_reiniciar_sem_nada_gravado_nao_e_erro(opcoes, hermes, perfil):
    reiniciar_atendimento(opcoes)
    de_novo = reiniciar_atendimento(opcoes)
    assert de_novo.feito and de_novo.apagados == ()
    assert "Não havia nada gravado" in de_novo.mensagem
    assert len(paradas(hermes)) == 2  # o processo de apoio é parado mesmo assim: ele pode ter estado em memória


def test_reiniciar_em_perfil_que_nunca_conversou(opcoes, hermes):
    resultado = reiniciar_atendimento(opcoes)  # a pasta do perfil de mentira nem existe
    assert resultado.feito and resultado.apagados == ()


def test_se_o_processo_de_apoio_nao_para_nada_e_apagado(opcoes, hermes, perfil):
    (hermes.parent / "parada-falha").touch()
    resultado = reiniciar_atendimento(opcoes)
    assert not resultado.feito
    assert "código 1" in resultado.mensagem and "Nada foi apagado" in resultado.mensagem
    assert "Saída do comando: não foi possível parar" in resultado.mensagem and "\x1b" not in resultado.mensagem
    assert arquivos(perfil) == DO_ATENDIMENTO | DO_PERFIL


def test_parada_que_nao_termina_tem_limite_e_nada_e_apagado(opcoes, hermes, perfil, monkeypatch):
    monkeypatch.setattr(interface_web, "LIMITE_DA_PARADA", 1)
    (hermes.parent / "parada-lenta").touch()
    resultado = reiniciar_atendimento(opcoes)
    assert not resultado.feito and "não parou em 1 segundos" in resultado.mensagem
    assert arquivos(perfil) == DO_ATENDIMENTO | DO_PERFIL


def test_reiniciar_sem_o_comando_do_hermes_nao_apaga_nada(opcoes, perfil, tmp_path):
    sem_comando = Opcoes(perfil=opcoes.perfil, pasta=opcoes.pasta, hermes=str(tmp_path / "nao-existe"))
    resultado = reiniciar_atendimento(sem_comando)
    assert not resultado.feito and "Não encontrei o comando do Hermes" in resultado.mensagem
    assert arquivos(perfil) == DO_ATENDIMENTO | DO_PERFIL


# ---------------------------------------------------- conferir_instalacao


def test_conferencia_aponta_o_que_falta(opcoes, tmp_path, monkeypatch):
    monkeypatch.setattr(interface_web, "pasta_do_perfil", PASTA_DO_PERFIL_DE_VERDADE)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert "perfil 'perfil-de-teste' não está instalado" in conferir_instalacao(opcoes)
    (tmp_path / ".hermes" / "profiles" / "perfil-de-teste").mkdir(parents=True)
    assert conferir_instalacao(opcoes) is None
    assert "não existe" in conferir_instalacao(Opcoes(perfil="perfil-de-teste", pasta=tmp_path / "sumiu", hermes=opcoes.hermes))
    assert "Não encontrei o comando" in conferir_instalacao(Opcoes(perfil="perfil-de-teste", hermes=str(tmp_path / "nao-existe")))


def test_sem_perfil_instalado_a_pagina_nao_sobe(opcoes, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(interface_web, "pasta_do_perfil", PASTA_DO_PERFIL_DE_VERDADE)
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
    _, conversa, _ = aba.predict("Oi, sou a Dona Maria!", [], api_name="/conversa")
    assert [fala["role"] for fala in conversa] == ["user", "assistant"]
    assert texto(conversa[0]) == "Oi, sou a Dona Maria!"
    assert texto(conversa[1]) == "resposta 1 para: Oi, sou a Dona Maria!"
    _, conversa, _ = aba.predict("Tenho forno.", conversa, api_name="/conversa")
    assert len(conversa) == 4 and texto(conversa[3]).startswith("resposta 2")
    assert retomadas(hermes) == [None, "sessao-1"]


def test_cada_aba_do_navegador_tem_a_sua_sessao(pagina, hermes):
    from gradio_client import Client

    uma, outra = Client(pagina, verbose=False), Client(pagina, verbose=False)
    _, conversa, _ = uma.predict("Oi!", [], api_name="/conversa")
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

    _, conversa, _ = Client(pagina, verbose=False).predict("   ", [], api_name="/conversa")
    assert conversa == []
    assert chamadas(hermes) == []


def test_a_caixa_volta_a_aceitar_texto_depois_da_resposta(pagina):
    from gradio_client import Client

    caixa, _, _ = Client(pagina, verbose=False).predict("FALHAR agora", [], api_name="/conversa")
    assert caixa["interactive"] is True and caixa["value"] == ""


def test_pela_pagina_os_bastidores_mostram_os_passos_antes_de_a_resposta_chegar(pagina, banco):
    from gradio_client import Client

    pedido = Client(pagina, verbose=False).submit("PASSO A PASSO", [], api_name="/conversa")
    _, conversa, painel = pedido.result(timeout=30)
    assert texto(conversa[1]) == "resposta 1 para: PASSO A PASSO"
    for trecho in ("Rodada 1", "O modelo pensou", "cozinha · consultar_despensa", "A ferramenta respondeu", "O modelo respondeu"):
        assert trecho in painel
    assert "Rodada concluída em " in painel and "custo estimado da conversa até aqui: US$ 0,0031" in painel
    # Entre a fala e a resposta, a página recebeu a coluna com a decisão do modelo e ainda sem a resposta.
    parciais = [saida[2] for saida in pedido.outputs()[:-1] if isinstance(saida[2], str)]
    assert any("O modelo decidiu chamar" in parcial and "O modelo respondeu" not in parcial for parcial in parciais)
    assert any("Aguardando a ferramenta…" in parcial for parcial in parciais)


def test_pela_pagina_a_segunda_rodada_soma_aos_bastidores_da_primeira(pagina, banco):
    from gradio_client import Client

    aba = Client(pagina, verbose=False)
    _, conversa, _ = aba.predict("Oi!", [], api_name="/conversa")
    _, _, painel = aba.predict("Tenho forno.", conversa, api_name="/conversa")
    assert painel.index("Rodada 1") < painel.index("Rodada 2")
    assert painel.count("O modelo respondeu") == 2


def test_limpar_a_conversa_limpa_os_bastidores(pagina, banco):
    from gradio_client import Client

    aba = Client(pagina, verbose=False)
    aba.predict("Oi!", [], api_name="/conversa")
    painel = aba.predict(api_name="/nova_conversa")
    assert bastidores.VAZIO in painel and "Rodada 1" not in painel


def test_sem_banco_de_sessoes_a_pagina_responde_e_avisa_nos_bastidores(pagina):
    from gradio_client import Client

    _, conversa, painel = Client(pagina, verbose=False).predict("Oi!", [], api_name="/conversa")
    assert texto(conversa[1]) == "resposta 1 para: Oi!"
    assert "Não consegui ler o histórico de sessões" in painel


def test_a_coluna_dos_bastidores_pode_ser_escondida_e_mostrada(interface):
    """A caixa de seleção liga e desliga a coluna inteira; a conversa não é uma das saídas, então nada nela muda."""
    blocos = interface.get_config_file()
    por_id = {componente["id"]: componente for componente in blocos["components"]}
    evento = next(dependencia for dependencia in blocos["dependencies"] if dependencia["api_name"] == "bastidores")
    assert [por_id[i]["type"] for i in evento["inputs"]] == ["checkbox"]
    assert [por_id[i]["type"] for i in evento["outputs"]] == ["column"]
    funcao = interface.fns[evento["id"]].fn
    assert funcao(False).visible is False and funcao(True).visible is True

    def filhos(no):
        return [no["id"], *(i for filho in no.get("children", []) for i in filhos(filho))]

    coluna = next(no for no in _nos(blocos["layout"]) if no["id"] == evento["outputs"][0])
    tipos_na_coluna = {por_id[i]["type"] for i in filhos(coluna)}
    assert "html" in tipos_na_coluna and "chatbot" not in tipos_na_coluna and "textbox" not in tipos_na_coluna


def _nos(no):
    yield no
    for filho in no.get("children", []):
        yield from _nos(filho)


def test_a_pagina_nao_oferece_refazer_nem_desfazer_uma_rodada(interface):
    """Refazer mandaria a mesma fala de novo a uma sessão que já a recebeu, e a compra poderia ser registrada duas vezes."""
    eventos = {evento for dependencia in interface.get_config_file()["dependencies"] for _, evento in dependencia["targets"]}
    assert {"submit", "clear"} <= eventos
    assert not eventos & {"retry", "undo", "edit"}


# ------------------------------------------- reiniciar o atendimento pela página


def _evento(interface, nome: str) -> dict:
    return next(d for d in interface.get_config_file()["dependencies"] if d["api_name"] == nome)


def test_o_botao_de_reiniciar_so_abre_a_confirmacao(interface, hermes, perfil):
    """Reiniciar apaga dados: o primeiro clique mostra o aviso, e desistir o esconde; nenhum dos dois toca no perfil."""
    blocos = interface.get_config_file()
    por_id = {componente["id"]: componente for componente in blocos["components"]}
    pedir, desistir = _evento(interface, "pedir_reinicio"), _evento(interface, "desistir_do_reinicio")
    assert [(por_id[i]["type"], por_id[i]["props"]["value"]) for i, _ in pedir["targets"]] == [("button", "Reiniciar atendimento")]
    assert pedir["outputs"] == desistir["outputs"] and [por_id[i]["type"] for i in pedir["outputs"]] == ["group"]
    aviso = por_id[pedir["outputs"][0]]
    assert aviso["props"]["visible"] is False  # a página abre com o aviso escondido
    assert interface.fns[pedir["id"]].fn().visible is True
    assert interface.fns[desistir["id"]].fn().visible is False
    assert paradas(hermes) == [] and arquivos(perfil) == DO_ATENDIMENTO | DO_PERFIL

    def filhos(no):
        return [no["id"], *(i for filho in no.get("children", []) for i in filhos(filho))]

    no_do_aviso = next(no for no in _nos(blocos["layout"]) if no["id"] == aviso["id"])
    botoes = [por_id[i]["props"]["value"] for i in filhos(no_do_aviso) if por_id[i]["type"] == "button"]
    assert botoes == ["Sim, apagar tudo e recomeçar", "Cancelar"]


def test_o_reinicio_entra_na_fila_das_rodadas_e_interrompe_a_da_propria_aba(interface):
    """Uma fila só para rodadas e reinícios; o clique de confirmação também cancela a rodada em andamento nesta aba."""
    blocos = interface.get_config_file()
    por_id = {componente["id"]: componente for componente in blocos["components"]}
    conversa, reinicio = _evento(interface, "conversa"), _evento(interface, "reiniciar")
    filas = {(interface.fns[e["id"]].concurrency_id, interface.fns[e["id"]].concurrency_limit) for e in (conversa, reinicio)}
    assert filas == {(interface_web.FILA_DO_AGENTE, 1)}
    # O clique cancela a rodada e o reinício vem encadeado depois dele. Em um evento só, o reinício entraria
    # na fila atrás da rodada antes de ela ser cancelada.
    (cancelamento,) = [d for d in blocos["dependencies"] if d["cancels"]]
    clique = next(d for d in blocos["dependencies"] if d["id"] == reinicio["trigger_after"])
    assert cancelamento["cancels"] == [conversa["id"]]
    assert cancelamento["targets"] == clique["targets"]
    assert [(por_id[i]["props"]["value"], evento) for i, evento in clique["targets"]] == [("Sim, apagar tudo e recomeçar", "click")]


def test_pela_pagina_reiniciar_apaga_o_atendimento_e_abre_conversa_nova(pagina, hermes, perfil, banco):
    from gradio_client import Client

    aba = Client(pagina, verbose=False)
    _, tela_antes, _ = aba.predict("Oi!", [], api_name="/conversa")
    recado, caixa, conversa, painel = aba.predict(api_name="/reiniciar")
    assert "Atendimento reiniciado" in recado["value"] and recado["visible"] is True
    assert conversa == [] and caixa["interactive"] is True
    assert bastidores.VAZIO in painel and "Rodada 1" not in painel
    assert arquivos(perfil) == DO_PERFIL
    # Mesmo mandando a tela antiga junto, a sessão da aba foi esquecida: a mensagem seguinte abre outra.
    aba.predict("Oi de novo!", tela_antes, api_name="/conversa")
    assert retomadas(hermes) == [None, None]


def test_reinicio_que_falha_avisa_e_deixa_a_conversa_como_estava(pagina, hermes, perfil):
    from gradio_client import Client

    (hermes.parent / "parada-falha").touch()
    aba = Client(pagina, verbose=False)
    _, tela_antes, _ = aba.predict("Oi!", [], api_name="/conversa")
    recado, caixa, _, _ = aba.predict(api_name="/reiniciar")
    assert "Nada foi apagado" in recado["value"] and recado["visible"] is True
    assert caixa["interactive"] is True  # a caixa é destravada mesmo assim
    assert arquivos(perfil) == DO_ATENDIMENTO | DO_PERFIL
    aba.predict("Continuando", tela_antes, api_name="/conversa")
    assert retomadas(hermes) == [None, "sessao-1"]  # a sessão da aba continua a mesma


def test_o_reinicio_espera_a_rodada_de_outra_aba_terminar(pagina, hermes, perfil):
    """Parar o processo de apoio no meio da rodada de outra pessoa derrubaria as ferramentas dela."""
    from gradio_client import Client

    ordem = hermes.parent / "ordem.txt"
    rodada = Client(pagina, verbose=False).submit("DEVAGAR", [], api_name="/conversa")
    for _ in range(100):
        if ordem.exists():
            break
        time.sleep(0.05)
    Client(pagina, verbose=False).predict(api_name="/reiniciar")
    rodada.result(timeout=30)
    assert ordem.read_text().split() == ["entrou", "saiu", "parou"]
    assert arquivos(perfil) == DO_PERFIL
