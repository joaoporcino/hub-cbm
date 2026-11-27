# hub-cbm

Acompanhamento do trabalho das IAs (Claude Code) nas sprints, chamados e erros de produção, com motor instalável nos repositórios dos devs. Nasceu do hub pessoal de um dev da CBM e ainda está em construção.

## Estado

Instalável por cópia: o motor fica em `motor/` e o `instalar.py` o grava num repositório de trabalho. Não é um plugin do Claude Code: os comandos continuam `/atividade`, `/chamados` etc., sem prefixo.

## Como usar

```bash
python instalar.py <repositorio>            # instala ou reinstala o motor
python instalar.py <repositorio> --simular  # mostra o que mudaria
```

Melhoria nova: edite em `motor/`, rode os testes e reinstale. Não edite os arquivos do motor no repositório de destino: a próxima instalação sobrescreve. Primeira instalação: `/hub-init` cria a configuração e a pasta de dados.

## O que o motor faz

- Ligar cada sessão do Claude Code a um item de trabalho (atividade da sprint, chamado, erro ou sessão avulsa) por uma chave.
- Registrar as escritas feitas pelos MCPs, sem guardar valores, e atribuir o trabalho dos subagentes ao item delegado.
- Agrupar atividades numa entrega (lote de deploy) e, depois do deploy, ligar chamados e erros de produção à entrega para achar a causa raiz.
- Gerar relatórios de uso dos MCPs (tokens, falhas, rodeios) por item.

## Estrutura

| Pasta | O que é |
|---|---|
| `motor/` | Fonte do motor: `scripts/`, `commands/`, `settings.motor.json` (hooks e permissões) |
| `instalar.py` | Copia o motor para um repositório e funde hooks e permissões no `.claude/settings.json` |
| `docs/plano.md` | Etapas até a primeira versão instalável |
| `docs/dados-e-motor.md` | Contrato entre o motor (plugin) e os dados de cada dev |

## Princípios

- O motor é compartilhado e versionado. Os dados (notas, registros, credenciais) ficam na máquina de cada dev, fora deste repositório.
- Nada de caminho de máquina, matrícula, e-mail pessoal, token ou senha neste repositório. Caminhos relativos, `${CLAUDE_PLUGIN_ROOT}` e `$CLAUDE_PROJECT_DIR`.
- Nenhum dado de colaborador, do tenant ou de produção entra aqui, nem em exemplos.
- Pt-BR em documentação e mensagens.
