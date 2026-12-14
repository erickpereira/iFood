"""Testes pelo protocolo MCP: o que o agente realmente enxerga e chama.

Usam o cliente em processo do SDK, que fala MCP de verdade com o servidor (listagem de
ferramentas, validação dos argumentos pelo esquema, serialização do resultado), sem subprocesso.
"""

import anyio
import pytest

from conftest import ARROZ_DOCE, COZINHA_BASICA, REQUISITOS_SIMPLES

mcp = pytest.importorskip("mcp", reason="o SDK de MCP só é necessário para o teste de integração")

from server import criar_servidor  # noqa: E402

FERRAMENTAS = {
    "carregar_despensa",
    "consultar_despensa",
    "definir_embalagem",
    "definir_conversao",
    "perfil_da_cozinha",
    "registrar_receita",
    "analisar_receita",
    "registrar_opiniao",
    "definir_orcamento",
    "registrar_compra",
    "remover_compra",
    "aceitar_prato",
    "calcular_cmv",
    "cenarios_de_preco",
    "avaliar_preco",
    "definir_preco",
    "resumo_do_cardapio",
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


def test_o_servidor_expoe_as_ferramentas_com_descricao_e_esquema(tmp_path):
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

    por_nome = {f.name: f for f in ferramentas}
    assert set(por_nome["registrar_receita"].input_schema["required"]) == {"nome", "rendimento_porcoes", "ingredientes"}
    # A compra não tem como ser registrada sem dizer para qual receita é.
    assert "receita_id" in por_nome["registrar_compra"].input_schema["required"]


def test_fluxo_completo_da_planilha_ao_cardapio(tmp_path, planilha):
    async def roteiro(chamar, cliente):
        carga = await chamar("carregar_despensa", caminho=str(planilha))
        analise = await chamar(
            "registrar_receita",
            nome="Arroz doce",
            rendimento_porcoes=6,
            ingredientes=ARROZ_DOCE,
            fonte="https://exemplo.test",
            **REQUISITOS_SIMPLES,
        )
        cedo_demais = await chamar("calcular_cmv", receita_id="arroz-doce")
        perfil = await chamar("perfil_da_cozinha", **COZINHA_BASICA, equipamentos=[{"nome": "panela", "sim": True}])
        await chamar("registrar_opiniao", receita_id="arroz-doce", gostou=True, observacao="receita da minha mãe")
        aceite = await chamar("aceitar_prato", receita_id="arroz-doce")
        cmv = await chamar("calcular_cmv", receita_id="arroz-doce")
        precos = await chamar("cenarios_de_preco", receita_id="arroz-doce")
        decisao = await chamar("definir_preco", receita_id="arroz-doce", preco=2.5)
        resumo = await chamar("resumo_do_cardapio")
        return carga, analise, cedo_demais, perfil, aceite, cmv, precos, decisao, resumo

    carga, analise, cedo_demais, perfil, aceite, cmv, precos, decisao, resumo = _sessao(tmp_path, roteiro)
    assert carga["ok"] and carga["ingredientes"] == 37
    assert analise["situacao_do_prato"] == "falta_confirmar_a_cozinha"
    assert (cedo_demais["ok"], cedo_demais["erro"]) == (False, "PratoNaoLiberado")  # a trava vale pelo protocolo
    assert perfil["falta_perguntar"] == []
    assert aceite["situacao_do_prato"] == "aceita_sem_preco"
    assert (cmv["cmv_total"], cmv["cmv_por_porcao"]) == ("R$ 6,74", "R$ 1,12")
    assert precos["preco_minimo"]["preco"] == "R$ 1,25"
    assert [c["preco"] for c in precos["cenarios"]] == ["R$ 2,00", "R$ 2,50", "R$ 4,00"]
    assert decisao["lucro_por_porcao"] == "R$ 1,13"
    assert resumo["pronto_para_lancar"] and resumo["cardapio"][0]["preco"] == "R$ 2,50"


def test_erro_de_dominio_chega_como_resposta_com_orientacao(tmp_path, planilha):
    async def roteiro(chamar, cliente):
        sem_despensa = await chamar("consultar_despensa")
        await chamar("carregar_despensa", caminho=str(planilha))
        await chamar("registrar_receita", nome="Camarão na moranga", rendimento_porcoes=4, ingredientes=ARROZ_DOCE, **REQUISITOS_SIMPLES)
        travada = await chamar(
            "registrar_compra", nome="Camarão", quantidade=1, unidade="kg", preco_pago=60, receita_id="camarao-na-moranga"
        )
        await chamar("perfil_da_cozinha", **COZINHA_BASICA, equipamentos=[{"nome": "panela", "sim": True}])
        await chamar("registrar_opiniao", receita_id="camarao-na-moranga", gostou=True)
        estouro = await chamar(
            "registrar_compra", nome="Camarão", quantidade=1, unidade="kg", preco_pago=120, receita_id="camarao-na-moranga"
        )
        ambiguo = await chamar("registrar_compra", nome="feijão", quantidade=1, unidade="kg", preco_pago=9, receita_id="camarao-na-moranga")
        return sem_despensa, travada, estouro, ambiguo

    sem_despensa, travada, estouro, ambiguo = _sessao(tmp_path, roteiro)
    assert (sem_despensa["ok"], sem_despensa["erro"]) == (False, "DespensaNaoCarregada")
    assert "carregar_despensa" in sem_despensa["como_resolver"]
    assert travada["erro"] == "PratoNaoLiberado" and "registrar_opiniao" in travada["como_resolver"]
    assert (estouro["erro"], estouro["saldo"]) == ("OrcamentoInsuficiente", "R$ 80,00")
    assert ambiguo["candidatos"] == ["Feijão carioquinha", "Feijão preto"]


def test_argumento_fora_do_esquema_e_barrado_pelo_protocolo(tmp_path, planilha):
    async def roteiro(chamar, cliente):
        await chamar("carregar_despensa", caminho=str(planilha))
        sem_ingredientes = await cliente.call_tool("registrar_receita", {"nome": "Sem ingredientes", "rendimento_porcoes": "muitas"})
        sem_receita = await cliente.call_tool("registrar_compra", {"nome": "Sal", "quantidade": 1, "unidade": "kg", "preco_pago": 2})
        resposta_torta = await cliente.call_tool("perfil_da_cozinha", {"equipamentos": [{"nome": "forno", "sim": "talvez"}]})
        return sem_ingredientes, sem_receita, resposta_torta

    for resultado in _sessao(tmp_path, roteiro):
        assert resultado.is_error


def test_toda_chamada_vai_para_o_diario_inclusive_as_recusadas(tmp_path, planilha):
    from cozinha import diario

    async def roteiro(chamar, cliente):
        await chamar("consultar_despensa")
        await chamar("carregar_despensa", caminho=str(planilha))
        await chamar("registrar_receita", nome="Arroz doce", rendimento_porcoes=6, ingredientes=ARROZ_DOCE, **REQUISITOS_SIMPLES)
        await chamar("calcular_cmv", receita_id="arroz-doce")

    _sessao(tmp_path, roteiro)
    registros = diario.ler(tmp_path / "dados")
    assert [(r["ferramenta"], r["ok"], r["erro"]) for r in registros] == [
        ("consultar_despensa", False, "DespensaNaoCarregada"),
        ("carregar_despensa", True, None),
        ("registrar_receita", True, None),
        ("calcular_cmv", False, "PratoNaoLiberado"),
    ]
    assert registros[1]["argumentos"]["posicionais"] == [str(planilha)]
    assert registros[2]["resultado"]["custo_dos_ingredientes"]["soma"] == "R$ 6,74"
    assert all(r["quando"].endswith("+00:00") for r in registros)
