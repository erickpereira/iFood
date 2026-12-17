from decimal import Decimal
from pathlib import Path

import pytest

from conftest import DESPENSA, criar_planilha
from cozinha.despensa import EMBALAGEM_DESCONHECIDA, Catalogo, ler_planilha
from cozinha.erros import IngredienteAmbiguo, IngredienteNaoEncontrado, PlanilhaInvalida
from cozinha.unidades import CONTAGEM, MASSA, VOLUME


@pytest.fixture
def catalogo(planilha) -> Catalogo:
    itens, _ = ler_planilha(planilha)
    return Catalogo(itens)


def test_le_os_37_ingredientes_e_o_total_pago(planilha):
    itens, avisos = ler_planilha(planilha)
    assert len(itens) == 37
    assert avisos == []
    assert sum(item.preco_pago for item in itens) == Decimal("663.39")


@pytest.mark.parametrize(
    "nome, dimensao, estoque, custo_formatado",
    [
        ("Arroz branco tipo 1", MASSA, 5000, "R$ 4,98/kg"),  # 24,90 ÷ 5 kg
        ("Ovos", CONTAGEM, 30, "R$ 0,80/un"),  # 24,00 ÷ 30
        ("Leite integral", VOLUME, 2000, "R$ 5,00/L"),
        ("Alcaparras", MASSA, 2000, "R$ 41,00/kg"),  # balde de 2 kg por 82,00
        ("Chantilly", MASSA, 500, "R$ 47,34/kg"),  # un de 500 g por 23,67
        ("Leite ninho em pó", MASSA, 400, "R$ 37,95/kg"),
        ("Azeite de oliva extra virgem", VOLUME, 500, "R$ 61,98/L"),
        ("Adoçante líquido", VOLUME, 100, "R$ 19,00/L"),
    ],
)
def test_custo_unitario_vem_do_cruzamento_das_abas(catalogo, nome, dimensao, estoque, custo_formatado):
    item = catalogo.buscar(nome)
    assert (item.dimensao, item.estoque) == (dimensao, Decimal(estoque))
    assert item.custo_formatado() == custo_formatado
    assert item.custo_unitario == item.preco_pago / item.comprado


def test_custo_unitario_divide_pelo_comprado_e_nao_pelo_estoque(tmp_path):
    """Na planilha do desafio o estoque é igual ao comprado em todas as linhas; aqui não, e em unidades diferentes."""
    caminho = criar_planilha(
        tmp_path / "parcial.xlsx",
        despensa=[("Arroz", 2000, "g"), ("Leite", 0.5, "L"), ("Ovos", 6, "un")],
        precos=[("Arroz", 5, "kg", 24.9), ("Leite", 2000, "ml", 10), ("Ovos", 30, "un", 24)],
    )
    itens, avisos = ler_planilha(caminho)
    assert avisos == []
    assert [(item.nome, item.estoque, item.comprado, item.custo_formatado()) for item in itens] == [
        ("Arroz", Decimal(2000), Decimal(5000), "R$ 4,98/kg"),  # 24,90 ÷ 5 kg, e não 24,90 ÷ 2 kg
        ("Leite", Decimal(500), Decimal(2000), "R$ 5,00/L"),
        ("Ovos", Decimal(6), Decimal(30), "R$ 0,80/un"),
    ]


def test_embalagem_sem_peso_fica_pendente_e_ovo_nao(catalogo):
    cobertura = catalogo.buscar("Cobertura de chocolate")
    assert cobertura.pendencia == EMBALAGEM_DESCONHECIDA
    assert cobertura.preco_pago == Decimal("79.90")  # sem o ruído 79.90000000000001
    assert cobertura.custo_formatado() == "R$ 79,90/un"
    assert catalogo.buscar("Ovos").pendencia == ""


def test_busca_tolera_acento_maiusculas_e_nome_parcial(catalogo):
    assert catalogo.buscar("acucar").nome == "Açúcar"
    assert catalogo.buscar("FRANGO").nome == "Peito de frango"
    assert catalogo.buscar("cúrcuma").nome == "Açafrão em pó (cúrcuma)"
    assert catalogo.buscar("ovo").nome == "Ovos"
    assert catalogo.buscar("sal").nome == "Sal"  # nome exato vence; não confunde com salsinha


@pytest.mark.parametrize("nome, quantos", [("feijão", 2), ("leite", 2), ("farinha", 2), ("queijo", 2), ("carne", 3)])
def test_nome_parcial_que_aponta_para_varios_e_ambiguo(catalogo, nome, quantos):
    with pytest.raises(IngredienteAmbiguo) as erro:
        catalogo.buscar(nome)
    assert len(erro.value.detalhes["candidatos"]) == quantos


def test_ingrediente_inexistente_sugere_parecidos(catalogo):
    assert catalogo.encontrar("creme de leite") is None
    with pytest.raises(IngredienteNaoEncontrado) as erro:
        catalogo.buscar("leite condensado")
    assert "Leite integral" in erro.value.detalhes["parecidos"]


# ------------------------------------------------ planilhas com problemas


