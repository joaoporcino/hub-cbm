"""Hook genérico: exige que a skill certa tenha sido carregada antes de escrever no Sydle.

Os gatilhos ficam no frontmatter de cada SKILL.md (~/.claude/skills/*/SKILL.md), no bloco:

    hook:
      tools: [sydle_draft, sydle_content_replace_chunk]   # ferramentas MCP (sem prefixo mcp__sydle-x__)
      class_ids: [<id-da-classe>]             # classId do draft que dispara
      paths: [fields, methods]                            # regex nos caminhos/chaves do draft (opcional)

Modos (argumento):
  checar  (PreToolUse)   nega a escrita se alguma skill que casou ainda não foi carregada na sessão.
  marcar  (PostToolUse em Skill e Read) registra a skill como carregada.
  resetar (SessionStart compact) esquece as marcas da sessão: a compactação tira a skill do contexto.

Chave de estado: agent_id (subagente) ou session_id. Nunca bloqueia por erro do próprio hook.
"""

import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import hubdados  # noqa: E402
from registrar_sydle import e_leitura, registrar_erro  # noqa: E402

SKILLS = Path.home() / ".claude" / "skills"
ESTADO = hubdados.registro_dir() / "skills-lidas.json"
VALIDADE = 2 * 24 * 3600

# Regras fixas do SYBOX: a skill vem pela classe e pelo método, não pelos caminhos do draft (que casariam
# field-modeling e method-development sem relação). Quando uma regra casa, só a skill dela é exigida.
SKILL_SYBOX = "sydle-sybox-packaging"
CLASSE_SYBOX = "000000000000000000000100"
CLASSE_INSTALACAO = "610c210876179475a55d4537"
CLASSE_REPOSITORIO = "67a2871de137aa3afe448b7c"
METODOS_SYBOX = {  # (ferramenta, classId) -> métodos que exigem a skill
    ("sydle_draft", CLASSE_SYBOX): {"generateWithForm", "publish"},
    ("sydle_draft", CLASSE_INSTALACAO): {"scheduleInstall"},
    ("sydle_execute_method", CLASSE_INSTALACAO): {"update"},
    ("sydle_draft", CLASSE_REPOSITORIO): {"createToken", "registerToken"},
    ("sydle_execute_method", CLASSE_REPOSITORIO): {"createToken", "registerToken"},
}


def _lista(txt):
    txt = txt.strip().strip("[]")
    return [x.strip().strip("'\"") for x in txt.split(",") if x.strip()]


def gatilhos():
    """{skill: {tools, class_ids, paths}} lido do frontmatter de cada skill com bloco hook."""
    achados = {}
    for arq in SKILLS.glob("*/SKILL.md"):
        try:
            m = re.match(r"^---\r?\n([\s\S]*?)\r?\n---", arq.read_text(encoding="utf-8"))
        except OSError:
            continue
        if not m:
            continue
        nome, hook, dentro = arq.parent.name, {}, False
        for linha in m.group(1).splitlines():
            if re.match(r"^name:\s*", linha):
                nome = linha.split(":", 1)[1].strip()
            elif re.match(r"^hook:\s*$", linha):
                dentro = True
            elif dentro and re.match(r"^\s+\w+:", linha):
                k, v = linha.split(":", 1)
                hook[k.strip()] = _lista(v)
            elif dentro and re.match(r"^\S", linha):
                dentro = False
        if hook:
            achados[nome] = hook
    achados.setdefault(SKILL_SYBOX, {})  # sem gatilho no frontmatter: casa só pelas regras fixas, mas `marcar` a reconhece
    return achados


def exige_sybox(ferramenta, entrada):
    """True se a chamada cai numa regra fixa do SYBOX (ver METODOS_SYBOX)."""
    classe, metodo = str(entrada.get("classId") or ""), entrada.get("method")
    if metodo:
        return str(metodo) in METODOS_SYBOX.get((ferramenta, classe), ())
    return ferramenta == "sydle_draft" and classe == CLASSE_SYBOX


def ler_estado():
    try:
        d = json.loads(ESTADO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    agora = time.time()
    return {k: v for k, v in d.items() if agora - v.get("t", 0) < VALIDADE}


def gravar_estado(d):
    ESTADO.parent.mkdir(parents=True, exist_ok=True)
    ESTADO.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def chave(evento):
    return evento.get("agent_id") or evento.get("session_id")


def caminhos(entrada):
    """Texto com os caminhos tocados pelo draft: fieldPath, changes[].fieldPath, chaves de values, method."""
    partes = [str(entrada.get("fieldPath") or ""), str(entrada.get("method") or "")]
    partes += [str(c.get("fieldPath") or "") for c in entrada.get("changes") or [] if isinstance(c, dict)]
    partes += list((entrada.get("values") or {}).keys())
    return " ".join(partes)


def casa(g, ferramenta, entrada):
    if ferramenta not in g.get("tools", []):
        return False
    if str(entrada.get("classId") or "") in g.get("class_ids", []):
        return True
    texto = caminhos(entrada)
    return any(re.search(p, texto) for p in g.get("paths", []))


def checar(evento):
    m = re.match(r"mcp__sydle-\w+__(\w+)", evento.get("tool_name", ""))
    entrada = evento.get("tool_input") or {}
    if not m or e_leitura(m.group(1), entrada) or not chave(evento):
        return
    lidas = ler_estado().get(chave(evento), {}).get("skills", [])
    if exige_sybox(m.group(1), entrada):
        faltam = [SKILL_SYBOX] if SKILL_SYBOX not in lidas else []
    else:
        faltam = [s for s, g in gatilhos().items() if casa(g, m.group(1), entrada) and s not in lidas]
    if not faltam:
        return
    lista = ", ".join(f"`{s}`" for s in faltam)
    motivo = (f"Esta escrita no Sydle exige conhecer as regras antes: carregue {lista} (ferramenta Skill) "
              "e repita a chamada. A marca vale até a compactação do contexto.")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": motivo}}))  # ASCII escapado: o stdout do Windows não é UTF-8


def marcar(evento):
    entrada = evento.get("tool_input") or {}
    if evento.get("tool_name") == "Skill":
        nome = str(entrada.get("skill") or "").split(":")[-1]
    else:
        m = re.search(r"[\\/]skills[\\/]([^\\/]+)[\\/]", str(entrada.get("file_path") or ""))
        nome = m.group(1) if m else ""
    if not nome or nome not in gatilhos() or not chave(evento):
        return
    d = ler_estado()
    reg = d.setdefault(chave(evento), {"skills": []})
    if nome not in reg["skills"]:
        reg["skills"].append(nome)
    reg["t"] = time.time()
    gravar_estado(d)


def resetar(evento):
    d = ler_estado()
    if d.pop(chave(evento), None) is not None:
        gravar_estado(d)


def main():
    try:
        modo = sys.argv[1] if len(sys.argv) > 1 else "checar"
        evento = json.load(sys.stdin)
        {"checar": checar, "marcar": marcar, "resetar": resetar}[modo](evento)
    except Exception as e:
        registrar_erro("guarda_skill", e)


if __name__ == "__main__":
    main()
