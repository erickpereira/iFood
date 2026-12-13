"""Casos de uso da consultoria: o que cada ferramenta do servidor MCP faz.

Cada método público corresponde a uma ferramenta. Todos devolvem dicionários prontos para virar
JSON, com os valores já formatados em reais e a conta escrita por extenso, porque o agente deve
repassar a matemática sem refazê-la. Erros de domínio são levantados como ``ErroCozinha``; quem
os converte em resposta é o servidor.
"""

from __future__ import annotations

import hashlib
from decimal import Decimal
from pathlib import Path

from . import precificacao, receitas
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
    ReceitaNaoEncontrada,
)
from .estado import Compra, carregar, salvar
from .numeros import brl, centavos, dec, numero, percentual, texto
from .receitas import Analise, Linha, LinhaAnalisada, Receita
from .unidades import BASE, CONTAGEM, MASSA, ML_POR_XICARA, formatar_quantidade, interpretar_medida, nome_da_peca, normalizar, raizes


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

    def _analise(self, receita_id: str) -> Analise:
        return receitas.analisar(self._receita(receita_id), self._catalogo(), self.estado.conversoes)

    def _analise_completa(self, receita_id: str) -> Analise:
        analise = self._analise(receita_id)
        if not analise.completa:
            raise CmvIncompleto(
                f"Ainda não dá para fechar o CMV de '{analise.receita.nome}'.",
                como_resolver="Resolva cada pendência (perguntando ou registrando a compra) e calcule de novo.",
                pendencias=[linha.mensagem for linha in analise.linhas if not linha.resolvida],
            )
        return analise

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
        # O preço dos itens inclui o que foi comprado depois; o total da despensa é só o da planilha.
        total = sum((item.preco_pago for item in da_planilha if item.preco_pago is not None), Decimal(0))
        total -= sum((c.preco for c in estado.compras if any(c.chave == item.chave for item in da_planilha)), Decimal(0))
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
                {"receita_id": receita.id, "nome": receita.nome, "rendimento_porcoes": receita.rendimento}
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
        item.unidade_planilha = f"{item.unidade_planilha} de {numero(quantidade, 3)} {medida.nome}"
        for compra in self.estado.compras:
            if compra.chave == item.chave:
                compra.quantidade, compra.dimensao = compra.quantidade * conteudo, medida.dimensao
        self._salvar()
        resposta = {"ok": True, **self._resumo_item(item)}
        if item.preco_pago is not None:
            resposta["conta"] = f"{brl(item.preco_pago)} ÷ {formatar_quantidade(item.comprado, item.dimensao)} = {item.custo_formatado()}"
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
        registro = self.estado.conversoes.setdefault(item.chave, {})
        if referencia.tipo == "caseira":
            registro["g_por_xicara"] = texto(gramas * ML_POR_XICARA / referencia.fator)
        elif referencia.tipo == "peca" or (referencia.tipo == "metrica" and referencia.dimensao == CONTAGEM):
            registro.setdefault("pecas", {})[nome_da_peca(referencia)] = texto(gramas)
        else:
            raise EntradaInvalida("A medida precisa ser caseira (xícara, colher) ou por peça (unidade, dente, lata).")
        self._salvar()
        rotulo = "unidade" if referencia.tipo == "metrica" else referencia.nome
        return {"ok": True, "ingrediente": item.nome, "registrado": f"1 {rotulo} de {item.nome} = {numero(gramas, 1)} g"}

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

    def registrar_compra(self, nome: str, quantidade, unidade: str, preco_pago, receita_id: str = "") -> dict:
        catalogo = self._catalogo()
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
        receita = self._receita(receita_id).id if receita_id.strip() else ""
        if preco > self.estado.saldo:
            raise OrcamentoInsuficiente(
                f"A compra custa {brl(preco)} e o saldo do orçamento é {brl(self.estado.saldo)}.",
                como_resolver=(
                    "Reduza a compra ou escolha outro prato. Se a Dona Maria decidir investir mais, "
                    "registre o novo valor com definir_orcamento."
                ),
                **self._orcamento(),
            )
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
        item.comprado += quantidade_base
        item.preco_pago = (item.preco_pago or Decimal(0)) + preco
        compra = Compra(f"c{self.estado.proxima_compra}", item.chave, item.nome, quantidade_base, item.dimensao, preco, receita)
        self.estado.proxima_compra += 1
        self.estado.compras.append(compra)
        self._salvar()
        return {
            "ok": True,
            "compra_id": compra.id,
            "ingrediente": item.nome,
            "comprado": formatar_quantidade(quantidade_base, item.dimensao),
            "pago": brl(preco),
            "estoque_agora": item.estoque_formatado(),
            "custo_unitario": item.custo_formatado(),
            **self._orcamento(),
        }

    def remover_compra(self, compra_id: str) -> dict:
        procurada = str(compra_id).strip().lower()
        compra = next((c for c in self.estado.compras if c.id == procurada), None)
        if compra is None:
            raise CompraNaoEncontrada(
                f"Não há compra com o identificador '{compra_id}'.",
                compras_registradas=[c.id for c in self.estado.compras],
            )
        item = next((i for i in self.estado.itens if i.chave == compra.chave), None)
        if item is not None:
            item.estoque -= compra.quantidade
            item.comprado -= compra.quantidade
            item.preco_pago = (item.preco_pago or Decimal(0)) - compra.preco
            if item.comprado <= 0:
                if item.origem == "compra":
                    self.estado.itens.remove(item)
                else:
                    item.comprado, item.preco_pago = Decimal(0), None
        self.estado.compras.remove(compra)
        self._salvar()
        return {
            "ok": True,
            "removida": compra.id,
            "ingrediente": compra.nome,
            "devolvido_ao_orcamento": brl(compra.preco),
            **self._orcamento(),
        }

    # ---------------------------------------------------------------- receitas

    def registrar_receita(self, nome: str, rendimento_porcoes, ingredientes: list[dict], fonte: str = "") -> dict:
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
        receita = Receita(_slug(titulo), titulo, rendimento, linhas, str(fonte or "").strip())
        self.estado.receitas[receita.id] = receita
        self._salvar()
        return self.analisar_receita(receita.id)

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
        if linha.aproximacao:
            saida["aproximacao"] = linha.aproximacao
        if linha.mensagem:
            saida["mensagem"] = linha.mensagem
        return saida

    def analisar_receita(self, receita_id: str) -> dict:
        analise = self._analise(receita_id)
        receita = analise.receita
        pendentes = [linha for linha in analise.linhas if not linha.resolvida]
        return {
            "ok": True,
            "receita_id": receita.id,
            "nome": receita.nome,
            "rendimento_porcoes": receita.rendimento,
            "fonte": receita.fonte,
            "ingredientes": [self._linha_analisada(linha) for linha in analise.linhas],
            "tem_tudo": analise.completa,
            "falta_comprar": [linha.mensagem for linha in pendentes if linha.situacao in receitas.RESOLVE_COMPRANDO],
            "falta_esclarecer": [linha.mensagem for linha in pendentes if linha.situacao not in receitas.RESOLVE_COMPRANDO],
            "aproximacoes": _sem_repetir(linha.aproximacao for linha in analise.linhas),
            **self._orcamento(),
        }

    # ------------------------------------------------------------- CMV e preço

    def calcular_cmv(self, receita_id: str) -> dict:
        analise = self._analise_completa(receita_id)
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
            "aproximacoes": _sem_repetir(linha.aproximacao for linha in analise.linhas),
        }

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
        }
        if avaliacao.preco != cenario.preco_exato:
            saida["arredondamento"] = (
                f"O preço exato para a margem alvo é {brl(cenario.preco_exato)}; foi arredondado para cima, para {brl(avaliacao.preco)}."
            )
        return saida

    def cenarios_de_preco(self, receita_id: str, margens: list | None = None, arredondar_para=precificacao.PASSO_PADRAO) -> dict:
        analise = self._analise_completa(receita_id)
        cmv = analise.cmv_por_porcao
        taxa = precificacao.TAXA_PLATAFORMA
        minimo = precificacao.preco_minimo(cmv)
        fica = f"{1 - taxa:.2f}".replace(".", ",")
        return {
            "ok": True,
            "receita_id": analise.receita.id,
            "nome": analise.receita.nome,
            "cmv_por_porcao": brl(cmv),
            "taxa_da_plataforma": percentual(taxa),
            "preco_minimo": {
                "preco": brl(minimo),
                "preco_valor": _valor(minimo),
                "conta": f"{brl(cmv)} ÷ {fica} = {brl(minimo)}",
                "significado": "Abaixo deste preço, cada porção vendida dá prejuízo.",
            },
            "cenarios": [self._cenario(c) for c in precificacao.cenarios(cmv, margens, taxa, dec(arredondar_para))],
            "observacao": precificacao.AVISO_CUSTOS,
            "decisao": "A escolha do preço é da Dona Maria. Qualquer outro valor pode ser conferido com avaliar_preco.",
        }

    def avaliar_preco(self, receita_id: str, preco) -> dict:
        analise = self._analise_completa(receita_id)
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
            "preco_minimo": brl(minimo),
            "observacao": precificacao.AVISO_CUSTOS,
        }
        if avaliacao.da_prejuizo:
            saida["alerta"] = f"Este preço dá prejuízo. O mínimo para não perder dinheiro é {brl(minimo)}."
        return saida
