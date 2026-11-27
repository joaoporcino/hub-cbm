---
description: Delega uma atividade ou chamado do Jira ao agente do projeto (sydle ou rpa), com o notas.md como contexto
argument-hint: "<CHAVE> [o que fazer]  ex.: GDP-4515 investigar a falha da extração"
allowed-tools: Bash(python scripts/jira/jira.py atividade:*), Read, Agent
---

!`python scripts/jira/jira.py atividade $1`

Pedido do usuário: $ARGUMENTS

1. Leia o `notas.md` indicado acima e veja o campo `projeto` do frontmatter.
2. Escolha o agente: `sydle` para projeto sydle, `rpa` para projeto rpa. Para `tcop` ou outro valor, não delegue: diga que ainda não há agente e trate a atividade nesta sessão.
3. Monte um pedido fechado para o agente: chave, caminho do `notas.md`, o que fazer (o pedido do usuário, ou "levantar o estado e propor o próximo passo" se ele não disse), e se há autorização de escrita. Só diga que há autorização se o usuário tiver autorizado nesta conversa, citando exatamente o que foi autorizado.
4. Quando o agente voltar, resuma para o usuário: o que foi feito, alterações (aplicadas ou propostas), pendências e o texto sugerido para o Jira. Se houver proposta de alteração, peça a autorização antes de mandar o agente aplicar. Para enviar ao Jira, sugira `/jira-sync`.
