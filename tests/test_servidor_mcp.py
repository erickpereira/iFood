"""Testes pelo protocolo MCP: o que o agente realmente enxerga e chama.

Usam o cliente em processo do SDK, que fala MCP de verdade com o servidor (listagem de
ferramentas, validação dos argumentos pelo esquema, serialização do resultado), sem subprocesso.
"""

import anyio
import pytest

from conftest import ARROZ_DOCE

mcp = pytest.importorskip("mcp", reason="o SDK de MCP só é necessário para o teste de integração")

from server import criar_servidor  # noqa: E402

FERRAMENTAS = {
    "carregar_despensa",
    "consultar_despensa",
    "definir_embalagem",
    "definir_conversao",
    "definir_orcamento",
    "registrar_compra",
    "remover_compra",
    "registrar_receita",
    "analisar_receita",
    "calcular_cmv",
    "cenarios_de_preco",
    "avaliar_preco",
}


def _sessao(tmp_path, roteiro):
    """Abre um cliente MCP ligado ao servidor e executa ``roteiro(chamar, cliente)``."""

    async def principal():
        async with mcp.Client(criar_servidor(tmp_path / "dados")) as cliente:

            async def chamar(ferramenta: str, **argumentos) -> dict:
                resultado = await cliente.call_tool(ferramenta, argumentos)
                assert not resultado.is_error, resultado.content
                return resultado.structured_content

            return await roteiro(chamar, cliente)

    return anyio.run(principal)


def test_o_servidor_expoe_as_doze_ferramentas_com_descricao_e_esquema(tmp_path):
    async def roteiro(chamar, cliente):
        return (await cliente.list_tools()).tools

    ferramentas = _sessao(tmp_path, roteiro)
    assert {f.name for f in ferramentas} == FERRAMENTAS
    for ferramenta in ferramentas:
        assert ferramenta.description and len(ferramenta.description) > 60, ferramenta.name
        propriedades = ferramenta.input_schema.get("properties", {})
        assert propriedades, ferramenta.name
        for nome, esquema in propriedades.items():
            assert esquema.get("description"), f"{ferramenta.name}.{nome} sem descrição"

    receita = next(f for f in ferramentas if f.name == "registrar_receita")
    assert set(receita.input_schema["required"]) == {"nome", "rendimento_porcoes", "ingredientes"}


def test_fluxo_completo_da_planilha_ao_preco(tmp_path, planilha):
    async def roteiro(chamar, cliente):
        carga = await chamar("carregar_despensa", caminho=str(planilha))
        analise = await chamar(
            "registrar_receita", nome="Arroz doce", rendimento_porcoes=6, ingredientes=ARROZ_DOCE, fonte="https://exemplo.test"
        )
        cmv = await chamar("calcular_cmv", receita_id=analise["receita_id"])
        precos = await chamar("cenarios_de_preco", receita_id="arroz-doce")
        conferido = await chamar("avaliar_preco", receita_id="arroz-doce", preco=3)
        return carga, analise, cmv, precos, conferido

    carga, analise, cmv, precos, conferido = _sessao(tmp_path, roteiro)
    assert carga["ok"] and carga["ingredientes"] == 37
    assert analise["tem_tudo"]
    assert (cmv["cmv_total"], cmv["cmv_por_porcao"]) == ("R$ 6,74", "R$ 1,12")
    assert precos["preco_minimo"]["preco"] == "R$ 1,25"
    assert [c["preco"] for c in precos["cenarios"]] == ["R$ 2,00", "R$ 2,50", "R$ 4,00"]
    assert conferido["lucro_por_porcao"] == "R$ 1,58"


def test_erro_de_dominio_chega_como_resposta_com_orientacao(tmp_path, planilha):
    async def roteiro(chamar, cliente):
        sem_despensa = await chamar("consultar_despensa")
        await chamar("carregar_despensa", caminho=str(planilha))
        estouro = await chamar("registrar_compra", nome="Camarão", quantidade=1, unidade="kg", preco_pago=120)
        ambiguo = await chamar("registrar_compra", nome="feijão", quantidade=1, unidade="kg", preco_pago=9)
        return sem_despensa, estouro, ambiguo

    sem_despensa, estouro, ambiguo = _sessao(tmp_path, roteiro)
    assert (sem_despensa["ok"], sem_despensa["erro"]) == (False, "DespensaNaoCarregada")
    assert "carregar_despensa" in sem_despensa["como_resolver"]
    assert (estouro["erro"], estouro["saldo"]) == ("OrcamentoInsuficiente", "R$ 80,00")
    assert ambiguo["candidatos"] == ["Feijão carioquinha", "Feijão preto"]


def test_argumento_fora_do_esquema_e_barrado_pelo_protocolo(tmp_path, planilha):
    async def roteiro(chamar, cliente):
        await chamar("carregar_despensa", caminho=str(planilha))
        return await cliente.call_tool("registrar_receita", {"nome": "Sem ingredientes", "rendimento_porcoes": "muitas"})

    resultado = _sessao(tmp_path, roteiro)
    assert resultado.is_error
