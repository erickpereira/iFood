"""Unidades de medida: as da planilha, as métricas e as caseiras das receitas.

Tudo é reduzido a três grandezas, cada uma com uma unidade base: massa em gramas, volume em
mililitros e contagem em unidades. A planilha traz kg, L, un e embalagens como "un 500g" ou
"balde 2kg"; as receitas trazem xícaras, colheres e dentes de alho.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from .erros import UnidadeDesconhecida
from .numeros import numero

MASSA, VOLUME, CONTAGEM = "massa", "volume", "contagem"
BASE = {MASSA: "g", VOLUME: "ml", CONTAGEM: "un"}

# Uma xícara de chá padrão. As equivalências em gramas (conversoes.py) são dadas por xícara.
ML_POR_XICARA = Decimal(240)


def sem_acentos(texto) -> str:
    return unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()


def normalizar(texto) -> str:
    """Minúsculas, sem acentos e sem pontuação: "Açafrão em pó (cúrcuma)" vira "acafrao em po curcuma"."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sem_acentos(texto).lower()).split())


_PALAVRAS_VAZIAS = frozenset({"de", "da", "do", "das", "dos", "em", "e", "a", "o", "com"})


def _raiz(palavra: str) -> str:
    """Tira o "s" do plural para "ovos" casar com "ovo" e "alcaparras" com "alcaparra"."""
    return palavra[:-1] if len(palavra) > 3 and palavra.endswith("s") else palavra


def raizes(texto) -> frozenset[str]:
    """Conjunto de palavras significativas de um nome, usado para comparar ingredientes."""
    return frozenset(_raiz(p) for p in normalizar(texto).split() if p not in _PALAVRAS_VAZIAS)


@dataclass(frozen=True)
class Medida:
    """Uma unidade usada em receita ou compra."""

    tipo: str  # "metrica", "caseira", "peca" ou "a_gosto"
    nome: str  # nome para exibir: "kg", "xícara", "dente"
    dimensao: str | None = None  # só para métricas e caseiras
    fator: Decimal | None = None  # métrica: quanto vale na unidade base; caseira: mililitros


_SINGULAR = {
    "xicaras": "xicara", "colheres": "colher", "copos": "copo", "pitadas": "pitada",
    "dentes": "dente", "folhas": "folha", "fatias": "fatia", "ramos": "ramo", "macos": "maco",
    "cabecas": "cabeca", "tabletes": "tablete", "cubos": "cubo", "latas": "lata",
    "caixas": "caixa", "caixinhas": "caixinha", "pacotes": "pacote", "saches": "sache",
    "gomos": "gomo", "unidades": "unidade", "gramas": "grama", "quilos": "quilo",
    "kilos": "kilo", "litros": "litro", "mililitros": "mililitro",
}  # fmt: skip

_MEDIDAS: dict[str, Medida] = {}


def _registrar(medida: Medida, *sinonimos: str) -> None:
    for nome in (medida.nome, *sinonimos):
        _MEDIDAS[_chave_medida(nome)] = medida


def _chave_medida(texto) -> str:
    palavras = [p for p in normalizar(texto).split() if p != "de"]
    return " ".join(_SINGULAR.get(p, p) for p in palavras)


_registrar(Medida("metrica", "kg", MASSA, Decimal(1000)), "quilo", "kilo", "quilograma")
_registrar(Medida("metrica", "g", MASSA, Decimal(1)), "gr", "grama")
_registrar(Medida("metrica", "L", VOLUME, Decimal(1000)), "l", "lt", "litro")
_registrar(Medida("metrica", "ml", VOLUME, Decimal(1)), "mililitro")
_registrar(Medida("metrica", "un", CONTAGEM, Decimal(1)), "und", "unid", "unidade")

