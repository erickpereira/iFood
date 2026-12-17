# /// script
# requires-python = ">=3.11"
# dependencies = ["gradio>=6,<7"]
# ///
"""Interface web mínima para conversar com a consultora no navegador.

Cada mensagem enviada pela página vira uma chamada ao mesmo comando usado no terminal
(``hermes -p <perfil> --oneshot=...``). A página não fala com o modelo nem com o servidor de cálculo: quem
conduz a conversa continua sendo o Hermes, com a persona, as skills, as ferramentas e as travas do
perfil instalado. Por isso o que vale no terminal vale aqui, sem uma segunda implementação.

Ao lado da conversa, a coluna "Bastidores" mostra o que o agente fez em cada rodada, enquanto acontece:
o raciocínio resumido do modelo, as ferramentas que ele decidiu chamar e o que elas responderam. Esses
passos são lidos do banco de sessões do próprio Hermes (ver ``bastidores.py``).

O botão "Reiniciar atendimento" apaga o que a consultoria guardou no perfil (estado e diário das ferramentas
e as preferências anotadas) e abre uma conversa nova, depois de uma confirmação.

Uso, a partir da pasta onde está a planilha:

    uv run --script interface_web.py
    uv run --script interface_web.py --modelo claude-haiku-5-5 --porta 7861
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import bastidores
from bastidores import Passo

PERFIL_PADRAO = "sabor-da-maria"
HERMES = shutil.which("hermes") or str(Path.home() / ".local" / "bin" / "hermes")
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
INTERVALO = 0.5  # segundos entre uma leitura e outra dos bastidores durante a rodada
ESFORCOS = ("low", "medium", "high", "xhigh", "max")
ESFORCO_PADRAO = "medium"
LIMITE_DA_PARADA = 60  # segundos de espera para o processo de apoio do Hermes parar
# O que o reinício apaga em cada pasta de dados do plugin; a memória de preferências (memories/*.md) também sai.
ARQUIVOS_DO_PLUGIN = ("estado.json", "diario.jsonl")
# Rodadas e reinícios passam por esta fila, um de cada vez: o estado do cardápio é um só por perfil.
FILA_DO_AGENTE = "agente"
# Comandos de rodada iniciados por este processo e ainda não terminados. O reinício os encerra antes de apagar.
_RODADAS_EM_ANDAMENTO: set[subprocess.Popen] = set()
_TRAVA_DAS_RODADAS = threading.Lock()

TITULO = "Sabor da Maria"
DESCRICAO = (
    "Consultoria de cardápio e preço para o delivery da Dona Maria. "
    "Cada resposta chega inteira, depois que a consultora termina de consultar as ferramentas, e pode levar mais de um minuto; "
    "enquanto isso, os bastidores mostram cada passo."
)
DESCRICAO_DOS_BASTIDORES = (
    "O que a consultora fez para responder, na ordem em que aconteceu: o raciocínio resumido do modelo, "
    "as ferramentas que ele decidiu chamar e o que elas devolveram."
)
AVISO_DO_REINICIO = (
    "**Reiniciar o atendimento apaga tudo o que a consultoria guardou:** as receitas e a situação de cada uma, as compras, "
    "as respostas sobre a cozinha, as correções de medida e as preferências anotadas. A planilha não é alterada, e o orçamento "
    "volta ao valor inicial. Uma resposta em andamento nesta aba é interrompida. Não dá para desfazer."
)
# Rótulo do botão -> mensagem que ele coloca na caixa de texto.
EXEMPLOS = {
    "Pedir ideias de pratos": (
        "Oi! Sou a Dona Maria. A planilha da minha despensa está nesta pasta. Que pratos eu posso vender com o que já tenho em casa?"
    ),
    "Trazer uma receita minha": (
        "Oi! Sou a Dona Maria. A planilha da minha despensa está nesta pasta. Quero vender panqueca de carne gratinada. Dá para fazer?"
    ),
    "Ver o cardápio": "O que já temos no cardápio?",
}


@dataclass(frozen=True)
class Opcoes:
    """Como chamar o agente: qual perfil, qual modelo e de que pasta."""

    perfil: str = PERFIL_PADRAO
    modelo: str | None = None  # None usa o modelo configurado no perfil
    pasta: Path = field(default_factory=Path.cwd)  # onde está a planilha; o agente lê os arquivos de regra dessa pasta
    limite: int = 600  # segundos de espera por uma resposta
    hermes: str = HERMES
    # Esforço de raciocínio informado a cada rodada. Informar o esforço é o que faz o Hermes pedir à API o
    # raciocínio resumido, que os bastidores mostram; "medium" é o esforço que o Opus 5.5 e o Haiku 5.5 já
    # usam quando nada é informado. None não informa nada: vale a configuração do perfil.
    raciocinio: str | None = ESFORCO_PADRAO


def comando(mensagem: str, sessao: str, opcoes: Opcoes, arquivo_de_uso: Path) -> list[str]:
    """Linha de comando de uma rodada. Com ``sessao`` a mensagem continua aquela conversa; sem, abre outra.

    A mensagem vai em ``--oneshot=<texto>`` e não em ``-z <texto>`` para que uma fala começada por
    hífen ("- 2 ovos") não seja lida como opção do comando.
    """
    return [
        opcoes.hermes,
        "-p",
        opcoes.perfil,
        *(["--resume", sessao] if sessao else []),
        *(["-m", opcoes.modelo] if opcoes.modelo else []),
        *(["--reasoning", opcoes.raciocinio] if opcoes.raciocinio else []),
        "--usage-file",
        str(arquivo_de_uso),
        f"--oneshot={mensagem}",
    ]


@dataclass(frozen=True)
class Andamento:
    """Retrato de uma rodada: o que o agente já fez e, quando ela acaba, a resposta."""

    passos: list[Passo] | None  # todos os passos da conversa até aqui; None quando o banco de sessões não pôde ser lido
    situacao: str  # o que se espera agora ou, no fim, o resumo da rodada
    resposta: str | None = None  # None enquanto a consultora trabalha
    sessao: str = ""  # sessão que a próxima mensagem deve continuar; só vale junto com a resposta


def _relatorio_de_uso(arquivo_de_uso: Path) -> dict:
    """O que o Hermes grava ao fim da rodada: a sessão, as chamadas ao modelo e o custo estimado."""
    try:
        relatorio = json.loads(arquivo_de_uso.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return relatorio if isinstance(relatorio, dict) else {}


def _situacao(passos: list[Passo] | None, marcador: int | None) -> str:
    """O que a rodada está esperando, a julgar pelo último passo gravado depois do marcador."""
    desta_rodada = [passo for passo in passos or [] if marcador is not None and passo.linha > marcador]
    if not desta_rodada:
        return "Iniciando o agente…"
    return "Aguardando a ferramenta…" if desta_rodada[-1].tipo == "chamada" else "Aguardando o modelo…"


def _resumo_da_rodada(segundos: float, relatorio: dict) -> str:
    """Linha final dos bastidores. No relatório do Hermes as chamadas são as da rodada e o custo é o da sessão inteira."""
    partes = [f"Rodada concluída em {segundos:.0f} s"]
    chamadas, custo = relatorio.get("api_calls"), relatorio.get("estimated_cost_usd")
    if isinstance(chamadas, int) and not isinstance(chamadas, bool):
        partes.append(f"{chamadas} chamada{'' if chamadas == 1 else 's'} ao modelo nesta rodada")
    if isinstance(custo, int | float) and not isinstance(custo, bool):
        partes.append(f"custo estimado da conversa até aqui: US$ {custo:.4f}".replace(".", ","))
    return " · ".join(partes)


def acompanhar(mensagem: str, historico: list, sessao: str, opcoes: Opcoes) -> Iterator[Andamento]:
    """Manda a mensagem ao agente e conta o andamento: um retrato a cada ``INTERVALO`` e, por último, a resposta.

    O último retrato sempre traz ``resposta`` e a sessão que a próxima mensagem deve continuar. Tela vazia
    abre uma sessão nova no Hermes, mesmo que a aba já tenha conversado antes: o que a pessoa vê e o que
    o agente lembra da conversa ficam iguais. O cardápio não se perde com isso, porque mora no estado do
    plugin.

    Uma falha não vira exceção: vira uma fala explicando o que houve, e a sessão anterior é mantida para
    que a mensagem possa ser enviada de novo.

    Abandonar o gerador antes do fim (a aba foi fechada, o pedido foi cancelado) encerra o comando do
    Hermes: ninguém leria a resposta, e uma rodada órfã poderia correr junto com a seguinte.
    """
    if not historico:
        sessao = ""
    banco = bastidores.banco_do_perfil(opcoes.perfil)
    marcador = bastidores.marcador(banco)
    passos = bastidores.ler(banco, sessao) if sessao else ([] if marcador is not None else None)
    yield Andamento(passos, "Iniciando o agente…")
    inicio = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="sabor-da-maria-web-") as pasta_temporaria:
        arquivo_de_uso = Path(pasta_temporaria) / "uso.json"
        # A saída vai para arquivos, e não para canos: ninguém os esvazia enquanto a rodada é acompanhada.
        arquivo_de_saida, arquivo_de_erros = Path(pasta_temporaria) / "saida.txt", Path(pasta_temporaria) / "erros.txt"
        try:
            with arquivo_de_saida.open("wb") as saida, arquivo_de_erros.open("wb") as erros:
                processo = subprocess.Popen(
                    comando(mensagem, sessao, opcoes, arquivo_de_uso),
                    cwd=opcoes.pasta,
                    stdout=saida,
                    stderr=erros,
                    stdin=subprocess.DEVNULL,
                )
        except FileNotFoundError:
            aviso = f"Não encontrei o comando do Hermes em `{opcoes.hermes}`. Confira a instalação descrita no README."
            yield Andamento(passos, "A rodada não começou.", resposta=aviso, sessao=sessao)
            return
        with _TRAVA_DAS_RODADAS:
            _RODADAS_EM_ANDAMENTO.add(processo)
        sessao_da_rodada = sessao
        try:
            while True:
                try:
                    codigo = processo.wait(timeout=INTERVALO)
                    break
                except subprocess.TimeoutExpired:
                    pass
                if time.monotonic() - inicio > opcoes.limite:
                    aviso = f"A consultora não respondeu em {opcoes.limite} segundos. Envie a mensagem de novo."
                    yield Andamento(passos, "A rodada foi interrompida pelo limite de espera.", resposta=aviso, sessao=sessao)
                    return
                sessao_da_rodada = sessao_da_rodada or bastidores.sessao_da_mensagem(banco, marcador, mensagem)
                if sessao_da_rodada:
                    passos = bastidores.ler(banco, sessao_da_rodada)
                yield Andamento(passos, _situacao(passos, marcador))
        finally:
            if processo.poll() is None:
                processo.kill()
                processo.wait()
            with _TRAVA_DAS_RODADAS:
                _RODADAS_EM_ANDAMENTO.discard(processo)
        relatorio = _relatorio_de_uso(arquivo_de_uso)
        resposta = _ANSI.sub("", arquivo_de_saida.read_text(encoding="utf-8", errors="replace")).strip()
        erros_do_comando = _ANSI.sub("", arquivo_de_erros.read_text(encoding="utf-8", errors="replace")).strip()
    sessao_da_rodada = str(relatorio.get("session_id") or "") or sessao_da_rodada
    if sessao_da_rodada:
        passos = bastidores.ler(banco, sessao_da_rodada)
    if codigo != 0 or not resposta:
        detalhe = (erros_do_comando or resposta)[-600:]
        aviso = f"A consultora não conseguiu responder (código {codigo}).\n\n{detalhe}".strip()
        yield Andamento(passos, "A rodada terminou com falha.", resposta=aviso, sessao=sessao)
        return
    resumo = _resumo_da_rodada(time.monotonic() - inicio, relatorio)
    yield Andamento(passos, resumo, resposta=resposta, sessao=str(relatorio.get("session_id") or "") or sessao)


def responder(mensagem: str, historico: list, sessao: str, opcoes: Opcoes) -> tuple[str, str]:
    """Manda a mensagem ao agente e devolve ``(resposta, sessão)``, sem acompanhar o andamento."""
    ultimo = Andamento(None, "")
    for andamento in acompanhar(mensagem, historico, sessao, opcoes):
        ultimo = andamento
    return ultimo.resposta or "", ultimo.sessao


def pasta_do_perfil(perfil: str) -> Path:
    """Pasta do perfil no Hermes, onde ficam o estado do plugin, a memória e o banco de sessões."""
    return Path.home() / ".hermes" / "profiles" / perfil


@dataclass(frozen=True)
class Reinicio:
    """O que aconteceu ao reiniciar o atendimento."""

    feito: bool
    mensagem: str  # o que dizer a quem clicou
    apagados: tuple[str, ...] = ()  # caminhos apagados, relativos à pasta do perfil


def encerrar_rodadas() -> int:
    """Encerra os comandos de rodada que ainda estiverem em andamento neste processo e devolve quantos eram.

    Uma rodada interrompida pela página só encerra o próprio comando no intervalo seguinte de leitura dos
    bastidores. Quem vai apagar o estado não pode contar com esse atraso.
    """
    with _TRAVA_DAS_RODADAS:
        vivos = [processo for processo in _RODADAS_EM_ANDAMENTO if processo.poll() is None]
    for processo in vivos:
        processo.kill()
        processo.wait()
    return len(vivos)


def reiniciar_atendimento(opcoes: Opcoes) -> Reinicio:
    """Apaga o que o atendimento acumulou no perfil, para a próxima conversa começar do zero.

    Saem o estado e o diário das ferramentas e a memória de preferências. O histórico de sessões fica: a
    conversa seguinte abre uma sessão nova e não o lê.

    A ordem importa. Primeiro é encerrado o comando de uma rodada que tenha ficado em andamento. Depois o
    processo de apoio do Hermes é parado, e só então os arquivos são apagados. O servidor de cálculo roda
    dentro desse processo com o estado em memória: apagado o arquivo com ele ligado, a operação seguinte
    gravaria o estado antigo de volta. Se o processo não parar, nada é apagado.
    """
    encerrar_rodadas()
    try:
        parada = subprocess.run(
            [opcoes.hermes, "gateway", "stop"], capture_output=True, text=True, timeout=LIMITE_DA_PARADA, stdin=subprocess.DEVNULL
        )
    except FileNotFoundError:
        return Reinicio(False, f"Não encontrei o comando do Hermes em `{opcoes.hermes}`. Nada foi apagado.")
    except subprocess.TimeoutExpired:
        return Reinicio(False, f"O processo de apoio do Hermes não parou em {LIMITE_DA_PARADA} segundos. Nada foi apagado.")
    if parada.returncode != 0:
        detalhe = _ANSI.sub("", parada.stderr or parada.stdout).strip()[-300:]
        aviso = f"Não consegui parar o processo de apoio do Hermes (código {parada.returncode}). Nada foi apagado."
        return Reinicio(False, f"{aviso} Saída do comando: {detalhe}" if detalhe else aviso)
    perfil = pasta_do_perfil(opcoes.perfil)
    alvos = [dados / nome for dados in sorted((perfil / "plugin-data").glob("agent-plugin-cozinha-*")) for nome in ARQUIVOS_DO_PLUGIN]
    alvos += sorted((perfil / "memories").glob("*.md"))
    apagados: list[str] = []
    for arquivo in alvos:
        try:
            arquivo.unlink()
        except FileNotFoundError:
            continue
        except OSError as erro:
            feitos = f" Já tinham sido apagados: {', '.join(apagados)}." if apagados else ""
            return Reinicio(False, f"Não consegui apagar {arquivo.relative_to(perfil)}: {erro}.{feitos}", tuple(apagados))
        apagados.append(str(arquivo.relative_to(perfil)))
    if not apagados:
        return Reinicio(True, "Atendimento reiniciado. Não havia nada gravado: a próxima mensagem começa do zero.")
    mensagem = (
        "Atendimento reiniciado. Foram apagados o estado da consultoria, o diário das ferramentas e as preferências anotadas "
        f"({len(apagados)} arquivo{'' if len(apagados) == 1 else 's'}). A próxima mensagem começa do zero, com a despensa da planilha."
    )
    return Reinicio(True, mensagem, tuple(apagados))


def conferir_instalacao(opcoes: Opcoes) -> str | None:
    """Devolve o que falta para a interface funcionar, ou ``None`` quando está tudo no lugar."""
    if not Path(opcoes.hermes).is_file():
        return f"Não encontrei o comando do Hermes em {opcoes.hermes}. Siga a instalação descrita no README."
    perfil = pasta_do_perfil(opcoes.perfil)
    if not perfil.is_dir():
        return f"O perfil '{opcoes.perfil}' não está instalado ({perfil}). Siga a instalação descrita no README."
    if not opcoes.pasta.is_dir():
        return f"A pasta {opcoes.pasta} não existe."
    return None


def criar_interface(opcoes: Opcoes):
    """Monta a página: a conversa e, ao lado, os bastidores. O Gradio só é importado aqui, para o resto do módulo não depender dele.

    A página é montada peça a peça, e não com o ``ChatInterface`` pronto do Gradio, porque ele sempre
    oferece "tentar novamente" e "desfazer" em cada resposta. Aqui esses botões enganariam: a rodada
    já foi gravada na sessão do Hermes e as ferramentas já mexeram no cardápio, então refazer a
    pergunta poderia registrar a mesma compra duas vezes, e desfazer só apagaria a fala da tela.
    """
    os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")  # telemetria do Gradio desligada
    import gradio as gr

    def ao_receber(mensagem: str, historico: list, sessao: str):
        """Mostra a fala dela na hora, trava a caixa enquanto a consultora trabalha e vai contando os passos nos bastidores."""
        mensagem = (mensagem or "").strip()
        historico = list(historico or [])
        if not mensagem:
            yield gr.Textbox(value=""), historico, sessao, gr.skip()
            return
        com_a_fala = [*historico, {"role": "user", "content": mensagem}]
        # Caixa travada: uma segunda mensagem enviada antes da resposta partiria de uma conversa desatualizada.
        yield gr.Textbox(value="", interactive=False), com_a_fala, sessao, gr.skip()
        resposta, painel_enviado = None, None
        try:
            with contextlib.closing(acompanhar(mensagem, historico, sessao, opcoes)) as andamentos:
                for andamento in andamentos:
                    painel = bastidores.em_html(andamento.passos, andamento.situacao, trabalhando=andamento.resposta is None)
                    if andamento.resposta is not None:
                        resposta, sessao = andamento.resposta, andamento.sessao
                        break
                    # Sem novidade nada é redesenhado, para não fechar um detalhe que a pessoa abriu para ler.
                    yield gr.skip(), gr.skip(), gr.skip(), (painel if painel != painel_enviado else gr.skip())
                    painel_enviado = painel
        except Exception as erro:  # a caixa precisa ser destravada aconteça o que acontecer
            resposta, painel = f"A página não conseguiu chamar a consultora: {erro}", gr.skip()
        yield gr.Textbox(value="", interactive=True), [*com_a_fala, {"role": "assistant", "content": resposta}], sessao, painel

    def ao_reiniciar():
        """Reinicia o atendimento e devolve a página ao começo: conversa vazia, sessão nova, bastidores limpos e caixa destravada.

        O resultado vai para a linha de recado, com a hora, e não para um aviso flutuante: os avisos do
        Gradio aparecem no canto em que ficam este botão e a caixa dos bastidores, e os cobririam.
        """
        resultado = reiniciar_atendimento(opcoes)
        recado = gr.Markdown(value=f"**{time.strftime('%H:%M')}** · {resultado.mensagem}", visible=True)
        caixa_destravada = gr.Textbox(value="", interactive=True)  # a rodada interrompida não chegou a destravá-la
        if not resultado.feito:
            return gr.Group(visible=False), recado, caixa_destravada, gr.skip(), gr.skip(), gr.skip()
        return gr.Group(visible=False), recado, caixa_destravada, [], "", bastidores.em_html([])

    with gr.Blocks(title=TITULO, analytics_enabled=False, fill_width=True) as pagina:
        with gr.Row():
            with gr.Column(scale=5):
                gr.Markdown(f"# {TITULO}\n\n{DESCRICAO}")
            # Fora da coluna que ela esconde, para continuar à mão quando só a conversa está na tela.
            with gr.Column(scale=1, min_width=220):
                mostrar = gr.Checkbox(value=True, label="Mostrar os bastidores", container=False)
                reiniciar = gr.Button("Reiniciar atendimento", size="sm")
        # O reinício apaga dados: o primeiro botão só abre este aviso, e quem apaga é o botão de confirmação.
        with gr.Group(visible=False) as confirmacao:
            gr.Markdown(AVISO_DO_REINICIO)
            with gr.Row():
                confirmar = gr.Button("Sim, apagar tudo e recomeçar", variant="stop")
                desistir = gr.Button("Cancelar")
        recado = gr.Markdown(visible=False)  # o que o último reinício fez, ou por que não foi feito
        sessao = gr.State("")  # sessão do Hermes desta aba do navegador
        with gr.Row():
            with gr.Column(scale=3, min_width=360):
                conversa = gr.Chatbot(
                    label="Conversa",
                    height="62vh",
                    latex_delimiters=[],  # o agente escreve valores como "R$ 5,26": nenhum cifrão vira fórmula
                    buttons=["copy", "copy_all"],  # sem o botão de compartilhar, que publicaria a conversa fora desta máquina
                    placeholder="Escreva como a Dona Maria escreveria.",
                )
                caixa = gr.Textbox(
                    show_label=False,
                    placeholder="Escreva a sua mensagem e aperte Enter",
                    submit_btn=True,
                    autofocus=True,
                    lines=1,
                    max_lines=6,
                )
                # Clicar em um exemplo só preenche a caixa: enviar gasta crédito e é decisão de quem usa.
                gr.Examples(
                    examples=[[mensagem] for mensagem in EXEMPLOS.values()],
                    example_labels=list(EXEMPLOS),
                    inputs=[caixa],
                    label="Exemplos de mensagem",
                )
            with gr.Column(scale=2, min_width=320) as coluna_dos_bastidores:
                gr.Markdown(f"### Bastidores\n\n{DESCRICAO_DOS_BASTIDORES}")
                painel = gr.HTML(value=bastidores.em_html([]), css_template=bastidores.ESTILO)
        rodada = caixa.submit(
            ao_receber,
            inputs=[caixa, conversa, sessao],
            outputs=[caixa, conversa, sessao, painel],
            concurrency_limit=1,  # o estado do cardápio é um só por perfil: uma rodada por vez, de qualquer aba
            concurrency_id=FILA_DO_AGENTE,
            api_name="conversa",
        )
        reiniciar.click(lambda: gr.Group(visible=True), outputs=[confirmacao], api_name="pedir_reinicio")
        desistir.click(lambda: gr.Group(visible=False), outputs=[confirmacao], api_name="desistir_do_reinicio")
        # O clique primeiro interrompe a rodada desta aba, o que encerra o comando do Hermes, e só então
        # pede o reinício. Em um evento só, o reinício entraria na fila atrás da rodada antes de ela ser
        # interrompida, e esperaria a rodada inteira. Na fila das rodadas, ele espera a de outra aba terminar.
        confirmar.click(fn=None, cancels=[rodada]).then(
            ao_reiniciar,
            outputs=[confirmacao, recado, caixa, conversa, sessao, painel],
            concurrency_limit=1,
            concurrency_id=FILA_DO_AGENTE,
            api_name="reiniciar",
        )
        # A lixeira da conversa limpa a tela e esquece a sessão; o cardápio continua no estado do plugin.
        conversa.clear(lambda: ("", bastidores.em_html([])), outputs=[sessao, painel], api_name="nova_conversa")
        # Escondida a coluna, a conversa ocupa a largura toda; os passos continuam sendo registrados.
        mostrar.change(
            lambda marcado: gr.Column(visible=bool(marcado)), inputs=[mostrar], outputs=[coluna_dos_bastidores], api_name="bastidores"
        )
    return pagina


def _argumentos(argumentos: list[str] | None = None) -> argparse.Namespace:
    analisador = argparse.ArgumentParser(description="Interface web para conversar com a consultora do Sabor da Maria.")
    analisador.add_argument("--perfil", default=PERFIL_PADRAO, help="perfil do Hermes com o agente instalado (padrão: %(default)s)")
    analisador.add_argument("--modelo", default=None, help="modelo para esta execução; sem a opção, vale o do perfil")
    analisador.add_argument("--pasta", type=Path, default=Path.cwd(), help="pasta onde está a planilha (padrão: a pasta atual)")
    analisador.add_argument("--porta", type=int, default=7860, help="porta local da página (padrão: %(default)s)")
    analisador.add_argument("--limite", type=int, default=600, help="segundos de espera por resposta (padrão: %(default)s)")
    analisador.add_argument(
        "--raciocinio",
        choices=[*ESFORCOS, "perfil"],
        default=ESFORCO_PADRAO,
        help="esforço de raciocínio informado ao Hermes, o que torna o raciocínio resumido visível nos bastidores; "
        "'perfil' não informa nada e vale a configuração do perfil (padrão: %(default)s)",
    )
    analisador.add_argument("--sem-navegador", action="store_true", help="não abrir o navegador ao iniciar")
    return analisador.parse_args(argumentos)


def principal(argumentos: list[str] | None = None) -> int:
    escolhas = _argumentos(argumentos)
    opcoes = Opcoes(
        perfil=escolhas.perfil,
        modelo=escolhas.modelo,
        pasta=escolhas.pasta.resolve(),
        limite=escolhas.limite,
        raciocinio=None if escolhas.raciocinio == "perfil" else escolhas.raciocinio,
    )
    problema = conferir_instalacao(opcoes)
    if problema:
        print(problema, file=sys.stderr)
        return 1
    # Só nesta máquina: quem abre a página gasta o crédito da chave e usa a busca na web do agente.
    criar_interface(opcoes).launch(
        server_name="127.0.0.1",
        server_port=escolhas.porta,
        share=False,
        inbrowser=not escolhas.sem_navegador,
        footer_links=["gradio", "settings"],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
