"""Hook PreToolUse: antes da primeira escrita no Sydle de uma sessão, exige uma atividade associada.

Se a sessão ainda não tem atividade (comando /atividade ou /executar, ou associação já confirmada),
nega a chamada e devolve à IA o que fazer: achar a atividade só se estiver explícita (pedido do
usuário, notas.md, chave no contexto) e associá-la; se não estiver, perguntar ao usuário se pode criar
uma atividade avulsa (ou dispensar a atividade). Só vale para escritas; leituras passam. Se algo
falhar no hook, a chamada segue (nunca bloqueia por erro do hook).
"""

import json
import re
import sys

from registrar_sydle import chave_da_sessao, e_leitura, registrar_erro


def main():
    try:
        evento = json.load(sys.stdin)
        m = re.match(r"mcp__sydle-(\w+)__(\w+)", evento.get("tool_name", ""))
        if not m or e_leitura(m.group(2), evento.get("tool_input")):
            return
        sessao = evento.get("session_id")
        if not sessao or chave_da_sessao(sessao):
            return
        motivo = (
            "Esta sessão ainda não está associada a uma atividade do hub, e o registro das escritas no Sydle "
            "depende disso. Faça nesta ordem, sem escrever no Sydle antes:\n"
            "1. Se a atividade estiver EXPLÍCITA (o usuário citou a chave, há notas.md aberto para ela ou a "
            "chave consta no contexto), associe: "
            f"python scripts/hooks/vincular_sessao.py --sessao {sessao} --chave <CHAVE>\n"
            "2. Se não estiver explícita, NÃO adivinhe: pergunte ao usuário (AskUserQuestion) se pode criar uma "
            "atividade avulsa (peça nome curto e título) ou se esta sessão fica sem atividade. Só com o OK dele: "
            f"python scripts/hooks/vincular_sessao.py --sessao {sessao} --criar-avulsa <NOME> --titulo \"<título>\" "
            f"--projeto <sydle|rpa|tcop|hub>  ou  python scripts/hooks/vincular_sessao.py --sessao {sessao} --sem-atividade\n"
            "Depois repita a chamada ao Sydle."
        )
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": "deny",
                                                 "permissionDecisionReason": motivo}}, ensure_ascii=False))
    except Exception as e:
        registrar_erro("exigir_atividade", e)  # auxiliar: nunca atrapalha a ferramenta


if __name__ == "__main__":
    main()
