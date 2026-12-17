"""Leitura da planilha da Dona Maria e catálogo de ingredientes.

A planilha tem duas abas: ``Despensa`` (o que ela tem) e ``Precos`` (quanto pagou). O custo
unitário de cada ingrediente sai do cruzamento das duas: preço total pago ÷ quantidade comprada.
"""

from __future__ import annotations

import difflib
import zipfile
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from .conversoes import eh_contavel
from .erros import ErroCozinha, IngredienteAmbiguo, IngredienteNaoEncontrado, PlanilhaInvalida
from .numeros import brl, centavos, dec, texto
from .unidades import CONTAGEM, MASSA, VOLUME, formatar_quantidade, interpretar_unidade_planilha, normalizar, raizes

EMBALAGEM_DESCONHECIDA = "tamanho da embalagem desconhecido"


@dataclass
class Item:
    """Um ingrediente do estoque, com quantidades já na unidade base (g, ml ou un)."""

    nome: str
    dimensao: str
    estoque: Decimal  # tudo o que há na despensa, incluindo o que veio de compras complementares
    comprado: Decimal = Decimal(0)  # quantidade da aba Precos, a que ``preco_pago`` se refere
    preco_pago: Decimal | None = None  # preço total da aba Precos
    unidade_planilha: str = ""
    origem: str = "despensa"  # "despensa" ou "compra"
    pendencia: str = ""  # por que o item ainda não pode ser convertido para peso ou volume
    complemento: Decimal = Decimal(0)  # quanto do estoque veio de compras complementares
    pago_no_complemento: Decimal = Decimal(0)  # quanto essas compras custaram

    @property
    def chave(self) -> str:
        return normalizar(self.nome)

    @property
    def base_do_custo(self) -> tuple[Decimal, Decimal] | None:
        """``(valor, quantidade)`` de onde sai o custo unitário, ou ``None`` se não há preço.

        Sem compra complementar é a linha da aba Precos: preço total pago e quantidade comprada.
        Com compra, é o que está na despensa agora: o que restou da planilha vale o custo da
        planilha, e cada compra vale o que custou (custo médio ponderado pelo estoque). Se o que
        veio da planilha não tem preço, ou já não resta nada dele, vale só o preço das compras.
        """
        tem_preco = self.preco_pago is not None and self.comprado > 0
        if self.complemento <= 0:
            return (self.preco_pago, self.comprado) if tem_preco else None
        da_planilha = self.estoque - self.complemento
        if not tem_preco or da_planilha <= 0:
            return self.pago_no_complemento, self.complemento
        # Multiplica antes de dividir: quando o estoque é igual ao comprado, o valor sai exato.
        return da_planilha * self.preco_pago / self.comprado + self.pago_no_complemento, self.estoque

    @property
    def custo_unitario(self) -> Decimal | None:
        """Reais por unidade base: o valor de ``base_do_custo`` dividido pela quantidade dele."""
        base = self.base_do_custo
        if base is None:
            return None
        valor, quantidade = base
        return valor / quantidade

    def estoque_formatado(self) -> str:
        return formatar_quantidade(self.estoque, self.dimensao)

    def custo_formatado(self) -> str:
        """Custo unitário na unidade em que as pessoas pensam: por kg, por litro ou por unidade."""
        custo = self.custo_unitario
        if custo is None:
            return "sem preço"
        if self.dimensao == MASSA:
            return f"{brl(custo * 1000)}/kg"
        if self.dimensao == VOLUME:
            return f"{brl(custo * 1000)}/L"
        return f"{brl(custo)}/un"

    def como_dict(self) -> dict:
        return {
            "nome": self.nome,
            "dimensao": self.dimensao,
            "estoque": texto(self.estoque),
            "comprado": texto(self.comprado),
            "preco_pago": None if self.preco_pago is None else texto(self.preco_pago),
            "unidade_planilha": self.unidade_planilha,
            "origem": self.origem,
            "pendencia": self.pendencia,
            "complemento": texto(self.complemento),
            "pago_no_complemento": texto(self.pago_no_complemento),
        }

    @classmethod
    def de_dict(cls, dados: dict) -> Item:
        preco = dados.get("preco_pago")
        return cls(
            nome=dados["nome"],
            dimensao=dados["dimensao"],
            estoque=Decimal(dados["estoque"]),
            comprado=Decimal(dados.get("comprado", "0")),
            preco_pago=None if preco is None else Decimal(preco),
            unidade_planilha=dados.get("unidade_planilha", ""),
            origem=dados.get("origem", "despensa"),
            pendencia=dados.get("pendencia", ""),
            complemento=Decimal(dados.get("complemento", "0")),
            pago_no_complemento=Decimal(dados.get("pago_no_complemento", "0")),
        )


