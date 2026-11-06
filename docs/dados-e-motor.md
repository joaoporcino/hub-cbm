# Contrato entre o motor e os dados

Implementado no hub pessoal em 06/11 (etapa 1 do plano, módulo `scripts/lib/hubdados.py`). O motor é o plugin; os dados são de cada dev.

## O que é motor (neste repositório)

Hooks, comandos, agentes, scripts de relatório, modelos de arquivo e esquemas. Versionado e igual para todos.

## O que é dado (fora do repositório)

Atividades, chamados, entregas, pegada, registros de sessão, cache de subagentes, log de erros dos hooks e credenciais. Contêm nomes de colaboradores, IDs do tenant e custo de uso: nunca entram aqui.

## Onde ficam os dados

- Pasta de dados, nesta ordem: variável de ambiente `SPRINT_HUB_DADOS`; senão a chave `dados` de `~/.sprint-hub/config.json` (caminho trocável por `SPRINT_HUB_CONFIG`); senão **modo legado**: os dados ficam dentro do próprio hub (`atividades/`, `chamados/`, `.claude/registro/`), que é o comportamento de hoje.
- No plugin instalado, o `/hub-init` grava `dados` na configuração (padrão proposto: `~/.sprint-hub/dados`). Esse padrão ainda não existe no código do hub pessoal.
- Configuração do dev: `~/.sprint-hub/config.json`, criada pelo `/hub-init` a partir de `plugins/sprint-hub/exemplo.config.json` (site do Jira, campos, fluxos, projetos).
- Credenciais: no cofre do sistema (no Windows, Credential Manager). Nunca em arquivo.

## Leiaute da pasta de dados

```
<dados>/
  atividades/sprint-<n>/<CHAVE>/{notas.md, monitoramento.json, pegada.jsonl}
  atividades/avulsas/<CHAVE>/...
  chamados/<CHAVE>/notas.md
  entregas/<id>.json
  registro/{sessoes.jsonl, agentes.jsonl, hooks-erros.log, tempo.json, atividade-ativa.json}
  erros/{sydle-fila.json, rpa-erros.json}
```

## Configuração do dev (`~/.sprint-hub/config.json`)

Chaves lidas pelo motor: `dados` (pasta de dados), `responsavel` (nome nas notas novas; sem ele vale o `git config user.name`) e `termosPessoais` (lista de termos que não podem aparecer no código compartilhável; o `auditar_portabilidade.py` usa). No hub pessoal essas chaves também podem estar no `hub.config.json`.

## Regras

- O motor nunca escreve dentro do repositório do plugin.
- Hooks acham o motor por `${CLAUDE_PLUGIN_ROOT}` e os dados pela configuração acima.
- Trocar de máquina é copiar a pasta de dados.
- Arquivos de dados guardam só ids, contagens e datas, não valores de campos.
