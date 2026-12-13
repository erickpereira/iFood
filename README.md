# Sabor da Maria: consultora de cardápio e precificação

Agente de IA construído sobre o [Hermes Agent](https://github.com/NousResearch/hermes-agent) (Nous Research) para acompanhar a Dona Maria da despensa ao cardápio de lançamento do seu delivery: quais pratos ela consegue produzir, o que falta comprar e quanto cobrar para ter lucro depois da taxa da plataforma. O enunciado completo está em [desafio-senior-ai-engineer.md](desafio-senior-ai-engineer.md).

Este repositório é uma **distribuição de agente do Hermes**: depois de instalar o Hermes, um único comando instala o agente como um perfil isolado.

## Estado atual

| Parte | Situação |
|---|---|
| Hermes Agent v1.0.2 instalado com versão fixada | Feito e conferido |
| Repositório no formato de distribuição, instalável como perfil | Feito e conferido |
| Persona inicial (`SOUL.md`) e modelo configurado (`config.yaml`) | Feito |
| Conversa com o modelo | Ainda não exercitada: depende da chave de API (passo 4) |
| Ferramentas de cálculo (despensa, CMV, preço), skills e avaliações | Ainda não implementadas |

## Manual de instalação

### Ambiente em que foi instalado e testado

| Item | Valor |
|---|---|
| Sistema | Ubuntu 26.04.1 LTS, x86_64, shell bash |
| Já existia na máquina | git 2.53.0 e curl |
| Uso de `sudo` | Nenhum |
| Espaço em disco usado | 2,7 GB em `~/.hermes` |
| Tempo de instalação | Cerca de 10 minutos |

Pré-requisitos: `git`, `curl`, acesso à internet e cerca de 3 GB livres. O instalador traz por conta própria, para dentro de `~/.hermes`, o `uv`, o Python 3.14, o Node.js, o ripgrep e o ffmpeg; nada disso precisa estar instalado antes.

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
Distribution: sabor-da-maria v0.1.0
  Consultora de cardápio e precificação do delivery Sabor da Maria
  Requires: Hermes >=1.0.2
  ...
  Env vars:
    • ANTHROPIC_API_KEY (required, needs setting) — Chave de API da Anthropic ...

✓ Installed 'sabor-da-maria' v0.1.0
  Profile path: /home/<usuario>/.hermes/profiles/sabor-da-maria
```

O comando cria o perfil em `~/.hermes/profiles/sabor-da-maria/` e, por causa de `--alias`, o atalho `sabor-da-maria` em `~/.local/bin`, equivalente a `hermes -p sabor-da-maria`. O perfil padrão do Hermes (`~/.hermes`) não é alterado.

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
- atualizar ou remover o perfil não afeta o `.env` do repositório.

Para usar outro provedor ou modelo, rode `sabor-da-maria model`, que abre o seletor do Hermes.

### 5. Conferir o agente

```bash
hermes profile list
sabor-da-maria config get model.default     # claude-opus-5-5
sabor-da-maria doctor
```

O `hermes profile list` deve mostrar o perfil `sabor-da-maria` com a distribuição `sabor-da-maria@0.1.0`.

No `doctor`, a seção `Configuration Files` indica o que falta:

- `.env file missing`: o link do passo 4 ainda não foi criado;
- `No API key found` ou `model.provider 'anthropic' is set but no API key is configured`: o `.env` está ligado, mas `ANTHROPIC_API_KEY` está vazia.

Para conversar com o agente:

```bash
sabor-da-maria chat
```

### Atualizar o agente depois de mudar o repositório

O perfil é uma cópia dos arquivos do repositório. Depois de editar `SOUL.md`, `config.yaml` ou qualquer outro arquivo da distribuição, aplique de novo:

```bash
hermes profile update sabor-da-maria --force-config --yes
```

O comando relê o repositório a partir do caminho usado na instalação. Sem `--force-config` o `config.yaml` do perfil é preservado e as mudanças feitas nele no repositório não chegam. Memórias, sessões e o `.env` nunca são tocados.

### Desinstalar

Remover só o agente (perfil e atalho):

```bash
hermes profile delete sabor-da-maria --yes
```

O comando apaga só o link para o `.env`; o arquivo do repositório, com a chave, continua lá.

Remover o Hermes inteiro: existe o comando `hermes uninstall`, que não foi executado neste ambiente. O que a instalação criou, para remoção manual, é `~/.hermes/`, `~/.local/bin/hermes` e os blocos `# Hermes Agent command` no `~/.bashrc` e no `~/.bash_profile`.

## Estrutura do repositório

| Arquivo | Papel |
|---|---|
| `distribution.yaml` | Manifesto da distribuição: nome, versão, variáveis exigidas e a lista do que é copiado para o perfil |
| `SOUL.md` | Persona da consultora: quem é a Dona Maria e como conduzir a conversa |
| `config.yaml` | Configuração do agente; contém só o que difere do padrão do Hermes |
| `.env.example` | Modelo das variáveis de ambiente; copiado para `.env`, que é local e ignorado pelo Git |
| `despensa_dona_maria.xlsx` | Dados de entrada: abas `Despensa` e `Precos` |
| `desafio-senior-ai-engineer.md` | Enunciado do desafio |

## Decisões desta etapa

- **Versão fixada por commit.** O instalador do Hermes segue a última versão estável. Fixar o commit da `v1.0.2` garante que quem reproduzir daqui a uma semana rode o mesmo código em que o agente foi desenvolvido.
- **Distribuição instalada como perfil, em vez de editar `~/.hermes`.** É o mecanismo do próprio Hermes para entregar um agente completo em um repositório Git. A configuração fica versionada, a instalação é um comando e o perfil padrão de quem instala permanece intacto.
- **Lista explícita em `distribution_owned`.** Sem ela, o Hermes copia a raiz inteira do repositório para o perfil, incluindo README, planilha e testes. A lista restringe a cópia ao que o agente realmente usa.
- **`config.yaml` mínimo.** O arquivo padrão do Hermes tem cerca de 2.500 linhas. Manter só as chaves alteradas deixa visível o que este agente muda; o restante é herdado, o que foi conferido lendo `terminal.backend` no perfil instalado.
- **Sem navegador, controle de computador e serviço de mensagens.** O agente não precisa deles, e deixá-los de fora reduz o tempo de instalação e a superfície exposta.
- **`.env` na pasta do repositório, fora do Git, com `.env.example` versionado.** É o arranjo que qualquer pessoa reconhece ao clonar um projeto. Como o Hermes só lê o `.env` da pasta do perfil, o perfil aponta para o arquivo do repositório por um link simbólico, em vez de manter uma segunda cópia da chave. Foi conferido que o Hermes lê e grava através do link e que atualizar ou remover o perfil não toca no arquivo. O `.gitignore` bloqueia `.env` e `auth.json`, e o instalador de distribuições do Hermes também se recusa a copiar esses arquivos.
- **Só a chave do `.env`, sem login emprestado (`auth.adopt_external_logins: false`).** Com o padrão do Hermes, o `doctor` deste perfil dava o provedor Anthropic como configurado mesmo com a chave vazia, porque encontrava o login do Claude Code da máquina. Desligar a opção torna o comportamento igual em qualquer máquina e evita que o agente interfira no login de outro programa.
