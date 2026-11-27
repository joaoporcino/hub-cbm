---
title: Checklist de prontidão antes do lote em PRD
summary: Seção a copiar para o notas.md da entrega (ou da atividade) antes de levar um lote ao PRD pelo SYBOX.
when_to_read: ao montar ou revisar uma entrega que vai de DEV/HOM para PRD
keywords: sybox, prd, entrega, compile, pós-reversão, homologação
---

# Checklist de prontidão antes do lote em PRD

> [!TIP] **TL;DR / Consulta Rápida:**
> - Cada mudança sobe uma versão nova do SYBOX; nunca reaproveitar uma versão já gerada.
> - Antes de subir, conferir se o PRD já instalou a versão anterior.
> - Processo mexido: compile da versão de processo; ter o script de pós-reversão.
> - O arquivo do SYBOX é gerado pela tela (o MCP não tem permissão). A verificação em HOM tem de estar registrada.

Copie o bloco abaixo para o `notas.md` da entrega, marque cada item e anote a data e o que foi visto. Item não aplicável: escreva "n/a" e o motivo.

## Prontidão para PRD

- [ ] **Versão do SYBOX nova:** a versão sobe a cada mudança; esta versão ainda não foi gerada antes. Versão: ____
- [ ] **PRD já instalou a anterior?** Conferido no PRD (instalações do SYBOX) antes de gerar a nova: sim / não. Se não instalou, decidir com o responsável se substitui ou acumula.
- [ ] **Compile da versão de processo:** as versões de processo do lote foram compiladas e a versão publicada é a que as instâncias usam (método de processo fica na versão, não na classe compilada).
- [ ] **Script de pós-reversão:** existe, foi lido e cobre o que o lote muda (a reversão do SYBOX não desfaz tudo). Onde está: ____
- [ ] **Arquivo do SYBOX gerado pela tela:** o MCP não tem permissão para gerar; gerado por: ____ em ____
- [ ] **Verificação em HOM registrada:** teste rodado, ambiente HOM, data e resultado na seção "Verificação" do `notas.md`.
- [ ] **Impacto nas interfaces compartilhadas:** objetos tocados por mais de uma atividade conferidos (`sydle_relations` ou `sydle-navegador`).
- [ ] **Quem valida e quando entra em PRD:** ____ / ____
