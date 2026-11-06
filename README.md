# sprint-harness

Acompanhamento do trabalho das IAs (Claude Code) nas sprints, chamados e erros de produção, empacotado como plugin para os devs instalarem. Nasceu do hub pessoal de um dev da CBM e ainda está em construção.

## Estado

Esqueleto. Nada aqui é instalável ainda: o motor (hooks, comandos, agentes e relatório) continua no hub pessoal e só será copiado para cá depois de separar dados e motor (ver `docs/plano.md`, etapa 1).

## O que o plugin vai fazer

- Ligar cada sessão do Claude Code a um item de trabalho (atividade da sprint, chamado, erro ou sessão avulsa) por uma chave.
- Registrar as escritas feitas pelos MCPs, sem guardar valores, e atribuir o trabalho dos subagentes ao item delegado.
- Agrupar atividades numa entrega (lote de deploy) e, depois do deploy, ligar chamados e erros de produção à entrega para achar a causa raiz.
- Gerar relatórios de uso dos MCPs (tokens, falhas, rodeios) por item.

## Estrutura

| Pasta | O que é |
|---|---|
| `.claude-plugin/marketplace.json` | Marketplace do projeto (lista o plugin `sprint-hub`) |
| `plugins/sprint-hub/` | O plugin: `hooks/`, `commands/`, `agents/` e `scripts/` |
| `docs/plano.md` | Etapas até a primeira versão instalável |
| `docs/dados-e-motor.md` | Contrato entre o motor (plugin) e os dados de cada dev |

## Princípios

- O motor é compartilhado e versionado. Os dados (notas, registros, credenciais) ficam na máquina de cada dev, fora deste repositório.
- Nada de caminho de máquina, matrícula, e-mail pessoal, token ou senha neste repositório. Caminhos relativos, `${CLAUDE_PLUGIN_ROOT}` e `$CLAUDE_PROJECT_DIR`.
- Nenhum dado de colaborador, do tenant ou de produção entra aqui, nem em exemplos.
- Pt-BR em documentação e mensagens.
