"""Casos de uso da consultoria: o que cada ferramenta do servidor MCP faz.

Cada método público corresponde a uma ferramenta. Todos devolvem dicionários prontos para virar
JSON, com os valores já formatados em reais e a conta escrita por extenso, porque o agente deve
repassar a matemática sem refazê-la. Erros de domínio são levantados como ``ErroCozinha``; quem
os converte em resposta é o servidor.

As travas do fluxo ficam aqui, e não em instruções ao modelo:

- uma compra só é registrada para uma receita que a Dona Maria disse que quer fazer e que ela
  comprovadamente consegue produzir (nenhuma exigência desconhecida, nenhum impedimento);
- um prato só é aceito com opinião favorável, viabilidade confirmada e ingredientes garantidos;
- CMV e preço só são calculados para pratos aceitos;
- um preço abaixo do mínimo não é registrado, e um prato cujo custo subiu depois do preço, a ponto
  de o preço ficar abaixo do mínimo, sai da condição de pronto até o preço ser revisto.
"""

from __future__ import annotations

import hashlib
from decimal import Decimal
from pathlib import Path

from . import precificacao, receitas, viabilidade
from .conversoes import eh_contavel
from .despensa import EMBALAGEM_DESCONHECIDA, Catalogo, Item, ler_planilha
from .erros import (
    CmvIncompleto,
    CompraNaoEncontrada,
    DespensaNaoCarregada,
    EntradaInvalida,
    ErroCozinha,
    OrcamentoInsuficiente,
    PlanilhaInvalida,
    PratoNaoLiberado,
    ReceitaNaoEncontrada,
)
from .estado import Compra, carregar, salvar
from .numeros import brl, centavos, dec, numero, percentual, texto
from .receitas import GOSTOU, NAO_GOSTOU, Analise, Linha, LinhaAnalisada, Receita
from .unidades import BASE, CONTAGEM, MASSA, ML_POR_XICARA, formatar_quantidade, interpretar_medida, nome_da_peca, normalizar, raizes
from .viabilidade import CONDICAO, EQUIPAMENTO, TECNICA, Requisitos, Viabilidade

# Situação de um prato no caminho até o cardápio, na ordem em que as travas são verificadas.
DESCARTADA = "descartada"
INVIAVEL = "inviavel"
FALTA_CONFIRMAR_A_COZINHA = "falta_confirmar_a_cozinha"
FALTA_A_OPINIAO = "falta_a_opiniao_dela"
FALTA_INGREDIENTE = "falta_ingrediente"
PRONTA_PARA_ACEITAR = "pronta_para_aceitar"
ACEITA_SEM_PRECO = "aceita_sem_preco"
PRECO_ABAIXO_DO_MINIMO = "preco_abaixo_do_minimo"
NO_CARDAPIO = "no_cardapio"


def _slug(nome: str) -> str:
    return normalizar(nome).replace(" ", "-")


def _valor(quantia: Decimal) -> float:
    """Número para quem consome o JSON por código; o texto formatado é o que vai para a conversa."""
    return float(centavos(quantia))


def _impressao_digital(arquivo: Path) -> str:
    """Resumo SHA-256 do conteúdo do arquivo, ou vazio se ele não puder ser lido."""
    try:
        return hashlib.sha256(arquivo.read_bytes()).hexdigest()
    except OSError:
        return ""


def _sem_repetir(textos) -> list[str]:
    return list(dict.fromkeys(t for t in textos if t))


