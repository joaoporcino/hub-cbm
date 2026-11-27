"""Hook PostToolUse: registra no notas.md da atividade ativa cada escrita feita pelo MCP do Sydle.

Grava só identificadores (ambiente, ferramenta, classe, objeto, método) e o resultado, nunca os
valores enviados, que podem ter dados pessoais. Só registra se a sessão foi associada a uma atividade
por comando (/atividade ou /executar <CHAVE>, gravado em sessoes.jsonl, na pasta de registro, por
vincular_sessao.py); a atividade ativa global não vale mais. Sem associação, não faz nada.
Leituras (draft inspect, métodos _get/_search/_count etc.) não são registradas.
Chamada feita por subagente (agent_id no payload): a chave do item sai do prompt do Agent que o criou
(cache em agentes.jsonl, na pasta de registro); sem chave no prompt, vale a da sessão pai, com "sem_item".
Nunca bloqueia: erro do próprio hook vai para hooks-erros.log, na pasta de registro (ver hubdados.py).
"""

import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import hubdados  # noqa: E402

try:
    import msvcrt
except ImportError:  # fora do Windows: sem trava (o hub roda no Windows)
    msvcrt = None

HUB = hubdados.HUB
REGISTRO = hubdados.registro_dir() / "sessoes.jsonl"
AGENTES = hubdados.registro_dir() / "agentes.jsonl"
DRAFTS = hubdados.registro_dir() / "drafts.jsonl"
LOG_ERROS = hubdados.registro_dir() / "hooks-erros.log"
SECAO = "## Alterações registradas (automático)"
CHAVES_ID = re.compile(r"(^_?id$|Id$|^method$|^identifier$|^processVersionId$|^taskId$)")
CHAVE_ITEM = re.compile(r"\b(?:GDP|GDAG|AVULSA|HUB|MCP|ERRO|GESTAO)-[A-Za-z0-9_-]*[A-Za-z0-9]\b")
LEITURA_METODO = re.compile(r"^(_get|_search|_count|getDraftForm$|getForm$|getDisplayMethods$)")


def registrar_erro(hook, exc):
    """Anota o erro do hook (nome, tipo e mensagem curta; nunca a entrada) sem propagar nada."""
    try:
        LOG_ERROS.parent.mkdir(parents=True, exist_ok=True)
        msg = " ".join(str(exc).split())[:200]
        linha = f"{datetime.now().isoformat(timespec='seconds')}\t{hook}\t{type(exc).__name__}\t{msg}\n"
        with open(LOG_ERROS, "a", encoding="utf-8") as f:
            f.write(linha)
    except Exception:
        pass  # nem o log pode atrapalhar a ferramenta


def e_leitura(nome, entrada):
    if nome == "sydle_draft" and (entrada or {}).get("action") == "inspect":
        return True
    if nome == "sydle_execute_method" and LEITURA_METODO.match(str((entrada or {}).get("method") or "")):
        return True
    return False


def identificadores(entrada):
    achados = []
    for k, v in (entrada or {}).items():
        if isinstance(v, str) and CHAVES_ID.search(k) and len(v) <= 80:
            achados.append(f"{k}={v}")
    return ", ".join(achados) or "sem identificadores"


def resultado(resposta):
    texto = json.dumps(resposta, ensure_ascii=False) if not isinstance(resposta, str) else resposta
    if re.search(r'\\?"ok\\?"\s*:\s*false|"isError"\s*:\s*true', texto):
        return "erro"
    return "ok"


CLASSE_SYBOX = "000000000000000000000100"  # portabilidade: ok (classe SYBOX, constante da plataforma)
IDENT_SEGURO = re.compile(r"[\w.+:@-]{1,80}")  # pacote, versão e _id: só identificadores curtos, nunca conteúdo


