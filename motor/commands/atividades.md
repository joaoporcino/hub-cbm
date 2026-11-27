---
description: Lista minhas atividades do Jira (GDP) na sprint atual; use "abertas" para todas as abertas
argument-hint: "[abertas | <n da sprint>]"
allowed-tools: Bash(python scripts/jira/jira.py:*), mcp__ccd_session_mgmt__list_sessions
---

!`python scripts/jira/jira.py atividades $(case "$1" in "") ;; abertas) echo --abertas ;; *) echo --sprint "$1" ;; esac)`

!`python scripts/jira/jira.py pendentes`

Mostre as tabelas acima ao usuário sem repetir o que elas já dizem; a segunda lista notas com atualização ainda não enviada (sugira /jira-sync). Se houver itens em Impedimento ou parados há muito tempo, aponte em uma linha. Não consulte o Jira de novo pelo MCP para isso.

Sessões das atividades: faça um único `list_sessions` e, para cada atividade `GDP-*` da primeira tabela, veja se já existe uma sessão cujo título contém o código (`GDP-<código>`, em qualquer sprint do prefixo). Diga em uma linha quais atividades já têm sessão e quais não têm. Não abra nem renomeie nada aqui; se faltarem sessões, ofereça abri-las (o usuário decide). Ao abrir, use `start_session` (fork da sessão "Atividades") com o título `<sprint>-GDP-<código>` e o prompt `/atividade GDP-<código>`, uma por atividade sem sessão; nunca para as que já têm.
