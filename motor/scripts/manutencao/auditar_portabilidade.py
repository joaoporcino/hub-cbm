"""Confere se o motor do hub (o que vai para o plugin) está livre do que é só do dev.

Procura nos arquivos versionados do motor: caminhos de máquina (unidade de disco, pasta de usuário),
IDs de 24 hexadecimais (classes e objetos do tenant), e-mails e os termos pessoais que cada dev lista em
`termosPessoais` (config do dev ou hub.config.json). Uma linha com `portabilidade: ok` é ignorada (use em
exemplos que precisam do padrão). Só leitura. Código de saída 1 se achar algo.

O que é específico da empresa ou da máquina (filas do Sydle, RPA, Outlook, painéis, agentes de projeto)
fica fora do motor: ver FORA_DO_MOTOR. Esses arquivos não vão para o plugin.

Uso: python scripts/manutencao/auditar_portabilidade.py [--tudo]
"""

import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import hubdados  # noqa: E402

HUB = hubdados.HUB
# Pastas e arquivos que formam o motor (devem estar limpos)
MOTOR = [
    "scripts/hooks", "scripts/lib", "scripts/mcp-metricas", "scripts/filtro",
    "scripts/jira/jira.py",
    ".claude/commands/atividade.md", ".claude/commands/atividades.md", ".claude/commands/chamados.md",
    ".claude/commands/executar.md", ".claude/commands/jira-pull.md", ".claude/commands/jira-sync.md",
]
# Específico da empresa ou da máquina: fica no hub pessoal e não entra no plugin
FORA_DO_MOTOR = {
    "scripts/fila": "contagem de erros da fila do Sydle (CBM)",
    "scripts/rpa": "erros do BotCity (CBM)",
    "scripts/jira/assumir.py": "fluxo de chamados do GDAG (CBM)",
    "scripts/manutencao": "manutenção do hub pessoal e ajustes do MCP desta máquina",
    "scripts/analise": "análise estática dos scripts do Sydle (CBM)",
    "scripts/agenda": "agenda do Outlook (máquina)",
    "scripts/benchmark": "benchmarks do MCP do Sydle (CBM)",
    ".claude/agents": "agentes dos projetos do hub (CBM)",
    ".claude/commands/erros.md": "usa os scripts de fila e RPA",
    ".claude/commands/agenda.md": "usa o Outlook",
    ".claude/commands/painel-sydle.md": "painel da análise do Sydle",
}
PADROES = {
    "caminho de máquina": re.compile(r"(?<![A-Za-z])[A-Z]:[\\/](?![\\/])|[\\/]Users[\\/]\w+|[\\/]home[\\/]\w+"),
    "id de 24 hexadecimais": re.compile(r"\b[0-9a-f]{24}\b"),
    "e-mail": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
}
MARCA = "portabilidade: ok"
TEXTO = {".py", ".md", ".json", ".cjs", ".js", ".ts", ".txt", ".yml", ".yaml", ".toml", ""}


def varrer(texto, termos=()):
    """Lista (linha, tipo, trecho curto) dos achados em um texto."""
    achados = []
    for n, linha in enumerate(texto.splitlines(), 1):
        if MARCA in linha:
            continue
        for tipo, rx in PADROES.items():
            m = rx.search(linha)
            if m:
                achados.append((n, tipo, m.group(0)[:40]))
        baixa = linha.lower()
        for t in termos:
            if t.lower() in baixa:
                achados.append((n, "termo pessoal", "<termo da configuração>"))
    return achados


def arquivos(caminhos):
    saida = subprocess.run(["git", "-C", str(HUB), "ls-files", "--", *caminhos], capture_output=True, text=True, encoding="utf-8")
    return [p for p in saida.stdout.splitlines() if p and Path(p).suffix in TEXTO and "__pycache__" not in p]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    alvo = list(MOTOR) + (list(FORA_DO_MOTOR) if "--tudo" in sys.argv else [])
    termos = hubdados.termos_pessoais()
    total = 0
    for rel in arquivos(alvo):
        try:
            texto = (HUB / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for n, tipo, trecho in varrer(texto, termos):
            total += 1
            print(f"{rel}:{n}: {tipo}: {trecho}")
    if total:
        print(f"\n{total} achado(s) no motor. Troque por configuração, caminho relativo ou valor fictício.")
        return 1
    print("Motor sem caminho de máquina, ID do tenant, e-mail ou termo pessoal.")
    if "--tudo" not in sys.argv:
        print("Fora do motor (ficam no hub pessoal): " + ", ".join(sorted(FORA_DO_MOTOR)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