def _json_da_resposta(resposta):
    """Primeiro dict achado na resposta (dict, JSON em texto ou blocos de texto); {} se não houver."""
    if isinstance(resposta, dict):
        if isinstance(resposta.get("content"), list) and "output" not in resposta:
            return _json_da_resposta(resposta["content"])
        return resposta
    if isinstance(resposta, str):
        try:
            d = json.loads(resposta)
        except ValueError:
            return {}
        return d if isinstance(d, dict) else {}
    if isinstance(resposta, list):
        for b in resposta:
            d = _json_da_resposta(b.get("text") if isinstance(b, dict) and "text" in b else b)
            if d:
                return d
    return {}


def artefato_sybox(entrada, resposta):
    """{pacote, versao, artefato} do publish de um SYBOX, só com os campos presentes; só identificadores."""
    if entrada.get("classId") != CLASSE_SYBOX or entrada.get("method") != "publish":
        return {}
    saida = _json_da_resposta(resposta).get("output")
    art = saida.get("artifact") if isinstance(saida, dict) else None
    if not isinstance(art, dict):
        return {}
    achados = {"pacote": art.get("package"), "versao": art.get("version"), "artefato": art.get("_id")}
    return {k: v for k, v in achados.items() if isinstance(v, str) and IDENT_SEGURO.fullmatch(v)}


METACLASSE = "000000000000000000000000"  # portabilidade: ok (metaclasse, constante da plataforma)
ALVO_NOVA = "(nova)"  # classe ainda sem objeto publicado (criação)
ALVO_DESCONHECIDA = "(desconhecida)"
DRAFT_RESP = re.compile(r'draftId\\*"\s*:\s*\\*"([0-9a-fA-F]{24})')


def draft_da_resposta(resposta):
    """draftId (24-hex) devolvido pela resposta de um prepare; None se não achar."""
    try:
        texto = resposta if isinstance(resposta, str) else json.dumps(resposta, ensure_ascii=False)
    except (TypeError, ValueError):
        return None
    m = DRAFT_RESP.search(texto)
    return m.group(1) if m else None


def _mapa_drafts():
    try:
        return [json.loads(l) for l in DRAFTS.read_text(encoding="utf-8").splitlines() if l.strip()]
    except (OSError, ValueError):
        return []


def alvo_da_classe(sessao, entrada, resposta, pegada_anterior):
    """(alvoClassId, origem) da escrita numa classe (classId = metaclasse).

    O prepare traz publishedObjectId (a classe editada) e a resposta traz o draftId: o par vai para
    drafts.jsonl; as chamadas seguintes (patch, publish, replace_chunk) só trazem o draftId e acham o
    alvo ali. Sem o mapa, vale o último prepare da mesma sessão na pegada (origem "inferido").
    """
    publicado = entrada.get("publishedObjectId")
    draft = entrada.get("draftId")
    if entrada.get("action") == "prepare":
        alvo = publicado if isinstance(publicado, str) and publicado else ALVO_NOVA
        novo = draft_da_resposta(resposta)
        if novo:
            DRAFTS.parent.mkdir(parents=True, exist_ok=True)
            with open(DRAFTS, "a", encoding="utf-8") as f:
                f.write(json.dumps({"sessao": sessao, "draftId": novo, "alvo": alvo}, ensure_ascii=False) + "\n")
        return alvo, ("entrada" if alvo != ALVO_NOVA else "nova")
    if isinstance(publicado, str) and publicado:
        return publicado, "entrada"
    if isinstance(draft, str) and draft:
        for d in reversed(_mapa_drafts()):
            if d.get("sessao") == sessao and d.get("draftId") == draft:
                return d["alvo"], "mapa"
    for p in reversed(pegada_anterior):
        if p.get("sessao") == sessao and p.get("classId") == METACLASSE and p.get("action") == "prepare":
            return p.get("alvoClassId") or p.get("publishedObjectId") or ALVO_NOVA, "inferido"
    return ALVO_DESCONHECIDA, "desconhecido"


def _ler_pegada(caminho):
    try:
        return [json.loads(l) for l in caminho.read_text(encoding="utf-8").splitlines()[-200:] if l.strip()]
    except (OSError, ValueError):
        return []


