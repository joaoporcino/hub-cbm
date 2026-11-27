---
description: Envia ao Jira a atualização do notas.md (status, comentário, horas e, em chamado, os campos de fechamento), com confirmação
argument-hint: "[CHAVE]  (padrão: atividade ativa)"
allowed-tools: Bash(python scripts/jira/jira.py plano:*), Bash(python scripts/jira/jira.py feito:*), mcp__ccd_session_mgmt__list_sessions, mcp__ccd_session_mgmt__set_session_title
---

!`python scripts/jira/jira.py plano $1`

O JSON acima é o plano montado a partir da seção "Atualização para o Jira" do `notas.md`. Nada foi enviado ainda.

1. Se `acoes` estiver vazio ou o comando tiver falhado, explique o que falta no `notas.md` e pare.
   Se `avisos` não estiver vazio, mostre cada aviso antes do resumo (ex.: seção "Verificação" vazia com status de Testando em diante). É só aviso: não bloqueia; pergunte se o usuário quer preencher a seção antes de enviar.
2. Mostre ao usuário, para cada ação, o que vai acontecer na issue: a mudança de status (de → para), o texto exato do comentário, as horas e, em chamado, cada campo de fechamento com o valor. Peça confirmação explícita.
3. Só depois do "sim", execute as ações **na ordem do plano** com as ferramentas do MCP da Atlassian indicadas em `ferramenta`, passando `cloudId`, `issueIdOrKey` = `chave` e os `args`. Peça só os campos de resposta necessários.
4. Se alguma chamada falhar, pare, diga o que já foi enviado e o que não foi, e **não** rode o passo 5.
5. Com tudo enviado, rode `python scripts/jira/jira.py feito <chave>` para mover a atualização para o histórico do `notas.md`.
6. Se a chave for `GDP-*` e houve mudança de status, renomeie a sessão da atividade: com `list_sessions`, ache a sessão cujo título contém `GDP-<código>` (em qualquer sprint do prefixo) e use `set_session_title` para `<sprint>-GDP-<código>` mais ` C` (Concluído) ou ` I` (Impedimento); outros status ficam sem sufixo. Não toque se o resto do título depois do código não for vazio, ` C` ou ` I` (nome dado à mão). Se não houver sessão, não crie.
