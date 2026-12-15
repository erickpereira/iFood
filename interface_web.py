# /// script
# requires-python = ">=3.11"
# dependencies = ["gradio>=6,<7"]
# ///
"""Interface web mínima para conversar com a consultora no navegador.

Cada mensagem enviada pela página vira uma chamada ao mesmo comando usado no terminal
(``hermes -p <perfil> --oneshot=...``). A página não fala com o modelo nem com o servidor de cálculo: quem
conduz a conversa continua sendo o Hermes, com a persona, as skills, as ferramentas e as travas do
perfil instalado. Por isso o que vale no terminal vale aqui, sem uma segunda implementação.

Uso, a partir da pasta onde está a planilha:

    uv run --script interface_web.py
    uv run --script interface_web.py --modelo claude-haiku-5-5 --porta 7861
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

PERFIL_PADRAO = "sabor-da-maria"
HERMES = shutil.which("hermes") or str(Path.home() / ".local" / "bin" / "hermes")
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

TITULO = "Sabor da Maria"
DESCRICAO = (
    "Consultoria de cardápio e preço para o delivery da Dona Maria. "
    "Cada resposta chega inteira, depois que a consultora termina de consultar as ferramentas, e pode levar mais de um minuto."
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
        "--usage-file",
        str(arquivo_de_uso),
        f"--oneshot={mensagem}",
    ]


def _sessao_gravada(arquivo_de_uso: Path) -> str:
    """Identificador da sessão que o Hermes grava no relatório de uso; vazio quando não há."""
    try:
        return str(json.loads(arquivo_de_uso.read_text(encoding="utf-8")).get("session_id") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def responder(mensagem: str, historico: list, sessao: str, opcoes: Opcoes) -> tuple[str, str]:
    """Manda a mensagem ao agente e devolve ``(resposta, sessão)``.

    A sessão devolvida é a que a próxima mensagem deve continuar. Tela vazia abre uma sessão nova no
    Hermes, mesmo que a aba já tenha conversado antes: o que a pessoa vê e o que o agente lembra da
    conversa ficam iguais. O cardápio não se perde com isso, porque mora no estado do plugin.

    Uma falha não vira exceção: vira uma fala explicando o que houve, e a sessão anterior é mantida
    para que a mensagem possa ser enviada de novo.
    """
    if not historico:
        sessao = ""
    with tempfile.TemporaryDirectory(prefix="sabor-da-maria-web-") as pasta_temporaria:
        arquivo_de_uso = Path(pasta_temporaria) / "uso.json"
        try:
            resultado = subprocess.run(
                comando(mensagem, sessao, opcoes, arquivo_de_uso),
                cwd=opcoes.pasta,
                capture_output=True,
                text=True,
                timeout=opcoes.limite,
                stdin=subprocess.DEVNULL,
            )
        except FileNotFoundError:
            return f"Não encontrei o comando do Hermes em `{opcoes.hermes}`. Confira a instalação descrita no README.", sessao
        except subprocess.TimeoutExpired:
            return f"A consultora não respondeu em {opcoes.limite} segundos. Envie a mensagem de novo.", sessao
        sessao_da_rodada = _sessao_gravada(arquivo_de_uso)
    resposta = _ANSI.sub("", resultado.stdout).strip()
    if resultado.returncode != 0 or not resposta:
        detalhe = _ANSI.sub("", resultado.stderr or resultado.stdout).strip()[-600:]
        return f"A consultora não conseguiu responder (código {resultado.returncode}).\n\n{detalhe}".strip(), sessao
    return resposta, sessao_da_rodada or sessao


def conferir_instalacao(opcoes: Opcoes) -> str | None:
    """Devolve o que falta para a interface funcionar, ou ``None`` quando está tudo no lugar."""
    if not Path(opcoes.hermes).is_file():
        return f"Não encontrei o comando do Hermes em {opcoes.hermes}. Siga a instalação descrita no README."
    perfil = Path.home() / ".hermes" / "profiles" / opcoes.perfil
    if not perfil.is_dir():
        return f"O perfil '{opcoes.perfil}' não está instalado ({perfil}). Siga a instalação descrita no README."
    if not opcoes.pasta.is_dir():
        return f"A pasta {opcoes.pasta} não existe."
    return None


def criar_interface(opcoes: Opcoes):
    """Monta a página de conversa. O Gradio só é importado aqui, para o resto do módulo não depender dele.

    A página é montada peça a peça, e não com o ``ChatInterface`` pronto do Gradio, porque ele sempre
    oferece "tentar novamente" e "desfazer" em cada resposta. Aqui esses botões enganariam: a rodada
    já foi gravada na sessão do Hermes e as ferramentas já mexeram no cardápio, então refazer a
    pergunta poderia registrar a mesma compra duas vezes, e desfazer só apagaria a fala da tela.
    """
    os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")  # telemetria do Gradio desligada
    import gradio as gr

    def ao_receber(mensagem: str, historico: list, sessao: str):
        """Mostra a fala dela na hora, trava a caixa enquanto a consultora trabalha e depois mostra a resposta."""
        mensagem = (mensagem or "").strip()
        historico = list(historico or [])
        if not mensagem:
            yield gr.Textbox(value=""), historico, sessao
            return
        com_a_fala = [*historico, {"role": "user", "content": mensagem}]
        # Caixa travada: uma segunda mensagem enviada antes da resposta partiria de uma conversa desatualizada.
        yield gr.Textbox(value="", interactive=False), com_a_fala, sessao
        try:
            resposta, sessao = responder(mensagem, historico, sessao, opcoes)
        except Exception as erro:  # a caixa precisa ser destravada aconteça o que acontecer
            resposta = f"A página não conseguiu chamar a consultora: {erro}"
        yield gr.Textbox(value="", interactive=True), [*com_a_fala, {"role": "assistant", "content": resposta}], sessao

    with gr.Blocks(title=TITULO, analytics_enabled=False) as pagina:
        gr.Markdown(f"# {TITULO}\n\n{DESCRICAO}")
        sessao = gr.State("")  # sessão do Hermes desta aba do navegador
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
        caixa.submit(
            ao_receber,
            inputs=[caixa, conversa, sessao],
            outputs=[caixa, conversa, sessao],
            concurrency_limit=1,  # o estado do cardápio é um só por perfil: uma rodada por vez, de qualquer aba
            api_name="conversa",
        )
        # A lixeira da conversa limpa a tela e esquece a sessão; o cardápio continua no estado do plugin.
        conversa.clear(lambda: "", outputs=[sessao], api_name="nova_conversa")
    return pagina


def _argumentos(argumentos: list[str] | None = None) -> argparse.Namespace:
    analisador = argparse.ArgumentParser(description="Interface web para conversar com a consultora do Sabor da Maria.")
    analisador.add_argument("--perfil", default=PERFIL_PADRAO, help="perfil do Hermes com o agente instalado (padrão: %(default)s)")
    analisador.add_argument("--modelo", default=None, help="modelo para esta execução; sem a opção, vale o do perfil")
    analisador.add_argument("--pasta", type=Path, default=Path.cwd(), help="pasta onde está a planilha (padrão: a pasta atual)")
    analisador.add_argument("--porta", type=int, default=7860, help="porta local da página (padrão: %(default)s)")
    analisador.add_argument("--limite", type=int, default=600, help="segundos de espera por resposta (padrão: %(default)s)")
    analisador.add_argument("--sem-navegador", action="store_true", help="não abrir o navegador ao iniciar")
    return analisador.parse_args(argumentos)


def principal(argumentos: list[str] | None = None) -> int:
    escolhas = _argumentos(argumentos)
    opcoes = Opcoes(perfil=escolhas.perfil, modelo=escolhas.modelo, pasta=escolhas.pasta.resolve(), limite=escolhas.limite)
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