ORIGENS_VALIDAS = ("comando", "corrigido", "ia", "avulsa")
SEM_ATIVIDADE = "SEM-ATIVIDADE"  # o usuário decidiu que a sessão não tem atividade: não registra nem pergunta


def chave_da_sessao(sessao):
    """Chave da atividade associada à sessão (comando do usuário ou associação confirmada); None se não houver."""
    if not sessao or not REGISTRO.exists():
        return None
    chave = None
    for linha in REGISTRO.read_text(encoding="utf-8").splitlines():
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        if d.get("sessao") == sessao and d.get("origem") in ORIGENS_VALIDAS and d.get("chave"):
            chave = d["chave"]  # a última associação da sessão vale
    return chave


def notas_da_chave(chave):
    """notas.md da atividade ou chamado com essa chave; None se não existir."""
    if not chave or not re.fullmatch(r"[A-Za-z0-9_-]+", chave):
        return None
    raiz = hubdados.dados_dir() or HUB  # HUB pode ser trocado (testes); dados configurados vencem
    for padrao in (f"atividades/*/{chave}/notas.md", f"chamados/{chave}/notas.md"):
        achados = sorted(raiz.glob(padrao))
        if achados:
            return achados[0]
    return None


def notas_da_sessao(sessao):
    """notas.md da atividade associada à sessão; None se não houver."""
    return notas_da_chave(chave_da_sessao(sessao))


# --- subagentes: chave do item pelo prompt do Agent ---------------------------------------------

def _cache_agente(sessao, agent_id):
    """(achou, chave) do cache agentes.jsonl; a última linha do par vale."""
    achou, chave = False, None
    if AGENTES.exists():
        for linha in AGENTES.read_text(encoding="utf-8").splitlines():
            try:
                d = json.loads(linha)
            except ValueError:
                continue
            if d.get("sessao") == sessao and d.get("agent_id") == agent_id:
                achou, chave = True, d.get("chave")
    return achou, chave


def _prompt_do_agent(transcript, tool_use_id):
    """Prompt do tool_use com esse id na transcrição do pai (lê por linhas e para ao achar)."""
    with open(transcript, encoding="utf-8", errors="replace") as f:
        for linha in f:
            if tool_use_id not in linha:
                continue
            try:
                d = json.loads(linha)
            except ValueError:
                continue
            conteudo = (d.get("message") or {}).get("content")
            for bloco in conteudo if isinstance(conteudo, list) else []:
                if isinstance(bloco, dict) and bloco.get("type") == "tool_use" and bloco.get("id") == tool_use_id:
                    prompt = (bloco.get("input") or {}).get("prompt")
                    return prompt if isinstance(prompt, str) else ""
    return None


def chave_do_agente(evento):
    """Chave do item do subagente (primeira chave do hub no prompt do Agent); None se não achar."""
    sessao, agent_id = evento.get("session_id"), evento.get("agent_id")
    achou, chave = _cache_agente(sessao, agent_id)
    if achou:
        return chave
    chave = None
    transcript = evento.get("transcript_path")
    if transcript and sessao and agent_id:
        meta = Path(transcript).parent / sessao / "subagents" / f"agent-{agent_id}.meta.json"
        if meta.exists():
            tool_use_id = json.loads(meta.read_text(encoding="utf-8")).get("toolUseId")
            prompt = _prompt_do_agent(transcript, tool_use_id) if tool_use_id else None
            m = CHAVE_ITEM.search(prompt or "")
            if m and notas_da_chave(m.group(0)):
                chave = m.group(0)
    AGENTES.parent.mkdir(parents=True, exist_ok=True)
    with open(AGENTES, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), "sessao": sessao,
                            "agent_id": agent_id, "chave": chave}, ensure_ascii=False) + "\n")
    return chave


# --- gravação ----------------------------------------------------------------------------------

