# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp>=2,<3", "openpyxl>=3.1,<4"]
# ///
"""Servidor MCP "cozinha": as ferramentas de cálculo da consultora da Dona Maria.

Este arquivo só traduz chamadas MCP em chamadas ao pacote ``cozinha``. Não há regra de negócio
aqui: a aritmética, as conversões de unidade, as travas do fluxo e o estado ficam no pacote, que
tem testes próprios.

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

from cozinha import diario  # noqa: E402
from cozinha.erros import ErroCozinha  # noqa: E402
from cozinha.servico import Cozinha  # noqa: E402

INSTRUCOES = """\
Ferramentas para levar a Dona Maria da despensa ao cardápio. Toda conta (custo unitário, \
conversão de medidas, CMV, preço) é feita aqui: repasse os valores e as contas que as \
ferramentas devolvem, sem recalcular de cabeça.

O caminho de cada prato tem travas, nesta ordem:
1. carregar_despensa, uma vez.
2. registrar_receita, com os ingredientes E o que a receita exige (equipamentos, técnicas, \
tempo de preparo, bocas do fogão).
3. Confirmar a cozinha: a resposta traz, em o_que_falta, as perguntas que ainda não foram \
feitas à Dona Maria. Pergunte e registre cada resposta com perfil_da_cozinha. Nada é presumido: \
o que ela não respondeu conta como desconhecido.
4. registrar_opiniao: ela gosta de cozinhar esse prato? Vê algum impedimento?
5. Só então registrar_compra para o que falta. A compra é recusada enquanto os passos 3 e 4 \
não estiverem resolvidos, para ela não gastar com um prato que não consegue fazer.
6. aceitar_prato, quando tudo estiver garantido.
7. calcular_cmv, cenarios_de_preco e, depois que ela escolher, definir_preco.

Uma compra ou uma medida corrigida pode mudar o custo de um prato que já foi aceito. Quando isso \
acontece, a resposta traz pratos_com_custo_alterado: avise a Dona Maria na mesma fala.

