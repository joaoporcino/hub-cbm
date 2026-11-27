---
description: Atualiza o cabeçalho do notas.md (título, status, responsável, sprint) com os dados atuais do Jira
argument-hint: "[CHAVE]  (padrão: atividade ativa)"
allowed-tools: Bash(python scripts/jira/jira.py pull:*), mcp__ccd_session_mgmt__list_sessions, mcp__ccd_session_mgmt__set_session_title
---

!`python scripts/jira/jira.py pull $1`

O `pull` só troca o cabeçalho; as demais seções (inclusive "Critérios de aceite" e "Verificação") são preservadas.

Informe ao usuário em uma linha o que mudou (ou que não houve mudança).

Se a chave for `GDP-*` e o status mudou, renomeie a sessão da atividade: com `list_sessions`, ache a sessão cujo título contém `GDP-<código>` (em qualquer sprint do prefixo) e use `set_session_title` para `<sprint>-GDP-<código>` mais ` C` (Concluído) ou ` I` (Impedimento); outros status ficam sem sufixo. Não toque se o resto do título depois do código não for vazio, ` C` ou ` I` (nome dado à mão). Se não houver sessão, não crie.