class _Trava:
    """Trava de arquivo (.lock ao lado do notas.md) com timeout curto; sem trava se não conseguir."""

    def __init__(self, caminho, timeout=5.0):
        self.caminho, self.timeout, self.f = Path(str(caminho) + ".lock"), timeout, None

    def __enter__(self):
        if msvcrt is None:
            return self
        self.f = open(self.caminho, "a+b")
        if os.path.getsize(self.caminho) == 0:
            self.f.write(b"0")
            self.f.flush()
        fim = time.monotonic() + self.timeout
        while True:
            try:
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
                return self
            except OSError:
                if time.monotonic() >= fim:
                    return self  # melhor registrar sem trava do que perder a linha
                time.sleep(0.02)

    def __exit__(self, *a):
        if self.f:
            try:
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            self.f.close()


def anexar_linha_notas(notas, linha):
    """Acrescenta a linha à seção automática do notas.md (trava + escrita atômica)."""
    with _Trava(notas):
        texto = notas.read_text(encoding="utf-8").rstrip("\n")
        if SECAO not in texto:
            texto += f"\n\n{SECAO}\n"
        antes, depois = texto.split(SECAO, 1)
        proxima = re.search(r"^## ", depois, re.M)
        corpo, resto = (depois[:proxima.start()], depois[proxima.start():]) if proxima else (depois, "")
        corpo = corpo.rstrip("\n") + "\n" + linha + "\n"
        tmp = notas.with_name(f"{notas.name}.{os.getpid()}.{time.monotonic_ns()}.tmp")
        tmp.write_text(antes + SECAO + corpo + ("\n" + resto if resto else ""), encoding="utf-8")
        os.replace(tmp, notas)


def main():
    try:
        evento = json.load(sys.stdin)
        sessao = evento.get("session_id")
        chave_pai = chave_da_sessao(sessao)
        if not chave_pai:
            return
        m = re.match(r"mcp__sydle-(\w+)__(\w+)", evento.get("tool_name", ""))
        if not m:
            return
        entrada = evento.get("tool_input") or {}
        if e_leitura(m.group(2), entrada):
            return
        agent_id, chave, sem_item = evento.get("agent_id"), chave_pai, False
        if agent_id:
            chave = chave_do_agente(evento)
            if not chave:
                chave, sem_item = chave_pai, True
        notas = notas_da_chave(chave)
        if not notas:
            return
        agora = datetime.now()
        res = resultado(evento.get("tool_response"))
        extra = artefato_sybox(entrada, evento.get("tool_response")) if res == "ok" else {}
        ids = identificadores(entrada)
        if extra:
            ids = ", ".join(([ids] if ids != "sem identificadores" else []) + [f"{k}={v}" for k, v in extra.items()])
        linha = f"- {agora:%Y-%m-%d %H:%M} · {m.group(1)} · {m.group(2)} · {ids} · {res}"
        pegada = {"ts": agora.isoformat(timespec="seconds"), "sessao": sessao,
                  "ambiente": m.group(1), "ferramenta": m.group(2), "resultado": res,
                  **{k: v for k, v in entrada.items()
                     if isinstance(v, str) and CHAVES_ID.search(k) and len(v) <= 80},
                  **({"action": entrada["action"]} if isinstance(entrada.get("action"), str) else {}),
                  **extra,
                  **({"agent_id": agent_id, "agent_type": evento.get("agent_type"),
                      "chave": chave} if agent_id else {}),
                  **({"sem_item": True} if sem_item else {})}
        arq_pegada = notas.parent / "pegada.jsonl"
        if entrada.get("classId") == METACLASSE:
            alvo, origem_alvo = alvo_da_classe(sessao, entrada, evento.get("tool_response"), _ler_pegada(arq_pegada))
            pegada.update({"alvoClassId": alvo, "alvoOrigem": origem_alvo})
        with open(arq_pegada, "a", encoding="utf-8") as f:
            f.write(json.dumps(pegada, ensure_ascii=False) + "\n")
        anexar_linha_notas(notas, linha)
    except Exception as e:
        registrar_erro("registrar_sydle", e)  # o registro é auxiliar: nunca atrapalha a ferramenta


if __name__ == "__main__":
    main()