_registrar(Medida("caseira", "xícara", VOLUME, ML_POR_XICARA), "xicara cha", "xic")
_registrar(Medida("caseira", "copo", VOLUME, Decimal(200)), "copo americano")
_registrar(Medida("caseira", "colher de sopa", VOLUME, Decimal(15)), "colher sopa", "c sopa", "cs")
_registrar(Medida("caseira", "colher de sobremesa", VOLUME, Decimal(10)), "colher sobremesa")
_registrar(Medida("caseira", "colher de chá", VOLUME, Decimal(5)), "colher cha", "c cha")
_registrar(Medida("caseira", "colher de café", VOLUME, Decimal("2.5")), "colher cafe")
_registrar(Medida("caseira", "pitada", VOLUME, Decimal("0.5")))

for _peca in ("dente", "folha", "fatia", "ramo", "maço", "cabeça", "tablete", "cubo", "lata",
              "caixa", "caixinha", "pacote", "sachê", "gomo"):  # fmt: skip
    _registrar(Medida("peca", _peca))

_registrar(Medida("a_gosto", "a gosto"), "quanto baste", "q b", "qb")


def interpretar_medida(texto) -> Medida:
    """Reconhece a unidade de uma linha de receita ou de uma compra.

    Texto vazio conta como unidade ("3 ovos"). Levanta ``UnidadeDesconhecida`` se não reconhecer.
    """
    chave = _chave_medida(texto or "un")
    medida = _MEDIDAS.get(chave)
    if medida is None:
        raise UnidadeDesconhecida(
            f"Não reconheço a unidade '{texto}'.",
            como_resolver=(
                "Use kg, g, L, ml, un, xícara, copo, colher de sopa, colher de chá, pitada, "
                "dente, folha, fatia, maço, lata, caixa, pacote, tablete ou 'a gosto'."
            ),
        )
    return medida


def nome_da_peca(medida: Medida) -> str:
    """Nome sob o qual o peso de uma peça fica registrado nas equivalências ("dente", "maco")."""
    return "unidade" if medida.tipo == "metrica" else normalizar(medida.nome)


@dataclass(frozen=True)
class UnidadeEstoque:
    """Unidade de uma linha da planilha, já reduzida à unidade base."""

    dimensao: str
    fator: Decimal  # quanto vale 1 da unidade da planilha, na unidade base
    embalagem: str = ""  # "un", "balde": preenchido quando a unidade descreve uma embalagem


_EMBALAGEM = re.compile(r"^(?P<embalagem>[a-z]+)\s+(?P<numero>\d+(?:\.\d+)?)\s*(?P<unidade>kg|g|ml|l)$")


def interpretar_unidade_planilha(texto) -> UnidadeEstoque:
    """Lê a coluna "Unidade" da planilha: "kg", "L", "un", "un 500g", "balde 2kg"."""
    bruto = " ".join(sem_acentos(texto or "").lower().replace(",", ".").split())
    simples = _MEDIDAS.get(_chave_medida(bruto)) if bruto else None
    if simples is not None and simples.tipo == "metrica":
        return UnidadeEstoque(simples.dimensao, simples.fator)
    achado = _EMBALAGEM.match(bruto)
    if achado:
        metrica = _MEDIDAS[achado["unidade"]]
        return UnidadeEstoque(metrica.dimensao, Decimal(achado["numero"]) * metrica.fator, achado["embalagem"])
    raise UnidadeDesconhecida(
        f"Não reconheço a unidade '{texto}' da planilha.",
        como_resolver="Unidades aceitas: kg, g, L, ml, un ou embalagem com conteúdo, como 'un 500g'.",
    )


def formatar_quantidade(valor: Decimal, dimensao: str) -> str:
    """Quantidade na unidade base em formato legível: 1500 g vira "1,5 kg"."""
    if dimensao == MASSA:
        return f"{numero(valor / 1000, 3)} kg" if valor >= 1000 else f"{numero(valor, 1)} g"
    if dimensao == VOLUME:
        return f"{numero(valor / 1000, 3)} L" if valor >= 1000 else f"{numero(valor, 1)} ml"
    return f"{numero(valor, 2)} un"
