# Plano até a primeira versão instalável

Origem: hub pessoal de um dev da CBM (no hub: `planos/mcp-sydle.md` e `planos/acompanhamento-execucao.md`). Este plano cobre só o empacotamento.

Decisão de ordem: o empacotamento só começa depois do veredito do piloto da Baixada de campo no hub pessoal. As etapas 1 e 2 servem ao hub mesmo se nada for compartilhado, e podem começar antes.

| # | Etapa | Entrega | Aceite |
|---|---|---|---|
| 1 | Separar dados e motor no hub pessoal (feito em 06/11, 20 testes passam) | Hooks, comandos e relatório lêem a pasta de dados de uma configuração (ver `dados-e-motor.md`) | `test_hooks.py` passa com a pasta de dados fora do repositório |
| 2 | Tirar o que é do dev do código (feito em 06/11: `auditar_portabilidade.py` passa no motor) | Sem `C:\repo`, sem lista fixa de projetos, sem `classId` em scripts | Busca por caminhos de máquina e IDs no código não acha nada |
| 3 | Copiar o motor para `motor/` e criar o `instalar.py` (feito em 16/11; decisão: instalador por cópia, sem plugin, comandos sem prefixo) | `motor/` com scripts, comandos e `settings.motor.json` | `instalar.py` num repositório reproduz o motor e roda idempotente |
| 4 | Comando de instalação (`/hub-init`, feito: `motor/commands/hub-init.md` e `scripts/init/hub_init.py`) | Cria a pasta de dados, a configuração a partir de um exemplo e as chaves de gestão; confere dependências | Dev novo roda o comando e consegue `/atividade <chave>` |
| 5 | Documentação curta | Chaves, regra de uma chave por sessão, o que é gravado e o que não é | Um segundo dev instala só com o README |
| 6 | Piloto com um segundo dev | Uso real por uma sprint | Lista de atritos e decisão de ampliar |

## Pontos em aberto

- **Fora do motor, por decisão:** comandos `/agenda`, `/erros`, `/painel-sydle`, `/publicar` e `/retro`, agentes `sydle`/`rpa`/`sydle-navegador`, regras `atividades.md` e `testes-sydle.md`, e `scripts/analise` (entregas e relatórios). Decidir quais entram na primeira versão; o `instalar.py` só copia `scripts/` e `commands/`.
- **Sincronia com o hub pessoal:** o motor é cópia dos scripts do hub; ao mudar um hook no hub, copiar para `motor/` e rodar `auditar_portabilidade.py` e os testes. `conferir_mcp.py` existe no motor mas não está registrado em settings.

- **Python nos hooks:** o motor atual é em Python. Se os outros devs não tiverem Python, o `/hub-init` exige a instalação ou os hooks são reescritos em Node.
- **Dependência do MCP do Sydle:** o motor assume um MCP do Sydle com ferramentas `sydle_*`. O pacote do MCP (`sydle-cli`) é instalado à parte.
- **Vários devs no mesmo épico:** o desenho atual é de uma pessoa só. Falta definir quem confirma o vínculo e como unir entregas.
- **Agregação entre devs:** fora do escopo da primeira versão. Cada dev vê só os próprios dados.
- **Aprovação da empresa** antes de publicar o repositório.
- **Hospedagem:** repositório próprio no GitHub da organização. Ainda não criado; este repositório é local.
