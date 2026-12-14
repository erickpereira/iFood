"""Diário das chamadas de ferramenta, em um arquivo JSON por linha.

Cada chamada que o agente faz fica registrada com os argumentos e o resultado, inclusive as
recusadas. Serve para duas coisas: auditar uma conversa (o que o agente tentou, em que ordem, e
quantas vezes uma trava precisou segurá-lo) e alimentar as avaliações automáticas, que conferem
se todo valor em reais dito à Dona Maria saiu de uma ferramenta.

O diário é só observação. Uma falha ao gravá-lo nunca derruba a ferramenta.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

ARQUIVO = "diario.jsonl"


def anotar(dir_dados: Path | str, ferramenta: str, argumentos: dict, resultado: dict) -> None:
    """Acrescenta uma linha ao diário. Nunca levanta exceção."""
    registro = {
        "quando": datetime.now(UTC).isoformat(timespec="seconds"),
        "ferramenta": ferramenta,
        "ok": bool(resultado.get("ok")) if isinstance(resultado, dict) else None,
        "erro": resultado.get("erro") if isinstance(resultado, dict) else None,
        "argumentos": argumentos,
        "resultado": resultado,
    }
    try:
        pasta = Path(dir_dados)
        pasta.mkdir(parents=True, exist_ok=True)
        with (pasta / ARQUIVO).open("a", encoding="utf-8") as saida:
            saida.write(json.dumps(registro, ensure_ascii=False, default=str) + "\n")
    except OSError:
        pass


def ler(dir_dados: Path | str) -> list[dict]:
    """Lê o diário inteiro; linhas ilegíveis são ignoradas."""
    try:
        linhas = (Path(dir_dados) / ARQUIVO).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    registros = []
    for linha in linhas:
        try:
            registros.append(json.loads(linha))
        except ValueError:
            continue
    return registros
