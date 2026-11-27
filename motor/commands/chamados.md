---
description: Lista meus chamados abertos do Jira (GDAG); use "fila" para ver todos os abertos
argument-hint: "[fila]"
allowed-tools: Bash(python scripts/jira/jira.py:*)
---

!`python scripts/jira/jira.py chamados $([ "$1" = "fila" ] && echo --fila)`

Mostre a tabela acima ao usuário. Assumir um chamado de outra pessoa é escrita no Jira: só pelo MCP da Atlassian e depois de o usuário confirmar.
