"""As skills são texto, mas têm contrato com o código: nomes de ferramentas, de campos e de etapas.

Estes testes não avaliam se a skill é boa (isso é com as avaliações de conversa). Garantem que ela
não aponta para algo que não existe mais, o que aconteceria em silêncio ao renomear uma ferramenta.
"""

import re
from pathlib import Path

import pytest

from cozinha import servico

RAIZ = Path(__file__).resolve().parent.parent
PLUGIN = RAIZ / "plugins" / "cozinha"
SKILLS = sorted(pasta for pasta in (PLUGIN / "skills").iterdir() if pasta.is_dir())

# Ferramentas e campos do próprio Hermes que as skills citam.
DO_HERMES = {"web_search", "web_extract", "skill_view"}


def _frontmatter(skill: Path) -> dict:
    texto = (skill / "SKILL.md").read_text(encoding="utf-8")
    assert texto.startswith("---\n"), f"{skill.name}: falta o cabeçalho"
    cabecalho = texto[4 : texto.index("\n---\n", 4)]
    return dict(linha.split(": ", 1) for linha in cabecalho.splitlines() if ": " in linha)


def _corpo(skill: Path) -> str:
    texto = (skill / "SKILL.md").read_text(encoding="utf-8")
    return texto[texto.index("\n---\n", 4) + 5 :]


def test_ha_as_quatro_skills():
    assert [skill.name for skill in SKILLS] == [
        "confirmar-a-cozinha",
        "fechar-prato-e-preco",
        "pesquisar-receitas",
        "roteiro-da-consultoria",
    ]


@pytest.mark.parametrize("skill", SKILLS, ids=lambda s: s.name)
def test_cabecalho_segue_as_regras_de_plugin_do_hermes(skill):
    """As mesmas regras que o Hermes aplica ao carregar: nome igual à pasta e descrição de até 1024 caracteres."""
    cabecalho = _frontmatter(skill)
    assert cabecalho["name"] == skill.name
    assert re.fullmatch(r"(?!.*--)[a-z0-9]+(?:-[a-z0-9]+)*", skill.name) and len(skill.name) <= 64
    assert 1 <= len(cabecalho["description"]) <= 1024
    assert set(cabecalho) <= {"name", "description", "license", "compatibility"}


@pytest.mark.parametrize("skill", SKILLS, ids=lambda s: s.name)
def test_skills_citadas_existem(skill):
    existentes = {pasta.name for pasta in SKILLS}
    for citada in re.findall(r"`cozinha:([a-z0-9-]+)`", _corpo(skill)):
        assert citada in existentes, f"{skill.name} cita a skill inexistente cozinha:{citada}"


@pytest.mark.parametrize("skill", SKILLS, ids=lambda s: s.name)
def test_ferramentas_e_campos_citados_existem_no_codigo(skill):
    """Todo identificador entre crases com sublinhado precisa existir no código do plugin ou ser do Hermes."""
    fonte = "\n".join(arquivo.read_text(encoding="utf-8") for arquivo in [PLUGIN / "server.py", *sorted((PLUGIN / "cozinha").glob("*.py"))])
    citados = set(re.findall(r"`([a-z]+(?:_[a-z]+)+)`", _corpo(skill)))
    assert citados, f"{skill.name} não cita nenhuma ferramenta"
    for nome in citados - DO_HERMES:
        assert re.search(rf"\b{nome}\b", fonte), f"{skill.name} cita `{nome}`, que não existe no plugin"


def test_o_roteiro_cobre_todas_as_etapas_de_um_prato():
    roteiro = _corpo(PLUGIN / "skills" / "roteiro-da-consultoria")
    etapas = [
        servico.FALTA_CONFIRMAR_A_COZINHA,
        servico.INVIAVEL,
        servico.FALTA_A_OPINIAO,
        servico.FALTA_INGREDIENTE,
        servico.PRONTA_PARA_ACEITAR,
        servico.ACEITA_SEM_PRECO,
        servico.PRECO_ABAIXO_DO_MINIMO,
        servico.NO_CARDAPIO,
    ]
    for etapa in etapas:
        assert f"`{etapa}`" in roteiro, f"o roteiro não explica a etapa {etapa}"


def test_a_skill_carregada_automaticamente_existe():
    configuracao = (RAIZ / "config.yaml").read_text(encoding="utf-8")
    carregadas = re.findall(r'auto_load: \["cozinha:([a-z0-9-]+)"\]', configuracao)
    assert carregadas == ["roteiro-da-consultoria"]
    assert (PLUGIN / "skills" / carregadas[0] / "SKILL.md").is_file()
