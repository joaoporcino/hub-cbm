"""Liga a sessão do Claude Code a uma atividade, em qualquer pasta.

Modo hook (UserPromptSubmit, sem argumentos): grava {ts, sessao, chave, origem, pasta} em
sessoes.jsonl (pasta de registro, ver hubdados.py), sem repetir o par sessão+chave. A chave vem só do comando que o
usuário digitou na sessão (/atividade <CHAVE> ou /executar <CHAVE>), origem "comando". Sessão sem
comando fica sem atividade: a atividade ativa global (.claude/atividade-ativa.json) não é herdada.
Chaves sem Jira também valem (ex.: MCP-INFRA para melhorias do próprio MCP).

Modo comando (usado pela IA depois que exigir_atividade.py negou uma escrita no Sydle):
  python scripts/hooks/vincular_sessao.py --sessao ID --chave CHAVE            associa (origem "ia")
  python scripts/hooks/vincular_sessao.py --sessao ID --sem-atividade          o usuário dispensou
  python scripts/hooks/vincular_sessao.py --sessao ID --criar-avulsa NOME --titulo "..." [--projeto sydle]
      cria atividades/avulsas/NOME/notas.md (só depois de o usuário autorizar) e associa (origem "avulsa").
É usado pelo relatório de métricas. Nunca grava o texto da mensagem.
"""

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from registrar_sydle import registrar_erro
import hubdados

HUB = hubdados.HUB
REGISTRO = hubdados.registro_dir() / "sessoes.jsonl"
COMANDO = re.compile(r"^\s*/(?:hub:)?(atividade|executar)\s+([A-Za-z][A-Za-z0-9_-]*-?[A-Za-z0-9]+)\b")
CHAVE_OK = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,60}")


def chave_vigente(sessao):
    """Chave da última linha da sessão no registro (a que vale); None se não houver."""
    chave = None
    if REGISTRO.exists():
        for linha in REGISTRO.read_text(encoding="utf-8").splitlines():
            try:
                d = json.loads(linha)
            except ValueError:
                continue
            if d.get("sessao") == sessao and d.get("chave"):
                chave = d["chave"]
    return chave


def gravar(sessao, chave, origem, pasta=""):
    # só não repete se a chave vigente da sessão já é esta (A -> B -> A precisa gravar a volta para A)
    if chave_vigente(sessao) == chave:
        return False
    REGISTRO.parent.mkdir(parents=True, exist_ok=True)
    with open(REGISTRO, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), "sessao": sessao,
                            "chave": chave, "origem": origem, "pasta": pasta}, ensure_ascii=False) + "\n")
    return True


def criar_avulsa(nome, titulo, projeto):
    pasta = (hubdados.dados_dir() or HUB) / "atividades" / "avulsas" / nome
    notas = pasta / "notas.md"
    if notas.exists():
        return notas
    pasta.mkdir(parents=True, exist_ok=True)
    titulo = titulo.replace('"', "'")
    notas.write_text(
        f"---\nchave: {nome}\ntipo: local\nprojeto: {projeto}\ntitulo: \"{titulo}\"\nstatus: Em andamento\n"
        f"responsavel: {hubdados.responsavel()}\ncriado_em: {datetime.now():%Y-%m-%d}\n---\n\n# {nome} — {titulo}\n\n"
        "## Contexto e decisões\n\n## Alterações registradas (automático)\n\n", encoding="utf-8")
    return notas


def modo_comando(argv):
    p = argparse.ArgumentParser()
    p.add_argument("--sessao", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--chave")
    g.add_argument("--sem-atividade", action="store_true")
    g.add_argument("--criar-avulsa")
    p.add_argument("--titulo", default="Trabalho avulso")
    p.add_argument("--projeto", default="sydle", choices=["sydle", "rpa", "tcop", "hub"])
    a = p.parse_args(argv)
    if a.sem_atividade:
        gravar(a.sessao, "SEM-ATIVIDADE", "ia")
        print("Sessão sem atividade: o hook não pergunta mais nesta sessão.")
    elif a.criar_avulsa:
        if not CHAVE_OK.fullmatch(a.criar_avulsa):
            sys.exit("Nome inválido: use letras, números, hífen e sublinhado.")
        nome = a.criar_avulsa.upper()
        notas = criar_avulsa(nome, a.titulo, a.projeto)
        gravar(a.sessao, nome, "avulsa")
        print(f"Atividade avulsa associada: {notas}")
    else:
        if not CHAVE_OK.fullmatch(a.chave):
            sys.exit("Chave inválida.")
        gravar(a.sessao, a.chave.upper(), "ia")
        print(f"Sessão associada a {a.chave.upper()}.")


def modo_hook():
    try:
        evento = json.load(sys.stdin)
        sessao = evento.get("session_id")
        if not sessao:
            return
        m = COMANDO.match(evento.get("prompt") or "")
        if m:
            verbo, chave = m.group(1).lower(), m.group(2).upper()
            # sessão de gestão orquestra e delega: /executar não troca a chave dela
            if verbo == "executar" and (chave_vigente(sessao) or "").startswith("GESTAO-"):
                return
            gravar(sessao, chave, "comando", Path(evento.get("cwd") or "").name)
    except Exception as e:
        registrar_erro("vincular_sessao", e)  # auxiliar: nunca atrapalha a sessão


if __name__ == "__main__":
    if len(sys.argv) > 1:
        modo_comando(sys.argv[1:])
    else:
        modo_hook()