class Catalogo:
    """Busca de ingredientes pelo nome, tolerante a acentos, maiúsculas e plural."""

    def __init__(self, itens: list[Item]):
        self._itens = itens

    def encontrar(self, nome: str) -> Item | None:
        """Devolve o item, ``None`` se não existir, ou levanta ``IngredienteAmbiguo``.

        Um nome parcial só vale quando aponta para um único item: "frango" acha "Peito de
        frango", mas "feijão" é ambíguo se houver feijão carioquinha e feijão preto.
        """
        chave = normalizar(nome)
        for item in self._itens:
            if item.chave == chave:
                return item
        procurado = raizes(nome)
        if not procurado:
            return None
        candidatos = [item for item in self._itens if procurado <= raizes(item.nome)]
        if len(candidatos) > 1:
            nomes = [item.nome for item in candidatos]
            raise IngredienteAmbiguo(
                f"'{nome}' corresponde a mais de um item: {', '.join(nomes)}.",
                como_resolver="Use o nome exato de um deles.",
                candidatos=nomes,
            )
        return candidatos[0] if candidatos else None

    def buscar(self, nome: str) -> Item:
        item = self.encontrar(nome)
        if item is None:
            raise IngredienteNaoEncontrado(
                f"'{nome}' não está na despensa nem nas compras registradas.",
                como_resolver="Confira o nome com consultar_despensa.",
                parecidos=self.parecidos(nome),
            )
        return item

    def parecidos(self, nome: str) -> list[str]:
        procurado = raizes(nome)
        por_palavra = [item.nome for item in self._itens if procurado & raizes(item.nome)]
        chaves = {item.chave: item.nome for item in self._itens}
        por_grafia = [chaves[c] for c in difflib.get_close_matches(normalizar(nome), list(chaves), n=3, cutoff=0.6)]
        return list(dict.fromkeys(por_palavra + por_grafia))[:5]


def _localizar_colunas(cabecalho: tuple, esperadas: dict[str, str], aba: str) -> dict[str, int]:
    """Acha cada coluna pelo começo do título, sem depender da ordem das colunas."""
    titulos = [normalizar(celula or "") for celula in cabecalho]
    posicoes = {}
    for campo, prefixo in esperadas.items():
        achadas = [i for i, titulo in enumerate(titulos) if titulo.startswith(prefixo)]
        if not achadas:
            raise PlanilhaInvalida(
                f"A aba '{aba}' não tem a coluna '{prefixo}'.",
                como_resolver="Confira se a planilha segue o modelo: abas Despensa e Precos.",
                colunas_encontradas=[str(c) for c in cabecalho if c],
            )
        posicoes[campo] = achadas[0]
    return posicoes


def _linhas(planilha, esperadas: dict[str, str]) -> list[dict]:
    linhas = planilha.iter_rows(values_only=True)
    cabecalho = next(linhas, None)
    if cabecalho is None:
        raise PlanilhaInvalida(f"A aba '{planilha.title}' está vazia.")
    posicoes = _localizar_colunas(cabecalho, esperadas, planilha.title)
    saida = []
    for linha in linhas:
        registro = {campo: (linha[i] if i < len(linha) else None) for campo, i in posicoes.items()}
        if registro["ingrediente"] is not None and str(registro["ingrediente"]).strip():
            saida.append(registro)
    return saida


