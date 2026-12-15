"""Bastidores da conversa: o que o agente fez, passo a passo, para chegar a cada resposta.

O Hermes grava cada mensagem de uma sessão no banco SQLite do perfil (``state.db``) assim que ela
acontece: a fala recebida, o que o modelo decidiu (o raciocínio resumido, o que disse e as ferramentas
que pediu) e o que cada ferramenta devolveu. Este módulo lê essas linhas, sempre em modo somente
leitura, e as transforma em uma lista de passos e no HTML da coluna lateral da página.

Nada aqui chama o modelo, altera o banco ou depende do Gradio: só a biblioteca padrão.
"""

from __future__ import annotations

import html
import json
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

LIMITE_DO_TEXTO = 1500  # caracteres mostrados de uma fala, de um raciocínio ou de um resumo
LIMITE_DA_RESPOSTA = 280  # a resposta inteira já está na conversa; aqui basta o começo, para marcar o fim da rodada
LIMITE_DOS_ARGUMENTOS = 300  # caracteres dos argumentos de uma chamada mostrados em uma linha
LIMITE_DO_DETALHE = 6000  # caracteres mostrados de argumentos e resultados por extenso

ROTULOS = {
    "usuario": "Mensagem recebida",
    "raciocinio": "O modelo pensou",
    "fala": "O modelo disse",
    "chamada": "O modelo decidiu chamar",
    "resultado": "A ferramenta respondeu",
    "resposta": "O modelo respondeu",
}
# O que fazem as ferramentas do próprio Hermes; as do plugin se explicam pelo nome e pelos argumentos.
EXPLICACOES = {
    "tool_search": "procurar ferramentas pelo assunto",
    "tool_describe": "ler a descrição de ferramentas antes de usá-las",
    "skill_view": "abrir um procedimento (skill)",
    "skills_list": "listar os procedimentos disponíveis",
    "web_search": "pesquisar na web",
    "web_extract": "ler páginas da web",
    "memory": "gravar ou consultar a memória",
    "clarify": "fazer uma pergunta de esclarecimento",
    "todo": "atualizar a lista de etapas",
}
VAZIO = "Os passos aparecem aqui durante a conversa: o que o modelo pensou, as ferramentas que decidiu chamar e o que elas responderam."
ILEGIVEL = "Não consegui ler o histórico de sessões do Hermes neste perfil. A conversa funciona normalmente, só sem os bastidores."


@dataclass(frozen=True)
class Passo:
    """Um acontecimento da conversa, na ordem em que o Hermes o gravou."""

    tipo: str  # "usuario", "raciocinio", "fala", "chamada", "resultado" ou "resposta"
    linha: int  # identificador da mensagem no banco; cresce com o tempo
    rodada: int  # 1 para a primeira mensagem da conversa
    quando: float  # instante gravado pelo Hermes, em segundos desde 1970
    ferramenta: str = ""  # nome da ferramenta como o Hermes o grava, nas chamadas e nos resultados
    texto: str = ""  # o que aparece sempre
    detalhe: str = ""  # o que fica recolhido: argumentos ou resultado por extenso
    ok: bool | None = None  # resultado de ferramenta: aceitou, recusou ou não informou


# ------------------------------------------------------------------ leitura


def banco_do_perfil(perfil: str) -> Path:
    """Banco de sessões que o Hermes mantém para o perfil."""
    return Path.home() / ".hermes" / "profiles" / perfil / "state.db"


def _consultar(banco: Path, sql: str, parametros: tuple = ()) -> list[tuple]:
    """Consulta somente leitura; ``mode=ro`` também impede o SQLite de criar um banco que não existe."""
    conexao = sqlite3.connect(f"{banco.resolve().as_uri()}?mode=ro", uri=True, timeout=2)
    try:
        return conexao.execute(sql, parametros).fetchall()
    finally:
        conexao.close()


def marcador(banco: Path) -> int | None:
    """Identificador da última mensagem gravada: o que vier depois pertence à rodada que vai começar.

    ``None`` quando o banco não pôde ser lido; sem marcador não dá para saber o que é novo.
    """
    try:
        return int(_consultar(banco, "select coalesce(max(id), 0) from messages")[0][0])
    except (sqlite3.Error, OSError, IndexError, TypeError, ValueError):
        return None


def sessao_da_mensagem(banco: Path, depois_de: int | None, mensagem: str) -> str:
    """Sessão em que o Hermes gravou esta fala depois do marcador; vazio enquanto ela não aparece.

    Serve à primeira rodada de uma conversa, quando o identificador da sessão ainda não é conhecido.
    O marcador é indispensável: as mensagens de exemplo se repetem de uma conversa para outra.
    """
    if depois_de is None:
        return ""
    sql = "select session_id from messages where id > ? and role = 'user' and content = ? order by id limit 1"
    try:
        linhas = _consultar(banco, sql, (depois_de, mensagem))
    except (sqlite3.Error, OSError):
        return ""
    return str(linhas[0][0]) if linhas else ""


