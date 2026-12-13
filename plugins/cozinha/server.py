# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp>=2,<3", "openpyxl>=3.1,<4"]
# ///
"""Servidor MCP "cozinha": as ferramentas de cálculo da consultora da Dona Maria.

Este arquivo só traduz chamadas MCP em chamadas ao pacote ``cozinha``. Não há regra de negócio
aqui: a aritmética, as conversões de unidade e o estado ficam no pacote, que tem testes próprios.

O Hermes inicia o servidor a partir do ``mcp.json`` deste plugin, com
``uv run --script server.py --dados <pasta de dados do plugin>``. O bloco acima declara as
dependências, então não há ambiente virtual para preparar.
"""

import argparse
import os
import sys
from pathlib import Path
from typing import Annotated, Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mcp.server.mcpserver import MCPServer  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from cozinha.erros import ErroCozinha  # noqa: E402
from cozinha.servico import Cozinha  # noqa: E402

INSTRUCOES = """\
Ferramentas de cálculo para montar o cardápio da Dona Maria. Toda conta (custo unitário, \
conversão de medidas, CMV, preço) é feita aqui: repasse os valores e as contas que as \
ferramentas devolvem, sem recalcular de cabeça.

Ordem usual: carregar_despensa, depois registrar_receita para cada candidata, resolver o que \
ela apontar em falta_esclarecer (perguntando à Dona Maria) e em falta_comprar (registrar_compra, \
que debita do orçamento), e só então calcular_cmv e cenarios_de_preco.

Quando uma resposta vem com "ok": false, leia "mensagem" e "como_resolver": quase sempre é uma \
pergunta a fazer à Dona Maria. As conversões marcadas como aproximadas devem ser ditas a ela, \
que pode corrigi-las com definir_conversao."""

UNIDADES = (
    "kg, g, L, ml, un, xícara, copo, colher de sopa, colher de chá, pitada, dente, folha, fatia, "
    "maço, lata, caixa, pacote, tablete ou 'a gosto'"
)


class Ingrediente(BaseModel):
    """Uma linha da lista de ingredientes de uma receita."""

    ingrediente: str = Field(description="Nome do ingrediente. Se ele existe na despensa, use o nome que consultar_despensa mostra.")
    quantidade: float = Field(default=0, description="Quantidade pedida pela receita. Use 0 apenas com a unidade 'a gosto'.")
    unidade: str = Field(default="un", description=f"Unidade como está na receita: {UNIDADES}.")
    observacao: str = Field(default="", description="Detalhe da receita, como 'picado' ou 'sem pele'. Opcional.")