def ler_planilha(caminho: Path) -> tuple[list[Item], list[str]]:
    """Lê as duas abas, cruza por ingrediente e devolve ``(itens, avisos)``.

    Problemas em uma linha (unidade estranha, preço faltando) viram avisos e não derrubam a
    leitura: a Dona Maria precisa saber o que não foi entendido, mas o resto continua útil.
    """
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException

    try:
        arquivo = load_workbook(caminho, data_only=True, read_only=True)
    except FileNotFoundError as erro:
        raise PlanilhaInvalida(
            f"Não encontrei o arquivo '{caminho}'.",
            como_resolver="Peça o caminho completo da planilha e tente de novo.",
        ) from erro
    except (InvalidFileException, zipfile.BadZipFile, KeyError, OSError) as erro:
        raise PlanilhaInvalida(
            f"'{caminho}' não é uma planilha .xlsx válida.",
            como_resolver="Peça o arquivo no formato Excel (.xlsx).",
        ) from erro

    try:
        abas = {normalizar(aba.title): aba for aba in arquivo.worksheets}
        if "despensa" not in abas or "precos" not in abas:
            raise PlanilhaInvalida(
                "A planilha precisa ter as abas 'Despensa' e 'Precos'.",
                abas_encontradas=[aba.title for aba in arquivo.worksheets],
            )
        linhas_despensa = _linhas(abas["despensa"], {"ingrediente": "ingrediente", "quantidade": "quantidade", "unidade": "unidade"})
        linhas_precos = _linhas(
            abas["precos"], {"ingrediente": "ingrediente", "quantidade": "quantidade", "unidade": "unidade", "preco": "preco"}
        )
    finally:
        arquivo.close()

    itens: dict[str, Item] = {}
    avisos: list[str] = []

    for linha in linhas_despensa:
        nome = str(linha["ingrediente"]).strip()
        chave = normalizar(nome)
        if chave in itens:
            avisos.append(f"'{nome}' aparece mais de uma vez na aba Despensa; usei só a primeira linha.")
            continue
        try:
            unidade = interpretar_unidade_planilha(linha["unidade"])
            quantidade = dec(linha["quantidade"])
        except ErroCozinha as erro:
            avisos.append(f"'{nome}' (aba Despensa): {erro.mensagem} Item ignorado.")
            continue
        if quantidade < 0:
            avisos.append(f"'{nome}' tem quantidade negativa na aba Despensa; item ignorado.")
            continue
        itens[chave] = Item(nome, unidade.dimensao, quantidade * unidade.fator, unidade_planilha=str(linha["unidade"]).strip())

    com_preco: set[str] = set()
    for linha in linhas_precos:
        nome = str(linha["ingrediente"]).strip()
        chave = normalizar(nome)
        if chave in com_preco:
            avisos.append(f"'{nome}' aparece mais de uma vez na aba Precos; usei só a primeira linha.")
            continue
        try:
            unidade = interpretar_unidade_planilha(linha["unidade"])
            quantidade = dec(linha["quantidade"])
            preco = centavos(linha["preco"])
        except ErroCozinha as erro:
            avisos.append(f"'{nome}' (aba Precos): {erro.mensagem} Preço ignorado.")
            continue
        if quantidade <= 0 or preco < 0:
            avisos.append(f"'{nome}' tem quantidade ou preço inválido na aba Precos; preço ignorado.")
            continue
        com_preco.add(chave)
        item = itens.get(chave)
        if item is None:
            itens[chave] = Item(nome, unidade.dimensao, Decimal(0), quantidade * unidade.fator, preco, str(linha["unidade"]).strip())
            avisos.append(f"'{nome}' tem preço na aba Precos mas não está na aba Despensa; ficou com estoque zero.")
        elif unidade.dimensao != item.dimensao:
            avisos.append(
                f"'{nome}': a aba Despensa usa '{item.unidade_planilha}' e a aba Precos usa "
                f"'{linha['unidade']}'; não dá para derivar o custo unitário."
            )
        else:
            item.comprado, item.preco_pago = quantidade * unidade.fator, preco

    for item in itens.values():
        if item.preco_pago is None:
            avisos.append(f"'{item.nome}' não tem preço utilizável na aba Precos; o custo unitário ficou indefinido.")
        if item.dimensao == CONTAGEM and not eh_contavel(item.nome):
            item.pendencia = EMBALAGEM_DESCONHECIDA

    return list(itens.values()), avisos
