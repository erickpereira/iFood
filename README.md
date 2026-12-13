# Sabor da Maria: consultora de cardápio e precificação

Agente de IA construído sobre o [Hermes Agent](https://github.com/NousResearch/hermes-agent) (Nous Research) para acompanhar a Dona Maria da despensa ao cardápio de lançamento do seu delivery: quais pratos ela consegue produzir, o que falta comprar e quanto cobrar para ter lucro depois da taxa da plataforma. O enunciado completo está em [desafio-senior-ai-engineer.md](desafio-senior-ai-engineer.md).

Este repositório é uma **distribuição de agente do Hermes**: depois de instalar o Hermes, um único comando instala o agente como um perfil isolado.

## Estado atual

| Parte | Situação |
|---|---|
| Hermes Agent v1.0.2 instalado com versão fixada | Feito e conferido |
| Repositório no formato de distribuição, instalável como perfil | Feito e conferido |
| Persona inicial (`SOUL.md`) e modelo configurado (`config.yaml`) | Feito |
| Ferramentas de cálculo (plugin `cozinha`): despensa, conversão de medidas, compras e orçamento, CMV e preço | Feito, com 150 testes automatizados |
| Conversa com o modelo usando as ferramentas | Conferida com o `claude-opus-5-5` em perguntas avulsas (ver [Como usar](#como-usar)) |
| Perfil da cozinha (utensílios, técnicas, restrições), viabilidade e aceitação do prato | Ainda não implementados |
| Pesquisa de receitas na web | Ferramenta habilitada, ainda não exercitada |
| Skills e avaliações de conversa | Ainda não implementadas |

## Manual de instalação

### Ambiente em que foi instalado e testado

| Item | Valor |
|---|---|
| Sistema | Ubuntu 26.04.1 LTS, x86_64, shell bash |
| Já existia na máquina | git 2.53.0 e curl |
| Uso de `sudo` | Nenhum |
| Espaço em disco usado | 2,7 GB em `~/.hermes` |
| Tempo de instalação | Cerca de 10 minutos |

Pré-requisitos: `git`, `curl`, acesso à internet e cerca de 3 GB livres. O instalador traz por conta própria, para dentro de `~/.hermes`, o `uv`, o Python 3.14, o Node.js, o ripgrep e o ffmpeg; nada disso precisa estar instalado antes. O servidor de cálculo deste agente também roda com esse `uv` do Hermes, então não há ambiente Python para preparar.

Em instalações mínimas de Debian ou Ubuntu, confira antes se a biblioteca `libatomic` existe, porque o Node.js do Hermes depende dela e o instalador só consegue instalá-la com `sudo`:

```bash
ldconfig -p | grep libatomic.so.1 || sudo apt-get install -y libatomic1
```

### 1. Instalar o Hermes Agent v1.0.2

Baixe o instalador oficial, leia se quiser e execute com a versão fixada:

```bash
curl -fsSL -o /tmp/hermes-install.sh https://hermes-agent.nousresearch.com/install.sh
less /tmp/hermes-install.sh        # opcional: conferir antes de executar

bash /tmp/hermes-install.sh \
  --non-interactive \
  --skip-browser \
  --skip-computer-use \
  --no-gateway-service \
  --commit 750c82d8c6ea29fe0d431cd71d4baef86692eb64
```

| Opção | Por que foi usada |
|---|---|
| `--commit 750c82d8…` | Fixa o código no commit da tag `v1.0.2`. Sem ela, o instalador pega a última versão estável do dia, que pode ser outra. |
| `--non-interactive` | Pula o assistente de configuração. A configuração deste agente vem do repositório (passo 3). |
| `--skip-browser` | Não instala o Chromium. O agente pesquisa na web sem precisar de navegador. |
| `--skip-computer-use` | Não instala o controle de mouse e teclado, que o agente não usa. |
| `--no-gateway-service` | Não instala o serviço em segundo plano das integrações de mensagens (Telegram, WhatsApp etc.). |

O que a instalação altera na máquina:

- cria `~/.hermes/` (código em `~/.hermes/hermes-agent`, ferramentas e configuração padrão);
- cria o comando `~/.local/bin/hermes`;
- acrescenta um bloco comentado como `# Hermes Agent command`, que põe `~/.local/bin` no `PATH`, aos arquivos de inicialização do bash que ainda não faziam isso (nesta máquina, `~/.bashrc` e `~/.bash_profile`).

Se `~/.local/bin` ainda não estava no seu `PATH`, abra um terminal novo ou rode `source ~/.bashrc`.

**Se a máquina tem o Claude Code ou o Codex CLI instalados**, desligue o empréstimo de login logo após instalar:

```bash
hermes config set auth.adopt_external_logins false
```

Por padrão, quando o Hermes não tem credencial própria, ele pega emprestado e renova o login desses programas. O arquivo de configuração do próprio Hermes avisa que os tokens de renovação são de uso único e que dois programas no mesmo login podem deslogar um ao outro. O agente deste repositório já vem com essa opção desligada; o comando acima cobre o perfil padrão do Hermes.

### 2. Conferir a instalação

```bash
hermes --version
```

Primeiras linhas da saída esperada (o diretório muda conforme o usuário):

```text
Hermes Agent v1.0.2 (2026.9.24) · stable · local 750c82d8c6ea
Install directory: /home/<usuario>/.hermes/hermes-agent
Install method: git
Python: 3.14.9
```

O trecho `local 750c82d8c6ea` confirma o commit fixado.

```bash
hermes doctor
```

Avisos esperados nesta etapa, todos inofensivos:

- `No API key found`: a chave entra no passo 4;
- `Chromium not installed`: consequência de `--skip-browser`;
- `python-telegram-bot` e `discord.py` não instalados: integrações opcionais que o agente não usa;
- provedores de autenticação "not logged in": só importam para quem usa esses provedores.

### 3. Instalar o agente deste repositório

Na raiz do repositório clonado:

```bash
hermes profile install "$PWD" --alias -y
```

Saída esperada:

```text
Distribution: sabor-da-maria v0.2.0
  Consultora de cardápio e precificação do delivery Sabor da Maria
  Requires: Hermes >=1.0.2
  ...
  Env vars:
    • ANTHROPIC_API_KEY (required, needs setting) — Chave de API da Anthropic ...

✓ Installed 'sabor-da-maria' v0.2.0
  Profile path: /home/<usuario>/.hermes/profiles/sabor-da-maria
```

O comando cria o perfil em `~/.hermes/profiles/sabor-da-maria/`, copia para ele a persona, a configuração e o plugin de cálculo e, por causa de `--alias`, cria o atalho `sabor-da-maria` em `~/.local/bin`, equivalente a `hermes -p sabor-da-maria`. O perfil padrão do Hermes (`~/.hermes`) não é alterado.

### 4. Configurar a chave de API

O modelo padrão é o `claude-opus-5-5`, pelo provedor `anthropic`. A chave é criada no Console da Anthropic (platform.claude.com), que é uma conta separada da conta do claude.ai. Uma assinatura Pro do claude.ai não serve de credencial: a documentação do Hermes informa que o login por conta só funciona no plano Max com créditos de uso extra.

A chave fica em um arquivo `.env` na raiz do repositório, criado a partir do `.env.example` versionado. O Git ignora o `.env`, então a chave nunca é commitada.

```bash
cp .env.example .env
chmod 600 .env
```

Edite o `.env` e preencha `ANTHROPIC_API_KEY=`. Depois, ainda na raiz do repositório, aponte o perfil para esse arquivo:

```bash
ln -sfn "$PWD/.env" ~/.hermes/profiles/sabor-da-maria/.env
```

O link é necessário porque o Hermes só lê o `.env` da pasta do perfil. Com ele existe um único arquivo de segredos, o do repositório: o Hermes lê dali e, quando grava (por exemplo com `sabor-da-maria config set`), grava ali também.

Observações:

- a mensagem do instalador no passo 3 sugere copiar o `.env.EXAMPLE` do perfil; ignore, o link acima substitui esse passo;
- se a pasta do repositório for movida ou renomeada, refaça o comando `ln`;
- atualizar o perfil não afeta o link; remover o perfil apaga só o link, e reinstalar exige refazer o comando `ln`.

Para usar outro provedor ou modelo, rode `sabor-da-maria model`, que abre o seletor do Hermes.

### 5. Conferir o agente

```bash
hermes profile list
sabor-da-maria config get model.default     # claude-opus-5-5
sabor-da-maria plugins list | grep cozinha  # cozinha │ enabled │ 0.2.0
sabor-da-maria doctor
```

O `hermes profile list` deve mostrar o perfil `sabor-da-maria` com a distribuição `sabor-da-maria@0.2.0`.

No `doctor`, a seção `Configuration Files` indica o que falta:

- `.env file missing`: o link do passo 4 ainda não foi criado;
- `No API key found` ou `model.provider 'anthropic' is set but no API key is configured`: o `.env` está ligado, mas `ANTHROPIC_API_KEY` está vazia.

O comando `sabor-da-maria mcp list` responde `No MCP servers configured`, e isso é esperado: ele só mostra servidores declarados no `config.yaml`, e o servidor de cálculo vem do plugin.

### Atualizar o agente depois de mudar o repositório

O perfil é uma cópia dos arquivos do repositório. Depois de editar `SOUL.md`, `config.yaml` ou o plugin, aplique de novo:

```bash
hermes profile update sabor-da-maria --force-config --yes
hermes gateway stop
```

O primeiro comando relê o repositório a partir do caminho usado na instalação. Sem `--force-config` o `config.yaml` do perfil é preservado e as mudanças feitas nele no repositório não chegam. Memórias, sessões e o `.env` nunca são tocados.

O segundo encerra o processo de apoio que o Hermes mantém entre conversas (ele é iniciado com a opção `--idle-exit`, e a conversa seguinte o inicia de novo). Esse processo guarda o servidor de cálculo em execução; sem pará-lo, a conversa seguinte continuaria usando o código anterior.

### Desinstalar

Remover só o agente (perfil e atalho):

```bash
hermes gateway stop
hermes profile delete sabor-da-maria --yes
```

O segundo comando apaga só o link para o `.env`; o arquivo do repositório, com a chave, continua lá. O `gateway stop` vem antes porque, em uma remoção feita com o processo de apoio em execução, o Hermes avisou `session/routing identity settlement is still pending`; nas remoções feitas sem ele, o aviso não apareceu.

Remover o Hermes inteiro: existe o comando `hermes uninstall`, que não foi executado neste ambiente. O que a instalação criou, para remoção manual, é `~/.hermes/`, `~/.local/bin/hermes` e os blocos `# Hermes Agent command` no `~/.bashrc` e no `~/.bash_profile`.

## Como usar

Inicie a conversa a partir da pasta onde está a planilha (a raiz do repositório), ou informe à consultora o caminho completo do arquivo:

```bash
sabor-da-maria chat
```

Para uma pergunta avulsa, sem abrir a conversa interativa:

```bash
sabor-da-maria -z "Carregue a minha planilha da despensa e me diga quantos ingredientes eu tenho, quanto paguei no total e se ficou alguma pendência."
```

Resposta obtida com o `claude-opus-5-5` (os números vêm da ferramenta `carregar_despensa`):

```text
Ingredientes na despensa: 37
Total que a senhora pagou: R$ 663,39
Orçamento para compras extras: R$ 80,00

Ficou uma pendência só: a Cobertura de chocolate aparece na planilha como "un" (unidade),
sem o peso nem o volume. [...] quanto tem em cada embalagem da cobertura de chocolate?
```

Em outra conversa, pedindo o custo e o preço de um arroz doce com a receita ditada (1 xícara de arroz, 1 litro de leite, 1 xícara de açúcar, 1 colher de chá de canela, sal a gosto, 6 porções), a consultora registrou a receita, calculou o CMV e propôs preços. Todos os valores da resposta coincidem com os das ferramentas: R$ 6,74 no total, R$ 1,12 por porção, preço mínimo de R$ 1,25 e cenários de R$ 2,00, R$ 2,50 e R$ 4,00.

Custo medido nessas duas perguntas: US$ 0,06 e US$ 0,09, com 3 e 5 chamadas ao modelo e 65% e 85% dos tokens de entrada servidos do cache.

## Ferramentas de cálculo (plugin `cozinha`)

O plugin em [plugins/cozinha](plugins/cozinha) é um servidor MCP em Python. Toda conta que aparece na conversa é feita por ele; o modelo conduz a conversa e repassa os resultados.

| Ferramenta | O que faz |
|---|---|
| `carregar_despensa` | Lê o `.xlsx`, cruza as abas `Despensa` e `Precos` e deriva o custo unitário de cada ingrediente |
| `consultar_despensa` | Lista ingredientes, estoque, custo unitário, saldo do orçamento, compras e receitas registradas |
| `definir_embalagem` | Registra o conteúdo de uma embalagem que a planilha traz só como `un` |
| `definir_conversao` | Registra quanto pesa uma medida segundo a Dona Maria ("minha xícara de farinha pesa 130 g") |
| `definir_orcamento` | Altera o orçamento para complementos, quando ela decide investir outro valor |
| `registrar_compra` | Registra uma compra complementar e a debita do orçamento; recusa o que não cabe no saldo |
| `remover_compra` | Desfaz uma compra e devolve o valor ao orçamento |
| `registrar_receita` | Registra uma receita candidata e a confronta com o estoque: o que tem, o que falta comprar, o que falta esclarecer |
| `analisar_receita` | Refaz essa comparação depois de uma compra ou de um esclarecimento |
| `calcular_cmv` | Calcula o CMV total e por porção, com a conta de cada ingrediente por extenso |
| `cenarios_de_preco` | Propõe o preço mínimo e um cenário de preço por margem, com a conta passo a passo |
| `avaliar_preco` | Confere um preço qualquer, por exemplo um que a Dona Maria sugeriu |

### Como a conta é feita

- **Custo unitário** = preço total pago ÷ quantidade comprada, com as duas abas cruzadas pelo nome do ingrediente. As unidades da planilha (`kg`, `L`, `un`, `un 500g`, `balde 2kg`, `un 500ml`) são reduzidas a gramas, mililitros ou unidades.
- **CMV do prato** = soma de quantidade usada × custo unitário de cada ingrediente, incluindo as compras complementares. O CMV por porção é o total dividido pelo rendimento.
- **Preço mínimo** = CMV ÷ 0,90, arredondado para o centavo de cima. A plataforma fica com 10% do preço de venda.
- **Lucro** = 0,90·P − CMV.
- **Margem** é sempre lucro ÷ preço de venda. Para atingir uma margem `m`, P = CMV ÷ (0,90 − m). Os cenários padrão usam 30%, 45% e 60%, e o preço proposto é arredondado para cima em passos de R$ 0,50.

O lucro calculado desconta apenas ingredientes e taxa. Embalagem, gás e trabalho ficam de fora, e toda resposta de preço leva esse aviso.

### Medidas aproximadas

Receitas vêm em xícaras, colheres e dentes de alho; o estoque está em quilos e litros. A conversão usa uma tabela de equivalências usuais de cozinha ([conversoes.py](plugins/cozinha/cozinha/conversoes.py)): 1 xícara de farinha de trigo ≈ 120 g, 1 dente de alho ≈ 5 g, 1 cebola ≈ 150 g. Esses valores são aproximações, e o plugin os trata como tal:

- toda conversão feita pela tabela sai marcada como aproximada e informa o fator usado, para a consultora dizer à Dona Maria qual suposição fez;
- a Dona Maria pode corrigir qualquer fator com `definir_conversao`, e a correção passa a valer no lugar da tabela;
- quando não existe equivalência conhecida, a ferramenta não estima: devolve a pergunta a ser feita.

Sobre o dente de alho, que varia de tamanho: o padrão de 5 g é mantido e declarado. Com o alho a R$ 20,00/kg, um dente de 5 g custa R$ 0,10 e um de 8 g custa R$ 0,16, uma diferença de R$ 0,06 por dente. O erro é pequeno diante do custo de um prato, então não vale interromper a conversa para pesar alho, mas a suposição fica visível e pode ser trocada em uma frase.

## Testes

```bash
uv run --no-project --with-requirements requirements-dev.txt pytest
```

Requer o `uv` no `PATH`. Quem só tem o do Hermes pode usar `~/.hermes/tools/uv-*/uv` no lugar de `uv`. O `--no-project` evita criar um `.venv` na raiz. Isso importa porque, pelo código do Hermes, o instalador de distribuições recusa uma pasta de origem que contenha links simbólicos, e todo `.venv` contém.

São 150 testes, que rodam em cerca de 3 segundos e cobrem:

- números: `Decimal` sem ruído de ponto flutuante, arredondamento de centavos e formatação em reais;
- unidades da planilha e medidas de receita, incluindo as que devem ser recusadas;
- conversões aproximadas, correções da Dona Maria e os casos em que a conversão deve falhar com uma pergunta;
- leitura da planilha: os 37 ingredientes, o total de R$ 663,39, custos unitários conferidos à mão e planilhas com defeito (aba ou coluna faltando, unidade estranha, preço ausente);
- receitas e CMV: valores conferidos à mão, estoque insuficiente, ingrediente ambíguo, compras complementares;
- orçamento: limite exato, custo médio, desfazer compra;
- preço: para todo CMV de R$ 0,01 a R$ 60,00, o preço mínimo cobre o custo e um centavo a menos não cobre;
- persistência do estado entre sessões;
- o protocolo MCP de verdade, com o cliente em processo do SDK: nomes, descrições e esquemas das 12 ferramentas, e o fluxo da planilha ao preço.

Para confirmar que a suíte pega erro, seis regras foram alteradas de propósito em uma cópia do código (taxa da plataforma, modo de arredondamento, teto do preço mínimo, uma equivalência, a base do custo unitário e o limite do orçamento). Cinco foram pegas de imediato; a sexta revelou um caso de teste que não distinguia os dois modos de arredondamento, que foi corrigido. Hoje as seis fazem testes falhar.

Verificação de estilo:

```bash
uv run --no-project --with ruff ruff check plugins tests
```

## Estrutura do repositório

| Caminho | Papel |
|---|---|
| `distribution.yaml` | Manifesto da distribuição: nome, versão, variáveis exigidas e a lista do que é copiado para o perfil |
| `SOUL.md` | Persona da consultora: quem é a Dona Maria e como conduzir a conversa |
| `config.yaml` | Configuração do agente; contém só o que difere do padrão do Hermes |
| `plugins/cozinha/plugin.json`, `mcp.json` | Manifestos do plugin e do servidor MCP que ele declara |
| `plugins/cozinha/server.py` | Ponto de entrada MCP: só traduz chamadas para o pacote `cozinha` |
| `plugins/cozinha/cozinha/` | Regra de negócio: `unidades`, `conversoes`, `despensa`, `receitas`, `precificacao`, `estado`, `servico` |
| `tests/` | Testes do pacote e do servidor |
| `.hermes.md` | Contexto que a consultora recebe quando é iniciada nesta pasta (onde está a planilha) |
| `.env.example` | Modelo das variáveis de ambiente; copiado para `.env`, que é local e ignorado pelo Git |
| `pytest.ini`, `ruff.toml`, `requirements-dev.txt` | Configuração e dependências de desenvolvimento |
| `despensa_dona_maria.xlsx` | Dados de entrada: abas `Despensa` e `Precos` |
| `desafio-senior-ai-engineer.md` | Enunciado do desafio |

## Decisões de arquitetura

### Instalação e entrega

- **Versão fixada por commit.** O instalador do Hermes segue a última versão estável. Fixar o commit da `v1.0.2` garante que quem reproduzir daqui a uma semana rode o mesmo código em que o agente foi desenvolvido.
- **Distribuição instalada como perfil, em vez de editar `~/.hermes`.** É o mecanismo do próprio Hermes para entregar um agente completo em um repositório Git. A configuração fica versionada, a instalação é um comando e o perfil padrão de quem instala permanece intacto.
- **Lista explícita em `distribution_owned`.** Sem ela, o Hermes copia a raiz inteira do repositório para o perfil, incluindo README, planilha e testes. A lista restringe a cópia ao que o agente realmente usa.
- **`config.yaml` mínimo.** O arquivo padrão do Hermes tem cerca de 2.500 linhas. Manter só as chaves alteradas deixa visível o que este agente muda; o restante é herdado, o que foi conferido lendo `terminal.backend` no perfil instalado.
- **Sem navegador, controle de computador e serviço de mensagens.** O agente não precisa deles, e deixá-los de fora reduz o tempo de instalação e a superfície exposta.
- **`.env` na pasta do repositório, fora do Git, com `.env.example` versionado.** É o arranjo que qualquer pessoa reconhece ao clonar um projeto. Como o Hermes só lê o `.env` da pasta do perfil, o perfil aponta para o arquivo do repositório por um link simbólico, em vez de manter uma segunda cópia da chave. Foi conferido que o Hermes lê e grava através do link e que atualizar ou remover o perfil não toca no arquivo. O `.gitignore` bloqueia `.env` e `auth.json`, e o instalador de distribuições do Hermes também se recusa a copiar esses arquivos.
- **Só a chave do `.env`, sem login emprestado (`auth.adopt_external_logins: false`).** Com o padrão do Hermes, o `doctor` deste perfil dava o provedor Anthropic como configurado mesmo com a chave vazia, porque encontrava o login do Claude Code da máquina. Desligar a opção torna o comportamento igual em qualquer máquina e evita que o agente interfira no login de outro programa.

### Ferramentas e cálculo

- **Conta em código, nunca no modelo.** Custo unitário, conversão, CMV e preço são calculados em Python com `Decimal`, e cada ferramenta devolve o valor já formatado e a conta por extenso ("185 g × R$ 4,98/kg = R$ 0,92"). O modelo repassa; não soma nem arredonda. Isso torna a matemática exata e testável, e a explicação didática deixa de depender de o modelo acertar a aritmética.
- **Servidor MCP próprio, em vez de scripts chamados pelo terminal.** As ferramentas têm esquema tipado, validado pelo protocolo antes de chegar ao código, e podem ser testadas sem o agente. Também é o que permite tirar o terminal do agente (ver menor privilégio, abaixo).
- **Plugin portátil, em vez de `mcp_servers` no `config.yaml`.** A primeira versão declarava o servidor no `config.yaml` com o caminho `${HERMES_HOME}/...`, e passava no `hermes mcp test`. Na conversa real falhava: as conversas passam por um processo de apoio que atende vários perfis, e nele `HERMES_HOME` aponta para a raiz do Hermes, não para o perfil. Como plugin, o Hermes entrega ao servidor `${PLUGIN_ROOT}` e `${PLUGIN_DATA}`, que valem em qualquer modo e não dependem de onde o perfil foi instalado. O plugin também é o lugar natural para as skills, que virão junto das ferramentas que elas ensinam a usar.
- **Menor privilégio (`platform_toolsets`).** A consultora fica com pesquisa na web, perguntas, memória, skills, lista de tarefas e o plugin. Não tem terminal, leitura ou escrita de arquivos, execução de código, navegador nem subagentes. A planilha é lida por `carregar_despensa`, não por acesso livre ao disco. Além da segurança, os esquemas das ferramentas nativas enviados ao modelo a cada chamada caíram de 35 KB para 13 KB.
- **Erros que dizem o que fazer.** Um erro de domínio volta como resposta com `mensagem` e `como_resolver`, quase sempre uma pergunta a fazer à Dona Maria ou uma ferramenta a chamar. Nenhuma ferramenta preenche lacuna por conta própria: sem preço, sem conversão ou sem tamanho de embalagem, o CMV não fecha e a pendência é listada.
- **Orçamento debita a embalagem inteira; o CMV usa só a fração gasta.** Comprar 400 g de creme de leite por R$ 7,00 tira R$ 7,00 do orçamento, mas uma receita que usa 200 g carrega R$ 3,50 no CMV. Comprar mais de um ingrediente que já existe gera custo médio ponderado.
- **Medidas aproximadas declaradas e corrigíveis.** Detalhado em [Medidas aproximadas](#medidas-aproximadas).
- **Preço mínimo arredondado para cima.** CMV ÷ 0,90 raramente dá centavos exatos; arredondar para baixo produziria um "mínimo" que dá prejuízo de fração de centavo. Os cenários também sobem para o próximo múltiplo de R$ 0,50, de modo que a margem real nunca fica abaixo da margem alvo.

### Estado, contexto e modelo

- **Estado estruturado em arquivo, fora da janela de contexto.** Despensa normalizada, compras, orçamento, receitas e correções de medida ficam em um JSON na pasta de dados do plugin, gravado de forma atômica. A conversa pode ser retomada em outra sessão, e o modelo só recebe os números que pedir. A memória nativa do Hermes, limitada a poucos milhares de caracteres, fica para preferências da Dona Maria.
- **Carregar a mesma planilha duas vezes não altera nada.** No teste com o modelo real, a consultora recarregou a planilha ao abrir uma sessão nova. Como recarregar descartava as compras, a ferramenta passou a reconhecer o arquivo pelo conteúdo (SHA-256) e só substituir a despensa quando ele muda. A proteção fica no código, não em uma instrução ao modelo.
- **`.hermes.md` para o contexto da pasta.** O Hermes injeta no prompt um arquivo de regras do diretório onde é iniciado e aceita vários nomes, entre eles `CLAUDE.md`. Sem um `.hermes.md`, as instruções escritas para o Claude Code neste repositório entravam no prompt da consultora. O `.hermes.md` tem prioridade e traz só o que ela precisa saber da pasta: onde está a planilha. As regras de negócio não ficam nele, porque dependem do diretório de trabalho; ficam na persona e, depois, nas skills.
- **Modelo `claude-opus-5-5`, configurável.** A conversa exige chamadas de ferramenta encadeadas e explicação cuidadosa em português. O provedor e o modelo são trocados sem mexer no repositório, com `sabor-da-maria model`. O custo medido está em [Como usar](#como-usar).