class Cozinha:
    def __init__(self, dir_dados: Path | str):
        self._arquivo = Path(dir_dados) / "estado.json"
        self.estado = carregar(self._arquivo)

    # ------------------------------------------------------------------ apoio

    def _salvar(self) -> None:
        salvar(self.estado, self._arquivo)

    def _catalogo(self) -> Catalogo:
        if not self.estado.itens:
            raise DespensaNaoCarregada(
                "A despensa ainda não foi carregada.",
                como_resolver="Peça à Dona Maria o caminho da planilha e chame carregar_despensa.",
            )
        return Catalogo(self.estado.itens)

    def _receita(self, receita_id: str) -> Receita:
        receita = self.estado.receitas.get(_slug(receita_id))
        if receita is None:
            raise ReceitaNaoEncontrada(
                f"Não há receita registrada com o identificador '{receita_id}'.",
                como_resolver="Registre a receita com registrar_receita.",
                receitas_registradas=list(self.estado.receitas),
            )
        return receita

    def _reservado(self, exceto: str = "") -> dict[str, Decimal]:
        """Quanto os pratos já aceitos consomem de cada item, sem contar a receita ``exceto``."""
        catalogo = self._catalogo()
        total: dict[str, Decimal] = {}
        for receita in self.estado.receitas.values():
            if receita.aceita and receita.id != exceto:
                for chave, quantidade in receitas.quantidades_usadas(receita, catalogo, self.estado.conversoes).items():
                    total[chave] = total.get(chave, Decimal(0)) + quantidade
        return total

    def _analise(self, receita_id: str) -> Analise:
        receita = self._receita(receita_id)
        return receitas.analisar(receita, self._catalogo(), self.estado.conversoes, self._reservado(exceto=receita.id))

    def _viabilidade(self, receita: Receita) -> Viabilidade:
        return viabilidade.avaliar(receita.requisitos, self.estado.cozinha)

    def _situacao(self, receita: Receita, analise: Analise, viab: Viabilidade) -> tuple[str, list[str]]:
        """Em que ponto o prato está e o que falta, na ordem em que deve ser resolvido.

        A cozinha vem antes dos ingredientes de propósito: primeiro se confirma que ela consegue
        produzir, depois se fala em comprar.
        """
        if receita.opiniao == NAO_GOSTOU:
            return DESCARTADA, []
        if receita.aceita:
            if receita.preco is None:
                return ACEITA_SEM_PRECO, [
                    "Calcular o CMV, mostrar os cenários de preço e registrar a escolha da Dona Maria com definir_preco."
                ]
            if analise.completa and analise.cmv_por_porcao > 0:
                cmv = analise.cmv_por_porcao
                if precificacao.avaliar(cmv, receita.preco).da_prejuizo:
                    # O custo pode subir depois do preço: uma compra muda o custo médio, uma medida corrigida muda a quantidade.
                    return PRECO_ABAIXO_DO_MINIMO, [
                        f"O custo da porção passou a {brl(cmv)} depois que o preço foi definido: {brl(receita.preco)} ficou abaixo "
                        f"do mínimo de {brl(precificacao.preco_minimo(cmv))}. Mostrar a conta à Dona Maria com avaliar_preco ou "
                        "cenarios_de_preco e registrar o novo preço com definir_preco."
                    ]
            return NO_CARDAPIO, []
        faltas: list[str] = []
        if viab.status == viabilidade.REQUISITOS_NAO_INFORMADOS:
            faltas.append(
                "Informar o que a receita exige: registre-a de novo com equipamentos, tecnicas, tempo_preparo_min e bocas_necessarias."
            )
        faltas += [f"Impedimento: {texto_}" for texto_ in viab.impedimentos]
        faltas += [f"Perguntar à Dona Maria: {texto_}" for texto_ in viab.perguntas]
        if not receita.opiniao:
            faltas.append("Perguntar se ela gosta de cozinhar este prato e se vê algum impedimento; registrar com registrar_opiniao.")
        faltas += [linha.mensagem for linha in analise.linhas if not linha.resolvida]
        if viab.status == viabilidade.INVIAVEL:
            return INVIAVEL, faltas
        if viab.status != viabilidade.VIAVEL:
            return FALTA_CONFIRMAR_A_COZINHA, faltas
        if not receita.opiniao:
            return FALTA_A_OPINIAO, faltas
        if not analise.completa:
            return FALTA_INGREDIENTE, faltas
        return PRONTA_PARA_ACEITAR, ["Chamar aceitar_prato: o prato já cumpre todas as condições."]

    def _prato_aceito(self, receita_id: str) -> Analise:
        """Análise de um prato aceito, ou a trava dizendo o que falta para chegar lá."""
        receita = self._receita(receita_id)
        if not receita.aceita:
            situacao, faltas = self._situacao(receita, self._analise(receita_id), self._viabilidade(receita))
            raise PratoNaoLiberado(
                f"O CMV e o preço de '{receita.nome}' só são calculados depois que o prato é aceito.",
                como_resolver="Resolva o que falta, na ordem, e chame aceitar_prato.",
                situacao_do_prato=situacao,
                o_que_falta=faltas,
            )
        return self._analise_completa(receita_id)

    def _analise_completa(self, receita_id: str) -> Analise:
        analise = self._analise(receita_id)
        if not analise.completa:
            raise CmvIncompleto(
                f"Ainda não dá para fechar o CMV de '{analise.receita.nome}'.",
                como_resolver="Resolva cada pendência (perguntando ou registrando a compra) e calcule de novo.",
                pendencias=[linha.mensagem for linha in analise.linhas if not linha.resolvida],
            )
        return analise

    def _custos_do_cardapio(self) -> dict[str, Decimal | None]:
        """CMV por porção de cada prato aceito; ``None`` quando o custo não fecha por falta de ingrediente."""
        custos: dict[str, Decimal | None] = {}
        for receita in self.estado.receitas.values():
            if receita.aceita:
                analise = self._analise(receita.id)
                custos[receita.id] = analise.cmv_por_porcao if analise.completa else None
        return custos

    def _pratos_com_custo_alterado(self, antes: dict[str, Decimal | None]) -> list[dict]:
        """O que mudou no custo dos pratos aceitos desde ``antes``, para o agente avisar na hora.

        Uma compra muda o custo médio do ingrediente e uma medida corrigida muda a quantidade usada,
        e as duas coisas valem também para pratos que já tinham CMV apresentado e preço escolhido.
        """
        alterados = []
        for receita_id, custo_antes in antes.items():
            receita = self.estado.receitas[receita_id]
            analise = self._analise(receita_id)
            custo_agora = analise.cmv_por_porcao if analise.completa else None
            if custo_agora == custo_antes:
                continue
            situacao, faltas = self._situacao(receita, analise, self._viabilidade(receita))
            registro = {"receita_id": receita.id, "nome": receita.nome, "situacao_do_prato": situacao}
            if custo_agora is None:
                registro["aviso"] = "O prato ficou sem algum ingrediente garantido. Confira com analisar_receita."
            else:
                registro["cmv_por_porcao_antes"] = "não fechava" if custo_antes is None else brl(custo_antes)
                registro["cmv_por_porcao_agora"] = brl(custo_agora)
                if receita.preco is None or custo_agora <= 0:
                    registro["aviso"] = "O preço ainda não foi definido; os cenários já usam o custo novo."
                elif situacao == PRECO_ABAIXO_DO_MINIMO:
                    registro["aviso"] = faltas[0]
                else:
                    avaliacao = precificacao.avaliar(custo_agora, receita.preco)
                    registro["aviso"] = (
                        f"O preço de {brl(receita.preco)} continua acima do mínimo ({brl(precificacao.preco_minimo(custo_agora))}), "
                        f"mas o lucro por porção passou a {brl(avaliacao.lucro)}. Avise a Dona Maria."
                    )
            alterados.append(registro)
        return alterados

    def _orcamento(self) -> dict:
        estado = self.estado
        return {
            "orcamento": brl(estado.orcamento),
            "comprometido_em_compras": brl(estado.comprometido),
            "saldo": brl(estado.saldo),
            "saldo_valor": _valor(estado.saldo),
        }

    def _pendencias(self) -> list[str]:
        return [
            f"'{item.nome}' está em unidades ('{item.unidade_planilha}'), sem peso nem volume. Pergunte à Dona Maria "
            "o tamanho da embalagem e registre com definir_embalagem."
            for item in self.estado.itens
            if item.pendencia
        ]

    def _origem(self, item: Item) -> str:
        if item.origem == "compra":
            return "compra"
        if any(compra.chave == item.chave for compra in self.estado.compras):
            return "despensa e compra (custo médio)"
        return "despensa"

    def _resumo_item(self, item: Item) -> dict:
        resumo = {
            "nome": item.nome,
            "estoque": item.estoque_formatado(),
            "custo_unitario": item.custo_formatado(),
            "origem": self._origem(item),
        }
        if item.pendencia:
            resumo["pendencia"] = item.pendencia
        return resumo

    # --------------------------------------------------------------- despensa

    def carregar_despensa(self, caminho: str) -> dict:
        arquivo = Path(str(caminho).strip()).expanduser()
        if not arquivo.is_absolute():
            arquivo = Path.cwd() / arquivo
        estado = self.estado
        impressao = _impressao_digital(arquivo)
        if estado.itens and impressao and impressao == estado.planilha_hash:
            # Mesmo arquivo, mesmo conteúdo: carregar de novo apagaria compras e ajustes já feitos.
            return self._resumo_da_carga(ja_estava_carregada=True)
        itens, avisos = ler_planilha(arquivo)
        if not itens:
            raise PlanilhaInvalida("A planilha não tem nenhum ingrediente legível.", avisos=avisos)
        if estado.compras:
            avisos = [*avisos, f"A planilha mudou: {len(estado.compras)} compra(s) registrada(s) antes foram descartadas."]
        estado.planilha, estado.planilha_hash = str(arquivo), impressao
        estado.itens, estado.avisos, estado.compras = itens, avisos, []
        self._salvar()
        return self._resumo_da_carga(ja_estava_carregada=False)

    def _resumo_da_carga(self, ja_estava_carregada: bool) -> dict:
        estado = self.estado
        da_planilha = [item for item in estado.itens if item.origem == "despensa"]
        # Só o que veio da aba Precos; as compras complementares ficam à parte em cada item.
        total = sum((item.preco_pago for item in da_planilha if item.preco_pago is not None), Decimal(0))
        resposta = {
            "ok": True,
            "planilha": estado.planilha,
            "ingredientes": len(da_planilha),
            "total_pago_pela_despensa": brl(total),
            **self._orcamento(),
            "pendencias": self._pendencias(),
            "avisos": estado.avisos,
        }
        if ja_estava_carregada:
            resposta["ja_estava_carregada"] = True
            resposta["observacao"] = "Esta planilha já estava carregada e nada foi alterado: compras, receitas e ajustes continuam valendo."
        return resposta

    def consultar_despensa(self, busca: str = "") -> dict:
        self._catalogo()
        itens = self.estado.itens
        procurado = raizes(busca)
        if procurado:
            itens = [item for item in itens if procurado & raizes(item.nome)]
        return {
            "ok": True,
            "ingredientes": [self._resumo_item(item) for item in itens],
            "pendencias": self._pendencias(),
            **self._orcamento(),
            "compras": [
                {
                    "compra_id": compra.id,
                    "ingrediente": compra.nome,
                    "quantidade": formatar_quantidade(compra.quantidade, compra.dimensao),
                    "pago": brl(compra.preco),
                    "receita_id": compra.receita_id,
                }
                for compra in self.estado.compras
            ],
            "receitas_registradas": [
                {
                    "receita_id": receita.id,
                    "nome": receita.nome,
                    "rendimento_porcoes": receita.rendimento,
                    "situacao_do_prato": self._situacao(receita, self._analise(receita.id), self._viabilidade(receita))[0],
                }
                for receita in self.estado.receitas.values()
            ],
        }

    def definir_embalagem(self, ingrediente: str, quantidade, unidade: str) -> dict:
        item = self._catalogo().buscar(ingrediente)
        if item.pendencia != EMBALAGEM_DESCONHECIDA:
            raise EntradaInvalida(f"'{item.nome}' já está em {BASE[item.dimensao]}; não precisa de tamanho de embalagem.")
        medida = interpretar_medida(unidade)
        conteudo = dec(quantidade) * (medida.fator or 0)
        if medida.tipo != "metrica" or medida.dimensao == CONTAGEM or conteudo <= 0:
            raise EntradaInvalida("Informe o conteúdo de uma embalagem em kg, g, L ou ml, com quantidade maior que zero.")
        item.dimensao, item.pendencia = medida.dimensao, ""
        item.estoque *= conteudo
        item.comprado *= conteudo
        item.complemento *= conteudo
        item.unidade_planilha = f"{item.unidade_planilha} de {numero(quantidade, 3)} {medida.nome}"
        for compra in self.estado.compras:
            if compra.chave == item.chave:
                compra.quantidade, compra.dimensao = compra.quantidade * conteudo, medida.dimensao
        self._salvar()
        resposta = {"ok": True, **self._resumo_item(item)}
        if item.base_do_custo is not None:
            valor, comprado = item.base_do_custo
            resposta["conta"] = f"{brl(valor)} ÷ {formatar_quantidade(comprado, item.dimensao)} = {item.custo_formatado()}"
        return resposta

    def definir_conversao(self, ingrediente: str, medida: str, equivale_a, unidade: str = "g") -> dict:
        item = self._catalogo().buscar(ingrediente)
        referencia = interpretar_medida(medida)
        peso = interpretar_medida(unidade)
        if peso.tipo != "metrica" or peso.dimensao != MASSA:
            raise EntradaInvalida("Informe o equivalente em g ou kg.")
        gramas = dec(equivale_a) * peso.fator
        if gramas <= 0:
            raise EntradaInvalida("O peso equivalente precisa ser maior que zero.")
        por_peca = referencia.tipo == "peca" or (referencia.tipo == "metrica" and referencia.dimensao == CONTAGEM)
        if referencia.tipo != "caseira" and not por_peca:
            raise EntradaInvalida("A medida precisa ser caseira (xícara, colher) ou por peça (unidade, dente, lata).")
        custos_antes = self._custos_do_cardapio()
        registro = self.estado.conversoes.setdefault(item.chave, {})
        if por_peca:
            registro.setdefault("pecas", {})[nome_da_peca(referencia)] = texto(gramas)
        else:
            registro["g_por_xicara"] = texto(gramas * ML_POR_XICARA / referencia.fator)
        self._salvar()
        rotulo = "unidade" if referencia.tipo == "metrica" else referencia.nome
        resposta = {"ok": True, "ingrediente": item.nome, "registrado": f"1 {rotulo} de {item.nome} = {numero(gramas, 1)} g"}
        alterados = self._pratos_com_custo_alterado(custos_antes)
        if alterados:
            resposta["pratos_com_custo_alterado"] = alterados
        return resposta

    # ------------------------------------------------------ perfil da cozinha

    def perfil_da_cozinha(
        self,
        equipamentos: list[dict] | None = None,
        tecnicas: list[dict] | None = None,
        condicoes: list[dict] | None = None,
        bocas_do_fogao=None,
        tempo_maximo_por_preparo_min=None,
    ) -> dict:
        perfil = self.estado.cozinha
        novos: list[tuple[str, str, bool, str]] = []
        for tipo, lista in ((EQUIPAMENTO, equipamentos), (TECNICA, tecnicas), (CONDICAO, condicoes)):
            for dado in lista or []:
                nome = str(dado.get("nome") or "").strip()
                if not nome or not isinstance(dado.get("sim"), bool):
                    raise EntradaInvalida(
                        "Cada resposta precisa de 'nome' e de 'sim' como verdadeiro ou falso.",
                        como_resolver="Registre só o que a Dona Maria respondeu; o que ela não disse fica sem registro.",
                    )
                novos.append((tipo, nome, dado["sim"], str(dado.get("detalhe") or "")))
        bocas = self._inteiro(bocas_do_fogao, "O número de bocas do fogão", minimo=0)
        tempo = self._inteiro(tempo_maximo_por_preparo_min, "O tempo máximo por preparo", minimo=1)
        for tipo, nome, sim, detalhe in novos:
            perfil.registrar(tipo, nome, sim, detalhe)
        if bocas is not None:
            perfil.bocas_do_fogao = bocas
        if tempo is not None:
            perfil.tempo_maximo_min = tempo
        if novos or bocas is not None or tempo is not None:
            self._salvar()
        return {"ok": True, "cozinha": self._cozinha(), "falta_perguntar": self._perguntas_pendentes()}

    @staticmethod
    def _inteiro(valor, rotulo: str, minimo: int) -> int | None:
        if valor is None:
            return None
        try:
            numero_inteiro = int(valor)
        except (TypeError, ValueError) as erro:
            raise EntradaInvalida(f"{rotulo} precisa ser um número inteiro.") from erro
        if isinstance(valor, bool) or numero_inteiro != valor or numero_inteiro < minimo:
            raise EntradaInvalida(f"{rotulo} precisa ser um número inteiro maior ou igual a {minimo}.")
        return numero_inteiro

    def _cozinha(self) -> dict:
        perfil = self.estado.cozinha
        nao_perguntado = "ainda não perguntado"

        def respostas(fatos: dict) -> list[dict]:
            return [
                {"nome": f.nome, "resposta": "sim" if f.sim else "não", **({"detalhe": f.detalhe} if f.detalhe else {})}
                for f in fatos.values()
            ]

        return {
            "bocas_do_fogao": nao_perguntado if perfil.bocas_do_fogao is None else perfil.bocas_do_fogao,
            "tempo_maximo_por_preparo_min": nao_perguntado if perfil.tempo_maximo_min is None else perfil.tempo_maximo_min,
            "equipamentos": respostas(perfil.equipamentos),
            "tecnicas": respostas(perfil.tecnicas),
            "condicoes": respostas(perfil.condicoes),
        }

    def _perguntas_pendentes(self) -> list[dict]:
        """Tudo o que ainda é desconhecido: primeiro o básico, depois o que cada receita em análise exige."""

        def assunto(verificacao: viabilidade.Verificacao) -> tuple[str, str]:
            nomeado = verificacao.tipo in (EQUIPAMENTO, TECNICA, CONDICAO)
            return verificacao.tipo, viabilidade.chave(verificacao.nome, verificacao.tipo) if nomeado else ""

        basico = "qualquer prato"
        pendentes: dict[tuple[str, str], dict] = {}
        for verificacao in viabilidade.perguntas_basicas(self.estado.cozinha):
            pendentes[assunto(verificacao)] = {"pergunta": verificacao.mensagem, "sobre": verificacao.nome, "necessario_para": [basico]}
        for receita in self.estado.receitas.values():
            if receita.opiniao == NAO_GOSTOU or receita.aceita:
                continue
            for verificacao in self._viabilidade(receita).verificacoes:
                if verificacao.resultado != viabilidade.DESCONHECIDO:
                    continue
                registro = pendentes.setdefault(
                    assunto(verificacao), {"pergunta": verificacao.mensagem, "sobre": verificacao.nome, "necessario_para": []}
                )
                if basico not in registro["necessario_para"] and receita.nome not in registro["necessario_para"]:
                    registro["necessario_para"].append(receita.nome)
        return list(pendentes.values())

    # ------------------------------------------------------ compras e orçamento

    def definir_orcamento(self, valor) -> dict:
        novo = centavos(valor)
        if novo < self.estado.comprometido:
            raise EntradaInvalida(
                f"O orçamento não pode ficar abaixo do que já está comprometido em compras ({brl(self.estado.comprometido)}).",
                como_resolver="Remova compras com remover_compra antes de reduzir o orçamento.",
            )
        self.estado.orcamento = novo
        self._salvar()
        return {"ok": True, **self._orcamento()}

    def _exigir_liberada_para_compra(self, receita: Receita) -> None:
        """A trava central do desafio: não se compra para um prato que ela talvez não consiga fazer."""
        if receita.opiniao != GOSTOU:
            raise PratoNaoLiberado(
                f"Antes de comprar para '{receita.nome}', é preciso saber se a Dona Maria quer mesmo fazer este prato.",
                como_resolver="Pergunte se ela gosta de cozinhá-lo e se vê algum impedimento, e registre com registrar_opiniao.",
            )
        viab = self._viabilidade(receita)
        if viab.status != viabilidade.VIAVEL:
            faltam = [f"Impedimento: {t}" for t in viab.impedimentos] + [f"Perguntar à Dona Maria: {t}" for t in viab.perguntas]
            if viab.status == viabilidade.REQUISITOS_NAO_INFORMADOS:
                faltam = ["Registrar a receita de novo informando equipamentos, tecnicas, tempo_preparo_min e bocas_necessarias."]
            raise PratoNaoLiberado(
                f"Ainda não está confirmado que a Dona Maria consegue produzir '{receita.nome}'. "
                "Comprar agora seria arriscar o orçamento em um prato que ela talvez não possa fazer.",
                como_resolver="Resolva cada item abaixo antes de registrar a compra.",
                o_que_falta=faltam,
            )

    def registrar_compra(self, nome: str, quantidade, unidade: str, preco_pago, receita_id: str) -> dict:
        catalogo = self._catalogo()
        if not str(receita_id or "").strip():
            raise EntradaInvalida(
                "Informe para qual receita é a compra.",
                como_resolver="Toda compra complementar atende a um prato. Registre a receita antes, com registrar_receita.",
            )
        receita_da_compra = self._receita(receita_id)
        self._exigir_liberada_para_compra(receita_da_compra)
        medida = interpretar_medida(unidade)
        if medida.tipo != "metrica":
            raise EntradaInvalida(
                "Informe a quantidade comprada em kg, g, L, ml ou un.",
                como_resolver="Para embalagens, informe o conteúdo total: 2 caixas de 200 g são 400 g.",
            )
        quantidade_base = dec(quantidade) * medida.fator
        preco = centavos(preco_pago)
        if quantidade_base <= 0 or preco <= 0:
            raise EntradaInvalida("Quantidade e preço da compra precisam ser maiores que zero.")
        receita = receita_da_compra.id
        if preco > self.estado.saldo:
            raise OrcamentoInsuficiente(
                f"A compra custa {brl(preco)} e o saldo do orçamento é {brl(self.estado.saldo)}: faltam {brl(preco - self.estado.saldo)}.",
                como_resolver=(
                    "Reduza a compra ou escolha outro prato. Se a Dona Maria decidir investir mais, "
                    "registre o novo valor com definir_orcamento."
                ),
                faltam=brl(preco - self.estado.saldo),
                **self._orcamento(),
            )
        custos_antes = self._custos_do_cardapio()  # antes de o item novo entrar no catálogo
        item = catalogo.encontrar(nome)
        if item is None:
            item = Item(nome.strip(), medida.dimensao, Decimal(0), origem="compra", unidade_planilha=medida.nome)
            if medida.dimensao == CONTAGEM and not eh_contavel(item.nome):
                item.pendencia = EMBALAGEM_DESCONHECIDA
            self.estado.itens.append(item)
        elif item.pendencia:
            raise EntradaInvalida(
                f"'{item.nome}' ainda está sem tamanho de embalagem.",
                como_resolver="Registre o tamanho com definir_embalagem antes de comprar mais.",
            )
        elif item.dimensao != medida.dimensao:
            raise EntradaInvalida(
                f"'{item.nome}' está no estoque em {BASE[item.dimensao]}; informe a compra em uma unidade de {item.dimensao}."
            )
        item.estoque += quantidade_base
        item.complemento += quantidade_base
        item.pago_no_complemento += preco
        compra = Compra(f"c{self.estado.proxima_compra}", item.chave, item.nome, quantidade_base, item.dimensao, preco, receita)
        self.estado.proxima_compra += 1
        self.estado.compras.append(compra)
        self._salvar()
        resposta = {
            "ok": True,
            "compra_id": compra.id,
            "ingrediente": item.nome,
            "comprado": formatar_quantidade(quantidade_base, item.dimensao),
            "pago": brl(preco),
            "estoque_agora": item.estoque_formatado(),
            "custo_unitario": item.custo_formatado(),
            **self._orcamento(),
        }
        alterados = self._pratos_com_custo_alterado(custos_antes)
        if alterados:
            resposta["pratos_com_custo_alterado"] = alterados
        return resposta

    def remover_compra(self, compra_id: str) -> dict:
        procurada = str(compra_id).strip().lower()
        compra = next((c for c in self.estado.compras if c.id == procurada), None)
        if compra is None:
            raise CompraNaoEncontrada(
                f"Não há compra com o identificador '{compra_id}'.",
                compras_registradas=[c.id for c in self.estado.compras],
            )
        receita = self.estado.receitas.get(compra.receita_id)
        if receita is not None and receita.aceita:
            raise PratoNaoLiberado(
                f"A compra {compra.id} abastece '{receita.nome}', que já está entre os pratos aceitos.",
                como_resolver=(
                    "Se a Dona Maria desistiu do prato, registre isso com registrar_opiniao (gostou = falso); "
                    "depois a compra pode ser removida."
                ),
            )
        custos_antes = self._custos_do_cardapio()
        item = next((i for i in self.estado.itens if i.chave == compra.chave), None)
        if item is not None:
            item.estoque -= compra.quantidade
            item.complemento -= compra.quantidade
            item.pago_no_complemento -= compra.preco
            if item.origem == "compra" and item.complemento <= 0:
                self.estado.itens.remove(item)
        self.estado.compras.remove(compra)
        self._salvar()
        resposta = {
            "ok": True,
            "removida": compra.id,
            "ingrediente": compra.nome,
            "devolvido_ao_orcamento": brl(compra.preco),
            **self._orcamento(),
        }
        alterados = self._pratos_com_custo_alterado(custos_antes)
        if alterados:
            resposta["pratos_com_custo_alterado"] = alterados
        return resposta

    # ---------------------------------------------------------------- receitas

    def registrar_receita(
        self,
        nome: str,
        rendimento_porcoes,
        ingredientes: list[dict],
        fonte: str = "",
        equipamentos: list[str] | None = None,
        tecnicas: list[str] | None = None,
        tempo_preparo_min=None,
        bocas_necessarias=None,
        condicoes: list[str] | None = None,
    ) -> dict:
        self._catalogo()
        titulo = str(nome).strip()
        if not titulo:
            raise EntradaInvalida("A receita precisa de um nome.")
        try:
            rendimento = int(rendimento_porcoes)
        except (TypeError, ValueError) as erro:
            raise EntradaInvalida("O rendimento precisa ser um número inteiro de porções.") from erro
        if rendimento < 1:
            raise EntradaInvalida(
                "O rendimento precisa ser de pelo menos 1 porção.",
                como_resolver="Se a receita não informa, pergunte à Dona Maria quantas porções ela serve com essa quantidade.",
            )
        if not ingredientes:
            raise EntradaInvalida("A receita precisa de pelo menos um ingrediente.")
        linhas = [self._linha(dado) for dado in ingredientes]
        requisitos = self._requisitos(equipamentos, tecnicas, tempo_preparo_min, bocas_necessarias, condicoes)
        receita = Receita(_slug(titulo), titulo, rendimento, linhas, str(fonte or "").strip(), requisitos)
        anterior = self.estado.receitas.get(receita.id)
        if anterior is not None:
            # A opinião é sobre o prato e continua valendo; a aceitação e o preço eram da versão
            # anterior da receita e precisam ser refeitos, porque quantidades e exigências mudaram.
            receita.opiniao, receita.observacao = anterior.opiniao, anterior.observacao
        self.estado.receitas[receita.id] = receita
        self._salvar()
        resposta = self.analisar_receita(receita.id)
        if anterior is not None and anterior.aceita:
            resposta["aviso"] = "A receita foi alterada: a aceitação e o preço anteriores foram desfeitos e precisam ser refeitos."
        return resposta

    def _requisitos(self, equipamentos, tecnicas, tempo_preparo_min, bocas_necessarias, condicoes) -> Requisitos | None:
        """Exigências da receita. Ou vêm todas, ou a receita fica marcada como "exigências não informadas"."""
        essenciais = {
            "equipamentos": equipamentos,
            "tecnicas": tecnicas,
            "tempo_preparo_min": tempo_preparo_min,
            "bocas_necessarias": bocas_necessarias,
        }
        if all(valor is None for valor in essenciais.values()) and not condicoes:
            return None
        ausentes = [campo for campo, valor in essenciais.items() if valor is None]
        if ausentes:
            raise EntradaInvalida(
                f"Para avaliar se a Dona Maria consegue fazer o prato, faltou informar: {', '.join(ausentes)}.",
                como_resolver=(
                    "Informe as quatro exigências juntas. Use lista vazia quando a receita não exige "
                    "nenhum equipamento ou técnica especial."
                ),
            )

        def nomes(lista, tipo: str) -> list[str]:
            limpos = {viabilidade.chave(nome, tipo): str(nome).strip() for nome in lista or [] if str(nome).strip()}
            return list(limpos.values())

        return Requisitos(
            equipamentos=nomes(equipamentos, EQUIPAMENTO),
            tecnicas=nomes(tecnicas, TECNICA),
            condicoes=nomes(condicoes, CONDICAO),
            tempo_preparo_min=self._inteiro(tempo_preparo_min, "O tempo de preparo", minimo=1),
            bocas_necessarias=self._inteiro(bocas_necessarias, "O número de bocas necessárias", minimo=0),
        )

    @staticmethod
    def _linha(dado: dict) -> Linha:
        ingrediente = str(dado.get("ingrediente") or "").strip()
        if not ingrediente:
            raise EntradaInvalida("Há uma linha de ingrediente sem nome.")
        unidade = str(dado.get("unidade") or "").strip()
        bruta = dado.get("quantidade")
        quantidade = Decimal(0) if bruta in (None, "") else dec(bruta)
        try:
            a_gosto = interpretar_medida(unidade).tipo == "a_gosto"
        except ErroCozinha:
            a_gosto = False
        if quantidade < 0 or (quantidade == 0 and not a_gosto):
            raise EntradaInvalida(
                f"Falta a quantidade de '{ingrediente}'.",
                como_resolver="Informe um número maior que zero, ou a unidade 'a gosto' quando a receita não quantifica.",
            )
        return Linha(ingrediente, quantidade, unidade, str(dado.get("observacao") or "").strip())

    @staticmethod
    def _linha_analisada(linha: LinhaAnalisada) -> dict:
        saida = {"ingrediente": linha.linha.ingrediente, "pedido": linha.linha.pedido(), "situacao": linha.situacao}
        if linha.item is not None:
            saida["item_do_estoque"] = linha.item.nome
            saida["em_estoque"] = linha.item.estoque_formatado()
            if linha.quantidade is not None:
                saida["precisa"] = formatar_quantidade(linha.quantidade, linha.item.dimensao)
            if linha.falta > 0:
                saida["falta"] = formatar_quantidade(linha.falta, linha.item.dimensao)
        if linha.custo is not None and linha.situacao == receitas.OK:
            saida["custo"] = brl(linha.custo)
            saida["conta"] = receitas.conta_da_linha(linha)
        if linha.aproximacao:
            saida["aproximacao"] = linha.aproximacao
        if linha.mensagem:
            saida["mensagem"] = linha.mensagem
        return saida

    @staticmethod
    def _previa_de_custo(analise: Analise) -> dict:
        """Custo dos ingredientes já resolvidos, calculado aqui para o agente não somar de cabeça.

        É uma prévia para a conversa antes da aceitação. O CMV que vale e o preço continuam
        saindo de calcular_cmv e cenarios_de_preco, depois que o prato é aceito.
        """
        sem_custo = [linha.linha.ingrediente for linha in analise.linhas if not linha.resolvida]
        soma = analise.cmv_total
        previa = {
            "soma": brl(soma),
            "por_porcao": brl(soma / analise.receita.rendimento),
            "conta_por_porcao": f"{brl(soma)} ÷ {analise.receita.rendimento} porções = {brl(soma / analise.receita.rendimento)}",
            "completo": not sem_custo,
        }
        if sem_custo:
            previa["aviso"] = f"Soma parcial: ainda não inclui {', '.join(sem_custo)}. Não apresente como custo final."
        else:
            previa["aviso"] = "Prévia. O CMV oficial e os preços são calculados depois que o prato for aceito."
        return previa

    def analisar_receita(self, receita_id: str) -> dict:
        analise = self._analise(receita_id)
        receita = analise.receita
        viab = self._viabilidade(receita)
        situacao, faltas = self._situacao(receita, analise, viab)
        pendentes = [linha for linha in analise.linhas if not linha.resolvida]
        return {
            "ok": True,
            "receita_id": receita.id,
            "nome": receita.nome,
            "rendimento_porcoes": receita.rendimento,
            "fonte": receita.fonte,
            "situacao_do_prato": situacao,
            "o_que_falta": faltas,
            "viabilidade": {
                "status": viab.status,
                "verificacoes": [verificacao.como_dict() for verificacao in viab.verificacoes],
                "alertas": viab.alertas,
            },
            "opiniao_da_dona_maria": {"": "ainda não perguntada", GOSTOU: "quer fazer", NAO_GOSTOU: "não quer fazer"}[receita.opiniao]
            + (f" ({receita.observacao})" if receita.observacao else ""),
            "ingredientes": [self._linha_analisada(linha) for linha in analise.linhas],
            "custo_dos_ingredientes": self._previa_de_custo(analise),
            "tem_tudo": analise.completa,
            "falta_comprar": [linha.mensagem for linha in pendentes if linha.situacao in receitas.RESOLVE_COMPRANDO],
            "falta_esclarecer": [linha.mensagem for linha in pendentes if linha.situacao not in receitas.RESOLVE_COMPRANDO],
            "aproximacoes": _sem_repetir(linha.aproximacao for linha in analise.linhas),
            **self._orcamento(),
        }

    def registrar_opiniao(self, receita_id: str, gostou: bool, observacao: str = "") -> dict:
        receita = self._receita(receita_id)
        if not isinstance(gostou, bool):
            raise EntradaInvalida("Informe 'gostou' como verdadeiro ou falso.")
        saiu_do_cardapio = receita.aceita and not gostou
        receita.opiniao, receita.observacao = (GOSTOU if gostou else NAO_GOSTOU), str(observacao or "").strip()
        if not gostou:
            receita.aceita, receita.preco = False, None
        self._salvar()
        situacao, faltas = self._situacao(receita, self._analise(receita.id), self._viabilidade(receita))
        resposta = {"ok": True, "receita_id": receita.id, "nome": receita.nome, "situacao_do_prato": situacao, "o_que_falta": faltas}
        compras = [compra.id for compra in self.estado.compras if compra.receita_id == receita.id]
        if not gostou and compras:
            resposta["aviso"] = (
                f"Há compras registradas para este prato ({', '.join(compras)}). Se ela não for mais comprar, "
                "desfaça cada uma com remover_compra para devolver o valor ao orçamento."
            )
        if saiu_do_cardapio:
            resposta["saiu_do_cardapio"] = True
        return resposta

    def aceitar_prato(self, receita_id: str) -> dict:
        receita = self._receita(receita_id)
        analise = self._analise(receita.id)
        situacao, faltas = self._situacao(receita, analise, self._viabilidade(receita))
        if not receita.aceita:
            if situacao != PRONTA_PARA_ACEITAR:
                raise PratoNaoLiberado(
                    f"'{receita.nome}' ainda não pode ser aceito.",
                    como_resolver="Resolva o que falta, na ordem da lista.",
                    situacao_do_prato=situacao,
                    o_que_falta=faltas,
                )
            receita.aceita = True
            self._salvar()
            situacao, faltas = self._situacao(receita, analise, self._viabilidade(receita))
        return {
            "ok": True,
            "receita_id": receita.id,
            "nome": receita.nome,
            "situacao_do_prato": situacao,
            "reservado_do_estoque": [
                {"ingrediente": linha.item.nome, "quantidade": formatar_quantidade(linha.quantidade, linha.item.dimensao)}
                for linha in analise.linhas
                if linha.item is not None and linha.quantidade is not None
            ],
            "o_que_falta": faltas,
        }

    # ------------------------------------------------------------- CMV e preço

    def calcular_cmv(self, receita_id: str) -> dict:
        analise = self._prato_aceito(receita_id)
        receita = analise.receita
        linhas = []
        for linha in analise.linhas:
            if linha.situacao == receitas.A_GOSTO:
                linhas.append({"ingrediente": linha.linha.ingrediente, "pedido": "a gosto", "custo": brl(0), "observacao": linha.mensagem})
                continue
            registro = {
                "ingrediente": linha.item.nome,
                "pedido": linha.linha.pedido(),
                "quantidade_usada": formatar_quantidade(linha.quantidade, linha.item.dimensao),
                "custo_unitario": linha.item.custo_formatado(),
                "custo": brl(linha.custo),
                "conta": receitas.conta_da_linha(linha),
                "origem": self._origem(linha.item),
            }
            if linha.aproximacao:
                registro["aproximacao"] = linha.aproximacao
            linhas.append(registro)
        total, porcao = analise.cmv_total, analise.cmv_por_porcao
        return {
            "ok": True,
            "receita_id": receita.id,
            "nome": receita.nome,
            "rendimento_porcoes": receita.rendimento,
            "linhas": linhas,
            "cmv_total": brl(total),
            "cmv_total_valor": _valor(total),
            "cmv_por_porcao": brl(porcao),
            "cmv_por_porcao_valor": _valor(porcao),
            "conta_por_porcao": f"{brl(total)} ÷ {receita.rendimento} porções = {brl(porcao)}",
            "resumo": self._resumo_do_cmv(analise),
            "aproximacoes": _sem_repetir(linha.aproximacao for linha in analise.linhas),
        }

    @staticmethod
    def _resumo_do_cmv(analise: Analise) -> dict:
        """Os três maiores custos e a soma dos demais, para uma apresentação curta sem conta de cabeça."""
        com_custo = sorted((linha for linha in analise.linhas if linha.custo), key=lambda linha: linha.custo, reverse=True)
        maiores, demais = com_custo[:3], com_custo[3:]
        resumo: dict = {"maiores_custos": [{"ingrediente": linha.item.nome, "custo": brl(linha.custo)} for linha in maiores]}
        if demais:
            resumo["demais_ingredientes"] = {
                "ingredientes": [linha.item.nome for linha in demais],
                "soma": brl(sum((linha.custo for linha in demais), Decimal(0))),
            }
        return resumo

    @staticmethod
    def _cenario(cenario: precificacao.Cenario) -> dict:
        avaliacao = cenario.avaliacao
        saida = {
            "cenario": cenario.rotulo,
            "margem_alvo": percentual(cenario.margem_alvo),
            "preco": brl(avaliacao.preco),
            "preco_valor": _valor(avaliacao.preco),
            "voce_recebe": brl(avaliacao.recebe),
            "lucro_por_porcao": brl(avaliacao.lucro),
            "lucro_por_porcao_valor": _valor(avaliacao.lucro),
            "margem_real": percentual(avaliacao.margem),
            "conta": avaliacao.passo_a_passo(),
            "conta_da_margem": avaliacao.conta_da_margem(),
        }
        if cenario.afastado:
            saida["arredondamento"] = (
                f"O preço exato para a margem alvo é {brl(cenario.preco_exato)}. Arredondado, ele coincidia com o do cenário "
                f"anterior; por isso subiu mais um passo, para {brl(avaliacao.preco)}."
            )
        elif avaliacao.preco != cenario.preco_exato:
            saida["arredondamento"] = (
                f"O preço exato para a margem alvo é {brl(cenario.preco_exato)}; foi arredondado para cima, para {brl(avaliacao.preco)}."
            )
        return saida

    def cenarios_de_preco(self, receita_id: str, margens: list | None = None, arredondar_para=precificacao.PASSO_PADRAO) -> dict:
        analise = self._prato_aceito(receita_id)
        cmv = analise.cmv_por_porcao
        taxa = precificacao.TAXA_PLATAFORMA
        cenarios = [self._cenario(c) for c in precificacao.cenarios(cmv, margens, taxa, dec(arredondar_para))]
        minimo = precificacao.conta_do_preco_minimo(cmv, taxa)
        preco_minimo = {
            "preco": brl(minimo["preco"]),
            "preco_valor": _valor(minimo["preco"]),
            "conta": minimo["conta"],
            "significado": "Abaixo deste preço, cada porção vendida dá prejuízo.",
        }
        if "arredondamento" in minimo:
            preco_minimo["arredondamento"] = minimo["arredondamento"]
        return {
            "ok": True,
            "receita_id": analise.receita.id,
            "nome": analise.receita.nome,
            "cmv_por_porcao": brl(cmv),
            "taxa_da_plataforma": percentual(taxa),
            "preco_minimo": preco_minimo,
            "o_que_e_margem": precificacao.O_QUE_E_MARGEM,
            "cenarios": cenarios,
            "observacao": precificacao.AVISO_CUSTOS,
            "decisao": (
                "A escolha do preço é da Dona Maria. Outro valor pode ser conferido com avaliar_preco; "
                "a escolha final é registrada com definir_preco."
            ),
        }

    def avaliar_preco(self, receita_id: str, preco) -> dict:
        analise = self._prato_aceito(receita_id)
        cmv = analise.cmv_por_porcao
        avaliacao = precificacao.avaliar(cmv, preco)
        minimo = precificacao.preco_minimo(cmv)
        saida = {
            "ok": True,
            "receita_id": analise.receita.id,
            "nome": analise.receita.nome,
            "preco": brl(avaliacao.preco),
            "voce_recebe": brl(avaliacao.recebe),
            "lucro_por_porcao": brl(avaliacao.lucro),
            "lucro_por_porcao_valor": _valor(avaliacao.lucro),
            "margem": percentual(avaliacao.margem),
            "da_prejuizo": avaliacao.da_prejuizo,
            "conta": avaliacao.passo_a_passo(),
            "conta_da_margem": avaliacao.conta_da_margem(),
            "preco_minimo": brl(minimo),
            "observacao": precificacao.AVISO_CUSTOS,
        }
        if avaliacao.da_prejuizo:
            saida["alerta"] = f"Este preço dá prejuízo. O mínimo para não perder dinheiro é {brl(minimo)}."
        return saida

    def definir_preco(self, receita_id: str, preco) -> dict:
        analise = self._prato_aceito(receita_id)
        receita, cmv = analise.receita, analise.cmv_por_porcao
        avaliacao = precificacao.avaliar(cmv, preco)
        minimo = precificacao.preco_minimo(cmv)
        if avaliacao.da_prejuizo:
            raise EntradaInvalida(
                f"{brl(avaliacao.preco)} fica abaixo do preço mínimo de {brl(minimo)}: cada porção vendida daria prejuízo.",
                como_resolver="Mostre a conta à Dona Maria e peça outro valor, igual ou acima do mínimo.",
                preco_minimo=brl(minimo),
                conta=avaliacao.passo_a_passo(),
            )
        receita.preco = avaliacao.preco
        self._salvar()
        lucro_da_receita = avaliacao.lucro * receita.rendimento
        return {
            "ok": True,
            "receita_id": receita.id,
            "nome": receita.nome,
            "situacao_do_prato": NO_CARDAPIO,
            "preco_definido": brl(avaliacao.preco),
            "voce_recebe": brl(avaliacao.recebe),
            "lucro_por_porcao": brl(avaliacao.lucro),
            "margem": percentual(avaliacao.margem),
            "lucro_por_receita": brl(lucro_da_receita),
            "conta_por_receita": f"{brl(avaliacao.lucro)} × {receita.rendimento} porções = {brl(lucro_da_receita)}",
            "conta": avaliacao.passo_a_passo(),
            "conta_da_margem": avaliacao.conta_da_margem(),
            "observacao": precificacao.AVISO_CUSTOS,
        }

    # ----------------------------------------------------------------- cardápio

    def resumo_do_cardapio(self) -> dict:
        self._catalogo()
        cardapio, em_andamento, descartadas = [], [], []
        for receita in self.estado.receitas.values():
            analise = self._analise(receita.id)
            situacao, faltas = self._situacao(receita, analise, self._viabilidade(receita))
            if situacao == DESCARTADA:
                descartadas.append({"nome": receita.nome, "motivo": receita.observacao or "a Dona Maria não quis fazer"})
            elif not receita.aceita:
                em_andamento.append({"receita_id": receita.id, "nome": receita.nome, "situacao_do_prato": situacao, "o_que_falta": faltas})
            else:
                prato = {
                    "receita_id": receita.id,
                    "nome": receita.nome,
                    "rendimento_porcoes": receita.rendimento,
                    "situacao_do_prato": situacao,
                }
                if not analise.completa:
                    prato["pendencia"] = "O estoque mudou e este prato ficou sem algum ingrediente. Refaça a análise com analisar_receita."
                else:
                    cmv = analise.cmv_por_porcao
                    prato["cmv_por_porcao"] = brl(cmv)
                    if receita.preco is None:
                        prato["preco"] = "ainda não definido"
                    else:
                        avaliacao = precificacao.avaliar(cmv, receita.preco)
                        prato.update(
                            preco=brl(avaliacao.preco),
                            voce_recebe=brl(avaliacao.recebe),
                            lucro_por_porcao=brl(avaliacao.lucro),
                            margem=percentual(avaliacao.margem),
                            lucro_por_receita=brl(avaliacao.lucro * receita.rendimento),
                        )
                if faltas:
                    prato["o_que_falta"] = faltas
                cardapio.append(prato)
        return {
            "ok": True,
            "cardapio": cardapio,
            "pronto_para_lancar": bool(cardapio) and all(p["situacao_do_prato"] == NO_CARDAPIO and "pendencia" not in p for p in cardapio),
            "em_andamento": em_andamento,
            "descartadas": descartadas,
            **self._orcamento(),
            "compras": [
                {
                    "compra_id": compra.id,
                    "ingrediente": compra.nome,
                    "quantidade": formatar_quantidade(compra.quantidade, compra.dimensao),
                    "pago": brl(compra.preco),
                    "receita_id": compra.receita_id,
                }
                for compra in self.estado.compras
            ],
            "observacao": precificacao.AVISO_CUSTOS,
        }
