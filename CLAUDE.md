# sprint-harness

Plugin do Claude Code para acompanhar o trabalho das IAs nas sprints. Repositório próprio, separado do `claude-harness` (que fica com as skills Sydle, BotCity e MCPs do time).

## Regras do projeto

- Este repositório será compartilhado: nada pessoal ou sigiloso. Sem caminhos como `C:\repo\...` ou `C:\Users\...`, sem matrícula, e-mail pessoal, token ou senha. Use caminhos relativos, `${CLAUDE_PLUGIN_ROOT}`, `$CLAUDE_PROJECT_DIR` e `~`.
- Sem dados reais em exemplos e testes: nada de nomes de colaboradores, CPF, IDs do tenant ou de produção. Use valores fictícios.
- Os dados de cada dev (notas, registros, pegada, credenciais) ficam fora do repositório. O contrato está em `docs/dados-e-motor.md`.
- Os hooks nunca bloqueiam a ferramenta por erro próprio, mas registram a falha em um log. Todo hook novo tem teste.
- Documentação em pt-BR. Commits no estilo do hub (`tipo(área): resumo`), sem misturar com outros repositórios.
- Antes de copiar código do hub pessoal para cá, tirar o que é só do dev (caminhos, projetos, IDs de classe).

## Como trabalhar aqui

1. Ler `docs/plano.md` e seguir a ordem das etapas.
2. Mudou o contrato entre motor e dados? Atualizar `docs/dados-e-motor.md` no mesmo commit.
3. Mexeu em hook? Rodar os testes antes de commitar.
