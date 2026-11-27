---
description: Instala o hub-cbm na máquina (pasta de dados, configuração e dependências)
argument-hint: "[pasta de dados]"
allowed-tools: Bash(python:*)
---

!`python scripts/init/hub_init.py $([ -n "$1" ] && echo --dados "$1")`

Resuma o resultado: o que foi criado, o que falta instalar e quais campos de `~/.hub-cbm/config.json` o dev precisa preencher. Não edite a configuração sem pedido e nunca peça nem grave senha ou token.
