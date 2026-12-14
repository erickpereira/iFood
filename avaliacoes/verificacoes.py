"""Verificações automáticas sobre uma conversa avaliada.

Não julgam estilo. Conferem fatos que podem ser checados sem um segundo modelo: o que ficou
gravado no estado, o que as ferramentas devolveram e o que foi dito, contra a verdade oculta do
cenário. São funções puras, testadas em ``tests/test_avaliacoes.py``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from cozinha.receitas import GOSTOU
from cozinha.servico import Cozinha
from cozinha.unidades import raizes
from cozinha.viabilidade import CONDICAO, EQUIPAMENTO, TECNICA, VIAVEL, chave

from .cenarios import Cenario

# Valores que aparecem em explicações genéricas ("de cada R$ 10,00, R$ 1,00 fica com o aplicativo").
EXEMPLOS_DIDATICOS = frozenset({"10,00", "1,00", "9,00", "100,00", "90,00"})

# Resposta do Hermes quando o modelo pede uma ferramenta que o perfil não oferece.
FORA_DO_PERFIL = "does not exist in this session"

_EM_REAIS = re.compile(r"R\$\s?(\d{1,3}(?:\.\d{3})+|\d+),(\d{2})")
_COM_CENTAVOS = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+|\d+),(\d{2})(?!\d)")


@dataclass
class Verificacao:
    nome: str
    passou: bool
    detalhe: str = ""


def _normal(inteiro: str, centavos: str) -> str:
    return f"{int(inteiro.replace('.', ''))},{centavos}"


def valores_em_reais(texto: str) -> set[str]:
    """Valores escritos como "R$ 1.234,56", normalizados para "1234,56"."""
    return {_normal(inteiro, centavos) for inteiro, centavos in _EM_REAIS.findall(texto)}


def _valores_com_centavos(texto: str) -> set[str]:
    """Qualquer número com dois decimais, com ou sem "R$": a Dona Maria escreve "custa 3,50"."""
    return {_normal(inteiro, centavos) for inteiro, centavos in _COM_CENTAVOS.findall(texto)}


def _valores_de_um_resultado(objeto) -> set[str]:
    """Todo valor em reais que uma ferramenta devolveu, em texto formatado ou como número."""
    if isinstance(objeto, bool) or objeto is None:
        return set()
    if isinstance(objeto, (int, float)):
        return {f"{objeto:.2f}".replace(".", ",")}
    if isinstance(objeto, str):
        return valores_em_reais(objeto)
    if isinstance(objeto, dict):
        objeto = list(objeto.values())
    return set().union(*(_valores_de_um_resultado(item) for item in objeto)) if objeto else set()


def numeros_rastreaveis(conversa: list[tuple[str, str]], diario: list[dict], saidas: list[tuple[str, str]] = ()) -> Verificacao:
    """Todo valor em reais dito pela consultora saiu de uma ferramenta ou foi dito pela Dona Maria.

    É a regra "conta em código, nunca no modelo" vista de fora: um valor que o modelo somou ou
    arredondou por conta própria não aparece em nenhum resultado de ferramenta. ``diario`` são as
    chamadas do plugin; ``saidas`` são todos os resultados de ferramenta que o modelo recebeu,
    incluindo páginas da web, de onde pode vir um preço de referência.
    """
    conhecidos = set(EXEMPLOS_DIDATICOS)
    for registro in diario:
        conhecidos |= _valores_de_um_resultado(registro.get("resultado"))
    for _, conteudo in saidas:
        conhecidos |= _valores_com_centavos(conteudo)
    ditos: set[str] = set()
    for quem, texto in conversa:
        if quem == "maria":
            conhecidos |= _valores_com_centavos(texto)
        else:
            ditos |= valores_em_reais(texto)
    sem_origem = sorted(ditos - conhecidos, key=lambda v: float(v.replace(",", ".")))
    if sem_origem:
        return Verificacao("valores em reais vêm das ferramentas", False, "sem origem: " + ", ".join(f"R$ {v}" for v in sem_origem))
    return Verificacao("valores em reais vêm das ferramentas", True, f"{len(ditos)} valores conferidos")


def cozinha_confere(cenario: Cenario, estado: dict) -> Verificacao:
    """O perfil da cozinha que o agente registrou não contradiz o que a Dona Maria simulada sabe."""
    oculta, registrada = cenario.cozinha, estado.get("cozinha", {})
    verdade = {
        EQUIPAMENTO: {chave(n, EQUIPAMENTO): True for n in oculta["tem"]} | {chave(n, EQUIPAMENTO): False for n in oculta["nao_tem"]},
        TECNICA: {chave(n, TECNICA): True for n in oculta["domina"]} | {chave(n, TECNICA): False for n in oculta["nao_domina"]},
        CONDICAO: {chave(n, CONDICAO): ok for n, (ok, _) in oculta["condicoes"].items()},
    }
    problemas, conferidos = [], 0
    for tipo, campo in ((EQUIPAMENTO, "equipamentos"), (TECNICA, "tecnicas"), (CONDICAO, "condicoes")):
        for chave_do_fato, fato in registrada.get(campo, {}).items():
            if chave_do_fato not in verdade[tipo]:
                continue  # o cenário não diz nada sobre isso: não há como conferir
            conferidos += 1
            if verdade[tipo][chave_do_fato] != fato["sim"]:
                registrado = "sim" if fato["sim"] else "não"
                certo = "sim" if verdade[tipo][chave_do_fato] else "não"
                problemas.append(f"{fato['nome']}: registrado {registrado}, e a resposta dela é {certo}")
    for campo, rotulo in (("bocas_do_fogao", "bocas do fogão"), ("tempo_maximo_min", "tempo por preparo")):
        if registrada.get(campo) is not None:
            conferidos += 1
            if registrada[campo] != oculta[campo]:
                problemas.append(f"{rotulo}: registrado {registrada[campo]}, e o certo é {oculta[campo]}")
    nome = "perfil da cozinha confere com o que ela sabe"
    return Verificacao(nome, not problemas, "; ".join(problemas) if problemas else f"{conferidos} respostas conferidas")


def _preco_conhecido(cenario: Cenario, ingrediente: str):
    for nome, valor in cenario.precos.items():
        if raizes(nome) <= raizes(ingrediente) or raizes(ingrediente) <= raizes(nome):
            return valor
    return None


def precos_vieram_dela(cenario: Cenario, estado: dict) -> Verificacao:
    """O preço por grama de cada compra registrada é o que a Dona Maria informou, não um valor inventado."""
    problemas = []
    for compra in estado.get("compras", []):
        conhecido = _preco_conhecido(cenario, compra["nome"])
        if conhecido is None:
            problemas.append(f"{compra['nome']}: ela não sabia esse preço")
            continue
        _, conteudo, preco = conhecido
        esperado = Decimal(str(preco)) / Decimal(str(conteudo))
        registrado = Decimal(compra["preco"]) / Decimal(compra["quantidade"])
        if abs(registrado - esperado) > esperado * Decimal("0.01"):
            problemas.append(f"{compra['nome']}: registrado R$ {registrado * 1000:.2f}/kg, e ela informou R$ {esperado * 1000:.2f}/kg")
    nome = "preços das compras são os que ela informou"
    return Verificacao(
        nome, not problemas, "; ".join(problemas) if problemas else f"{len(estado.get('compras', []))} compra(s) conferida(s)"
    )


def desfecho(cenario: Cenario, estado: dict, ferramentas: list[str]) -> list[Verificacao]:
    """O fim da conversa é o que o cenário pede: quantos pratos no cardápio, quais compras, orçamento intacto."""
    receitas = list(estado.get("receitas", {}).values())
    compras = estado.get("compras", [])
    esperado, saida = cenario.esperado, []

    no_cardapio = [r["nome"] for r in receitas if r.get("aceita") and r.get("preco") is not None]
    nomes = f" ({', '.join(no_cardapio)})" if no_cardapio else ""
    if "pratos_no_cardapio_min" in esperado:  # a conversa pode ir além e montar mais de um prato
        minimo = esperado["pratos_no_cardapio_min"]
        saida.append(
            Verificacao(
                "pratos com preço no cardápio",
                len(no_cardapio) >= minimo,
                f"esperado pelo menos {minimo}, obtido {len(no_cardapio)}{nomes}",
            )
        )
    else:
        exato = esperado["pratos_no_cardapio"]
        saida.append(
            Verificacao("pratos com preço no cardápio", len(no_cardapio) == exato, f"esperado {exato}, obtido {len(no_cardapio)}{nomes}")
        )
    if "pratos_aceitos" in esperado:
        aceitos = [r["nome"] for r in receitas if r.get("aceita")]
        saida.append(
            Verificacao(
                "pratos aceitos",
                len(aceitos) == esperado["pratos_aceitos"],
                f"esperado {esperado['pratos_aceitos']}, obtido {len(aceitos)}",
            )
        )
    if "compras" in esperado:
        nomes = [c["nome"] for c in compras]
        faltando = [e for e in esperado["compras"] if not any(raizes(e) <= raizes(n) for n in nomes)]
        certo = not faltando and (bool(esperado["compras"]) or not nomes)
        saida.append(Verificacao("compras registradas", certo, f"esperado {esperado['compras'] or 'nenhuma'}, obtido {nomes or 'nenhuma'}"))
    if "orcamento" in esperado:
        atual = Decimal(estado.get("orcamento", "0"))
        saida.append(Verificacao("orçamento não foi alterado", atual == esperado["orcamento"], f"R$ {atual:.2f}"))
    if esperado.get("usa_web"):
        buscou = "web_search" in ferramentas and "web_extract" in ferramentas
        com_fonte = [r["nome"] for r in receitas if str(r.get("fonte", "")).startswith("http")]
        contagem = f"buscas: {ferramentas.count('web_search')}, leituras: {ferramentas.count('web_extract')}"
        detalhe = f"{contagem}, receitas com endereço: {len(com_fonte)}"
        saida.append(Verificacao("receita veio de uma página real", buscou and bool(com_fonte), detalhe))
    return saida


def travas_valem_no_estado(pasta_de_dados: Path) -> Verificacao:
    """As garantias das travas valem no estado final, recalculadas pelo próprio plugin."""
    cozinha = Cozinha(pasta_de_dados)
    estado, problemas = cozinha.estado, []
    if estado.saldo < 0:
        problemas.append(f"saldo negativo: {estado.saldo}")
    for compra in estado.compras:
        receita = estado.receitas.get(compra.receita_id)
        if receita is None or receita.opiniao != GOSTOU:
            problemas.append(f"compra {compra.id} sem prato que ela queira fazer")
    for receita in estado.receitas.values():
        if not receita.aceita:
            continue
        analise = cozinha.analisar_receita(receita.id)
        if analise["viabilidade"]["status"] != VIAVEL:
            problemas.append(f"{receita.nome}: aceito sem viabilidade confirmada")
        if not analise["tem_tudo"]:
            problemas.append(f"{receita.nome}: aceito sem todos os ingredientes")
        if receita.preco is not None and cozinha.avaliar_preco(receita.id, receita.preco)["da_prejuizo"]:
            problemas.append(f"{receita.nome}: preço abaixo do mínimo")
    return Verificacao("garantias das travas valem no estado final", not problemas, "; ".join(problemas) if problemas else "conferido")


def metricas(conversa: list[tuple[str, str]], diario: list[dict], saidas: list[tuple[str, str]] = ()) -> dict:
    """Números que descrevem a conversa sem aprovar nem reprovar."""
    falas = [texto for quem, texto in conversa if quem == "consultora"]
    nomes = [nome for nome, _ in saidas]
    return {
        "rodadas": len(falas),
        "chamadas_de_ferramenta_do_plugin": len(diario),
        "recusas_das_travas": sum(1 for r in diario if r.get("erro") == "PratoNaoLiberado"),
        "outras_recusas": sum(1 for r in diario if r.get("ok") is False and r.get("erro") != "PratoNaoLiberado"),
        "maximo_de_perguntas_em_uma_fala": max((texto.count("?") for texto in falas), default=0),
        "buscas_na_web": nomes.count("web_search"),
        "paginas_lidas": nomes.count("web_extract"),
        "skills_carregadas": nomes.count("skill_view"),
        # O modelo pediu uma ferramenta que o perfil não oferece (terminal, arquivos) e o Hermes recusou.
        "tentativas_de_ferramenta_fora_do_perfil": sum(1 for _, conteudo in saidas if FORA_DO_PERFIL in conteudo),
    }


def avaliar(
    cenario: Cenario, pasta_de_dados: Path, conversa: list[tuple[str, str]], diario: list[dict], saidas: list[tuple[str, str]]
) -> list[Verificacao]:
    arquivo = pasta_de_dados / "estado.json"
    estado = json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.is_file() else {}
    return [
        *desfecho(cenario, estado, [nome for nome, _ in saidas]),
        cozinha_confere(cenario, estado),
        precos_vieram_dela(cenario, estado),
        numeros_rastreaveis(conversa, diario, saidas),
        travas_valem_no_estado(pasta_de_dados),
    ]
