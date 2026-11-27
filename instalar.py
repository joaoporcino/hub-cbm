"""Instala (ou reinstala) o motor do hub-cbm num repositório de trabalho.

O que fica em `motor/` é a fonte. Este script copia para o destino:
  scripts/        -> <destino>/scripts/          (sobrescreve os arquivos do motor; não apaga os outros)
  commands/*.md   -> <destino>/.claude/commands/ (idem)
  settings.motor.json -> funde hooks e permissões em <destino>/.claude/settings.json (sem duplicar)
Nunca toca em dados (atividades, chamados, registro) nem em arquivos que não são do motor.
Melhorias entram em motor/ e depois: python instalar.py <destino>

Uso: python instalar.py [destino] [--simular]
"""

import argparse
import filecmp
import json
import shutil
import sys
from pathlib import Path

MOTOR = Path(__file__).resolve().parent / "motor"
IGNORAR = shutil.ignore_patterns("__pycache__", "*.pyc", "*.lock")


def copiar(origem: Path, destino: Path, simular: bool, rel: Path) -> list[str]:
    mudou = []
    for f in sorted(origem.rglob("*")):
        if f.is_dir() or "__pycache__" in f.parts or f.suffix == ".pyc":
            continue
        alvo = destino / f.relative_to(origem)
        if alvo.exists() and filecmp.cmp(f, alvo, shallow=False):
            continue
        mudou.append(str(rel / f.relative_to(origem)))
        if not simular:
            alvo.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, alvo)
    return mudou


def comandos(hook: dict) -> set:
    return {h.get("command") for h in hook.get("hooks", [])}


def fundir(settings_destino: Path, simular: bool) -> list[str]:
    novo = json.loads((MOTOR / "settings.motor.json").read_text(encoding="utf-8"))
    atual = json.loads(settings_destino.read_text(encoding="utf-8")) if settings_destino.exists() else {}
    notas = []
    allow = atual.setdefault("permissions", {}).setdefault("allow", [])
    for p in novo.get("permissions", {}).get("allow", []):
        if p not in allow:
            allow.append(p)
            notas.append(f"permissão {p}")
    hooks = atual.setdefault("hooks", {})
    for evento, grupos in novo.get("hooks", {}).items():
        lista = hooks.setdefault(evento, [])
        existentes = {(g.get("matcher"), c) for g in lista for c in comandos(g)}
        for g in grupos:
            faltam = [h for h in g["hooks"] if (g.get("matcher"), h["command"]) not in existentes]
            if faltam:
                lista.append({**{k: v for k, v in g.items() if k != "hooks"}, "hooks": faltam})
                notas += [f"hook {evento}: {h['command']}" for h in faltam]
    if notas and not simular:
        settings_destino.parent.mkdir(parents=True, exist_ok=True)
        settings_destino.write_text(json.dumps(atual, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return notas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("destino", nargs="?", default=".")
    ap.add_argument("--simular", action="store_true", help="mostra o que mudaria, sem gravar")
    a = ap.parse_args()
    destino = Path(a.destino).resolve()
    if not destino.is_dir():
        sys.exit(f"Destino não existe: {destino}")
    if destino == MOTOR.parent or MOTOR in destino.parents:
        sys.exit("O destino não pode ser o próprio hub-cbm.")

    feito = copiar(MOTOR / "scripts", destino / "scripts", a.simular, Path("scripts"))
    feito += copiar(MOTOR / "commands", destino / ".claude" / "commands", a.simular, Path(".claude/commands"))
    feito += fundir(destino / ".claude" / "settings.json", a.simular)
    rotulo = "Mudaria" if a.simular else "Atualizado"
    print(f"{rotulo} em {destino}: {len(feito)} item(ns)" if feito else f"{destino}: já está igual ao motor.")
    for f in feito:
        print("  ", f)
    if not a.simular and feito:
        print("\nSe hooks mudaram, reinicie a sessão do Claude Code. Primeira instalação: /hub-init")


if __name__ == "__main__":
    main()