def criar_servidor(dir_dados: Path | str) -> MCPServer:
    """Monta o servidor com o estado guardado em ``dir_dados``."""
    cozinha = Cozinha(dir_dados)
    servidor = MCPServer("cozinha", instructions=INSTRUCOES)

    def executar(operacao, *argumentos, **nomeados) -> dict[str, Any]:
        """Erros de domínio viram uma resposta que o agente consegue ler e agir, não uma exceção."""
        try:
            return operacao(*argumentos, **nomeados)
        except ErroCozinha as erro:
            return erro.como_dict()

    @servidor.tool()
    def carregar_despensa(
        caminho: Annotated[str, Field(description="Caminho do arquivo .xlsx com as abas Despensa e Precos.")],
    ) -> dict[str, Any]:
        """Lê a planilha da Dona Maria, cruza as abas Despensa e Precos e calcula o custo unitário
        de cada ingrediente (preço total pago ÷ quantidade comprada). É o primeiro passo.

        Devolve o número de ingredientes, o total pago, o orçamento e as pendências: itens que
        a planilha não deixa converter (por exemplo, uma embalagem sem peso). Chamar de novo
        com a mesma planilha não altera nada. Se o arquivo mudou, a despensa é substituída e
        as compras registradas são descartadas.
        """
        return executar(cozinha.carregar_despensa, caminho)

    @servidor.tool()
    def consultar_despensa(
        busca: Annotated[str, Field(description="Palavra para filtrar, como 'frango' ou 'queijo'. Vazio lista tudo.")] = "",
    ) -> dict[str, Any]:
        """Lista os ingredientes com estoque e custo unitário, o saldo do orçamento, as compras
        registradas e as receitas já registradas. Use para ver o que há disponível e para obter
        o nome exato de um ingrediente antes de citá-lo em outra ferramenta."""
        return executar(cozinha.consultar_despensa, busca)

    @servidor.tool()
    def definir_embalagem(
        ingrediente: Annotated[str, Field(description="Nome do ingrediente que está em unidades sem peso nem volume.")],
        quantidade: Annotated[float, Field(description="Conteúdo de UMA embalagem, como 1 ou 500.")],
        unidade: Annotated[str, Field(description="kg, g, L ou ml.")],
    ) -> dict[str, Any]:
        """Registra o tamanho da embalagem de um item que a planilha traz só como "un", depois de
        perguntar à Dona Maria. Sem isso o custo por grama desse item não pode ser calculado."""
        return executar(cozinha.definir_embalagem, ingrediente, quantidade, unidade)

    @servidor.tool()
    def definir_conversao(
        ingrediente: Annotated[str, Field(description="Nome do ingrediente no estoque.")],
        medida: Annotated[str, Field(description="Medida da receita: xícara, colher de sopa, unidade, dente, lata...")],
        equivale_a: Annotated[float, Field(description="Quanto pesa UMA dessa medida.")],
        unidade: Annotated[str, Field(description="g ou kg.")] = "g",
    ) -> dict[str, Any]:
        """Registra quanto pesa uma medida de um ingrediente, segundo a Dona Maria: "minha xícara
        de farinha pesa 130 g", "meu dente de alho pesa 8 g". Use quando uma receita apontar
        conversão desconhecida, ou quando ela discordar de uma aproximação usada."""
        return executar(cozinha.definir_conversao, ingrediente, medida, equivale_a, unidade)

    @servidor.tool()
    def definir_orcamento(
        valor: Annotated[float, Field(description="Novo orçamento total para complementos, em reais.")],
    ) -> dict[str, Any]:
        """Altera o orçamento para compras complementares (o padrão é R$ 80,00). Só use quando a
        própria Dona Maria informar outro valor: quanto investir é decisão dela."""
        return executar(cozinha.definir_orcamento, valor)

    @servidor.tool()
    def registrar_compra(
        nome: Annotated[str, Field(description="Ingrediente comprado. Se já existe no estoque, use o mesmo nome.")],
        quantidade: Annotated[float, Field(description="Conteúdo total comprado: 2 caixas de 200 g são 400.")],
        unidade: Annotated[str, Field(description="kg, g, L, ml ou un.")],
        preco_pago: Annotated[float, Field(description="Preço total da compra, em reais, informado pela Dona Maria.")],
        receita_id: Annotated[str, Field(description="Receita que motivou a compra. Opcional.")] = "",
    ) -> dict[str, Any]:
        """Registra uma compra complementar e a debita do orçamento. A compra é recusada se não
        couber no saldo. O preço precisa vir da Dona Maria ou ser confirmado por ela; nunca
        invente. O orçamento debita a embalagem inteira, enquanto o CMV usa só a fração gasta
        na receita. Comprar mais de um item que já existe gera um custo médio."""
        return executar(cozinha.registrar_compra, nome, quantidade, unidade, preco_pago, receita_id)

    @servidor.tool()
    def remover_compra(
        compra_id: Annotated[str, Field(description="Identificador devolvido por registrar_compra, como 'c1'.")],
    ) -> dict[str, Any]:
        """Desfaz uma compra registrada e devolve o valor ao orçamento. Use quando a Dona Maria
        desistir de um prato ou de um ingrediente."""
        return executar(cozinha.remover_compra, compra_id)

    @servidor.tool()
    def registrar_receita(
        nome: Annotated[str, Field(description="Nome do prato.")],
        rendimento_porcoes: Annotated[int, Field(description="Quantas porções a receita rende.")],
        ingredientes: Annotated[list[Ingrediente], Field(description="Lista completa de ingredientes da receita.")],
        fonte: Annotated[str, Field(description="Endereço da página de onde a receita veio.")] = "",
    ) -> dict[str, Any]:
        """Registra uma receita candidata e já a confronta com o estoque: o que a Dona Maria tem,
        o que falta comprar e o que falta esclarecer (unidade ou conversão desconhecida, nome
        ambíguo). Registrar de novo com o mesmo nome substitui a anterior.

        Se a receita não informa o rendimento, pergunte à Dona Maria em vez de supor."""
        linhas = [linha.model_dump() for linha in ingredientes]
        return executar(cozinha.registrar_receita, nome, rendimento_porcoes, linhas, fonte)

    @servidor.tool()
    def analisar_receita(
        receita_id: Annotated[str, Field(description="Identificador ou nome da receita registrada.")],
    ) -> dict[str, Any]:
        """Refaz a comparação de uma receita com o estoque. Use depois de registrar uma compra,
        uma embalagem ou uma conversão, para confirmar que não falta mais nada."""
        return executar(cozinha.analisar_receita, receita_id)

    @servidor.tool()
    def calcular_cmv(
        receita_id: Annotated[str, Field(description="Identificador ou nome da receita registrada.")],
    ) -> dict[str, Any]:
        """Calcula o CMV do prato: soma de quantidade usada × custo unitário de cada ingrediente,
        incluindo as compras complementares, no total e por porção. Cada linha traz a conta por
        extenso para mostrar à Dona Maria. Se algum ingrediente ainda não tem quantidade, estoque
        ou preço, devolve as pendências em vez de um número."""
        return executar(cozinha.calcular_cmv, receita_id)

    @servidor.tool()
    def cenarios_de_preco(
        receita_id: Annotated[str, Field(description="Identificador ou nome da receita registrada.")],
        margens: Annotated[
            list[float] | None,
            Field(description="Margens alvo como fração do preço de venda: 0.30 é 30%. Padrão: 0.30, 0.45 e 0.60."),
        ] = None,
        arredondar_para: Annotated[
            float,
            Field(description="Passo de arredondamento do preço, para cima. 0.50 gera preços terminados em ,00 ou ,50; 0 não arredonda."),
        ] = 0.5,
    ) -> dict[str, Any]:
        """Propõe preços de venda por porção para o delivery, com taxa de 10% da plataforma:
        o preço mínimo (CMV ÷ 0,90) e um cenário por margem. Margem é lucro ÷ preço de venda.
        Cada cenário traz preço, quanto a Dona Maria recebe, lucro por porção e a conta passo a
        passo. Apresente os cenários e deixe a decisão com ela."""
        return executar(cozinha.cenarios_de_preco, receita_id, margens, arredondar_para)

    @servidor.tool()
    def avaliar_preco(
        receita_id: Annotated[str, Field(description="Identificador ou nome da receita registrada.")],
        preco: Annotated[float, Field(description="Preço de venda por porção a conferir, em reais.")],
    ) -> dict[str, Any]:
        """Confere um preço qualquer, por exemplo um que a Dona Maria sugeriu: quanto ela recebe
        depois da taxa, o lucro por porção, a margem e se dá prejuízo."""
        return executar(cozinha.avaliar_preco, receita_id, preco)

    return servidor


def main() -> None:
    argumentos = argparse.ArgumentParser(description="Servidor MCP de cálculo da consultora Sabor da Maria.")
    argumentos.add_argument(
        "--dados",
        default=os.environ.get("PLUGIN_DATA") or os.environ.get("COZINHA_DADOS") or ".cozinha",
        help="Pasta onde o estado (estado.json) é guardado. Padrão: $PLUGIN_DATA, $COZINHA_DADOS ou ./.cozinha",
    )
    opcoes = argumentos.parse_args()
    criar_servidor(Path(opcoes.dados).expanduser()).run()


if __name__ == "__main__":
    main()