def ler(banco: Path, sessao: str) -> list[Passo] | None:
    """Passos da sessão, do mais antigo ao mais recente. ``None`` quando o banco não pôde ser lido."""
    sql = (
        "select id, role, content, tool_calls, tool_name, timestamp, reasoning, reasoning_content "
        "from messages where session_id = ? order by id"
    )
    try:
        linhas = _consultar(banco, sql, (sessao,))
    except (sqlite3.Error, OSError):
        return None
    passos: list[Passo] = []
    rodada = 0
    for identificador, papel, conteudo, chamadas, ferramenta, quando, raciocinio, raciocinio_alternativo in linhas:
        conteudo = conteudo if isinstance(conteudo, str) else ""
        comum = {"linha": int(identificador), "quando": float(quando or 0)}
        if papel == "user":
            rodada += 1
            passos.append(Passo("usuario", rodada=rodada, texto=_cortar(conteudo, LIMITE_DO_TEXTO), **comum))
        elif papel == "assistant":
            pensamento = str(raciocinio or raciocinio_alternativo or "").strip()
            if pensamento:
                passos.append(Passo("raciocinio", rodada=rodada, texto=_cortar(pensamento, LIMITE_DO_TEXTO), **comum))
            pedidas = _chamadas(chamadas)
            if pedidas and conteudo.strip():
                passos.append(Passo("fala", rodada=rodada, texto=_cortar(conteudo.strip(), LIMITE_DO_TEXTO), **comum))
            for nome, argumentos in pedidas:
                em_linha, por_extenso = _argumentos(argumentos)
                passos.append(Passo("chamada", rodada=rodada, ferramenta=nome, texto=em_linha, detalhe=por_extenso, **comum))
            if not pedidas and conteudo.strip():
                inicio_da_resposta = _cortar(conteudo.strip(), LIMITE_DA_RESPOSTA, "… (continua na conversa)")
                passos.append(Passo("resposta", rodada=rodada, texto=inicio_da_resposta, **comum))
        elif papel == "tool":
            ok, resumo, detalhe = _resultado(conteudo)
            passos.append(
                Passo("resultado", rodada=rodada, ferramenta=str(ferramenta or "?"), texto=resumo, detalhe=detalhe, ok=ok, **comum)
            )
    return passos


# ------------------------------------------------- formato gravado pelo Hermes


def _cortar(texto: str, limite: int, aviso: str = "") -> str:
    """O texto inteiro quando cabe no limite; do contrário, o começo dele e um aviso de que foi cortado."""
    if len(texto) <= limite:
        return texto
    return texto[:limite] + (aviso or f"… (cortado aqui; são {len(texto)} caracteres)")


def _json_ou_texto(valor):
    """O valor lido como JSON quando for um texto em JSON; do contrário, o próprio valor."""
    if not isinstance(valor, str):
        return valor
    try:
        return json.loads(valor)
    except ValueError:
        return valor


def _chamadas(gravado: str | None) -> list[tuple[str, object]]:
    """``(nome, argumentos)`` de cada ferramenta que o modelo pediu em uma mensagem.

    O Hermes entrega as ferramentas dos plugins por meio de uma ferramenta-envelope, ``tool_call``, cujo
    argumento ``calls`` lista as chamadas de verdade. Aqui o envelope é desfeito.
    """
    itens = _json_ou_texto(gravado or "")
    pedidas: list[tuple[str, object]] = []
    for item in itens if isinstance(itens, list) else []:
        funcao = item.get("function") if isinstance(item, dict) else None
        if not isinstance(funcao, dict):
            continue
        nome = str(funcao.get("name") or "?")
        argumentos = _json_ou_texto(funcao.get("arguments"))
        internas = argumentos.get("calls") if nome == "tool_call" and isinstance(argumentos, dict) else None
        if isinstance(internas, list) and internas and all(isinstance(interna, dict) for interna in internas):
            pedidas.extend((str(interna.get("name") or "?"), interna.get("arguments")) for interna in internas)
        else:
            pedidas.append((nome, argumentos))
    return pedidas


