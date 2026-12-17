"""Roda os cenários de avaliação contra o agente real e grava um relatório por cenário.

    uv run --no-project --with-requirements requirements-dev.txt python -m avaliacoes.rodar
    uv run --no-project --with-requirements requirements-dev.txt python -m avaliacoes.rodar --cenario sem-forno --modelo claude-opus-5-5

Cada execução gasta crédito da chave de API: o agente e a Dona Maria simulada são chamadas reais.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
for pasta in (RAIZ / "plugins" / "cozinha", RAIZ / "tests"):
    sys.path.insert(0, str(pasta))

from cozinha import diario as diario_do_plugin  # noqa: E402
from despensa_exemplo import criar_planilha  # noqa: E402

from . import agente, verificacoes  # noqa: E402
from .cenarios import CENARIOS, Cenario  # noqa: E402
from .dona_maria import MODELO_PADRAO, DonaMaria, carregar_env  # noqa: E402


def conversar(cenario: Cenario, modelo: str, modelo_da_simulacao: str, trabalho: Path) -> tuple[list[tuple[str, str]], dict, int]:
    """Conduz a conversa até a Dona Maria encerrar ou o limite de rodadas. Devolve a conversa, o uso e as chamadas ao modelo.

    A despedida dela ainda é entregue à consultora, que responde uma última vez. Ela pode decidir e
    se despedir na mesma mensagem ("fica R$ 12,00, obrigada!"), e parar ali deixaria a decisão sem registro.
    """
    planilha = criar_planilha(trabalho / "despensa_dona_maria.xlsx")
    maria = DonaMaria(cenario, modelo_da_simulacao)
    arquivo_de_uso = trabalho / "uso.json"
    conversa = [("maria", cenario.abertura.format(planilha=planilha))]
    chamadas = 0
    ela_se_despediu = False
    for rodada in range(cenario.max_rodadas):
        resposta = agente.enviar(conversa[-1][1], continuar=rodada > 0, modelo=modelo, cwd=trabalho, arquivo_de_uso=arquivo_de_uso)
        conversa.append(("consultora", resposta))
        chamadas += agente.uso(arquivo_de_uso).get("api_calls", 0)
        print(f"    rodada {rodada + 1}: consultora respondeu ({len(resposta)} caracteres)", flush=True)
        if ela_se_despediu:
            break
        fala, ela_se_despediu = maria.responder(conversa)
        if not fala:
            break
        conversa.append(("maria", fala))
    return conversa, agente.uso(arquivo_de_uso), chamadas


def relatorio(cenario: Cenario, modelo: str, conversa, resultados, metricas: dict, uso: dict) -> str:
    linhas = [
        f"# Avaliação: {cenario.nome}",
        "",
        cenario.descricao,
        "",
        f"Modelo do agente: `{modelo}`",
        "",
        "## Verificações",
        "",
        "| Verificação | Resultado | Detalhe |",
        "|---|---|---|",
    ]
    linhas += [f"| {v.nome} | {'passou' if v.passou else '**FALHOU**'} | {v.detalhe} |" for v in resultados]
    linhas += ["", "## Métricas", "", "| Métrica | Valor |", "|---|---|"]
    linhas += [f"| {nome.replace('_', ' ')} | {valor} |" for nome, valor in metricas.items()]
    if uso:
        linhas += [
            f"| tokens de entrada (acumulado) | {uso.get('input_tokens')} |",
            f"| custo estimado em US$ | {uso.get('estimated_cost_usd', 0):.4f} |",
        ]
    linhas += ["", "## Conversa", ""]
    for quem, texto in conversa:
        linhas += [f"**{'Dona Maria' if quem == 'maria' else 'Consultora'}:**", "", texto, ""]
    return "\n".join(linhas)


def _salvar_insumos(pasta: Path, conversa, saidas) -> None:
    """Guarda o que as verificações usam, para poder reavaliar uma conversa sem pagar por ela de novo.

    Dos resultados de ferramenta ficam só o nome, os valores numéricos e se a ferramenta foi
    recusada por não existir no perfil; o texto das páginas da web não é copiado para o repositório.
    """
    (pasta / "conversa.json").write_text(json.dumps(conversa, ensure_ascii=False, indent=1), encoding="utf-8")
    resumidas = [
        {
            "nome": nome,
            "valores": sorted(verificacoes._valores_com_centavos(conteudo)),
            "fora_do_perfil": verificacoes.FORA_DO_PERFIL in conteudo,
        }
        for nome, conteudo in saidas
    ]
    (pasta / "ferramentas.json").write_text(json.dumps(resumidas, ensure_ascii=False), encoding="utf-8")


def _ler_insumos(pasta: Path) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    conversa = [tuple(fala) for fala in json.loads((pasta / "conversa.json").read_text(encoding="utf-8"))]
    resumidas = json.loads((pasta / "ferramentas.json").read_text(encoding="utf-8"))
    saidas = [(r["nome"], " ".join(r["valores"]) + (f" {verificacoes.FORA_DO_PERFIL}" if r["fora_do_perfil"] else "")) for r in resumidas]
    return conversa, saidas


def _avaliar_pasta(cenario: Cenario, modelo: str, pasta: Path, uso: dict, chamadas: int) -> dict:
    """Aplica as verificações aos arquivos guardados de uma conversa e grava o relatório."""
    conversa, saidas = _ler_insumos(pasta)
    registros = diario_do_plugin.ler(pasta)
    resultados = verificacoes.avaliar(cenario, pasta, conversa, registros, saidas)
    metricas = {**verificacoes.metricas(conversa, registros, saidas), "chamadas_ao_modelo": chamadas}
    (pasta / "relatorio.md").write_text(relatorio(cenario, modelo, conversa, resultados, metricas, uso), encoding="utf-8")
    for v in resultados:
        print(f"    [{'ok' if v.passou else 'FALHOU'}] {v.nome}: {v.detalhe}", flush=True)
    return {
        "cenario": cenario.nome,
        "passou": all(v.passou for v in resultados),
        "verificacoes": [{"nome": v.nome, "passou": v.passou, "detalhe": v.detalhe} for v in resultados],
        "metricas": metricas,
        "custo_usd": uso.get("estimated_cost_usd", 0.0),
        "tokens_de_entrada": uso.get("input_tokens"),
    }


def rodar_cenario(cenario: Cenario, modelo: str, modelo_da_simulacao: str, saida: Path) -> dict:
    print(f"\n== {cenario.nome}: {cenario.descricao}", flush=True)
    agente.reiniciar()
    inicio = agente.marcador()
    trabalho = Path(tempfile.mkdtemp(prefix=f"avaliacao-{cenario.nome}-"))
    try:
        conversa, uso, chamadas = conversar(cenario, modelo, modelo_da_simulacao, trabalho)
    finally:
        agente._hermes("gateway", "stop")  # o servidor grava o estado a cada operação; parar garante o arquivo fechado
    pasta = saida / cenario.nome
    shutil.rmtree(pasta, ignore_errors=True)
    pasta.mkdir(parents=True)
    dados = agente.pasta_de_dados()
    if dados is not None:
        for nome in ("estado.json", "diario.jsonl"):
            if (dados / nome).is_file():
                shutil.copy(dados / nome, pasta / nome)
    _salvar_insumos(pasta, conversa, agente.resultados_de_ferramenta(inicio))
    shutil.rmtree(trabalho, ignore_errors=True)
    return _avaliar_pasta(cenario, modelo, pasta, uso, chamadas)


def reavaliar_cenario(cenario: Cenario, modelo: str, saida: Path, anterior: dict) -> dict | None:
    """Refaz as verificações de uma conversa já gravada, sem chamar modelo nenhum."""
    pasta = saida / cenario.nome
    if not (pasta / "conversa.json").is_file():
        return None
    print(f"\n== {cenario.nome} (reavaliação da conversa gravada)", flush=True)
    uso = {"estimated_cost_usd": anterior.get("custo_usd", 0.0), "input_tokens": anterior.get("tokens_de_entrada")}
    return _avaliar_pasta(cenario, modelo, pasta, uso, anterior.get("metricas", {}).get("chamadas_ao_modelo", 0))


def principal() -> int:
    opcoes = argparse.ArgumentParser(description="Avaliações de conversa da consultora Sabor da Maria.")
    opcoes.add_argument("--modelo", default="claude-haiku-5-5", help="Modelo do agente (padrão: claude-haiku-5-5, o mais barato).")
    opcoes.add_argument("--modelo-da-simulacao", default=MODELO_PADRAO, help="Modelo que faz o papel da Dona Maria.")
    opcoes.add_argument("--cenario", action="append", choices=sorted(CENARIOS), help="Cenário a rodar; pode repetir. Padrão: todos.")
    opcoes.add_argument("--saida", type=Path, help="Pasta dos relatórios. Padrão: avaliacoes/resultados/<modelo>.")
    opcoes.add_argument("--reavaliar", action="store_true", help="Refaz as verificações das conversas já gravadas, sem custo.")
    argumentos = opcoes.parse_args()

    saida = argumentos.saida or RAIZ / "avaliacoes" / "resultados" / argumentos.modelo
    saida.mkdir(parents=True, exist_ok=True)
    arquivo_do_resumo = saida / "resumo.json"
    anteriores = (
        {item["cenario"]: item for item in json.loads(arquivo_do_resumo.read_text(encoding="utf-8"))} if arquivo_do_resumo.is_file() else {}
    )
    escolhidos = argumentos.cenario or list(CENARIOS)

    if argumentos.reavaliar:
        novos = [reavaliar_cenario(CENARIOS[nome], argumentos.modelo, saida, anteriores.get(nome, {})) for nome in escolhidos]
    else:
        carregar_env(RAIZ)
        print(f"Instalando a distribuição no perfil de avaliação '{agente.PERFIL}'...", flush=True)
        agente.preparar_perfil(RAIZ)
        novos = [rodar_cenario(CENARIOS[nome], argumentos.modelo, argumentos.modelo_da_simulacao, saida) for nome in escolhidos]

    # Uma execução parcial atualiza só os cenários que rodou; os demais continuam como estavam.
    anteriores.update({item["cenario"]: item for item in novos if item is not None})
    resumo = [anteriores[nome] for nome in CENARIOS if nome in anteriores]
    arquivo_do_resumo.write_text(json.dumps(resumo, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\nResumo ({argumentos.modelo}):")
    for item in resumo:
        falhas = [v["nome"] for v in item["verificacoes"] if not v["passou"]]
        print(f"  {'passou' if item['passou'] else 'FALHOU'}  {item['cenario']:<20} US$ {item['custo_usd']:.4f}  {'; '.join(falhas)}")
    print(f"  custo total do agente: US$ {sum(item['custo_usd'] for item in resumo):.4f}")
    print(f"  relatórios em {saida}")
    return 0 if all(item["passou"] for item in resumo) else 1


if __name__ == "__main__":
    raise SystemExit(principal())
