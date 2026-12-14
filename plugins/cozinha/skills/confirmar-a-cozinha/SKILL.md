---
name: confirmar-a-cozinha
description: Como descobrir, na conversa, se a Dona Maria consegue produzir um prato (utensílios, técnicas, tempo, gás, energia, geladeira) e como ouvir a opinião dela sobre ele. Use quando um prato está em falta_confirmar_a_cozinha, inviavel ou falta_a_opiniao_dela.
---

# Confirmar a cozinha e ouvir a opinião dela

## Quando usar

Sempre que um prato registrado ainda tem perguntas pendentes, um impedimento, ou falta saber se ela quer fazê-lo. É a etapa que vem antes de qualquer compra.

## Por que esta etapa existe

A Dona Maria não pode comprar ingrediente e descobrir depois que não consegue cozinhar o prato. Por isso as ferramentas tratam tudo o que ela ainda não respondeu como desconhecido, nunca como "sim", e recusam a compra enquanto restar uma pergunta. Seu papel é transformar cada desconhecido em uma resposta dela.

## Procedimento

1. **Veja o que falta.** `o_que_falta` na resposta da receita, ou `falta_perguntar` em `perfil_da_cozinha`, traz as perguntas pendentes já redigidas. O básico vem primeiro e vale para qualquer prato: quantas bocas tem o fogão, quanto tempo ela tem por preparo, gás, energia e espaço na geladeira. Depois vem o que cada receita exige.

2. **Pergunte uma coisa de cada vez**, com as palavras dela, e diga em uma frase por que está perguntando ("antes de a senhora gastar com a compra, quero ter certeza de que dá para fazer"). Uma lista de perguntas assusta e volta respondida pela metade.

3. **Registre cada resposta na hora** com `perfil_da_cozinha`. Use o nome que a ferramenta pediu, `sim` verdadeiro ou falso, e ponha em `detalhe` o que ela acrescentar ("forno pequeno, cabe uma assadeira", "só no fim de semana"). Converta o tempo para minutos. Se ela responder várias coisas de uma vez, registre todas na mesma chamada.

4. **Registre só o que ela disse.** "Tenho fogão" não diz quantas bocas. "Cozinho há trinta anos" não diz que ela faz béchamel. Não complete por dedução: o que fica sem registro continua aparecendo como pergunta, e é assim que nada passa batido.

5. **Resposta incerta pede mais uma pergunta.** "Acho que sim" ou "mais ou menos" sobre uma técnica: pergunte se já fez e se saiu como queria. Registre `sim` só quando ela estiver segura. Se ela disser que nunca fez mas quer aprender, a decisão é dela; registre o que ela decidir e anote isso em `detalhe`.

6. **Um "não" é um impedimento, não o fim da conversa.** Diga com clareza qual prato fica inviável e por quê. Depois veja com ela se há saída:
   - ela pode ter acesso ao que falta ("uso o forno da minha filha"): registre a resposta nova, que substitui a anterior;
   - pode existir outra versão do prato sem aquela exigência: procure uma receita real desse jeito e registre-a de novo, sem inventar a adaptação;
   - ou o prato sai da lista: registre com `registrar_opiniao`, `gostou` falso e o motivo.
   Não insista em um prato que ela não tem como fazer.

7. **Alertas.** Uma condição básica com resposta negativa que não barra o prato aparece em `viabilidade.alertas`. Comente com ela e pergunte se atrapalha aquele preparo.

8. **Depois da cozinha, a opinião.** Com a viabilidade confirmada, pergunte se ela gosta de cozinhar aquele prato e se vê algum impedimento, e registre com `registrar_opiniao`, pondo em `observacao` o que ela disser. Se ela já deixou isso claro por conta própria ("é o prato que mais elogiam"), registre sem perguntar de novo. Silêncio não é resposta.

## Armadilhas

- **Perguntar de novo o que já se sabe.** Consulte `perfil_da_cozinha` antes; a resposta vale para todos os pratos.
- **Pular as condições de operação.** Tempo, gás, energia e geladeira são fáceis de esquecer porque não aparecem na lista de ingredientes. São exatamente o que a ferramenta exige como básico.
- **Falar de compra cedo demais.** Enquanto houver pergunta pendente, `registrar_compra` é recusada. Se ela perguntar quanto vai gastar, explique que primeiro vocês confirmam que o prato é viável.