def _argumentos(argumentos: object) -> tuple[str, str]:
    """Os argumentos em uma linha e, quando a linha não basta para mostrá-los inteiros, por extenso."""
    if argumentos in (None, "", {}, []):
        return "", ""
    if isinstance(argumentos, dict):
        em_linha = ", ".join(f"{chave}={json.dumps(valor, ensure_ascii=False)}" for chave, valor in argumentos.items())
    else:
        em_linha = argumentos if isinstance(argumentos, str) else json.dumps(argumentos, ensure_ascii=False)
    if len(em_linha) <= LIMITE_DOS_ARGUMENTOS:
        return em_linha, ""
    por_extenso = argumentos if isinstance(argumentos, str) else json.dumps(argumentos, ensure_ascii=False, indent=2)
    return f"{em_linha[:LIMITE_DOS_ARGUMENTOS]}…", _cortar(por_extenso, LIMITE_DO_DETALHE)


_MOLDURA = re.compile(r"\A\s*<untrusted_tool_result\b[^>]*>\n?(.*?)\n?</untrusted_tool_result>\s*\Z", re.DOTALL)
_AVISO_DA_MOLDURA = "The following content was retrieved from an external source."


def _sem_moldura(conteudo: str) -> str:
    """Tira a moldura e o aviso com que o Hermes marca, para o modelo, o que veio de fora (plugins e web)."""
    achado = _MOLDURA.match(conteudo)
    if not achado:
        return conteudo
    miolo = achado.group(1)
    if miolo.startswith(_AVISO_DA_MOLDURA):
        miolo = miolo.partition("\n\n")[2]
    return miolo


def _resultado(conteudo: str) -> tuple[bool | None, str, str]:
    """``(ok, resumo, detalhe)`` de um resultado de ferramenta.

    ``ok`` vem do campo ``ok`` (ferramentas do plugin) ou ``success`` (ferramentas do Hermes). O resumo só
    existe nas recusas, que são o que mais explica o passo seguinte do modelo.
    """
    dado = _json_ou_texto(_sem_moldura(conteudo))
    if isinstance(dado, dict) and set(dado) == {"result"}:  # as ferramentas do plugin chegam embrulhadas assim
        dado = _json_ou_texto(dado["result"])
    ok, resumo = None, ""
    if isinstance(dado, dict):
        ok = next((dado[chave] for chave in ("ok", "success") if isinstance(dado.get(chave), bool)), None)
        if ok is False:
            resumo = " — ".join(str(dado[chave]) for chave in ("erro", "error", "mensagem", "message") if dado.get(chave))
    detalhe = dado if isinstance(dado, str) else json.dumps(dado, ensure_ascii=False, indent=2)
    return ok, _cortar(resumo, LIMITE_DO_TEXTO), _cortar(detalhe, LIMITE_DO_DETALHE)


# --------------------------------------------------------------------- HTML


def nome_legivel(ferramenta: str) -> str:
    """``mcp__cozinha__calcular_cmv`` vira ``cozinha · calcular_cmv``; os demais nomes ficam como estão."""
    partes = ferramenta.split("__", 2)
    return f"{partes[1]} · {partes[2]}" if len(partes) == 3 and partes[0] == "mcp" else ferramenta


def _segundos(valor: float) -> str:
    return f"{valor:.1f} s".replace(".", ",")


def _passo_em_html(passo: Passo, inicio_da_rodada: float) -> str:
    seguro = html.escape
    recusa = passo.tipo == "resultado" and passo.ok is False
    rotulo = "A ferramenta recusou" if recusa else ROTULOS[passo.tipo]
    if passo.tipo == "usuario":
        tempo = time.strftime("%H:%M:%S", time.localtime(passo.quando))
    else:
        tempo = f"+{_segundos(max(0.0, passo.quando - inicio_da_rodada))}"
    corpo = []
    if passo.ferramenta:
        explicacao = EXPLICACOES.get(passo.ferramenta, "") if passo.tipo == "chamada" else ""
        corpo.append(
            f'<div class="ferramenta"><code>{seguro(nome_legivel(passo.ferramenta))}</code>'
            + (f'<span class="explicacao"> para {seguro(explicacao)}</span>' if explicacao else "")
            + "</div>"
        )
    if passo.texto:
        classe = "argumentos" if passo.tipo == "chamada" else "texto"
        corpo.append(f'<div class="{classe}">{seguro(passo.texto)}</div>')
    if passo.detalhe:
        chamada = "ver os argumentos por extenso" if passo.tipo == "chamada" else f"ver o resultado ({len(passo.detalhe)} caracteres)"
        corpo.append(f"<details><summary>{chamada}</summary><pre>{seguro(passo.detalhe)}</pre></details>")
    classes = f"passo {passo.tipo}{' recusa' if recusa else ''}"
    return (
        f'<div class="{classes}"><div class="cabeca"><span class="rotulo">{rotulo}</span>'
        f'<span class="tempo">{tempo}</span></div>{"".join(corpo)}</div>'
    )


