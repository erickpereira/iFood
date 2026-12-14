"""Condutor do agente real pelo comando do Hermes, em um perfil separado do de uso normal.

As avaliações instalam a distribuição em um perfil próprio para não misturar o estado delas com o
de quem usa o agente. Entre um cenário e outro o processo de apoio do Hermes é parado, porque ele
mantém o servidor de cálculo em memória e apagar só o arquivo de estado não bastaria.
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import subprocess
from pathlib import Path

PERFIL = "sabor-da-maria-avaliacao"
HERMES = shutil.which("hermes") or str(Path.home() / ".local" / "bin" / "hermes")
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _hermes(*argumentos: str, cwd: Path | None = None, limite: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run([HERMES, *argumentos], cwd=cwd, capture_output=True, text=True, timeout=limite, stdin=subprocess.DEVNULL)


def pasta_do_perfil() -> Path:
    return Path.home() / ".hermes" / "profiles" / PERFIL


def pasta_de_dados() -> Path | None:
    """Pasta de dados do plugin no perfil de avaliação; só existe depois da primeira chamada de ferramenta."""
    pastas = sorted((pasta_do_perfil() / "plugin-data").glob("agent-plugin-cozinha-*"))
    return pastas[0] if pastas else None


def preparar_perfil(raiz: Path) -> None:
    """Instala (ou reinstala) a distribuição do repositório no perfil de avaliação e liga o ``.env``."""
    resultado = _hermes("profile", "install", str(raiz), "--name", PERFIL, "--force", "-y")
    if resultado.returncode != 0 or "Installed" not in _ANSI.sub("", resultado.stdout):
        raise RuntimeError(f"Não consegui instalar o perfil de avaliação:\n{resultado.stdout}\n{resultado.stderr}")
    ligacao = pasta_do_perfil() / ".env"
    if ligacao.is_symlink() or ligacao.exists():
        ligacao.unlink()
    ligacao.symlink_to(raiz / ".env")


def reiniciar() -> None:
    """Deixa o perfil de avaliação como novo: sem estado, sem diário e sem memória."""
    _hermes("gateway", "stop")
    dados = pasta_de_dados()
    if dados is not None:
        for nome in ("estado.json", "diario.jsonl"):
            (dados / nome).unlink(missing_ok=True)
    for arquivo in (pasta_do_perfil() / "memories").glob("*.md"):
        arquivo.unlink()


def enviar(mensagem: str, *, continuar: bool, modelo: str, cwd: Path, arquivo_de_uso: Path, limite: int = 420) -> str:
    """Manda uma mensagem ao agente e devolve a resposta. ``continuar`` segue a conversa aberta naquela pasta."""
    argumentos = ["-p", PERFIL, *(["-c"] if continuar else []), "-m", modelo, "--usage-file", str(arquivo_de_uso), "-z", mensagem]
    resultado = _hermes(*argumentos, cwd=cwd, limite=limite)
    resposta = _ANSI.sub("", resultado.stdout).strip()
    if resultado.returncode != 0 or not resposta:
        raise RuntimeError(f"O agente não respondeu (código {resultado.returncode}):\n{resultado.stdout[-800:]}\n{resultado.stderr[-800:]}")
    return resposta


def uso(arquivo_de_uso: Path) -> dict:
    """Tokens e custo acumulados da sessão, como o Hermes os grava."""
    try:
        return json.loads(arquivo_de_uso.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _consultar(sql: str, parametros: tuple = ()) -> list[tuple]:
    """Consulta somente leitura ao banco de sessões do perfil de avaliação."""
    banco = pasta_do_perfil() / "state.db"
    if not banco.is_file():
        return []
    conexao = sqlite3.connect(f"file:{banco}?mode=ro", uri=True)
    try:
        return conexao.execute(sql, parametros).fetchall()
    except sqlite3.Error:
        return []
    finally:
        conexao.close()


def marcador() -> int:
    """Posição atual do histórico de mensagens; o que vier depois pertence ao próximo cenário."""
    linhas = _consultar("select coalesce(max(rowid), 0) from messages")
    return linhas[0][0] if linhas else 0


def resultados_de_ferramenta(desde: int) -> list[tuple[str, str]]:
    """``(nome, conteúdo)`` de cada resultado de ferramenta que o modelo recebeu desde o marcador.

    Inclui as ferramentas nativas do Hermes, como a busca na web, que o diário do plugin não vê.
    """
    linhas = _consultar("select tool_name, content from messages where role = 'tool' and rowid > ? order by rowid", (desde,))
    return [(nome or "", conteudo or "") for nome, conteudo in linhas]
