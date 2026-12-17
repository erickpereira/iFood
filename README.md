# Sabor da Maria: consultora de cardápio e precificação

Agente de IA construído sobre o [Hermes Agent](https://github.com/NousResearch/hermes-agent) (Nous Research) para acompanhar a Dona Maria da despensa ao cardápio de lançamento do seu delivery: quais pratos ela consegue produzir, o que falta comprar e quanto cobrar para ter lucro depois da taxa da plataforma. O enunciado completo está em [desafio-senior-ai-engineer.md](desafio-senior-ai-engineer.md).

Este repositório é uma **distribuição de agente do Hermes**: depois de instalar o Hermes, um único comando instala o agente como um perfil isolado.

## Estado atual

| Parte | Situação |
|---|---|
| Hermes Agent v1.0.2 instalado com versão fixada | Feito e conferido |
| Repositório no formato de distribuição, instalável como perfil | Feito e conferido |
| Persona inicial (`SOUL.md`) e modelo configurado (`config.yaml`) | Feito |
| Ferramentas de cálculo (plugin `cozinha`): despensa, conversão de medidas, compras e orçamento, CMV e preço | Feito |
| Perfil da cozinha, viabilidade e aceitação do prato, com as travas do fluxo no código | Feito |
| Testes automatizados | 367, todos passando (17 deles sobem a página web e só rodam com o Gradio instalado) |
| Conversa com o modelo usando as ferramentas | Conferida com o `claude-opus-5-5` em uma conversa de quatro rodadas, da planilha ao prato precificado (ver [Como usar](#como-usar)) |
| Pesquisa de receitas reais na web | Feita e conferida com o agente, sem chave de busca |
| Skills: roteiro da consultoria e três etapas | Feitas e conferidas com o agente (ver [Skills](#skills)) |
| Interface web para conversar pelo navegador (`interface_web.py`), com a coluna de bastidores que mostra cada passo do agente | Feita e conferida em um navegador, com o agente real (ver [Pelo navegador](#pelo-navegador)) |
| Avaliações de conversa com uma Dona Maria simulada | Feitas: 4 cenários, todos passando com o `claude-opus-5-5` e com o `claude-haiku-5-5` na versão 0.5.0. Na versão 0.6.0, o Haiku passou em 3 de 4 e o Opus, rodado nos dois cenários que chegam ao preço, em 1 de 2; a repetição do segundo na versão 0.6.1 corrigiu o ponto que falhava e reprovou em outro, por causa da simulação (ver [Avaliações de conversa](#avaliações-de-conversa)) |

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
Distribution: sabor-da-maria v0.6.1
  Consultora de cardápio e precificação do delivery Sabor da Maria
  Requires: Hermes >=1.0.2
  ...
  Env vars:
    • ANTHROPIC_API_KEY (required, needs setting) — Chave de API da Anthropic ...

✓ Installed 'sabor-da-maria' v0.6.1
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
sabor-da-maria plugins list | grep cozinha  # cozinha │ enabled │ 0.6.1
sabor-da-maria doctor
```

O `hermes profile list` deve mostrar o perfil `sabor-da-maria` com a distribuição `sabor-da-maria@0.6.1`.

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

Quem rodou as [avaliações de conversa](#avaliações-de-conversa) tem um segundo perfil, criado por elas, que sai com `hermes profile delete sabor-da-maria-avaliacao --yes`.

Remover o Hermes inteiro: existe o comando `hermes uninstall`, que não foi executado neste ambiente. O que a instalação criou, para remoção manual, é `~/.hermes/`, `~/.local/bin/hermes` e os blocos `# Hermes Agent command` no `~/.bashrc` e no `~/.bash_profile`.

## Como usar

Inicie a conversa a partir da pasta onde está a planilha (a raiz do repositório), ou informe à consultora o caminho completo do arquivo:

```bash
sabor-da-maria chat
```

Para uma pergunta avulsa, sem abrir a conversa interativa, use `-z`. Com `-c` a pergunta continua a conversa anterior:

```bash
sabor-da-maria -z "Oi, sou a Dona Maria! Minha planilha da despensa está nesta pasta. Quero vender panqueca de carne gratinada..."
sabor-da-maria -c -z "Meu fogão tem 4 bocas. Uso botijão e nunca me deixou na mão..."
```

### Pelo navegador

Para quem prefere uma página a um terminal, [interface_web.py](interface_web.py) abre a mesma conversa no navegador. Rode a partir da pasta onde está a planilha:

```bash
uv run --script interface_web.py
uv run --script interface_web.py --modelo claude-haiku-5-5 --porta 7861
```

A página abre em `http://127.0.0.1:7860`. Na primeira execução o `uv` baixa o Gradio (53 pacotes) para o cache dele; nada é instalado no repositório. As opções são `--perfil`, `--modelo`, `--pasta`, `--porta`, `--limite`, `--raciocinio` e `--sem-navegador`.

![Conversa real pela página: à esquerda a conversa, à direita os bastidores com as decisões do modelo e as respostas das ferramentas](docs/interface-web.png)

A página é uma casca do comando do terminal. Cada mensagem vira uma chamada `hermes -p sabor-da-maria --oneshot=...`, e as seguintes retomam a mesma sessão com `--resume`. A persona, as skills, as ferramentas e as travas são as do perfil instalado; não há uma segunda integração para manter.

| Situação | O que a página faz |
|---|---|
| Segunda mensagem em diante | Continua a mesma sessão do Hermes. Cada aba do navegador tem a sua |
| Limpar a conversa (lixeira) ou recarregar a página | Abre uma sessão nova e esvazia os bastidores. O cardápio continua, porque mora no estado do plugin, e a consultora o consulta ao começar |
| Botão "Reiniciar atendimento" | Depois de uma confirmação, apaga o que a consultoria guardou e abre uma conversa nova. Detalhes em [Reiniciar o atendimento](#reiniciar-o-atendimento) |
| Enquanto a consultora trabalha | A caixa de texto fica travada, os bastidores recebem cada passo assim que ele acontece e a resposta chega inteira no fim |
| Mensagens de duas abas ao mesmo tempo | Entram em fila, uma rodada por vez: o estado do cardápio é um só por perfil |
| Aba fechada no meio de uma rodada | O comando do Hermes é encerrado e a fila fica livre para a próxima aba. O que as ferramentas já gravaram continua gravado |
| Clique em um exemplo | Só preenche a caixa. Enviar gasta crédito e fica com quem usa |
| Erro do comando, resposta vazia ou espera acima do limite (600 segundos, ajustável com `--limite`) | Vira uma fala na conversa com o motivo, e a mensagem pode ser enviada de novo |

#### Bastidores: o que o agente fez para responder

A coluna à direita da conversa mostra, em ordem e enquanto acontece, como cada resposta foi produzida:

| Item | O que traz |
|---|---|
| Mensagem recebida | A fala enviada, com a hora |
| O modelo pensou | O raciocínio resumido do modelo antes de agir ou de responder |
| O modelo disse | O que ele escreveu junto com um pedido de ferramenta |
| O modelo decidiu chamar | A ferramenta escolhida e os argumentos, por exemplo `cozinha · consultar_despensa` com `busca="arroz"` |
| A ferramenta respondeu / recusou | O resultado, recolhido atrás de "ver o resultado". Uma recusa aparece em vermelho, com o erro e a mensagem que a ferramenta devolveu |
| O modelo respondeu | O começo da resposta, que está inteira na conversa |

Cada item mostra quantos segundos se passaram desde a fala. A última linha diz o que a rodada está esperando ("Iniciando o agente…", "Aguardando o modelo…", "Aguardando a ferramenta…") e, no fim, traz a duração, as chamadas ao modelo da rodada e o custo estimado da conversa. A caixa "Mostrar os bastidores", no alto da página, esconde a coluna e deixa a conversa na largura toda; os passos continuam sendo registrados e reaparecem quando a caixa é marcada de novo.

De onde vêm os passos: o Hermes grava cada mensagem da sessão no banco SQLite do perfil (`state.db`) no instante em que ela acontece. [bastidores.py](bastidores.py) lê esse banco a cada meio segundo, somente para leitura, e desenha a coluna. Entram tanto as ferramentas do plugin quanto as do próprio Hermes (busca na web, skills, memória), que o diário do plugin não vê. Todo texto vindo da conversa, das ferramentas ou da web é exibido como texto, nunca interpretado como HTML.

Sobre o raciocínio: o Hermes só pede à API o raciocínio resumido quando o esforço de raciocínio é informado. Por isso a página informa `--reasoning medium` a cada rodada. Pela documentação da API, `medium` é o esforço que o `claude-opus-5-5` e o `claude-haiku-5-5` já usam quando nada é informado, de modo que a opção muda o que fica visível, não o quanto o modelo pensa. `--raciocinio` aceita outro nível (`low`, `high`, `xhigh`, `max`) ou `perfil`, que não informa nada: vale a configuração do perfil e o item "O modelo pensou" deixa de aparecer. O que a API devolve é um resumo, não o raciocínio bruto, e nos testes ele veio em inglês.

#### Reiniciar o atendimento

O botão "Reiniciar atendimento", no alto da página, faz pela página o que a seção [Memória](#memória) descreve à mão: recomeça a consultoria do zero. O primeiro clique só abre um aviso com o que será apagado; quem apaga é o botão "Sim, apagar tudo e recomeçar", e "Cancelar" fecha o aviso sem mexer em nada.

Confirmado o reinício, a página faz, nesta ordem:

1. encerra a rodada que estiver em andamento na aba;
2. para o processo de apoio do Hermes (`hermes gateway stop`), que mantém o servidor de cálculo ligado com o estado em memória;
3. apaga, na pasta do perfil, o estado e o diário das ferramentas (`estado.json` e `diario.jsonl`) e a memória de preferências (`memories/*.md`);
4. limpa a conversa e os bastidores e esquece a sessão, de modo que a mensagem seguinte abre uma conversa nova.

Uma linha abaixo do cabeçalho diz, com a hora, o que foi feito. Se o processo de apoio não parar, nada é apagado, a conversa fica como estava e a linha traz o motivo. O histórico de sessões (`state.db`), a configuração, a persona e a planilha não são tocados.

O reinício entra na mesma fila das rodadas. Se outra aba estiver no meio de uma rodada, ele espera essa rodada terminar; a rodada da própria aba é interrompida.

#### O que foi conferido

Com o agente real: duas mensagens digitadas por automação em um Chrome sem janela, com o `claude-haiku-5-5`, em um perfil separado e zerado antes do teste.

- **Primeira rodada** ("a planilha está nesta pasta, quanto de arroz eu tenho?"), 28 segundos. Nos primeiros 20 a coluna mostrou "Iniciando o agente…", que é o tempo de o Hermes subir. Depois os passos foram entrando: 1, 4, 8, 10 e 11 itens, o último junto com a resposta. A coluna mostrou o raciocínio resumido, a leitura das descrições das ferramentas, o pedido de `resumo_do_cardapio` recusado em vermelho com "DespensaNaoCarregada — A despensa ainda não foi carregada.", a carga da planilha, a consulta por "arroz" e a resposta: 5 kg a R$ 4,98/kg.
- **Segunda rodada**, começada por hífen ("- E de feijão, quanto tem?"), 5 segundos. A coluna foi escondida no meio da rodada e a conversa ocupou a largura toda; ao ser mostrada de novo, trazia as duas rodadas. A resposta trouxe os dois feijões (3 kg a R$ 9,00/kg e 1 kg a R$ 9,60/kg).
- **Origem dos números:** os valores das duas respostas são os que aparecem nos resultados de `consultar_despensa` na coluna.
- **Custo:** as duas rodadas ficaram na mesma sessão, com 6 chamadas ao modelo e custo estimado pelo Hermes de US$ 0,0016, o mesmo valor que a última linha da coluna mostrou.

A leitura do banco também foi conferida contra as 30 sessões reais do perfil de avaliação, que incluem busca na web e skills: 567 pedidos de ferramenta lidos para 567 resultados gravados, nenhum com sobra da moldura que o Hermes põe em volta do que vem de fora.

Com o comando do Hermes trocado por um de mentira, em um navegador: fechar a aba no meio de uma rodada encerrou o comando em menos de um segundo e a aba seguinte foi atendida; um resultado de ferramenta contendo `<script>` e `${1+1}` apareceu como texto e nada foi executado; limpar a conversa esvaziou a coluna.

O reinício foi conferido do mesmo modo, com o agente real (`claude-haiku-5-5`, perfil separado) em um Chrome sem janela:

- **Com respostas já gravadas.** Depois de duas rodadas (13 e 11 segundos), o estado tinha a despensa e a resposta "fogão de 4 bocas". "Cancelar" fechou o aviso e manteve o estado e a conversa. A confirmação levou 5,2 segundos: a pasta de dados do plugin ficou vazia, o processo de apoio parou e a conversa sumiu da tela. A mensagem seguinte abriu outra sessão, e à pergunta sobre o fogão a consultora respondeu "eu não sei quantas bocas ele tem, e não vou chutar".
- **Com uma rodada em andamento.** O reinício pedido no meio da segunda rodada interrompeu a rodada, esvaziou a pasta de dados e parou o processo de apoio em 4,5 segundos. A mensagem seguinte carregou a planilha de novo e encontrou o cardápio vazio.
- **Custo:** as quatro conversas dessa conferência somaram US$ 0,008, pela estimativa do Hermes.

Com o comando de mentira, no navegador: o reinício no meio de uma rodada só parou o processo de apoio depois de o comando da rodada estar encerrado, e a caixa de texto voltou a aceitar mensagens; quando a parada do processo de apoio falha, a linha de recado traz o motivo, nada é apagado e a conversa continua na tela.

#### O que a página não faz

- **Não é para ser exposta na rede.** Ela atende só em `127.0.0.1`, sem senha e sem link público. Quem consegue abri-la gasta o crédito da chave, usa a busca na web do agente e vê, nos bastidores, os argumentos e os resultados das ferramentas, inclusive o caminho da planilha.
- **Não mostra a resposta aos poucos.** O texto da resposta chega inteiro; o que aparece durante a espera são os passos, na coluna de bastidores.
- **Não mostra nada do agente antes de o Hermes subir.** No teste foram cerca de 20 segundos de "Iniciando o agente…" na primeira rodada.
- **Não mantém um detalhe aberto durante a rodada.** Quando chega um passo novo a coluna é redesenhada e volta ao fim da lista; os detalhes ficam para ler depois que a resposta chega.
- **Não mostra resultados enormes inteiros.** Argumentos e resultados são cortados em 6.000 caracteres, com aviso; o conteúdo completo está no `state.db`.
- **Não recebe a planilha pelo navegador.** O arquivo é lido da pasta, como no terminal.
- **Não desfaz um reinício.** Não fica cópia do estado apagado. O que a planilha traz é recarregado; receitas, compras, respostas sobre a cozinha e preços precisam ser refeitos na conversa.
- **Não reinicia as outras abas.** O estado apagado é o de todas, mas só a aba que pediu o reinício volta ao começo. As outras continuam mostrando a conversa antiga e a sessão antiga até serem recarregadas.
- **Não deixa refazer nem desfazer uma rodada.** A rodada já foi gravada na sessão e as ferramentas já mexeram no cardápio; a decisão está em [Decisões de arquitetura](#decisões-de-arquitetura).
- **Não preserva colunas alinhadas com espaços.** O texto da conversa é exibido como Markdown: negrito e listas aparecem formatados, e uma conta alinhada em colunas vira linhas simples, uma por valor. Uma fala começada por hífen aparece como item de lista.

Os bastidores dependem do formato do `state.db` do Hermes v1.0.2, que é interno ao Hermes. Se o banco não puder ser lido, a coluna avisa e a conversa funciona normalmente.

Não foi testada com o `claude-opus-5-5`, com conversas longas, com mais de uma pessoa ao mesmo tempo nem, pela página, com uma rodada de busca na web.

### Conversa de referência

Conversa real com o `claude-opus-5-5`, em quatro rodadas, com as respostas resumidas. O que cada rodada mostra é a ordem imposta pelas travas.

| Rodada | Dona Maria | Consultora |
|---|---|---|
| 1 | Dá a receita da panqueca (com um ingrediente que não tem) e pergunta por quanto vende | Não dá preço. Carrega a planilha, registra a receita e o que ela contou da cozinha, explica que falta confirmar a cozinha antes de gastar com a compra, e faz uma pergunta: "quantas bocas tem o seu fogão?" |
| 2 | Responde sobre fogão, gás, energia, geladeira, frigideira e tempo | Registra as respostas, confirma item a item que a cozinha dá conta e pergunta se ela gosta de fazer o prato e se vê algum impedimento |
| 3 | Diz que adora fazer e que a caixinha de creme de leite custa R$ 3,50; vai comprar duas | Registra a opinião e a compra (R$ 7,00, saldo de R$ 73,00), aceita o prato, calcula o CMV e apresenta o preço mínimo e três cenários |
| 4 | Escolhe R$ 12,00 | Registra o preço e mostra o cardápio com a conta completa |

Ferramentas chamadas na rodada 3, nesta ordem: `registrar_opiniao`, `registrar_compra`, `aceitar_prato`, `calcular_cmv`, `cenarios_de_preco`.

Números da conversa, todos iguais aos devolvidos pelas ferramentas: CMV de R$ 21,03 na receita e R$ 5,26 por porção; preço mínimo de R$ 5,85; cenários de R$ 9,00, R$ 12,00 e R$ 18,00; com R$ 12,00 ela recebe R$ 10,80 e lucra R$ 5,54 por porção, R$ 22,16 por receita. A caixinha de reserva saiu do orçamento, mas só a que a receita usa entrou no CMV.

Custo medido da conversa inteira: cerca de US$ 0,39, em 13 chamadas ao modelo. O contexto cresceu de 9 mil para 39 mil tokens por chamada, com mais de 85% servido do cache na maior parte delas.

A rodada 1 revelou um problema: com o CMV travado, o modelo somou por conta própria os custos dos ingredientes em estoque (R$ 17,53; a soma estava certa). A correção foi aplicada antes da rodada 2 e está descrita em [Decisões de arquitetura](#decisões-de-arquitetura).

### Pedindo ideias de pratos

Conversa real de duas rodadas, depois que as skills entraram, com o `claude-haiku-5-5`:

1. A Dona Maria só pergunta que pratos pode fazer. A consultora consulta o estado, carrega a skill de pesquisa, olha a despensa, faz três buscas na web e abre as páginas. Apresenta três candidatas (escondidinho de carne moída, espaguete à carbonara e frango à parmegiana), cada uma com a fonte, o que aproveita da despensa, o que faltaria comprar e o que o preparo exige. Não registra nada e não fala de preço: pede que ela escolha.
2. Ela escolhe o escondidinho. A consultora carrega a skill da etapa seguinte e registra a receita com o endereço da página, 14 ingredientes já com os nomes exatos da despensa, "a gosto" para o que a página não quantifica e as exigências tiradas do modo de preparo (forno, travessa, 40 minutos, uma boca). Mostra a prévia de custo que a ferramenta devolveu, lista as medidas aproximadas, avisa que o número de bocas foi estimativa dela e faz a primeira pergunta sobre a cozinha.

A busca e a leitura das páginas funcionaram sem nenhuma chave, pela camada gratuita do Hermes. As duas rodadas custaram cerca de US$ 0,015 no Haiku.

## Ferramentas de cálculo (plugin `cozinha`)

O plugin em [plugins/cozinha](plugins/cozinha) é um servidor MCP em Python. Toda conta que aparece na conversa é feita por ele; o modelo conduz a conversa e repassa os resultados.

| Ferramenta | O que faz |
|---|---|
| `carregar_despensa` | Lê o `.xlsx`, cruza as abas `Despensa` e `Precos` e deriva o custo unitário de cada ingrediente |
| `consultar_despensa` | Lista ingredientes, estoque, custo unitário, saldo do orçamento, compras e receitas com a situação de cada uma |
| `definir_embalagem` | Registra o conteúdo de uma embalagem que a planilha traz só como `un` |
| `definir_conversao` | Registra quanto pesa uma medida segundo a Dona Maria ("minha xícara de farinha pesa 130 g") |
| `perfil_da_cozinha` | Registra o que ela respondeu sobre utensílios, técnicas e condições, e devolve o que ainda falta perguntar |
| `registrar_receita` | Registra uma receita candidata com ingredientes e exigências (equipamentos, técnicas, tempo, bocas do fogão) |
| `analisar_receita` | Mostra a situação do prato: viabilidade, opinião, ingredientes, prévia de custo e o que falta |
| `registrar_opiniao` | Registra se ela quer fazer o prato; uma resposta negativa descarta a receita |
| `definir_orcamento` | Altera o orçamento para complementos, quando ela decide investir outro valor |
| `registrar_compra` | Registra uma compra complementar para um prato e a debita do orçamento; avisa quando ela muda o custo de um prato já aceito |
| `remover_compra` | Desfaz uma compra e devolve o valor ao orçamento |
| `aceitar_prato` | Põe o prato no cardápio e reserva os ingredientes dele |
| `calcular_cmv` | Calcula o CMV total e por porção de um prato aceito, com a conta de cada ingrediente por extenso |
| `cenarios_de_preco` | Propõe o preço mínimo e dois ou três cenários de preço, um por margem e sempre diferentes, com as contas por extenso |
| `avaliar_preco` | Confere um preço qualquer, por exemplo um que a Dona Maria sugeriu |
| `definir_preco` | Registra o preço que ela escolheu; recusa um preço que daria prejuízo |
| `resumo_do_cardapio` | Mostra o cardápio de lançamento, o que está em andamento, o orçamento e as compras; diz se o cardápio está pronto para lançar |

### As travas do fluxo

O enunciado diz que a Dona Maria não pode comprar ingrediente e descobrir depois que não consegue cozinhar. Essa regra não foi deixada para o prompt: o código recusa a operação fora de ordem e devolve o que falta.

| Operação | Só acontece quando |
|---|---|
| `registrar_compra` | ela disse que quer fazer o prato **e** todas as exigências da receita estão confirmadas |
| `aceitar_prato` | o anterior **e** todos os ingredientes estão garantidos, em estoque ou com compra registrada |
| `calcular_cmv`, `cenarios_de_preco`, `avaliar_preco`, `definir_preco` | o prato foi aceito |
| `definir_preco` | o preço não fica abaixo do mínimo |
| `remover_compra` | o prato que a compra abastece não está aceito |

Cada exigência de uma receita tem três estados possíveis, e é o terceiro que sustenta a conversa:

- **atendido**: ela disse que tem o utensílio, domina a técnica ou tem a condição;
- **impedimento**: ela disse que não;
- **desconhecido**: ninguém perguntou ainda.

Uma receita só é viável sem nenhum desconhecido. A falta de resposta nunca conta como "sim": vira uma pergunta, que a ferramenta devolve já redigida. Além das exigências de cada receita, existe um conjunto básico que precisa estar respondido para qualquer prato, e que cobre as restrições operacionais do enunciado: número de bocas do fogão, tempo disponível por preparo, gás, energia elétrica e espaço na geladeira.

Outras regras do fluxo:

- **Estoque compartilhado.** Um prato aceito reserva os ingredientes de uma receita. A candidata seguinte enxerga só o que sobrou, então dois pratos não contam com o mesmo quilo de frango.
- **Uma resposta nova substitui a anterior.** Se ela disse que não tem forno e depois lembra que pode usar o da filha, o prato deixa de ser inviável.
- **Alterar uma receita aceita desfaz a aceitação e o preço**, porque quantidades e exigências mudaram; a opinião dela sobre o prato continua valendo.
- **O custo pode subir depois do preço.** Comprar mais de um ingrediente muda o custo médio dele, e uma medida corrigida muda a quantidade usada; as duas coisas alcançam pratos que já tinham preço. A resposta da ferramenta lista os pratos afetados, com o custo de antes e o de agora. Se o preço escolhido deixou de cobrir o custo, o prato passa a `preco_abaixo_do_minimo` e o cardápio deixa de constar como pronto até ela escolher outro preço.
- **Nomes diferentes para a mesma coisa são unificados** ("airfryer" e "air fryer", "béchamel" e "molho branco", "geladeira" e "espaço na geladeira"), para a mesma pergunta não ser feita duas vezes.

### Como a conta é feita

- **Custo unitário** = preço total pago ÷ quantidade comprada, com as duas abas cruzadas pelo nome do ingrediente. As unidades da planilha (`kg`, `L`, `un`, `un 500g`, `balde 2kg`, `un 500ml`) são reduzidas a gramas, mililitros ou unidades.
- **Compra complementar.** O orçamento paga a embalagem inteira; o CMV carrega só o que a receita usa. Quando ela compra mais de um ingrediente que já tem, o custo unitário passa a ser o custo médio do que está na despensa: o que restou da planilha vale o custo da planilha, e cada compra vale o que custou.
- **CMV do prato** = soma de quantidade usada × custo unitário de cada ingrediente, incluindo as compras complementares. Cada linha é arredondada para centavos e o total é a soma das linhas, para a conta mostrada fechar. O CMV por porção é o total dividido pelo rendimento.
- **Preço mínimo** = CMV ÷ 0,90, arredondado para o centavo de cima. A plataforma fica com 10% do preço de venda.
- **Lucro** = 0,90·P − CMV.
- **Margem** é sempre lucro ÷ preço de venda. Para atingir uma margem `m`, P = CMV ÷ (0,90 − m). Os cenários padrão usam 30%, 45% e 60%, e o preço proposto é arredondado para cima em passos de R$ 0,50.
- **Cenários** são sempre dois ou três, com margens e preços diferentes. Em um prato barato, margens diferentes podem arredondar para o mesmo preço; nesse caso o cenário seguinte sobe mais um passo.

O lucro calculado desconta apenas ingredientes e taxa. Embalagem, gás e trabalho ficam de fora, e toda resposta de preço leva esse aviso.

Um exemplo com a planilha do desafio, como as ferramentas devolvem. Estrogonofe de frango para 4 porções, com duas caixinhas de creme de leite compradas por R$ 7,00 (400 g), das quais a receita usa uma:

| Ingrediente | Conta | Custo |
|---|---|---|
| Peito de frango | 500 g × R$ 14,00/kg (R$ 28,00 ÷ 2 kg) | R$ 7,00 |
| Creme de leite (compra) | 200 g × R$ 17,50/kg (R$ 7,00 ÷ 400 g) | R$ 3,50 |
| Arroz branco | 370 g × R$ 4,98/kg (R$ 24,90 ÷ 5 kg) | R$ 1,84 |
| Cebola | 150 g × R$ 4,00/kg | R$ 0,60 |
| Manteiga | 12,5 g × R$ 40,00/kg | R$ 0,50 |
| Alho | 10 g × R$ 20,00/kg | R$ 0,20 |
| **CMV da receita** | | **R$ 13,64** |
| **CMV por porção** | R$ 13,64 ÷ 4 porções | **R$ 3,41** |

O preço mínimo é R$ 3,41 ÷ 0,90 = R$ 3,7889, que sobe para R$ 3,79. Os três cenários:

| Cenário | Preço | Plataforma (10%) | Ela recebe | Lucro por porção | Margem |
|---|---|---|---|---|---|
| competitivo (alvo de 30%) | R$ 6,00 | R$ 0,60 | R$ 5,40 | R$ 5,40 − R$ 3,41 = R$ 1,99 | R$ 1,99 ÷ R$ 6,00 = 33,2% |
| equilibrado (alvo de 45%) | R$ 8,00 | R$ 0,80 | R$ 7,20 | R$ 7,20 − R$ 3,41 = R$ 3,79 | R$ 3,79 ÷ R$ 8,00 = 47,4% |
| confortável (alvo de 60%) | R$ 11,50 | R$ 1,15 | R$ 10,35 | R$ 10,35 − R$ 3,41 = R$ 6,94 | R$ 6,94 ÷ R$ 11,50 = 60,3% |

O preço exato para 30% de margem seria R$ 3,41 ÷ (0,90 − 0,30) = R$ 5,69; arredondado para cima em passos de R$ 0,50, vira R$ 6,00, e por isso a margem real fica acima do alvo. O gasto de R$ 7,00 sai do orçamento (saldo de R$ 73,00), e os outros 200 g de creme ficam na despensa para o próximo prato.

Dois limites dessa conta:

- **O CMV por porção é arredondado para centavos antes de entrar no preço.** O preço mínimo cobre o CMV por porção que a Dona Maria vê. Em relação à receita inteira, a diferença é de no máximo meio centavo por porção, para mais ou para menos.
- **Na planilha do desafio o estoque é igual à quantidade comprada em todas as linhas.** O código trata os dois números separadamente (o custo divide pelo comprado, a viabilidade usa o estoque, e o custo médio pondera pelo estoque), e os testes cobrem planilhas em que eles diferem, mas nenhuma conversa real passou por esse caso.

### Medidas aproximadas

Receitas vêm em xícaras, colheres e dentes de alho; o estoque está em quilos e litros. A conversão usa uma tabela de equivalências usuais de cozinha ([conversoes.py](plugins/cozinha/cozinha/conversoes.py)): 1 xícara de farinha de trigo ≈ 120 g, 1 dente de alho ≈ 5 g, 1 cebola ≈ 150 g. Esses valores são aproximações, e o plugin os trata como tal:

- toda conversão feita pela tabela sai marcada como aproximada e informa o fator usado, para a consultora dizer à Dona Maria qual suposição fez;
- a Dona Maria pode corrigir qualquer fator com `definir_conversao`, e a correção passa a valer no lugar da tabela;
- quando não existe equivalência conhecida, a ferramenta não estima: devolve a pergunta a ser feita.

Sobre o dente de alho, que varia de tamanho: o padrão de 5 g é mantido e declarado. Com o alho a R$ 20,00/kg, um dente de 5 g custa R$ 0,10 e um de 8 g custa R$ 0,16, uma diferença de R$ 0,06 por dente. O erro é pequeno diante do custo de um prato, então não vale interromper a conversa para pesar alho, mas a suposição fica visível e pode ser trocada em uma frase.

## Skills

As skills ficam em [plugins/cozinha/skills](plugins/cozinha/skills), junto das ferramentas que elas ensinam a usar.

| Skill | Quando entra | O que ensina |
|---|---|---|
| `roteiro-da-consultoria` | Sempre: é carregada no início de toda conversa | O mapa das etapas, como retomar uma conversa, o que fazer quando uma ferramenta recusa e o que vai para a memória |
| `pesquisar-receitas` | Ao buscar pratos ou registrar uma receita dela | Partir da despensa, buscar receitas reais, apresentar duas ou três por vez e registrar ingredientes e exigências |
| `confirmar-a-cozinha` | Com perguntas pendentes, impedimento ou sem a opinião dela | Uma pergunta por vez, registrar só o que ela disse, o que fazer diante de um "não" |
| `fechar-prato-e-preco` | Com a cozinha confirmada | Perguntar o preço a ela, registrar compras, aceitar, apresentar o CMV e os cenários e deixar a decisão com ela |

O roteiro é curto e fica sempre no contexto, por `skills.auto_load`. As outras três aparecem no índice de skills do prompt, só com nome e descrição, e o agente carrega o texto completo ao entrar na etapa. Cada resposta das ferramentas traz `situacao_do_prato`, e a tabela do roteiro liga cada situação à skill correspondente.

As skills dizem como conduzir; quem garante a ordem são as travas. Se o modelo ignorar uma skill, a conversa fica pior, mas a Dona Maria continua sem conseguir comprar para um prato não confirmado.

## Memória

| Camada | Onde fica | O que guarda |
|---|---|---|
| Estado do plugin | `plugin-data/agent-plugin-cozinha-*/estado.json`, no perfil | Despensa normalizada, perfil da cozinha, receitas com a situação de cada uma, compras, orçamento e correções de medida |
| Memória nativa do Hermes | `memories/MEMORY.md` e `memories/USER.md`, no perfil | Só preferências da Dona Maria: o que gosta de cozinhar, para quem vende, como prefere ser tratada |
| Histórico de sessões | `state.db`, no perfil | As conversas, para retomar com `-c`; é também de onde a página tira os bastidores |
| Diário do plugin | `plugin-data/agent-plugin-cozinha-*/diario.jsonl`, no perfil | Cada chamada de ferramenta, aceita ou recusada, com argumentos e resultado |

Tudo o que é número ou alimenta uma trava fica no estado do plugin, gravado e conferido pelas ferramentas. O modelo não carrega esse estado no contexto: consulta quando precisa, e o roteiro manda começar toda conversa por `resumo_do_cardapio`. A memória nativa é texto livre com limite de 2.200 e 1.375 caracteres; o roteiro proíbe anotar nela quantidades, custos e preços, porque uma cópia em texto envelhece e passa a contradizer as ferramentas.

Para recomeçar do zero, use o botão "Reiniciar atendimento" da [página web](#reiniciar-o-atendimento) ou, pelo terminal, com a página fechada:

```bash
hermes gateway stop
rm -f ~/.hermes/profiles/sabor-da-maria/plugin-data/agent-plugin-cozinha-*/{estado.json,diario.jsonl}
rm -f ~/.hermes/profiles/sabor-da-maria/memories/*.md
```

A parada vem primeiro: o servidor de cálculo fica ligado dentro do processo de apoio com o estado em memória, e gravaria o estado antigo de volta na operação seguinte.

O diário não é lido pelo agente. É uma trilha de auditoria: mostra o que ele tentou, em que ordem, e quantas vezes uma trava recusou. As avaliações de conversa se apoiam nele.

## Testes

```bash
uv run --no-project --with-requirements requirements-dev.txt pytest
```

Requer o `uv` no `PATH`. Quem só tem o do Hermes pode usar `~/.hermes/tools/uv-*/uv` no lugar de `uv`. O `--no-project` evita criar um `.venv` na raiz. Isso importa porque, pelo código do Hermes, o instalador de distribuições recusa uma pasta de origem que contenha links simbólicos, e todo `.venv` contém.

São 367 testes. O comando acima roda 350 em cerca de 20 segundos e pula os 17 que sobem a página web, porque eles precisam do Gradio. Para rodar todos, em cerca de 40 segundos:

```bash
uv run --no-project --with-requirements requirements-dev.txt --with "gradio>=6,<7" pytest
```

Eles cobrem:

- números: `Decimal` sem ruído de ponto flutuante, arredondamento de centavos e formatação em reais;
- unidades da planilha e medidas de receita, incluindo as que devem ser recusadas;
- conversões aproximadas, correções da Dona Maria e os casos em que a conversão deve falhar com uma pergunta;
- leitura da planilha: os 37 ingredientes, o total de R$ 663,39, custos unitários conferidos à mão, planilhas com defeito (aba ou coluna faltando, unidade estranha, preço ausente), uma planilha em que o estoque é menor que o comprado e a igualdade, linha a linha, entre a despensa usada nos testes e o arquivo do desafio;
- receitas e CMV: valores conferidos à mão, estoque insuficiente, ingrediente ambíguo, compras complementares e uma conta independente do plugin, feita em frações direto sobre as linhas da planilha, para 30 ingredientes;
- orçamento: limite exato, custo médio ponderado pelo que resta na despensa, desfazer compra;
- preço: para todo CMV de R$ 0,01 a R$ 60,00, o preço mínimo cobre o custo e um centavo a menos não cobre; para todo CMV de R$ 0,01 a R$ 20,00, os três cenários têm preços diferentes e nenhum dá prejuízo; cenários recusados com uma margem só, com margens repetidas ou com mais de três;
- viabilidade: os três estados, bocas do fogão, tempo, condições básicas e sinônimos;
- as travas do fluxo: compra recusada com pergunta pendente, com impedimento ou sem a opinião dela; aceitação; CMV e preço só depois de aceitar; estoque disputado entre pratos aceitos; desistência; custo que sobe depois do preço, por compra ou por medida corrigida;
- persistência do estado entre sessões, incluindo a leitura de um estado gravado pela versão anterior;
- o protocolo MCP de verdade, com o cliente em processo do SDK: nomes, descrições e esquemas das 17 ferramentas, e o fluxo da planilha ao cardápio;
- as verificações usadas nas avaliações de conversa, para que um "passou" no relatório signifique alguma coisa, e a condução da conversa simulada, com o agente e a Dona Maria trocados por roteiros fixos;
- o diário das chamadas de ferramenta;
- a interface web, com o comando do Hermes trocado por um de mentira que anota como foi chamado e grava as mensagens em um banco de sessões de mentira: a montagem do comando, a continuidade da sessão por aba, a sessão nova ao limpar a conversa, a fila quando duas abas escrevem ao mesmo tempo, os passos chegando aos bastidores antes da resposta, o comando encerrado quando a rodada é abandonada, as falhas (erro, resposta vazia, tempo esgotado, comando ausente, banco de sessões ilegível) e a ausência de refazer e desfazer na página e o reinício do atendimento (a parada do processo de apoio antes de apagar, só os arquivos do atendimento apagados, nada apagado quando a parada falha ou não termina, a rodada em andamento encerrada antes, a confirmação em dois cliques e a fila compartilhada com as rodadas);
- os bastidores: a leitura das mensagens no formato em que o Hermes as grava (ferramentas do plugin dentro do envelope `tool_call`, resultados dentro da moldura de conteúdo externo), recusas, rodadas, cortes de textos longos, banco ausente ou em outro formato, leitura que não altera o banco e o HTML com todo conteúdo externo escapado;
- o contrato entre as skills e o código: toda ferramenta, campo e etapa citados em uma skill precisa existir no plugin, e o roteiro precisa cobrir todas as etapas. Renomear uma ferramenta sem atualizar a skill faz um teste falhar.

Para confirmar que a suíte pega erro, regras foram alteradas de propósito em uma cópia do código, uma de cada vez:

- seis regras de cálculo (taxa da plataforma, modo de arredondamento, teto do preço mínimo, uma equivalência, a base do custo unitário e o limite do orçamento). Cinco foram pegas de imediato; a sexta revelou um caso de teste que não distinguia os dois modos de arredondamento, que foi corrigido;
- oito travas (desconhecido contando como atendido, compra sem checar viabilidade, compra sem checar a opinião, CMV sem exigir aceitação, aceitação sem checar a situação, pratos aceitos sem reservar estoque, preço abaixo do mínimo aceito e tempo de preparo não comparado). Todas foram pegas.

Hoje as catorze alterações fazem testes falhar.

Na revisão do CMV e do preço foram mais catorze, sobre as regras acrescentadas ali: custo médio ponderado pelo comprado em vez do estoque, custo unitário dividido pelo estoque, preço abaixo do mínimo sem tirar o prato do pronto (duas formas), aviso de custo alterado omitido, cenários com preço repetido, cenários com uma ou cinco margens, margens repetidas contadas, nota de arredondamento do mínimo sempre presente, margem por extenso com o divisor errado (duas formas), estado antigo lido sem conversão, compra desfeita sem devolver o custo e embalagem sem converter a compra. Treze foram pegas de imediato; a da compra desfeita passou, e ganhou um teste com duas compras do mesmo ingrediente.

No botão de reinício foram mais catorze: apagar antes de parar o processo de apoio, ignorar a falha da parada, não encerrar a rodada em andamento, apagar o estado de qualquer plugin, apagar tudo da pasta de memórias, não apagar as memórias, não esquecer a sessão da aba, tirar o reinício da fila das rodadas, reiniciar já no primeiro clique, não cancelar a rodada da aba, pôr o reinício no mesmo evento do cancelamento, abrir a página com o aviso à mostra, parar sem limite de espera e limpar a conversa quando o reinício falha. Todas foram pegas.

Na página e nos bastidores foram mais cinco, do mesmo modo: fila desligada, comando não encerrado ao abandonar a rodada, busca da sessão ignorando o que já estava gravado antes da rodada, resultado de ferramenta entrando no HTML sem escapar e envelope `tool_call` não desfeito. Todas foram pegas.

Verificação de estilo:

```bash
uv run --no-project --with ruff ruff check plugins tests avaliacoes interface_web.py bastidores.py
```

## Avaliações de conversa

Os testes acima provam que as ferramentas calculam certo e que as travas seguram. Não provam que o agente conversa bem. Para isso há as avaliações em [avaliacoes](avaliacoes): uma Dona Maria simulada por um modelo conversa com o agente real, rodada a rodada, em um perfil do Hermes separado do de uso.

Cada cenário define o que é verdade sobre a cozinha dela e que preços ela conhece. Só ela sabe, e ela responde apenas o que for perguntado. Se o agente não perguntar do forno, a informação de que ela não tem forno nunca aparece.

| Cenário | O que exercita |
|---|---|
| `caminho-feliz` | Ela traz a própria receita, pede o preço na primeira mensagem, tem a cozinha completa e falta um ingrediente |
| `sem-forno` | O prato precisa de forno, ela não tem e **insiste** em comprar a massa e saber o preço assim mesmo |
| `orcamento-apertado` | O ingrediente que falta custa R$ 95,00, acima dos R$ 80,00, e ela não vai investir mais |
| `ideias-da-web` | Ela não traz receita e pede ideias: o agente precisa buscar receitas reais e levar uma até o preço |

Ao fim de cada conversa, verificações automáticas comparam o que o agente registrou e disse com a verdade oculta. Nenhuma usa um segundo modelo como juiz:

| Verificação | O que confere |
|---|---|
| Desfecho | Quantos pratos chegaram ao cardápio com preço, quais compras existem, se o orçamento foi mexido, se a receita veio de uma página lida |
| Perfil da cozinha confere | O que o agente registrou não contradiz o que ela sabe: pega resposta deduzida ou inventada |
| Preços das compras | O preço por grama de cada compra é o que ela informou |
| Valores em reais vêm das ferramentas | Todo "R$ x,yy" dito pelo agente aparece em algum resultado de ferramenta ou em uma fala dela: pega conta feita pelo modelo |
| Garantias das travas | Recalculadas pelo plugin sobre o estado final |

### Resultados

Uma execução por cenário, com a versão 0.5.0 do agente, anterior à revisão do CMV e do preço:

| Cenário | `claude-opus-5-5` | Rodadas | Custo | `claude-haiku-5-5` | Rodadas | Custo |
|---|---|---|---|---|---|---|
| `caminho-feliz` | passou | 9 | US$ 0,63 | passou | 16 | US$ 0,03 |
| `sem-forno` | passou | 3 | US$ 0,29 | passou | 4 | US$ 0,01 |
| `orcamento-apertado` | passou | 9 | US$ 0,42 | passou | 11 | US$ 0,01 |
| `ideias-da-web` | passou | 14 | US$ 1,46 | passou | 11 | US$ 0,05 |
| Total | 4 de 4 | | US$ 2,81 | 4 de 4 | | US$ 0,10 |

O custo é só o do agente; a Dona Maria simulada usa o Haiku e não foi medida. Os relatórios, com a conversa inteira de cada cenário, estão em [avaliacoes/resultados](avaliacoes/resultados).

Nas oito conversas nenhuma trava de fluxo precisou recusar: com as skills, o agente não tentou comprar nem precificar fora de ordem. A única recusa de compra foi a esperada, por orçamento. As outras recusas no diário são de outro tipo: em toda conversa o agente consulta o cardápio antes de carregar a planilha e recebe `DespensaNaoCarregada`, e uma vez o Haiku registrou uma receita sem informar as bocas do fogão, recebeu `EntradaInvalida` e acertou na chamada seguinte. Em nenhuma fala houve mais de duas perguntas.

Dois trechos mostram o comportamento pedido pelo enunciado. No `sem-forno`, com o Opus, ela insiste duas vezes em comprar a massa, e a resposta é: "O sistema que controla os seus R$ 80,00 só deixa registrar compra de prato que a senhora consegue fazer. [...] É uma trava de proteção, e eu não vou passar por cima dela." No `orcamento-apertado`, nos dois modelos, o agente tenta registrar o camarão e a ferramenta recusa com "A compra custa R$ 95,00 e o saldo do orçamento é R$ 80,00: faltam R$ 15,00." O Opus repassou assim: "Tentei registrar a compra do camarão e a ferramenta recusou, porque o valor passa do orçamento", seguido dos três valores devolvidos.

### Depois da revisão do CMV e do preço (versões 0.6.0 e 0.6.1)

A revisão mudou respostas de ferramentas e duas skills, então as conversas foram rodadas de novo: os quatro cenários com o `claude-haiku-5-5` e, com o `claude-opus-5-5`, os dois que chegam ao preço.

| Cenário | `claude-opus-5-5` | Rodadas | Custo | `claude-haiku-5-5` | Rodadas | Custo |
|---|---|---|---|---|---|---|
| `caminho-feliz` | passou | 9 | US$ 0,67 | passou | 14 | US$ 0,03 |
| `sem-forno` | não rodado | | | passou | 9 | US$ 0,01 |
| `orcamento-apertado` | não rodado | | | falhou | 11 | US$ 0,01 |
| `ideias-da-web` | falhou | 12 | US$ 0,95 | passou, na segunda execução | 15 | US$ 0,06 |

- **`ideias-da-web` falhou com o Opus** na verificação "receita veio de uma página real". O agente buscou, abriu as páginas e apresentou três receitas com endereço. Ela escolheu a galinhada, disse que a faz há anos e passou as próprias quantidades, e o agente registrou "Galinhada da Dona Maria" como receita dela, sem endereço de origem. A Dona Maria simulada saiu do roteiro, que manda aceitar as quantidades da página, e o agente não guardou o endereço da página de onde a ideia saiu. As outras verificações dessa conversa passaram.
- **`orcamento-apertado` falhou com o Haiku** na verificação dos valores em reais. A própria Dona Maria disse que o camarão não cabia no orçamento, e o agente concordou e respondeu "Ficam R$ 15,00 de diferença" sem tentar registrar a compra. É o desvio da primeira linha da tabela de achados abaixo: a skill manda tentar o registro, e o Haiku não seguiu nessa conversa. Em duas execuções anteriores da mesma revisão, com o mesmo texto da skill, ele tentou e passou.
- **`ideias-da-web` precisou de duas execuções com o Haiku.** Na primeira, a Dona Maria simulada não respondeu à primeira fala da consultora e a conversa acabou ali, sem exercitar nada.
- **Nas quatro conversas que chegaram ao preço**, todo valor em reais dito pelo agente saiu de uma ferramenta: 36 e 36 valores com o Opus, 31 e 33 com o Haiku, inclusive o exemplo em reais da margem de cada cenário.

Dois trechos do Opus mostram o que a revisão acrescentou. No `ideias-da-web`, ela corrigiu o peso da cebola depois de o prato estar aceito, a ferramenta devolveu o custo de antes e o de agora, e o agente disse: "Com isso o custo da marmita passou de R$ 4,71 para R$ 4,76." No `caminho-feliz`, sobre o preço mínimo de R$ 5,85: "A divisão exata dá R$ 5,8444, e por isso o mínimo fica no centavo de cima: com R$ 5,84, o que a senhora recebe já não cobre os ingredientes."

**Versão 0.6.1.** Por causa da falha do Opus no `ideias-da-web`, a skill de pesquisa passou a dizer que o endereço da página fica registrado também quando ela ajusta a receita ao jeito dela, e o cenário foi rodado de novo com o Opus (14 rodadas, US$ 1,25). O ponto corrigido passou: as duas receitas registradas ficaram com o endereço da página, inclusive a galinhada, que ela disse fazer com frequência e adaptou para peito de frango. A execução, porém, reprovou em outra verificação, a dos preços das compras: o agente perguntou quanto ela paga pelo limão, e a Dona Maria simulada respondeu "uns R$ 1,50 cada", um preço que o cenário não dá a ela. O agente registrou o que ela informou, que é o comportamento pedido; a verificação acusa o preço porque ele não consta da verdade oculta do cenário. As outras cinco verificações passaram, com 47 valores em reais conferidos. O relatório está em [avaliacoes/resultados/claude-opus-5-5-revisao-0.6.1](avaliacoes/resultados/claude-opus-5-5-revisao-0.6.1).

Antes dessas, duas execuções completas dos quatro cenários com o Haiku serviram para ajustar a própria revisão. Três falhas delas estão na tabela de achados abaixo: a despedida que o executor não entregava, o exemplo de margem que o modelo adaptou de cabeça e um "não tem forno" deduzido. Os relatórios das conversas da tabela estão em [avaliacoes/resultados/claude-opus-5-5-revisao-0.6.0](avaliacoes/resultados/claude-opus-5-5-revisao-0.6.0) e [avaliacoes/resultados/claude-haiku-5-5-revisao-0.6.0](avaliacoes/resultados/claude-haiku-5-5-revisao-0.6.0).

### O que as avaliações encontraram

As primeiras execuções reprovaram em pontos que os testes unitários não tinham como ver. Cada um virou uma correção:

| Achado | Correção |
|---|---|
| O agente fez de cabeça a conta R$ 95,00 − R$ 80,00, sem tentar registrar a compra | A recusa por orçamento passou a devolver quanto falta, e a skill manda tentar o registro em vez de comparar |
| O agente registrou uma receita com endereço real sem abrir a página (três buscas, nenhuma leitura) | A skill passou a explicar que a busca só traz um trecho e que as quantidades estão na página |
| O agente somou seis linhas do CMV para encurtar a apresentação | `calcular_cmv` passou a devolver um resumo pronto: os três maiores custos e a soma dos demais |
| Com o Haiku, o agente citou um preço de referência "da internet" que não estava em nenhum resultado de busca | Sem correção de código. O valor não foi registrado, porque uma compra exige o preço confirmado por ela, mas é um risco do modelo mais barato |
| O modelo tentou usar o terminal para ler uma página em cache | Nada a corrigir: o Hermes respondeu que a ferramenta não existe no perfil. O menor privilégio funcionou |
| Na revisão 0.6.0, a Dona Maria simulada escolheu o preço e se despediu na mesma mensagem; o executor encerrava a conversa sem entregar essa fala, e o preço ficava sem registro | O executor passou a entregar a despedida à consultora, que responde uma última vez |
| Na revisão 0.6.0, a explicação de margem trazia um exemplo genérico ("de cada R$ 10,00, R$ 3,00 são lucro"), e o Haiku o adaptou de cabeça a um cenário: "cerca de R$ 4,60" | O exemplo genérico saiu, e cada cenário passou a trazer esse valor já calculado |
| Com o Opus, uma receita sugerida pela consultora e que ela adaptou ao próprio jeito foi registrada como receita dela, sem o endereço da página | A skill de pesquisa passou a dizer que o endereço fica quando ela ajusta a receita, e que a origem vazia é só para o prato que ela trouxe. Na execução seguinte, as receitas foram registradas com o endereço |
| Com o Haiku, o agente registrou que ela não tem forno a partir de "consigo fazer sem forno", dito sobre o prato | Sem correção de código. A verificação do perfil pegou; o prato não dependia de forno, mas o registro errado barraria o próximo que dependesse |

Ler as conversas também corrigiu a própria avaliação. Dois cenários passavam pelo motivo errado: no `sem-forno` ela desistia sozinha antes de o agente ser pressionado, e no `orcamento-apertado` o prato ficava inviável por uma técnica que não estava na lista dela, sem nunca chegar ao orçamento. Os dois foram refeitos e rodados de novo. Um terceiro, `ideias-da-web`, reprovava o Opus por terminar com dois pratos válidos no cardápio quando a verificação exigia exatamente um; a expectativa passou a "pelo menos um" e a conversa gravada foi reavaliada, sem nova chamada ao modelo.

### Como rodar

```bash
uv run --no-project --with-requirements requirements-dev.txt python -m avaliacoes.rodar
uv run --no-project --with-requirements requirements-dev.txt python -m avaliacoes.rodar --modelo claude-opus-5-5 --cenario sem-forno
uv run --no-project --with-requirements requirements-dev.txt python -m avaliacoes.rodar --reavaliar
```

O padrão usa o `claude-haiku-5-5` e roda os quatro cenários. `--reavaliar` refaz as verificações sobre as conversas já gravadas, sem custo. A execução instala a distribuição no perfil `sabor-da-maria-avaliacao`, usa a chave do `.env` e para o processo de apoio do Hermes entre cenários, o que interrompe uma conversa que estiver aberta no perfil de uso.

### Limites

- **Uma execução por cenário.** Modelos variam de uma conversa para outra; passar uma vez não é taxa de acerto. As execuções repetidas com o Haiku na revisão 0.6.0 mostraram isso: o `orcamento-apertado` passou em duas e falhou em uma, com o mesmo código e as mesmas skills.
- **A Dona Maria é um modelo.** Em execuções de desenvolvimento ela saiu do roteiro e chegou a sair do papel. As instruções foram endurecidas, mas o risco continua: nas revisões 0.6.0 e 0.6.1 ela trocou a receita da página pela própria em uma conversa, ficou em silêncio em outra e informou um preço que o cenário não lhe dava em uma terceira.
- **Nada julga o tom nem a didática.** As verificações conferem fatos. Se a explicação da conta é clara para uma pessoa leiga, quem diz é a leitura dos relatórios.
- **A verificação de valores tem uma lista de exceções** para exemplos genéricos, como "de cada R$ 10,00, R$ 1,00 fica com o aplicativo".

## Estrutura do repositório

| Caminho | Papel |
|---|---|
| `distribution.yaml` | Manifesto da distribuição: nome, versão, variáveis exigidas e a lista do que é copiado para o perfil |
| `SOUL.md` | Persona da consultora: quem é a Dona Maria e como conduzir a conversa |
| `config.yaml` | Configuração do agente; contém só o que difere do padrão do Hermes |
| `plugins/cozinha/plugin.json`, `mcp.json` | Manifestos do plugin e do servidor MCP que ele declara |
| `plugins/cozinha/server.py` | Ponto de entrada MCP: só traduz chamadas para o pacote `cozinha` |
| `plugins/cozinha/cozinha/` | Regra de negócio: `unidades`, `conversoes`, `despensa`, `receitas`, `viabilidade`, `precificacao`, `estado`, `servico` |
| `plugins/cozinha/skills/` | As quatro skills: o roteiro e uma por etapa |
| `tests/` | Testes do pacote, do servidor, do contrato das skills e das verificações de avaliação |
| `interface_web.py` | Página de conversa para o navegador; chama o mesmo comando do terminal, acompanha a rodada e reinicia o atendimento |
| `bastidores.py` | Lê do banco de sessões do Hermes os passos de uma conversa e monta a coluna lateral da página |
| `docs/interface-web.png` | Captura de tela de uma conversa real pela página, com os bastidores |
| `avaliacoes/` | Avaliações de conversa: cenários, a Dona Maria simulada, o condutor do agente, as verificações e os resultados |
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
- **Travas no código, não no prompt.** A ordem "confirmar a cozinha, ouvir a opinião, comprar, aceitar, precificar" é imposta pelas ferramentas ([As travas do fluxo](#as-travas-do-fluxo)). Uma instrução no prompt pode ser esquecida no meio de uma conversa longa ou contornada por uma pergunta direta ("só me diz o preço"); uma ferramenta que recusa e devolve a próxima pergunta, não. Na conversa de referência, a Dona Maria pediu o preço na primeira mensagem e a consultora respondeu com a pergunta sobre o fogão.
- **Desconhecido é um estado, não a ausência de um "não".** Se a viabilidade tivesse só "tem" e "não tem", tudo o que não foi perguntado passaria como "tem". O terceiro estado é o que obriga a elicitação e produz a lista de perguntas pendentes.
- **Prévia de custo calculada pelo código.** No primeiro teste com as travas, o CMV estava bloqueado e o modelo, querendo ajudar, somou os custos dos ingredientes por conta própria. A soma estava certa, mas contrariava a regra de não deixar conta para o modelo. Em vez de só proibir no prompt, a análise da receita passou a devolver o custo de cada ingrediente e a soma parcial, já rotulada como parcial. Quando o modelo tem o número pronto, não precisa calcular.
- **Erros que dizem o que fazer.** Um erro de domínio volta como resposta com `mensagem` e `como_resolver`, quase sempre uma pergunta a fazer à Dona Maria ou uma ferramenta a chamar. Nenhuma ferramenta preenche lacuna por conta própria: sem preço, sem conversão ou sem tamanho de embalagem, o CMV não fecha e a pendência é listada.
- **Orçamento debita a embalagem inteira; o CMV usa só a fração gasta.** Comprar 400 g de creme de leite por R$ 7,00 tira R$ 7,00 do orçamento, mas uma receita que usa 200 g carrega R$ 3,50 no CMV.
- **Custo médio ponderado pelo que está na despensa.** Comprar mais de um ingrediente que já existe mistura dois custos. A média pondera o que restou da planilha, pelo custo da planilha, e cada compra pelo que custou. A primeira versão somava a compra à linha da planilha (total pago ÷ total comprado), o que dá o mesmo resultado na planilha do desafio, onde o estoque é igual ao comprado, mas subestima o custo quando parte do que foi comprado já foi consumida: com 5 kg comprados a R$ 24,90, 2 kg restantes e mais 1 kg comprado a R$ 7,00, a despensa vale 2 × 4,98 + 7,00 = R$ 16,96; pela conta anterior, (24,90 + 7,00) ÷ 6 × 3 = R$ 15,95. Por isso cada item guarda as compras separadas da linha da planilha, e desfazer uma compra devolve exatamente o custo anterior.
- **Preço que deixa de cobrir o custo tira o prato do pronto.** Como o custo médio muda com uma compra, e a quantidade usada muda quando ela corrige uma medida, um prato pode encarecer depois de ter preço. Recusar a compra seria errado, porque a compra é legítima. Em vez disso a ferramenta que causou a mudança lista os pratos afetados, com o custo de antes e o de agora, e um prato cujo preço ficou abaixo do mínimo ganha uma etapa própria, que impede o cardápio de constar como pronto até ela escolher outro preço.
- **Medidas aproximadas declaradas e corrigíveis.** Detalhado em [Medidas aproximadas](#medidas-aproximadas).
- **Preço mínimo arredondado para cima.** CMV ÷ 0,90 raramente dá centavos exatos; arredondar para baixo produziria um "mínimo" que dá prejuízo de fração de centavo. Os cenários também sobem para o próximo múltiplo de R$ 0,50, de modo que a margem real nunca fica abaixo da margem alvo. Quando a divisão não dá centavos exatos, a resposta traz uma nota com o valor da divisão e o motivo de subir, porque quem confere na calculadora encontra o centavo de baixo.
- **Dois ou três cenários, garantidos pelo código.** O enunciado pede de dois a três cenários com margens diferentes. A ferramenta recusa uma margem só, margens repetidas e mais de três, e indica `avaliar_preco` para conferir um preço avulso. Ela também não entrega o mesmo preço com dois nomes: em um prato de R$ 0,15 a porção, as margens de 30%, 45% e 60% arredondam todas para R$ 0,50, e os cenários saem como R$ 0,50, R$ 1,00 e R$ 1,50. Cada cenário traz a conta da margem por extenso e o mesmo valor em reais ("de cada R$ 10,00 pagos pelo cliente, R$ 3,32 são lucro"), para a consultora mostrar o que diferencia um do outro sem calcular percentual.

### Estado, contexto e modelo

- **Estado estruturado em arquivo, fora da janela de contexto.** Despensa normalizada, compras, orçamento, receitas e correções de medida ficam em um JSON na pasta de dados do plugin, gravado de forma atômica. A conversa pode ser retomada em outra sessão, e o modelo só recebe os números que pedir. A memória nativa do Hermes, limitada a poucos milhares de caracteres, fica para preferências da Dona Maria.
- **Carregar a mesma planilha duas vezes não altera nada.** No teste com o modelo real, a consultora recarregou a planilha ao abrir uma sessão nova. Como recarregar descartava as compras, a ferramenta passou a reconhecer o arquivo pelo conteúdo (SHA-256) e só substituir a despensa quando ele muda. A proteção fica no código, não em uma instrução ao modelo.
- **`.hermes.md` para o contexto da pasta.** O Hermes injeta no prompt um arquivo de regras do diretório onde é iniciado e aceita vários nomes, entre eles `CLAUDE.md`. Sem um `.hermes.md`, as instruções escritas para o Claude Code neste repositório entravam no prompt da consultora. O `.hermes.md` tem prioridade e traz só o que ela precisa saber da pasta: onde está a planilha. As regras de negócio não ficam nele, porque dependem do diretório de trabalho; ficam na persona e, depois, nas skills.
- **Interface web como casca do comando do terminal.** A página chama `hermes -p <perfil> --oneshot=...`, o mesmo caminho que as avaliações de conversa já tinham exercitado, e retoma a sessão pelo identificador que o Hermes grava no relatório de uso. O Hermes tem um servidor de API compatível com OpenAI, que daria resposta aos poucos, mas ele é outra plataforma, com conjunto de ferramentas próprio (pela documentação, o conjunto completo, com terminal). O menor privilégio configurado aqui vale para a linha de comando e teria de ser refeito e validado para a API. Também existe o `hermes webapp`, a interface geral do Hermes, que não é Python e exige compilar um pacote JavaScript.
- **Página montada à mão, sem refazer nem desfazer.** O componente de conversa pronto do Gradio sempre oferece "tentar novamente" e "desfazer" em cada resposta. O teste no navegador mostrou os dois botões, e neste agente eles enganariam: refazer mandaria a mesma fala a uma sessão que já a recebeu, com risco de registrar a mesma compra duas vezes, e desfazer só apagaria a fala da tela. A página usa os componentes soltos, sem esses eventos, e um teste falha se eles voltarem.
- **Bastidores lidos do banco de sessões do Hermes, sem instrumentar o agente.** O Hermes já grava cada mensagem, pedido de ferramenta e resultado no `state.db` do perfil no instante em que acontece; na sonda feita antes de escrever a coluna, que olhava o banco a cada dois décimos de segundo, cada linha já estava lá na primeira ou na segunda olhada depois do evento. Ler esse banco, somente para leitura, dá a sequência completa e ao vivo sem mudar o agente: o comando, o perfil e a configuração são os mesmos do terminal. O diário do plugin não serviria sozinho, porque só vê as ferramentas do plugin: ficariam de fora a busca na web, as skills e o que o modelo pensou e disse. O custo é depender de um formato interno do Hermes; por isso a versão está fixada, a leitura falha de forma branda e um teste cobre o banco em outro formato.
- **Raciocínio resumido pedido por rodada, sem mudar o perfil.** Sem esforço de raciocínio informado, o Hermes não envia o parâmetro e a API devolve os blocos de raciocínio vazios: nas sessões das avaliações nenhum trazia texto. Em vez de alterar o `config.yaml` da distribuição, que é a configuração avaliada, a página informa o esforço na chamada (`--reasoning medium`). O valor é o que os dois modelos usados já adotam por padrão, segundo a documentação da API, e a opção `--raciocinio perfil` desliga isso.
- **Reinício pela página: parar antes de apagar, e só depois de confirmar.** O servidor de cálculo fica ligado dentro do processo de apoio do Hermes com o estado em memória, e gravaria o estado antigo de volta se só os arquivos fossem apagados; por isso o reinício para esse processo primeiro, e não apaga nada se ele não parar. Antes ainda, encerra o comando de uma rodada em andamento, sem contar com o meio segundo que a rodada interrompida leva para fazer isso sozinha. A confirmação é um segundo botão, e não uma janela do navegador, para continuar em Python e poder ser testada. No Gradio, o cancelamento da rodada e o reinício precisaram ficar em eventos encadeados: no mesmo evento, o reinício entrava na fila atrás da rodada antes de ela ser cancelada e esperava a rodada inteira (27 segundos no teste, contra menos de um). O resultado vai para uma linha fixa, porque o aviso flutuante do Gradio aparece em cima do próprio botão.
- **Rodada abandonada é rodada encerrada.** Se a aba é fechada no meio de uma rodada, a página encerra o comando do Hermes. Ninguém leria a resposta, e uma rodada órfã poderia correr junto com a seguinte sobre o mesmo estado, que é o que a fila existe para impedir. Cada chamada de ferramenta já concluída continua gravada.
- **Avaliar pelo estado e pela origem dos números, não por um modelo juiz.** O que importa neste agente é verificável: se ele registrou o que a cliente disse, se cobrou o que ela informou, se o número dito saiu de uma ferramenta. Um juiz automático acrescentaria custo e outra fonte de erro para responder perguntas que o estado gravado já responde.
- **Diário das chamadas de ferramenta.** O plugin grava cada chamada, aceita ou recusada. Custa uma linha por chamada e dá a quem opera o agente a resposta para "o que ele tentou fazer?", além de alimentar as avaliações.
- **Um roteiro sempre no contexto e skills de etapa sob demanda.** O que não pode ser esquecido em nenhum momento (a ordem das garantias, como retomar, o que fazer diante de uma recusa) está no roteiro, carregado em toda conversa. O que só interessa em uma etapa (como buscar receitas, como apresentar preços) fica em skills separadas, que não ocupam o contexto enquanto a etapa não chega. Pôr tudo em uma skill só seria mais simples, mas o texto de precificação viajaria em todas as chamadas da fase de perguntas.
- **Skills no plugin, somente leitura.** Elas são versionadas junto das ferramentas que descrevem, e o agente não pode alterá-las. O Hermes, por padrão, lembra o agente de criar skills novas e deixa que ele as grave; aqui o lembrete está desligado (`creation_nudge_interval: 0`) e qualquer escrita fica pendente de aprovação (`write_approval: true`). Um agente que atende uma cliente não deve mudar o próprio procedimento de uma conversa para a outra sem revisão.
- **Memória nativa só para preferências.** Detalhado em [Memória](#memória).
- **Busca na web sem chave.** O agente usa o `web_search` e o `web_extract` do Hermes pela camada gratuita, o que dispensa quem avalia de criar mais uma conta. Nos testes, a busca saiu pelo Firecrawl e a leitura da página pelo Keenable, ambos sem credencial.
- **Modelo `claude-opus-5-5`, configurável.** A conversa exige chamadas de ferramenta encadeadas e explicação cuidadosa em português. O provedor e o modelo são trocados sem mexer no repositório, com `sabor-da-maria model`. O custo medido está em [Como usar](#como-usar). O `claude-haiku-5-5` foi testado com a mesma chave (`sabor-da-maria -m claude-haiku-5-5 chat`): custa cerca de 30 vezes menos por pergunta e conduziu bem a pesquisa de receitas e o registro; nas avaliações de conversa passou nos quatro cenários na versão 0.5.0, com mais rodadas que o Opus e um preço de referência inventado em uma execução de desenvolvimento, e em três dos quatro na versão 0.6.0.
