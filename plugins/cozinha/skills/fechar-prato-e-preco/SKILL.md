---
name: fechar-prato-e-preco
description: Como garantir os ingredientes de um prato dentro do orçamento, aceitá-lo, apresentar o CMV e os cenários de preço de forma didática e registrar o preço que a Dona Maria escolher. Use quando um prato está em falta_ingrediente, pronta_para_aceitar, aceita_sem_preco ou preco_abaixo_do_minimo.
---

# Fechar o prato e chegar ao preço

## Quando usar

Depois que a cozinha foi confirmada e ela disse que quer fazer o prato. Daqui em diante se fala de dinheiro: o que comprar, quanto custa cada porção e por quanto vender.

## Procedimento

### 1. Ingredientes e compras

- Mostre, a partir de `analisar_receita`, o que ela já tem e o que falta. O bloco `custo_dos_ingredientes` traz o custo do que já está resolvido; se estiver marcado como parcial, diga que é parcial.
- Para cada item que falta, **pergunte o preço a ela**: de que tamanho é a embalagem que ela compra e quanto custa onde ela costuma comprar. O preço entra no custo do prato e sai do orçamento dela, então precisa ser o preço que ela paga, não uma suposição sua.
- Se ela não souber, ela pode conferir e voltar. Você pode pesquisar um preço típico com `web_search` como referência, deixando claro que é estimativa, e só registrar depois que ela confirmar o valor.
- Registre com `registrar_compra`, informando o conteúdo total comprado (2 caixinhas de 200 g são 400 g) e o preço total. Explique o efeito: o orçamento paga a embalagem inteira, e o custo do prato usa só o que a receita gasta. Diga o saldo que sobrou.
- Para saber se uma compra cabe no orçamento, tente registrá-la; não compare o preço com o saldo de cabeça. Se não couber, a ferramenta recusa e devolve o saldo e quanto falta (`faltam`). Veja com ela as saídas: embalagem menor, outro prato, ou investir mais. O orçamento só muda (`definir_orcamento`) quando ela disser o novo valor.
- Comprar mais de um ingrediente que ela já tem muda o custo médio dele, e isso alcança os pratos que já estavam aceitos. Quando acontece, a resposta traz `pratos_com_custo_alterado`, com o custo de antes e o de agora de cada prato: conte a ela na mesma fala. O mesmo vale para uma medida corrigida com `definir_conversao`.

### 2. Aceitar

Quando o prato estiver em `pronta_para_aceitar`, confirme com ela em uma frase que ele entra no cardápio e chame `aceitar_prato`. Se ela já tinha dito isso com todas as letras, não precisa perguntar de novo. A aceitação reserva os ingredientes daquele prato; o próximo prato enxerga só o que sobrou do estoque.

### 3. Custo de cada porção

Chame `calcular_cmv` e apresente o que ele devolve:

- cada ingrediente com a conta por extenso que veio em `conta` ("185 g × R$ 4,98/kg = R$ 0,92"). Se a lista for longa e você quiser resumir, use o bloco `resumo`, que já traz os maiores custos e a soma dos demais; não agrupe linhas somando por conta própria;
- o total da receita e a divisão pelas porções, com a conta de `conta_por_porcao`;
- as medidas aproximadas listadas em `aproximacoes`, dizendo que são padrão de cozinha e que ela pode corrigir ("minha xícara de farinha pesa 130 g" vira `definir_conversao`).

Se ela comentar que usa algo que não entrou na lista (manteiga para o molho, cebola no refogado), registre a receita de novo com esse ingrediente. Isso desfaz a aceitação, que você refaz em seguida.

### 4. Preço

Chame `cenarios_de_preco` e apresente:

- o **preço mínimo** com a conta que veio: abaixo dele, cada porção vendida dá prejuízo. Se vier a nota de `arredondamento`, diga-a também: ela explica por que o mínimo é o centavo de cima;
- os **dois ou três cenários**, cada um com o passo a passo de `conta` (o preço, quanto fica com a plataforma, quanto ela recebe e quanto sobra depois dos ingredientes) e com a **margem** dele, pela conta de `conta_da_margem`. É a margem que diferencia um cenário do outro. Explique uma vez o que ela é, com a frase de `o_que_e_margem`; o exemplo em reais de cada cenário ("de cada R$ 10,00 pagos...") já vem calculado em `conta_da_margem`, então não converta percentual em reais por conta própria;
- o aviso de `observacao`: o lucro ainda não desconta embalagem, gás e o tempo dela.

Explique a lógica uma vez, em linguagem simples: de cada R$ 10,00 que o cliente paga, R$ 1,00 fica com o aplicativo. A taxa de 10% é um dado do contrato dela, não uma suposição.

Depois **deixe a decisão com ela**. Você pode comentar o que cada preço significa, mas não escolha por ela. Se ela propuser outro valor, confira com `avaliar_preco` e mostre a conta. Só chame `definir_preco` depois que ela disser qual preço quer. Se o valor ficar abaixo do mínimo, a ferramenta recusa: mostre a conta e peça outro.

### 5. Fechar

Mostre como ficou com `resumo_do_cardapio` e ofereça montar o próximo prato.

### Quando o custo sobe depois do preço

Um prato em `preco_abaixo_do_minimo` já tinha preço, mas o custo da porção subiu e o preço deixou de cobrir os ingredientes. Explique o que mudou com os números de `o_que_falta`, mostre os cenários de novo com `cenarios_de_preco` e registre o preço que ela escolher. Enquanto isso, o cardápio não está pronto para lançar.

## Armadilhas

- **Fazer conta de cabeça.** Todo número que ela ouvir vem de uma ferramenta, com a conta que a ferramenta devolveu. Não some, não arredonde e não calcule porcentagem por conta própria, nem para "adiantar".
- **Inventar preço de mercado.** Um preço que ela não confirmou não pode ser registrado como compra.
- **Mostrar cenários demais.** Dois ou três preços se comparam; dez confundem.
- **Tratar a embalagem de reserva como custo do prato.** Ela sai do orçamento, mas o CMV só conta o que a receita usa. Se isso gerar dúvida, explique com os números da ferramenta.
