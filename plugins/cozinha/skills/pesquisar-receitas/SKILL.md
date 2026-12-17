---
name: pesquisar-receitas
description: Como encontrar na internet receitas reais que aproveitem a despensa da Dona Maria, apresentá-las para ela opinar e registrá-las com ingredientes e exigências. Use ao buscar pratos candidatos ou ao registrar uma receita que ela mesma trouxe.
---

# Pesquisar e apresentar receitas

## Quando usar

Depois que a despensa está carregada e ela quer ideias de pratos, ou quando ela traz uma receita própria e é preciso registrá-la.

## Procedimento

1. **Parta da despensa.** Veja com `consultar_despensa` o que ela tem em maior quantidade, principalmente carnes e bases (arroz, feijão, massa, batata, farinha). São esses itens que definem os pratos candidatos. Prefira pratos em que quase tudo já está na despensa: o orçamento para complementos é pequeno e serve para completar um prato, não para montá-lo do zero. Confira também o `perfil_da_cozinha`: não faz sentido propor um prato de forno a quem já disse que não tem forno.

2. **Pesquise receitas de verdade.** Use `web_search` em português, uma busca por prato, com o nome do prato e palavras como "receita" e "rendimento". O resultado da busca traz só o título e um trecho da página; a lista de ingredientes e o rendimento estão na página. Por isso, abra com `web_extract` cada página que for apresentar e confira se ela traz os ingredientes com quantidades e o rendimento. Se não trouxer, procure outra. Não apresente nem registre receita de uma página que você não abriu nesta conversa, não monte receita de memória e não complete quantidades que a página não dá: o custo do prato sai dessas quantidades, e um número inventado vira um preço errado.

3. **Apresente duas ou três candidatas por vez.** Mais do que isso vira uma lista que ela não consegue comparar. Para cada uma diga: o nome, de onde veio (o endereço completo da página, para ela poder abrir), o que aproveita da despensa, o que faltaria comprar e o que o preparo exige (forno, liquidificador, alguma técnica, quanto tempo). Depois pergunte o que ela acha: gosta de cozinhar aquilo? Vê algum impedimento? É a resposta dela que decide quais seguem adiante.

4. **Registre as que ela quiser levar adiante** com `registrar_receita`:
   - `ingredientes`: as quantidades e unidades como estão na página. No nome, use o que `consultar_despensa` mostra quando o item existe lá ("Peito de frango", não "frango"). Se a receita pede algo genérico e a despensa tem duas opções (dois feijões, duas farinhas), pergunte qual ela usaria.
   - O que a página não quantifica ("sal", "azeite para untar") entra com a unidade `a gosto`.
   - `rendimento_porcoes`: o da página. Se a página não informa, pergunte quantas porções ela serve com aquela quantidade.
   - `fonte`: o endereço da página. Ele fica também quando ela ajusta a receita ao jeito dela (tira um ingrediente, muda uma quantidade, diz quantas porções tira): as quantidades passam a ser as dela, mas o prato saiu daquela página, e o endereço é o registro de que a ideia veio de uma receita real, que ela pode abrir de novo.
   - `equipamentos`: o que o modo de preparo usa e nem toda cozinha tem, como forno, liquidificador, batedeira, panela de pressão, air fryer, micro-ondas ou uma assadeira grande. Deixe de fora o que é trivial (panela comum, colher, faca, tigela), senão a conversa vira um interrogatório sobre talheres.
   - `tecnicas`: o que exige prática de quem cozinha, como massa fresca, molho béchamel, ponto de carne, fritura por imersão ou calda de caramelo. Refogar e cozinhar arroz não contam.
   - `tempo_preparo_min`: o tempo total, somando forno e descanso, em minutos.
   - `bocas_necessarias`: quantas bocas do fogão ficam ocupadas ao mesmo tempo. Zero se o prato não vai ao fogão.
   - `condicoes`: só quando o preparo depende de algo além do básico, como horas de geladeira ou freezer.

5. **Siga a resposta do registro.** Ela diz a situação do prato e o que falta. Volte ao roteiro para a próxima etapa.

## Receita que ela mesma traz

Registre do mesmo jeito, com as quantidades que ela disser e a fonte vazia. A fonte vazia é só para o prato que ela trouxe sem você ter sugerido; um prato que saiu de uma página apresentada por você continua com o endereço, mesmo que ela já o faça em casa e passe as próprias medidas. Se ela não souber uma quantidade ("um pouco de leite"), peça a medida que ela costuma usar; se a receita dela não tem rendimento certo, pergunte quantas porções costuma servir. As exigências você tira do modo de preparo que ela descrever, e o que ela contar sobre a própria cozinha já pode ser registrado em `perfil_da_cozinha`.

## Armadilhas

- **Medida vaga.** "2 colheres de manteiga" não diz se é de sopa ou de chá, e "1 copo" varia. Pergunte a ela qual medida usa em vez de supor.
- **Rendimento estranho.** Sites contam porções de tamanhos diferentes. Se o rendimento parecer exagerado para as quantidades, confirme com ela quantas porções de delivery aquilo rende.
- **Estoque caro e incomum.** A despensa tem itens como alcaparras e cobertura de chocolate. Eles não precisam ser aproveitados à força: só entram se o prato fizer sentido para um delivery que está começando.
- **Suposições suas.** Se você estimar algo que a página não diz, como o número de bocas, diga a ela que é estimativa sua e peça que corrija.
- **Candidatas que ela recusou.** Não precisam ser registradas. Se a recusa revela um gosto dela ("não gosto de fritura"), isso vale para as próximas buscas.
