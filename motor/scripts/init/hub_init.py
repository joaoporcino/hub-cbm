"""Instala o hub-cbm na máquina do dev: pasta de dados, configuração e conferência de dependências.

Não sobrescreve nada que já existe. Uso: python hub_init.py [--dados PASTA]
Configuração: ~/.hub-cbm/config.json (ou HUB_CBM_CONFIG). Padrão da pasta de dados: ~/.hub-cbm/dados.
"""

import argparse
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

SUBPASTAS = ["atividades/avulsas", "chamados", "entregas", "registro", "erros"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dados", help="pasta de dados (padrão ~/.hub-cbm/dados)")
    a = ap.parse_args()

    cfg_path = Path(os.environ.get("HUB_CBM_CONFIG") or Path.home() / ".hub-cbm" / "config.json")
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    if cfg_path.exists():
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        print(f"Configuração existente mantida: {cfg_path}")
    else:
        cfg = json.loads((Path(__file__).resolve().parent / "exemplo.config.json").read_text(encoding="utf-8"))
        print(f"Configuração criada a partir do exemplo: {cfg_path}")
    if a.dados:
        cfg["dados"] = a.dados
    cfg.setdefault("dados", str(Path.home() / ".hub-cbm" / "dados"))
    cfg_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")

    dados = Path(cfg["dados"]).expanduser()
    for s in SUBPASTAS:
        (dados / s).mkdir(parents=True, exist_ok=True)
    print(f"Pasta de dados pronta: {dados}")

    print("\nDependências:")
    ok = True
    for nome, cond in [
        (f"Python {sys.version.split()[0]}", sys.version_info >= (3, 9)),
        ("módulo requests (pip install requests)", importlib.util.find_spec("requests") is not None),
        ("git", shutil.which("git") is not None),
    ]:
        print(f"  [{'ok' if cond else 'FALTA'}] {nome}")
        ok &= bool(cond)

    vazios = [k for k in ("site", "cloudId") if not cfg.get("jira", {}).get(k)]
    if vazios:
        print(f"\nPreencha em {cfg_path}: jira.{', jira.'.join(vazios)}, jira.campos, jira.projetos, responsavel.")
    print("\nPróximo passo: /atividade <CHAVE>. Credenciais do Jira: python scripts/jira/jira.py login (ficam no cofre do sistema).")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