def test_arquivo_inexistente(tmp_path):
    with pytest.raises(PlanilhaInvalida, match="Não encontrei"):
        ler_planilha(tmp_path / "nao-existe.xlsx")


def test_arquivo_que_nao_e_xlsx(tmp_path):
    falso = tmp_path / "despensa.xlsx"
    falso.write_text("isto não é uma planilha")
    with pytest.raises(PlanilhaInvalida, match="não é uma planilha"):
        ler_planilha(falso)


def test_aba_faltando(tmp_path):
    from openpyxl import Workbook

    arquivo = Workbook()
    arquivo.active.title = "Despensa"
    arquivo.active.append(["Ingrediente", "Quantidade em estoque", "Unidade"])
    arquivo.save(tmp_path / "so-despensa.xlsx")
    with pytest.raises(PlanilhaInvalida) as erro:
        ler_planilha(tmp_path / "so-despensa.xlsx")
    assert erro.value.detalhes["abas_encontradas"] == ["Despensa"]


def test_coluna_faltando(tmp_path):
    from openpyxl import Workbook

    arquivo = Workbook()
    arquivo.active.title = "Despensa"
    arquivo.active.append(["Ingrediente", "Unidade"])
    arquivo.create_sheet("Precos").append(["Ingrediente", "Quantidade comprada", "Unidade", "Preço total pago (R$)"])
    arquivo.save(tmp_path / "sem-coluna.xlsx")
    with pytest.raises(PlanilhaInvalida, match="quantidade"):
        ler_planilha(tmp_path / "sem-coluna.xlsx")


def test_linhas_com_problema_viram_aviso_e_o_resto_e_lido(tmp_path):
    caminho = criar_planilha(
        tmp_path / "problemas.xlsx",
        despensa=[
            ("Arroz", 5, "kg"),
            ("Tempero misterioso", 1, "saco"),  # unidade desconhecida
            ("Farinha", 2, "kg"),  # sem preço
            ("Leite", 2, "L"),  # preço em outra grandeza
            ("Arroz", 9, "kg"),  # duplicado
        ],
        precos=[
            ("Arroz", 5, "kg", 24.9),
            ("Leite", 2, "kg", 10),
            ("Fermento", 100, "g", 4.5),  # preço sem estoque
        ],
    )
    itens, avisos = ler_planilha(caminho)
    por_nome = {item.nome: item for item in itens}

    assert set(por_nome) == {"Arroz", "Farinha", "Leite", "Fermento"}
    assert por_nome["Arroz"].estoque == 5000  # primeira linha, não a duplicada
    assert por_nome["Farinha"].custo_unitario is None
    assert por_nome["Leite"].custo_unitario is None
    assert por_nome["Fermento"].estoque == 0
    assert por_nome["Fermento"].custo_formatado() == "R$ 45,00/kg"
    texto_avisos = " | ".join(avisos)
    for trecho in ("Tempero misterioso", "mais de uma vez", "'Farinha' não tem preço", "não dá para derivar", "estoque zero"):
        assert trecho in texto_avisos


def test_ordem_das_colunas_nao_importa(tmp_path):
    from openpyxl import Workbook

    arquivo = Workbook()
    aba = arquivo.active
    aba.title = "Despensa"
    aba.append(["Unidade", "Ingrediente", "Quantidade em estoque"])
    aba.append(["kg", "Arroz", 5])
    aba = arquivo.create_sheet("Preços")  # com cedilha: o nome da aba também é normalizado
    aba.append(["Preço total pago (R$)", "Unidade", "Quantidade comprada", "Ingrediente"])
    aba.append([24.9, "kg", 5, "Arroz"])
    arquivo.save(tmp_path / "outra-ordem.xlsx")
    itens, avisos = ler_planilha(tmp_path / "outra-ordem.xlsx")
    assert avisos == []
    assert itens[0].custo_formatado() == "R$ 4,98/kg"


def test_planilha_original_do_desafio_quando_presente():
    """Confere o arquivo real, se ele estiver na raiz do repositório."""
    original = Path(__file__).resolve().parent.parent / "despensa_dona_maria.xlsx"
    if not original.exists():
        pytest.skip("despensa_dona_maria.xlsx não está na raiz do repositório")
    itens, avisos = ler_planilha(original)
    assert len(itens) == 37
    assert avisos == []
    assert sum(item.preco_pago for item in itens) == Decimal("663.39")
    assert [item.nome for item in itens if item.pendencia] == ["Cobertura de chocolate"]


def test_a_despensa_dos_testes_e_a_planilha_do_desafio(planilha):
    """Os valores conferidos à mão nos testes valem para o arquivo real: a réplica tem as mesmas linhas."""
    original = Path(__file__).resolve().parent.parent / "despensa_dona_maria.xlsx"
    if not original.exists():
        pytest.skip("despensa_dona_maria.xlsx não está na raiz do repositório")

    def linhas(caminho):
        return [
            (i.nome, i.dimensao, i.estoque, i.comprado, i.preco_pago, i.unidade_planilha, i.pendencia) for i in ler_planilha(caminho)[0]
        ]

    assert linhas(planilha) == linhas(original)
    assert len(DESPENSA) == 37
