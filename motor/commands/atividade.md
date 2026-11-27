---
description: Cria (ou abre) o notas.md de uma atividade ou chamado do Jira no hub
argument-hint: "<CHAVE>  ex.: GDP-4515, GDAG-7216 ou MCP-INFRA (trabalho sem atividade, só para métricas)"
allowed-tools: Bash(python scripts/jira/jira.py:*), Read, mcp__ccd_session_mgmt__set_session_title
---

!`python scripts/jira/jira.py atividade $1 || echo "Chave sem Jira (ex.: MCP-INFRA): sessão vinculada só para as métricas, sem notas.md."`

Leia o `notas.md` indicado acima e trate esta atividade como a ativa nesta sessão: registre nele o contexto, as decisões e as alterações feitas (no Sydle, ambiente e objeto alterado). O campo `projeto` do frontmatter diz qual pasta e quais regras valem (sydle, rpa ou tcop). O `notas.md` novo já traz as seções "Critérios de aceite" (um por linha, verificável, com quem valida) e "Verificação" (teste rodado, ambiente, data, resultado): ajude o usuário a preencher os critérios no início e registre a verificação antes de a atividade passar de Testando. Nada vai para o Jira sem confirmação do usuário.

Nome da sessão (só para chave `GDP-*`; pule para as demais): renomeie esta sessão com `set_session_title` (`session_id: "self"`) para `<sprint>-GDP-<código>` (sprint e status vêm do frontmatter do `notas.md`), mais ` C` se o status for Concluído ou ` I` se for Impedimento; os demais status ficam sem sufixo. Não pergunte; informe o nome em uma linha.
