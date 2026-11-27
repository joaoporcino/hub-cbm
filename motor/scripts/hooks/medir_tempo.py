"""Hook UserPromptSubmit e Stop: mede o tempo de trabalho de cada sessão, para o benchmark.

Grava uma entrada por sessão em tempo.json, na pasta de registro (ver hubdados.py; arquivo que muda no lugar, com trava e
escrita atômica, porque sessões paralelas gravam ao mesmo tempo):
  {sessao: {chave, primeira, ultima, ativo_segundos, turnos, inicio_turno}}

- UserPromptSubmit abre um turno (turnos += 1, inicio_turno = agora). Se o turno anterior ficou aberto
  (Stop não veio: interrupção), soma o intervalo limitado ao teto de ociosidade.
- Stop fecha o turno e soma a duração dele (o agente estava trabalhando, mesmo que longa).
  Stop sem turno aberto soma o intervalo desde o último evento só se for menor que o teto.
- O tempo ocioso entre um Stop e o próximo prompt nunca é somado.
- chave = atividade associada à sessão no momento do evento (a última vale; vem de sessoes.jsonl).

Duas medidas por atividade (modo --resumo):
  esforço = soma do ativo_segundos das sessões; duração = união dos intervalos [primeira, ultima].
A "Horas:" do /jira-sync continua sendo o tempo humano apontado pelo usuário, nunca esta soma.
Nunca grava o texto da mensagem. Nunca bloqueia: erro vai para hooks-erros.log.

  python scripts/hooks/medir_tempo.py --resumo [CHAVE]
"""

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from registrar_sydle import _Trava, chave_da_sessao, registrar_erro  # põe scripts/lib no sys.path
import hubdados

HUB = hubdados.HUB
TEMPO = hubdados.registro_dir() / "tempo.json"
TETO_OCIOSIDADE = 600  # segundos


def _ler():
    if TEMPO.exists():
        try:
            return json.loads(TEMPO.read_text(encoding="utf-8"))
        except ValueError:
            return {}
    return {}


def _gravar(dados):
    tmp = TEMPO.with_name(f"{TEMPO.name}.{os.getpid()}.{time.monotonic_ns()}.tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    for tentativa in range(50):  # no Windows o replace falha se alguém está abrindo o destino (leitor, antivírus)
        try:
            os.replace(tmp, TEMPO)
            return
        except PermissionError:
            if tentativa == 49:
                raise
            time.sleep(0.02)


def registrar(tipo, sessao, chave, agora=None):
    """Aplica um evento ('prompt' ou 'stop') à entrada da sessão."""
    agora = agora or datetime.now()
    TEMPO.parent.mkdir(parents=True, exist_ok=True)
    with _Trava(TEMPO):
        dados = _ler()
        e = dados.setdefault(sessao, {"chave": chave, "primeira": agora.isoformat(timespec="seconds"),
                                      "ultima": None, "ativo_segundos": 0, "turnos": 0, "inicio_turno": None})
        ref = e.get("inicio_turno") or e.get("ultima")
        delta = (agora - datetime.fromisoformat(ref)).total_seconds() if ref else 0
        if tipo == "prompt":
            if e.get("inicio_turno"):  # turno anterior sem Stop: conta até o teto
                e["ativo_segundos"] += min(max(delta, 0), TETO_OCIOSIDADE)
            e["turnos"] += 1
            e["inicio_turno"] = agora.isoformat(timespec="seconds")
        else:
            if e.get("inicio_turno"):
                e["ativo_segundos"] += max(delta, 0)
            elif ref and 0 <= delta < TETO_OCIOSIDADE:
                e["ativo_segundos"] += delta
            e["inicio_turno"] = None
        e["ativo_segundos"] = round(e["ativo_segundos"])
        e["ultima"] = agora.isoformat(timespec="seconds")
        if chave:
            e["chave"] = chave
        _gravar(dados)


def resumo(chave=None):
    """{chave: {esforco_segundos, duracao_segundos, sessoes}} a partir do tempo.json."""
    por_chave = {}
    for e in _ler().values():
        if chave and e.get("chave") != chave:
            continue
        por_chave.setdefault(e.get("chave") or "SEM-ATIVIDADE", []).append(e)
    saida = {}
    for k, sessoes in por_chave.items():
        intervalos = sorted((datetime.fromisoformat(s["primeira"]), datetime.fromisoformat(s["ultima"]))
                            for s in sessoes if s.get("ultima"))
        uniao, fim_atual = 0.0, None
        for ini, fim in intervalos:
            if fim_atual is None or ini > fim_atual:
                uniao += (fim - ini).total_seconds()
                fim_atual = fim
            elif fim > fim_atual:
                uniao += (fim - fim_atual).total_seconds()
                fim_atual = fim
        saida[k] = {"esforco_segundos": sum(s.get("ativo_segundos", 0) for s in sessoes),
                    "duracao_segundos": round(uniao), "sessoes": len(sessoes)}
    return saida


def main():
    try:
        evento = json.load(sys.stdin)
        sessao = evento.get("session_id")
        nome = evento.get("hook_event_name")
        if not sessao or nome not in ("UserPromptSubmit", "Stop"):
            return
        registrar("prompt" if nome == "UserPromptSubmit" else "stop", sessao, chave_da_sessao(sessao))
    except Exception as e:
        registrar_erro("medir_tempo", e)  # auxiliar: nunca atrapalha a sessão


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--resumo":
        for k, v in sorted(resumo(sys.argv[2] if len(sys.argv) > 2 else None).items()):
            print(f"{k}: esforço {v['esforco_segundos'] / 60:.0f} min · duração "
                  f"{v['duracao_segundos'] / 60:.0f} min · {v['sessoes']} sessão(ões)")
    else:
        main()