Quando uma resposta vem com "ok": false, leia "mensagem", "como_resolver" e "o_que_falta": \
quase sempre é uma pergunta a fazer à Dona Maria. As conversões marcadas como aproximadas \
devem ser ditas a ela, que pode corrigi-las com definir_conversao."""

UNIDADES = (
    "kg, g, L, ml, un, xícara, copo, colher de sopa, colher de chá, pitada, dente, folha, fatia, "
    "maço, lata, caixa, pacote, tablete ou 'a gosto'"
)

RECEITA_ID = "Identificador ou nome da receita registrada."


class Ingrediente(BaseModel):
    """Uma linha da lista de ingredientes de uma receita."""

    ingrediente: str = Field(description="Nome do ingrediente. Se ele existe na despensa, use o nome que consultar_despensa mostra.")
    quantidade: float = Field(default=0, description="Quantidade pedida pela receita. Use 0 apenas com a unidade 'a gosto'.")
    unidade: str = Field(default="un", description=f"Unidade como está na receita: {UNIDADES}.")
    observacao: str = Field(default="", description="Detalhe da receita, como 'picado' ou 'sem pele'. Opcional.")


class Resposta(BaseModel):
    """Uma resposta da Dona Maria sobre a cozinha dela."""

    nome: str = Field(
        description="Do que se trata: 'forno', 'panela de pressão', 'molho béchamel', 'gás'. Use o nome que a ferramenta pediu."
    )
    sim: bool = Field(description="Verdadeiro se ela tem, domina ou pode contar com isso; falso se não.")
    detalhe: str = Field(default="", description="O que ela acrescentou: 'forno pequeno', 'só no fim de semana'. Opcional.")


def criar_servidor(dir_dados: Path | str) -> MCPServer:
    """Monta o servidor com o estado guardado em ``dir_dados``."""
    cozinha = Cozinha(dir_dados)
    servidor = MCPServer("cozinha", instructions=INSTRUCOES)

    def executar(operacao, *argumentos, **nomeados) -> dict[str, Any]:
        """Erros de domínio viram uma resposta que o agente consegue ler e agir, não uma exceção.
        Toda chamada, aceita ou recusada, vai para o diário."""
        try:
            resultado = operacao(*argumentos, **nomeados)
        except ErroCozinha as erro:
            resultado = erro.como_dict()
        diario.anotar(dir_dados, operacao.__name__, {"posicionais": list(argumentos), **nomeados}, resultado)
        return resultado

    def respostas(lista: list[Resposta] | None) -> list[dict] | None:
        return None if lista is None else [item.model_dump() for item in lista]

    # ------------------------------------------------------------- despensa

    @servidor.tool()
    def carregar_despensa(
        caminho: Annotated[str, Field(description="Caminho completo do arquivo .xlsx com as abas Despensa e Precos.")],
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
        registradas e as receitas com a situação de cada uma. Use para ver o que há disponível e
        para obter o nome exato de um ingrediente antes de citá-lo em outra ferramenta."""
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

    # --------------------------------------------------------------- cozinha

    @servidor.tool()
    def perfil_da_cozinha(
        equipamentos: Annotated[
            list[Resposta] | None,
            Field(description="Utensílios e equipamentos sobre os quais ela respondeu: forno, liquidificador, air fryer..."),
        ] = None,
        tecnicas: Annotated[
            list[Resposta] | None,
            Field(description="Técnicas sobre as quais ela respondeu: massa fresca, molho béchamel, ponto de carne..."),
        ] = None,
        condicoes: Annotated[
            list[Resposta] | None,
            Field(description="Condições de operação sobre as quais ela respondeu: gás, energia elétrica, espaço na geladeira..."),
        ] = None,
        bocas_do_fogao: Annotated[int | None, Field(description="Quantas bocas tem o fogão dela. 0 se não tem fogão.")] = None,
        tempo_maximo_por_preparo_min: Annotated[
            int | None, Field(description="Quanto tempo, em minutos, ela consegue dedicar a um preparo do começo ao fim.")
        ] = None,
    ) -> dict[str, Any]:
        """Registra o que a Dona Maria respondeu sobre a cozinha dela e devolve o perfil completo
        com a lista do que ainda falta perguntar. Sem argumentos, só consulta.

        Registre apenas o que ela disse. Não deduza que ela tem um utensílio porque é comum nem
        que domina uma técnica porque cozinha bem: o que não foi respondido precisa continuar
        desconhecido, porque é isso que faz a pergunta aparecer. Uma resposta nova substitui a
        anterior sobre o mesmo assunto."""
        return executar(
            cozinha.perfil_da_cozinha,
            respostas(equipamentos),
            respostas(tecnicas),
            respostas(condicoes),
            bocas_do_fogao,
            tempo_maximo_por_preparo_min,
        )

    # -------------------------------------------------------------- receitas

    @servidor.tool()
    def registrar_receita(
        nome: Annotated[str, Field(description="Nome do prato.")],
        rendimento_porcoes: Annotated[int, Field(description="Quantas porções a receita rende.")],
        ingredientes: Annotated[list[Ingrediente], Field(description="Lista completa de ingredientes da receita.")],
        fonte: Annotated[
            str, Field(description="Endereço da página de onde a receita veio. Vazio só quando a própria Dona Maria trouxe a receita.")
        ] = "",
        equipamentos: Annotated[
            list[str] | None,
            Field(description="Utensílios e equipamentos que a receita exige: forno, liquidificador, air fryer. Lista vazia se nenhum."),
        ] = None,
        tecnicas: Annotated[
            list[str] | None,
            Field(
                description="Técnicas que a receita exige de quem cozinha: massa fresca, béchamel, ponto de carne. Lista vazia se nenhuma."
            ),
        ] = None,
        tempo_preparo_min: Annotated[
            int | None, Field(description="Tempo total de preparo em minutos, do início até ficar pronto.")
        ] = None,
        bocas_necessarias: Annotated[
            int | None, Field(description="Quantas bocas do fogão ficam em uso ao mesmo tempo. 0 se não usa fogão.")
        ] = None,
        condicoes: Annotated[
            list[str] | None,
            Field(
                description="Condições de operação que a receita exige além do básico, como 'espaço na geladeira' ou 'freezer'. Opcional."
            ),
        ] = None,
    ) -> dict[str, Any]:
        """Registra uma receita candidata, com os ingredientes e com o que ela exige da cozinha e
        de quem cozinha. A resposta já diz em que ponto o prato está (situacao_do_prato) e o que
        falta, na ordem: perguntas sobre a cozinha, opinião dela, ingredientes a comprar.

        Informe equipamentos, tecnicas, tempo_preparo_min e bocas_necessarias juntos; sem eles a
        viabilidade não pode ser avaliada. Se a receita não informa o rendimento, pergunte à
        Dona Maria em vez de supor. Registrar de novo com o mesmo nome substitui a anterior."""
        linhas = [linha.model_dump() for linha in ingredientes]
        return executar(
            cozinha.registrar_receita,
            nome,
            rendimento_porcoes,
            linhas,
            fonte,
            equipamentos,
            tecnicas,
            tempo_preparo_min,
            bocas_necessarias,
            condicoes,
        )

    @servidor.tool()
    def analisar_receita(
        receita_id: Annotated[str, Field(description=RECEITA_ID)],
    ) -> dict[str, Any]:
        """Mostra a situação completa de uma receita: viabilidade (cada exigência como atendida,
        impedimento ou desconhecida), opinião da Dona Maria, ingredientes em estoque e em falta,
        e o que falta para o prato poder ser aceito. Use depois de registrar uma resposta, uma
        compra, uma embalagem ou uma conversão."""
        return executar(cozinha.analisar_receita, receita_id)

    @servidor.tool()
    def registrar_opiniao(
        receita_id: Annotated[str, Field(description=RECEITA_ID)],
        gostou: Annotated[bool, Field(description="Verdadeiro se ela quer fazer o prato; falso se não quer ou desistiu.")],
        observacao: Annotated[str, Field(description="O que ela disse: por que gosta, que impedimento vê, por que desistiu.")] = "",
    ) -> dict[str, Any]:
        """Registra a resposta da Dona Maria depois de você apresentar uma receita candidata e
        perguntar se ela gosta de cozinhar aquilo e se vê algum impedimento. Com gostou falso, a
        receita é descartada (e sai do cardápio, se já tinha sido aceita)."""
        return executar(cozinha.registrar_opiniao, receita_id, gostou, observacao)

    # ---------------------------------------------------- compras e orçamento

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
        receita_id: Annotated[str, Field(description="Receita para a qual a compra é feita.")],
    ) -> dict[str, Any]:
        """Registra uma compra complementar para um prato e a debita do orçamento.

        A compra é recusada se a Dona Maria ainda não disse que quer fazer o prato, se resta
        alguma pergunta sobre a cozinha sem resposta, se há impedimento, ou se o valor não cabe
        no saldo. O preço precisa vir dela ou ser confirmado por ela; nunca invente. O orçamento
        debita a embalagem inteira, enquanto o CMV usa só a fração gasta na receita. Comprar mais
        de um ingrediente que já existe muda o custo médio dele, inclusive nos pratos já aceitos."""
        return executar(cozinha.registrar_compra, nome, quantidade, unidade, preco_pago, receita_id)

    @servidor.tool()
    def remover_compra(
        compra_id: Annotated[str, Field(description="Identificador devolvido por registrar_compra, como 'c1'.")],
    ) -> dict[str, Any]:
        """Desfaz uma compra registrada e devolve o valor ao orçamento. Use quando a Dona Maria
        desistir de um ingrediente ou de um prato."""
        return executar(cozinha.remover_compra, compra_id)

    # ---------------------------------------------- aceitação, CMV e preço

    @servidor.tool()
    def aceitar_prato(
        receita_id: Annotated[str, Field(description=RECEITA_ID)],
    ) -> dict[str, Any]:
        """Aceita o prato para o cardápio e reserva os ingredientes dele no estoque. Só funciona
        quando a Dona Maria disse que quer fazer o prato, todas as exigências da cozinha estão
        confirmadas e todos os ingredientes estão garantidos (em estoque ou com compra
        registrada). Caso contrário devolve o que falta."""
        return executar(cozinha.aceitar_prato, receita_id)

    @servidor.tool()
    def calcular_cmv(
        receita_id: Annotated[str, Field(description=RECEITA_ID)],
    ) -> dict[str, Any]:
        """Calcula o CMV de um prato aceito: soma de quantidade usada × custo unitário de cada
        ingrediente, incluindo as compras complementares, no total e por porção. Cada linha traz
        a conta por extenso para mostrar à Dona Maria."""
        return executar(cozinha.calcular_cmv, receita_id)

    @servidor.tool()
    def cenarios_de_preco(
        receita_id: Annotated[str, Field(description=RECEITA_ID)],
        margens: Annotated[
            list[float] | None,
            Field(description="Duas ou três margens alvo diferentes, como fração do preço: 0.30 é 30%. Padrão: 0.30, 0.45 e 0.60."),
        ] = None,
        arredondar_para: Annotated[
            float,
            Field(description="Passo de arredondamento do preço, para cima. 0.50 gera preços terminados em ,00 ou ,50; 0 não arredonda."),
        ] = 0.5,
    ) -> dict[str, Any]:
        """Propõe preços de venda por porção para um prato aceito, com taxa de 10% da plataforma:
        o preço mínimo (CMV ÷ 0,90) e dois ou três cenários, um por margem, sempre com preços
        diferentes. Margem é lucro ÷ preço de venda. Cada cenário traz preço, quanto a Dona Maria
        recebe, lucro por porção, a margem e as contas por extenso. Apresente os cenários e deixe
        a decisão com ela. Para conferir um preço específico, use avaliar_preco."""
        return executar(cozinha.cenarios_de_preco, receita_id, margens, arredondar_para)

    @servidor.tool()
    def avaliar_preco(
        receita_id: Annotated[str, Field(description=RECEITA_ID)],
        preco: Annotated[float, Field(description="Preço de venda por porção a conferir, em reais.")],
    ) -> dict[str, Any]:
        """Confere um preço qualquer de um prato aceito, por exemplo um que a Dona Maria sugeriu:
        quanto ela recebe depois da taxa, o lucro por porção, a margem e se dá prejuízo."""
        return executar(cozinha.avaliar_preco, receita_id, preco)

    @servidor.tool()
    def definir_preco(
        receita_id: Annotated[str, Field(description=RECEITA_ID)],
        preco: Annotated[float, Field(description="Preço de venda por porção que a Dona Maria escolheu, em reais.")],
    ) -> dict[str, Any]:
        """Registra o preço que a Dona Maria escolheu para um prato aceito. Use só depois de ela
        decidir; não escolha por ela. Um preço abaixo do mínimo, que daria prejuízo, é recusado."""
        return executar(cozinha.definir_preco, receita_id, preco)

    @servidor.tool()
    def resumo_do_cardapio(
        incluir_descartadas: Annotated[bool, Field(description="Listar também as receitas que ela descartou.")] = True,
    ) -> dict[str, Any]:
        """Mostra o cardápio de lançamento: pratos aceitos com CMV, preço, lucro por porção e por
        receita; receitas ainda em andamento com o que falta em cada uma; saldo do orçamento e
        compras. Use para fechar a conversa ou para retomar de onde parou."""
        resumo = executar(cozinha.resumo_do_cardapio)
        if not incluir_descartadas:
            resumo.pop("descartadas", None)
        return resumo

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