def em_html(passos: list[Passo] | None, situacao: str = "", trabalhando: bool = False) -> str:
    """HTML da coluna. Todo texto vindo da conversa, das ferramentas ou da web é escapado antes de entrar.

    ``situacao`` é a linha final (o que se espera agora, ou o resumo da rodada); ``trabalhando`` liga o
    sinal de espera ao lado dela.
    """
    partes: list[str] = []
    if passos is None:
        partes.append(f'<p class="aviso">{html.escape(ILEGIVEL)}</p>')
    elif not passos and not situacao:
        partes.append(f'<p class="aviso">{html.escape(VAZIO)}</p>')
    inicio_da_rodada = 0.0
    for passo in passos or []:
        if passo.tipo == "usuario":
            inicio_da_rodada = passo.quando
            partes.append(f'<div class="rodada">Rodada {passo.rodada}</div>')
        partes.append(_passo_em_html(passo, inicio_da_rodada))
    if situacao:
        pulso = '<span class="pulso"></span>' if trabalhando else ""
        partes.append(f'<div class="situacao{" trabalhando" if trabalhando else ""}">{pulso}{html.escape(situacao)}</div>')
    return f'<div class="bastidores"><div class="folga"></div><div class="trilha">{"".join(partes)}</div></div>'


# A coluna rola por dentro e fica presa ao fim: com "column-reverse" o navegador mantém à vista o último
# passo enquanto a lista cresce. A folga, que vem antes da trilha e por isso fica embaixo dela, ocupa o
# espaço que sobra e deixa os primeiros passos no alto quando ainda são poucos.
ESTILO = """
.bastidores { height: 64vh; overflow-y: auto; display: flex; flex-direction: column-reverse;
  border: 1px solid var(--border-color-primary); border-radius: var(--radius-lg); background: var(--background-fill-secondary); }
.bastidores .folga { flex: 1 1 0; }
.bastidores .trilha { flex: 0 0 auto; padding: 10px 12px; font-size: 13px; line-height: 1.45; color: var(--body-text-color); }
.bastidores .aviso { margin: 4px 2px; color: var(--body-text-color-subdued); }
.bastidores .rodada { margin: 14px 0 6px; font-size: 11px; font-weight: 600; letter-spacing: .06em; text-transform: uppercase;
  color: var(--body-text-color-subdued); }
.bastidores .rodada:first-child { margin-top: 2px; }
.bastidores .passo { margin: 6px 0; padding: 6px 10px; border-left: 3px solid #94a3b8; border-radius: 4px;
  background: var(--background-fill-primary); }
.bastidores .passo.raciocinio { border-left-color: #8b5cf6; }
.bastidores .passo.fala { border-left-color: #64748b; }
.bastidores .passo.chamada { border-left-color: #2563eb; }
.bastidores .passo.resultado { border-left-color: #16a34a; }
.bastidores .passo.resultado.recusa { border-left-color: #dc2626; }
.bastidores .passo.resposta { border-left-color: #ea580c; }
.bastidores .cabeca { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; }
.bastidores .rotulo { font-size: 11px; font-weight: 600; letter-spacing: .03em; text-transform: uppercase;
  color: var(--body-text-color-subdued); }
.bastidores .recusa .rotulo { color: #dc2626; }
.bastidores .tempo { font-size: 11px; font-variant-numeric: tabular-nums; color: var(--body-text-color-subdued); white-space: nowrap; }
.bastidores .texto { margin-top: 3px; white-space: pre-wrap; overflow-wrap: anywhere; }
.bastidores .raciocinio .texto { font-style: italic; }
.bastidores .ferramenta { margin-top: 3px; }
.bastidores .ferramenta code { font-weight: 600; }
.bastidores .explicacao { color: var(--body-text-color-subdued); }
.bastidores .argumentos { margin-top: 3px; font-family: var(--font-mono); font-size: 12px; overflow-wrap: anywhere; }
.bastidores details { margin-top: 4px; }
.bastidores summary { cursor: pointer; font-size: 12px; color: var(--body-text-color-subdued); }
.bastidores pre { margin: 4px 0 0; padding: 8px; max-height: 320px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere;
  font-size: 12px; border-radius: 4px; background: var(--background-fill-secondary); }
.bastidores .situacao { margin: 10px 2px 2px; font-size: 12px; color: var(--body-text-color-subdued); }
.bastidores .pulso { display: inline-block; width: 8px; height: 8px; margin-right: 8px; border-radius: 50%; background: #2563eb;
  animation: bastidores-pulso 1.1s ease-in-out infinite; }
@keyframes bastidores-pulso { 0%, 100% { opacity: .25; } 50% { opacity: 1; } }
"""
