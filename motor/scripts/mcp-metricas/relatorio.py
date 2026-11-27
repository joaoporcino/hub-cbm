#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Relatório de qualidade do uso dos MCPs pela IA (somente leitura, sem rede).

Fontes:
  - audit do MCP Sydle: ~/.sydle/mcp/workspace/.sydle/audit/audit-AAAA-MM-DD.jsonl
  - transcrições do Claude Code: ~/.claude/projects/**/*.jsonl (chamadas de MCP, usage
    de tokens por message.id; subagentes em subpastas subagents/ ou isSidechain)
  - registro de sessões: sessoes.jsonl na pasta de registro (ver hubdados.py) ({ts, sessao, chave}).
    Fonte principal do vínculo sessão -> atividade; a chave vigente é a do ts mais
    recente anterior à chamada/mensagem.
  - heurística (só para sessões sem registro): blocos automáticos das notas (só datas)
    em atividades/ e chamados/, com janela de ±120 s.
  - pegada.jsonl ao lado de cada notas.md (escritas no Sydle): só contagens.

Escrita Sydle: falha = campo ok False ou resultado em {erro, error, falha, failed, fail}.
Tokens: total = entrada + saída + cache lido + cache criado. Uma mensagem (message.id)
conta uma vez; entre as linhas do mesmo id vale o maior valor de cada campo.

Privacidade: não grava valores de args/input, prompts, trechos de resultado nem ids
de objetos do Sydle (pegada é lida só para contagem). Mensagens de erro passam pelo
filtro sensivel.py e são normalizadas antes de sair.

Uso:
  python scripts/mcp-metricas/relatorio.py [--desde AAAA-MM-DD] [--ate AAAA-MM-DD]
                                           [--saida arquivo.md] [--comparar anterior.md]
"""
import argparse
import bisect
import json
import math
import os
import re
import statistics
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path

HUB = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(HUB / "scripts" / "filtro"))
sys.path.insert(0, str(HUB / "scripts" / "lib"))
import hubdados  # noqa: E402
from sensivel import mascarar  # noqa: E402

AUDIT_DIR = Path.home() / ".sydle" / "mcp" / "workspace" / ".sydle" / "audit"
PROJETOS_DIR = Path.home() / ".claude" / "projects"
REGISTRO = hubdados.registro_dir() / "sessoes.jsonl"
SERVIDORES = ["sydle-dev", "sydle-hom", "sydle-prd", "claude_ai_Atlassian", "botcity-mcp"]
BUSCA = {"sydle_search_instance", "sydle_search_code", "sydle_content_search", "searchJiraIssuesUsingJql"}
LEITURA = {"sydle_get", "sydle_content_view", "sydle_response_view", "getJiraIssue"}
JANELA_S = 120
LIMITE_RESPOSTA = 20000
SECAO_AUTO = "## Alterações registradas (automático)"
HEX24 = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{24}(?![0-9a-fA-F])")
UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
ESCRITA_ERRO = {"erro", "error", "falha", "failed", "fail"}
TOK = ("ent", "sai", "cl", "cc")
SEM = "sem atividade"
# vínculos por herança da atividade ativa global: a regra atual não permite mais; ficam no arquivo, mas não contam
ORIGENS_IGNORADAS = {"ativa-global"}


# ---------------------------------------------------------------- utilitários

def sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").lower()


def parse_ts(valor):
    """ISO com Z (UTC) -> datetime naive no fuso local. Sem fuso: tratado como local."""
    if not isinstance(valor, str) or not valor:
        return None
    try:
        d = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is not None:
        d = d.astimezone().replace(tzinfo=None)
    return d


def separar_nome(nome):
    """mcp__<servidor>__<ferramenta> -> (grupo, servidor, ferramenta, rótulo)."""
    srv, _, ferr = nome[len("mcp__"):].partition("__")
    if srv.startswith("plugin_botcity"):
        srv = "botcity-mcp"
    grupo = srv if srv in SERVIDORES else "outros"
    return grupo, srv, ferr, f"{srv}/{ferr}"


def texto_do_conteudo(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(i.get("text", "") for i in c if isinstance(i, dict) and isinstance(i.get("text"), str))
    return ""


def normalizar(msg):
    """Mensagem de erro segura para o relatório: sem dados, ids nem números longos."""
    s = str(msg)
    try:
        s = mascarar(s)[0]
    except Exception:  # filtro indisponível: não arrisca a mensagem crua
        s = "(mensagem omitida)"
    s = re.sub(r"\s+", " ", s).strip()
    if "{" in s:
        pre = s[: s.index("{")].strip(" :-[")
        s = (pre + " [...]") if pre else "(resposta JSON sem mensagem)"
    s = re.sub(r"https?://\S+", "<url>", s)
    s = UUID.sub("<uuid>", s)
    s = HEX24.sub("<id>", s)
    s = re.sub(r"\d{5,}", "<n>", s)
    return s[:120].replace("|", "/")


def redigir_final(texto):
    """Última barreira: nenhum ObjectId de 24 hex sai no relatório."""
    achados = len(HEX24.findall(texto))
    return HEX24.sub("<id>", texto), achados


def fmt_int(x):
    if x is None:
        return "—"
    return f"{round(x):,}".replace(",", ".")


def fmt_pct(parte, total):
    if not total:
        return "—"
    return f"{100 * parte / total:.1f}%".replace(".", ",")


def mediana(v):
    return statistics.median(v) if v else None


def p95(v):
    if not v:
        return None
    s = sorted(v)
    return s[max(0, math.ceil(0.95 * len(s)) - 1)]


def maximo(v):
    return max(v) if v else None


def top_txt(contador, k=5):
    itens = contador.most_common(k)
    return ", ".join(f"{a} ({b})" for a, b in itens) if itens else "nenhuma"


def txt_lista(itens, k=3):
    itens = sorted(itens)
    if not itens:
        return SEM
    return ", ".join(itens[:k]) + (f" +{len(itens) - k}" if len(itens) > k else "")


def total_tok(m):
    return m["ent"] + m["sai"] + m["cl"] + m["cc"]


def rotulo(chave, origem):
    return f"{chave} (heurística)" if origem == "heurística" else chave


# ---------------------------------------------------------------- leitura das fontes

def ler_audit(ini, fim):
    regs, arquivos = [], 0
    if not AUDIT_DIR.is_dir():
        return regs, arquivos
    for p in sorted(AUDIT_DIR.glob("audit-*.jsonl")):
        m = re.search(r"(\d{4}-\d{2}-\d{2})", p.name)
        if m:
            d = date.fromisoformat(m.group(1))
            if d < (ini - timedelta(days=1)).date() or d > fim.date():
                continue
        try:
            fh = open(p, encoding="utf-8", errors="replace")
        except OSError:
            continue
        arquivos += 1
        with fh:
            for linha in fh:
                try:
                    r = json.loads(linha)
                except ValueError:
                    continue
                t = parse_ts(r.get("timestamp"))
                if t is None or not (ini <= t < fim):
                    continue
                g = r.get("guardrail") or {}
                dur = r.get("durationMs")
                regs.append({
                    "tool": r.get("tool") or "?",
                    "ok": r.get("success") is True,
                    "dur": dur if isinstance(dur, (int, float)) else None,
                    "bloqueado": g.get("allowed") is False,
                })
    return regs, arquivos


def ler_transcricoes():
    """Devolve (usos, resultados, nº de arquivos). Sem campos de valor: só o necessário."""
    usos, resultados, arquivos = {}, {}, 0
    for raiz, _, nomes in os.walk(PROJETOS_DIR):
        for nome in nomes:
            if not nome.endswith(".jsonl"):
                continue
            caminho = os.path.join(raiz, nome)
            try:
                fh = open(caminho, encoding="utf-8", errors="replace")
            except OSError:
                continue
            arquivos += 1
            with fh:
                for linha in fh:
                    if "tool_use" not in linha:
                        continue
                    try:
                        e = json.loads(linha)
                    except ValueError:
                        continue
                    conteudo = (e.get("message") or {}).get("content")
                    if not isinstance(conteudo, list):
                        continue
                    ts = parse_ts(e.get("timestamp"))
                    sessao = e.get("sessionId") or nome
                    for x in conteudo:
                        if not isinstance(x, dict):
                            continue
                        if x.get("type") == "tool_use":
                            nm = x.get("name") or ""
                            if not nm.startswith("mcp__"):
                                continue
                            entrada = x.get("input") if isinstance(x.get("input"), dict) else {}
                            usos[x.get("id")] = {
                                "nome": nm, "ts": ts, "sessao": sessao,
                                "sem_fields": "fields" not in entrada,  # só a presença da chave
                            }
                        elif x.get("type") == "tool_result":
                            resultados[x.get("tool_use_id")] = {
                                "texto": texto_do_conteudo(x.get("content")),
                                "erro": bool(x.get("is_error")),
                            }
    return usos, resultados, arquivos


def ler_tokens():
    """Uma entrada por message.id (maior valor de cada campo entre as linhas do mesmo id).

    Devolve (mensagens, nº de arquivos). O filtro de período é feito depois.
    """
    msgs, sem_id, arquivos = {}, 0, 0
    for raiz, _, nomes in os.walk(PROJETOS_DIR):
        de_subagente = "subagents" in Path(raiz).parts
        for nome in nomes:
            if not nome.endswith(".jsonl"):
                continue
            try:
                fh = open(os.path.join(raiz, nome), encoding="utf-8", errors="replace")
            except OSError:
                continue
            arquivos += 1
            with fh:
                for linha in fh:
                    if '"usage"' not in linha:
                        continue
                    try:
                        e = json.loads(linha)
                    except ValueError:
                        continue
                    m = e.get("message")
                    u = m.get("usage") if isinstance(m, dict) else None
                    if not isinstance(u, dict):
                        continue
                    mid = m.get("id")
                    if not isinstance(mid, str) or not mid:
                        sem_id += 1
                        mid = ("sem-id", sem_id)

                    def num(k):
                        v = u.get(k)
                        return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0

                    atual = {
                        "ts": parse_ts(e.get("timestamp")),
                        "sessao": e.get("sessionId") or nome,
                        "modelo": m.get("model") if isinstance(m.get("model"), str) else "desconhecido",
                        "ent": num("input_tokens"), "sai": num("output_tokens"),
                        "cl": num("cache_read_input_tokens"), "cc": num("cache_creation_input_tokens"),
                        "sub": bool(e.get("isSidechain")) or de_subagente,
                    }
                    if mid in msgs:
                        ant = msgs[mid]
                        for k in TOK:
                            ant[k] = max(ant[k], atual[k])
                        ant["sub"] = ant["sub"] or atual["sub"]
                        if ant["ts"] is None:
                            ant["ts"] = atual["ts"]
                    else:
                        msgs[mid] = atual
    return list(msgs.values()), arquivos


def montar_chamadas(usos, resultados, ini, fim):
    chamadas = []
    for id_, u in usos.items():
        t = u["ts"]
        if t is None or not (ini <= t < fim):
            continue
        r = resultados.get(id_)
        texto = r["texto"] if r else None
        falhou = bool(r and r["erro"])
        msg = None
        if texto is not None and texto.lstrip().startswith("{"):
            try:
                j = json.loads(texto)
            except ValueError:
                j = None
            if isinstance(j, dict) and j.get("ok") is False:
                falhou = True
                msg = j.get("error") or texto
        if falhou and msg is None:
            msg = texto or "(sem mensagem)"
        tb = sem_acento(texto or "")
        grupo, srv, ferr, rot = separar_nome(u["nome"])
        chamadas.append({
            "nome": u["nome"], "grupo": grupo, "srv": srv, "ferr": ferr, "rotulo": rot,
            "sessao": u["sessao"], "ts": t, "sem_fields": u["sem_fields"],
            "tam": len(texto) if texto is not None else None,
            "falhou": falhou, "msg": str(msg) if falhou else None,
            "inexistente": ("tool desconhecida" in tb) or ("foi removida" in tb),
        })
    return chamadas


def ler_registro():
    """sessao -> ([datas ordenadas], [chaves]) a partir de registro/sessoes.jsonl (sem as origens ignoradas)."""
    brutos = defaultdict(list)
    if not REGISTRO.is_file():
        return {}
    try:
        fh = open(REGISTRO, encoding="utf-8", errors="replace")
    except OSError:
        return {}
    with fh:
        for linha in fh:
            try:
                r = json.loads(linha)
            except ValueError:
                continue
            if not isinstance(r, dict):
                continue
            t, s, c = parse_ts(r.get("ts")), r.get("sessao"), r.get("chave")
            if t is None or not isinstance(s, str) or not isinstance(c, str) or not c:
                continue
            if r.get("origem") in ORIGENS_IGNORADAS:
                continue
            brutos[s].append((t, c))
    reg = {}
    for s, pares in brutos.items():
        pares.sort(key=lambda p: p[0])
        reg[s] = ([p[0] for p in pares], [p[1] for p in pares])
    return reg


def atribuir(sessao, ts, registro, heur):
    """(chave, origem). Com registro: chave vigente pelo ts mais recente anterior; antes do
    primeiro registro da sessão, usa a primeira chave. Sem registro: heurística."""
    if sessao in registro:
        datas, chaves = registro[sessao]
        i = bisect.bisect_right(datas, ts) - 1 if ts is not None else -1
        return chaves[max(i, 0)], "registro"
    chave = heur.get(sessao, SEM)
    return chave, (SEM if chave == SEM else "heurística")


def ler_atividades():
    """Chave -> lista de datetimes (locais) dos registros automáticos do hook. Só datas."""
    entradas = defaultdict(list)
    notas = list(hubdados.atividades_dir().glob("sprint-*/*/notas.md")) + list(hubdados.chamados_dir().glob("*/notas.md"))
    for p in notas:
        dentro = False
        try:
            linhas = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for linha in linhas:
            if linha.startswith("## "):
                dentro = linha.strip() == SECAO_AUTO
                continue
            if dentro:
                m = re.match(r"- (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) ·", linha)
                if m:
                    entradas[p.parent.name].append(datetime.strptime(m.group(1), "%Y-%m-%d %H:%M"))
    return entradas


def ler_pegadas(ini, fim):
    """Chave da atividade -> {escritas, falhas, classes}. Só contagens; ids não saem daqui."""
    res = {}
    pastas = list(hubdados.atividades_dir().glob("sprint-*/*")) + list(hubdados.chamados_dir().glob("*"))
    for pasta in pastas:
        p = pasta / "pegada.jsonl"
        if not p.is_file():
            continue
        try:
            fh = open(p, encoding="utf-8", errors="replace")
        except OSError:
            continue
        esc = fal = 0
        classes = set()
        with fh:
            for linha in fh:
                try:
                    r = json.loads(linha)
                except ValueError:
                    continue
                if not isinstance(r, dict):
                    continue
                t = parse_ts(r.get("ts"))
                if t is None or not (ini <= t < fim):
                    continue
                esc += 1
                resultado = str(r.get("resultado") or "").strip().lower()
                if r.get("ok") is False or resultado in ESCRITA_ERRO:
                    fal += 1
                cid = r.get("classId")
                if isinstance(cid, str) and cid:
                    classes.add(cid)
        if esc:
            res[pasta.name] = {"escritas": esc, "falhas": fal, "classes": classes}
    return res


def associar_atividades(janelas, entradas):
    """Heurística (fallback): a sessão vai para a atividade com mais registros de escrita Sydle na sua janela (±120 s)."""
    mapa = {}
    folga = timedelta(seconds=JANELA_S)
    for sessao, (ini_s, fim_s) in janelas.items():
        melhor, hits = SEM, 0
        for chave in sorted(entradas):
            n = sum(1 for t in entradas[chave] if ini_s - folga <= t <= fim_s + folga)
            if n > hits:
                melhor, hits = chave, n
        mapa[sessao] = melhor
    return mapa


def sinais_de_rodeio(chamadas):
    por_sessao = defaultdict(list)
    for c in chamadas:
        por_sessao[c["sessao"]].append(c)
    rod_sessao = Counter()
    a_ferr, c_ferr, d1_ferr = Counter(), Counter(), Counter()
    a = b = c_n = d1 = d2 = 0
    for sessao, lst in por_sessao.items():
        lst.sort(key=lambda x: x["ts"])
        for i, x in enumerate(lst):
            if not x["falhou"]:
                continue
            for y in lst[i + 1:]:
                if (y["ts"] - x["ts"]).total_seconds() > JANELA_S:
                    break
                if y["nome"] == x["nome"]:
                    a += 1
                    a_ferr[x["rotulo"]] += 1
                    rod_sessao[sessao] += 1
                    break
        n_busca = 0
        for x in lst:
            if x["ferr"] in LEITURA:
                break
            if x["ferr"] in BUSCA:
                n_busca += 1
        if n_busca >= 3:
            b += 1
            rod_sessao[sessao] += 1
    for x in chamadas:
        if x["inexistente"]:
            c_n += 1
            c_ferr[x["rotulo"]] += 1
            rod_sessao[x["sessao"]] += 1
        if x["tam"] is not None and x["tam"] > LIMITE_RESPOSTA:
            d1 += 1
            d1_ferr[x["rotulo"]] += 1
            rod_sessao[x["sessao"]] += 1
        if x["ferr"] == "searchJiraIssuesUsingJql" and x["sem_fields"]:
            d2 += 1
            rod_sessao[x["sessao"]] += 1
    resumo = {
        "falha_repetida": a, "busca_antes_de_leitura": b, "ferramenta_inexistente": c_n,
        "resposta_acima_de_20k": d1, "jira_busca_sem_fields": d2,
        "total": a + b + c_n + d1 + d2,
    }
    ferr = {"falha_repetida": a_ferr, "ferramenta_inexistente": c_ferr, "resposta_acima_de_20k": d1_ferr}
    return resumo, ferr, rod_sessao


def comparar(atual, caminho):
    try:
        txt = Path(caminho).read_text(encoding="utf-8")
    except OSError as e:
        print(f"Não consegui ler o relatório anterior: {e}", file=sys.stderr)
        sys.exit(2)
    blocos = re.findall(r"```json\n(.*?)\n```", txt, re.S)
    if not blocos:
        print("O relatório anterior não tem o bloco JSON de métricas.", file=sys.stderr)
        sys.exit(2)
    ant = json.loads(blocos[-1])
    linhas = ["| Métrica | Anterior | Atual | Variação |", "|---|---:|---:|---:|"]
    chaves = [
        ("Chamadas", "chamadas", None),
        ("Taxa de falha (%)", "taxa_falha_pct", "pp"),
        ("Tamanho mediano (caracteres)", "tamanho_mediana", None),
        ("Tamanho p95 (caracteres)", "tamanho_p95", None),
        ("Rodeios (total)", ("rodeios", "total"), None),
        ("Tokens (total)", ("tokens", "total"), None),
        ("Tokens em subagentes", ("tokens", "subagentes"), None),
        ("Escritas Sydle (total)", ("escritas_sydle", "total"), None),
    ]
    for rotulo_, chave, tipo in chaves:
        va = ant.get(chave) if isinstance(chave, str) else (ant.get(chave[0]) or {}).get(chave[1])
        vb = atual.get(chave) if isinstance(chave, str) else (atual.get(chave[0]) or {}).get(chave[1])
        if va is None or vb is None:
            linhas.append(f"| {rotulo_} | {va if va is not None else '—'} | {vb if vb is not None else '—'} | — |")
            continue
        delta = vb - va
        sinal = "+" if delta > 0 else ""
        dtxt = f"{sinal}{delta:.1f} pp".replace(".", ",") if tipo == "pp" else f"{sinal}{round(delta)}"
        linhas.append(f"| {rotulo_} | {va} | {vb} | {dtxt} |")
    return "\n".join(linhas)


# ---------------------------------------------------------------- relatório

def construir(args):
    desde = date.fromisoformat(args.desde) if args.desde else date.today() - timedelta(days=7)
    ate = date.fromisoformat(args.ate) if args.ate else date.today()
    if ate < desde:
        print("--ate é anterior a --desde.", file=sys.stderr)
        sys.exit(2)
    ini = datetime.combine(desde, time.min)
    fim = datetime.combine(ate + timedelta(days=1), time.min)

    audit, n_audit_arq = ler_audit(ini, fim)
    usos, resultados, n_tr_arq = ler_transcricoes()
    chamadas = montar_chamadas(usos, resultados, ini, fim)
    entradas = ler_atividades()
    registro = ler_registro()
    msgs_todas, n_tok_arq = ler_tokens()
    msgs = [m for m in msgs_todas if m["ts"] is not None and ini <= m["ts"] < fim]
    pegadas = ler_pegadas(ini, fim)

    # janelas por sessão (chamadas de MCP) e, para a heurística, também as de tokens
    janelas = {}
    for c in chamadas:
        s = c["sessao"]
        if s in janelas:
            janelas[s] = (min(janelas[s][0], c["ts"]), max(janelas[s][1], c["ts"]))
        else:
            janelas[s] = (c["ts"], c["ts"])
    janelas_todas = dict(janelas)
    for m in msgs:
        s = m["sessao"]
        if s in janelas_todas:
            janelas_todas[s] = (min(janelas_todas[s][0], m["ts"]), max(janelas_todas[s][1], m["ts"]))
        else:
            janelas_todas[s] = (m["ts"], m["ts"])
    heur = associar_atividades({s: w for s, w in janelas_todas.items() if s not in registro}, entradas)

    for c in chamadas:
        c["chave"], c["origem"] = atribuir(c["sessao"], c["ts"], registro, heur)
    for m in msgs:
        m["chave"], m["origem"] = atribuir(m["sessao"], m["ts"], registro, heur)

    def origem_sessao(s):
        if s in registro:
            return "registro"
        return "heurística" if heur.get(s, SEM) != SEM else SEM

    n_reg = sum(1 for s in janelas if origem_sessao(s) == "registro")
    n_heu = sum(1 for s in janelas if origem_sessao(s) == "heurística")
    n_sem = len(janelas) - n_reg - n_heu

    rodeio, rodeio_ferr, rod_sessao = sinais_de_rodeio(chamadas)

    total = len(chamadas)
    com_res = [c for c in chamadas if c["tam"] is not None]
    falhas = [c for c in chamadas if c["falhou"]]
    tams = [c["tam"] for c in com_res]
    t_med, t_p95, t_max = mediana(tams), p95(tams), maximo(tams)
    taxa = round(100 * len(falhas) / total, 2) if total else 0.0

    # tokens
    tot = {k: sum(m[k] for m in msgs) for k in TOK}
    tot_geral = sum(total_tok(m) for m in msgs)
    tot_sub = sum(total_tok(m) for m in msgs if m["sub"])
    n_sub_msgs = sum(1 for m in msgs if m["sub"])
    por_modelo = defaultdict(lambda: {k: 0 for k in TOK})
    for m in msgs:
        for k in TOK:
            por_modelo[m["modelo"]][k] += m[k]
    tok_sessao = defaultdict(lambda: {"total": 0, "sub": 0, "ini": None, "rot": set()})
    tok_ativ = defaultdict(lambda: {"msgs": 0, "total": 0, "sub": 0, "sess": set()})
    for m in msgs:
        t = total_tok(m)
        rot = rotulo(m["chave"], m["origem"])
        d = tok_sessao[m["sessao"]]
        d["total"] += t
        d["sub"] += t if m["sub"] else 0
        d["ini"] = m["ts"] if d["ini"] is None else min(d["ini"], m["ts"])
        d["rot"].add(rot)
        a = tok_ativ[rot]
        a["msgs"] += 1
        a["total"] += t
        a["sub"] += t if m["sub"] else 0
        a["sess"].add(m["sessao"])

    # escritas Sydle (pegada)
    esc_total = sum(v["escritas"] for v in pegadas.values())
    esc_falhas = sum(v["falhas"] for v in pegadas.values())
    classes_total = len(set().union(*(v["classes"] for v in pegadas.values()))) if pegadas else 0

    # audit por ferramenta
    aud_n, aud_dur, aud_falha = Counter(), defaultdict(list), Counter()
    for a in audit:
        aud_n[a["tool"]] += 1
        if not a["ok"]:
            aud_falha[a["tool"]] += 1
        if a["dur"] is not None:
            aud_dur[a["tool"]].append(a["dur"])
    aud_bloq = sum(1 for a in audit if a["bloqueado"])
    aud_falhas = sum(1 for a in audit if not a["ok"])
    aud_todas_dur = [a["dur"] for a in audit if a["dur"] is not None]

    def linha_stats(lst):
        tams_l = [c["tam"] for c in lst if c["tam"] is not None]
        return {
            "n": len(lst), "f": sum(1 for c in lst if c["falhou"]),
            "med": mediana(tams_l), "p95": p95(tams_l), "max": maximo(tams_l),
        }

    por_grupo = defaultdict(list)
    por_ferr = defaultdict(list)
    for c in chamadas:
        por_grupo[c["grupo"]].append(c)
        por_ferr[c["rotulo"]].append(c)

    bloco = {
        "periodo": {"desde": desde.isoformat(), "ate": ate.isoformat()},
        "chamadas": total,
        "falhas": len(falhas),
        "taxa_falha_pct": taxa,
        "tamanho_mediana": round(t_med) if t_med is not None else None,
        "tamanho_p95": t_p95,
        "tamanho_max": t_max,
        "sessoes": len(janelas),
        "rodeios": rodeio,
        "ferramentas": {r: {"chamadas": len(por_ferr[r]), "falhas": sum(1 for c in por_ferr[r] if c["falhou"])}
                        for r in por_ferr},
        "tokens": {
            "total": tot_geral, "subagentes": tot_sub, "mensagens": len(msgs),
            "por_modelo": {
                mod: {"entrada": v["ent"], "saida": v["sai"], "cache_lido": v["cl"],
                      "cache_criado": v["cc"], "total": sum(v.values())}
                for mod, v in sorted(por_modelo.items()) if sum(v.values())
            },
        },
        "vinculo": {"sessoes_registro": n_reg, "sessoes_heuristica": n_heu, "sessoes_sem_atividade": n_sem},
        "escritas_sydle": {
            "total": esc_total, "falhas": esc_falhas, "classes_distintas": classes_total,
            "atividades": {k: {"escritas": v["escritas"], "falhas": v["falhas"], "classes": len(v["classes"])}
                           for k, v in sorted(pegadas.items())},
        },
    }

    L = []
    L.append("---")
    L.append(f'title: "Métricas de uso dos MCPs {desde:%Y-%m-%d} a {ate:%Y-%m-%d}"')
    L.append(f'summary: "Chamadas, falhas, tamanho de respostas, rodeios, tokens, escritas Sydle e atividades dos MCPs Sydle, Jira, BotCity e outros, medidos pelo audit, pelas transcrições do Claude Code e pelas pegadas das atividades."')
    L.append('when_to_read: "Ao avaliar a qualidade do uso dos MCPs pela IA, o consumo de tokens (inclusive subagentes), comparar semanas ou procurar ferramentas com muitas falhas ou respostas grandes."')
    L.append("keywords: [mcp, sydle, metricas, falhas, rodeio, tokens, subagentes, audit, transcricoes, pegada]")
    L.append("---")
    L.append("")
    L.append(f"# Métricas de uso dos MCPs: {desde:%d/%m/%Y} a {ate:%d/%m/%Y}")
    L.append("")
    top3 = Counter(c["rotulo"] for c in chamadas).most_common(3)
    top3_txt = ", ".join(f"{a} ({b})" for a, b in top3) if top3 else "nenhuma"
    top_erro = Counter(normalizar(c["msg"]) for c in falhas).most_common(1)
    top_erro_txt = top_erro[0][0] if top_erro else "nenhum"
    maior = max(com_res, key=lambda c: c["tam"]) if com_res else None
    maior_txt = f"{maior['rotulo']} ({fmt_int(maior['tam'])} caracteres)" if maior else "—"
    L.append("> [!TIP] **TL;DR / Consulta Rápida:**")
    L.append(f"> - **Volume:** {fmt_int(total)} chamadas de MCP em {fmt_int(len(janelas))} sessões. Mais usadas: {top3_txt}.")
    L.append(f"> - **Falhas:** {fmt_int(len(falhas))} ({fmt_pct(len(falhas), total)}). Erro mais frequente: {top_erro_txt}.")
    L.append(f"> - **Respostas (caracteres):** mediana {fmt_int(t_med)}, p95 {fmt_int(t_p95)}, máximo {fmt_int(t_max)}. Maior: {maior_txt}.")
    L.append(f"> - **Rodeios:** {fmt_int(rodeio['total'])} sinais (falha repetida {rodeio['falha_repetida']}, "
             f"3+ buscas antes de leitura em {rodeio['busca_antes_de_leitura']} sessões, ferramenta inexistente {rodeio['ferramenta_inexistente']}, "
             f"resposta acima de 20 mil {rodeio['resposta_acima_de_20k']}, busca Jira sem fields {rodeio['jira_busca_sem_fields']}).")
    L.append(f"> - **Tokens da semana:** {fmt_int(tot_geral)} no período (entrada, saída, cache lido e criado). "
             f"Em subagentes: {fmt_int(tot_sub)} ({fmt_pct(tot_sub, tot_geral)}).")
    L.append(f"> - **Atividades:** {fmt_int(n_reg)} sessões vinculadas pelo registro, {fmt_int(n_heu)} pela heurística (sem registro), "
             f"{fmt_int(n_sem)} sem atividade, de {fmt_int(len(janelas))} com chamadas de MCP.")
    L.append(f"> - **Escritas Sydle:** {fmt_int(esc_total)} no período, {fmt_int(esc_falhas)} falhas, em {fmt_int(len(pegadas))} atividade(s) "
             f"({fmt_int(classes_total)} classes distintas no total).")
    L.append("")
    L.append("## Fontes e escopo")
    L.append("")
    L.append(f"- Audit do MCP Sydle: {fmt_int(len(audit))} registros em {n_audit_arq} arquivo(s). O audit não identifica o servidor; "
             "a duração é associada pelo nome da ferramenta.")
    L.append(f"- Transcrições do Claude Code: {n_tr_arq} arquivo(s) lidos; {fmt_int(total)} chamadas de MCP no período.")
    L.append(f"- Vínculo sessão -> atividade: registro de sessões com {fmt_int(len(registro))} sessão(ões). "
             "Sessões sem registro usam a heurística (janela de ±120 s com os registros automáticos das notas), marcada como \"(heurística)\".")
    L.append(f"- Tokens: {fmt_int(len(msgs))} mensagens únicas (message.id) no período, de {n_tok_arq} arquivo(s); "
             f"{fmt_int(n_sub_msgs)} de subagentes (isSidechain ou pasta subagents).")
    L.append(f"- Escritas Sydle: pegada.jsonl de {fmt_int(len(pegadas))} atividade(s) com escritas no período. Só contagens.")
    L.append("- Sem valores de argumentos nem trechos de resultado. Mensagens de erro passam pelo filtro e são normalizadas.")
    L.append("")

    L.append("## Por servidor MCP")
    L.append("")
    L.append("| Servidor | Chamadas | Falhas | Falha % | Tam. med. | Tam. p95 | Tam. máx. |")
    L.append("|---|---:|---:|---:|---:|---:|---:|")
    for g in SERVIDORES + ["outros"]:
        s = linha_stats(por_grupo.get(g, []))
        L.append(f"| {g} | {fmt_int(s['n'])} | {fmt_int(s['f'])} | {fmt_pct(s['f'], s['n'])} | "
                 f"{fmt_int(s['med'])} | {fmt_int(s['p95'])} | {fmt_int(s['max'])} |")
    L.append("")

    L.append("## Por ferramenta")
    L.append("")
    L.append("Duração (ms) vem do audit e só existe para ferramentas `sydle_*`. \"Audit n\" é o nº de registros do audit para o nome.")
    L.append("")
    L.append("| Ferramenta | Chamadas | Falhas | Falha % | Tam. med. | Tam. p95 | Tam. máx. | Dur. med. (ms) | Dur. p95 (ms) | Audit n |")
    L.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for rot in sorted(por_ferr, key=lambda r: (-len(por_ferr[r]), r)):
        lst = por_ferr[rot]
        s = linha_stats(lst)
        ferr = rot.split("/", 1)[1]
        srv = rot.split("/", 1)[0]
        usa_audit = srv.startswith("sydle")
        d = aud_dur.get(ferr, []) if usa_audit else []
        L.append(f"| {rot} | {fmt_int(s['n'])} | {fmt_int(s['f'])} | {fmt_pct(s['f'], s['n'])} | "
                 f"{fmt_int(s['med'])} | {fmt_int(s['p95'])} | {fmt_int(s['max'])} | "
                 f"{fmt_int(mediana(d))} | {fmt_int(p95(d))} | {fmt_int(aud_n.get(ferr, 0) if usa_audit else None)} |")
    L.append("")

    L.append("## Audit do MCP Sydle")
    L.append("")
    L.append(f"- Registros: {fmt_int(len(audit))}; falhas: {fmt_int(aud_falhas)} ({fmt_pct(aud_falhas, len(audit))}); "
             f"bloqueados pelo guardrail: {fmt_int(aud_bloq)}.")
    L.append(f"- Duração geral: mediana {fmt_int(mediana(aud_todas_dur))} ms, p95 {fmt_int(p95(aud_todas_dur))} ms.")
    L.append("")

    L.append("## Top 15 erros (normalizados)")
    L.append("")
    if falhas:
        cont_err = Counter(f"{c['rotulo']} | {normalizar(c['msg'])}" for c in falhas)
        L.append("| Ocorrências | Ferramenta \\| mensagem |")
        L.append("|---:|---|")
        for chave, n in sorted(cont_err.items(), key=lambda kv: (-kv[1], kv[0]))[:15]:
            L.append(f"| {n} | {chave} |")
    else:
        L.append("Nenhuma falha no período.")
    L.append("")

    L.append("## Sinais de rodeio")
    L.append("")
    L.append(f"- (a) Falha seguida de nova chamada da mesma ferramenta em até 120 s: {rodeio['falha_repetida']}. "
             f"Mais: {top_txt(rodeio_ferr['falha_repetida'])}.")
    L.append(f"- (b) Sessões com 3+ buscas antes do primeiro get/view: {rodeio['busca_antes_de_leitura']}.")
    L.append(f"- (c) Ferramentas inexistentes ou removidas: {rodeio['ferramenta_inexistente']}. "
             f"Mais: {top_txt(rodeio_ferr['ferramenta_inexistente'])}.")
    L.append(f"- (d) Respostas acima de 20 mil caracteres: {rodeio['resposta_acima_de_20k']}. "
             f"Mais: {top_txt(rodeio_ferr['resposta_acima_de_20k'])}.")
    L.append(f"- (d) Buscas Jira (searchJiraIssuesUsingJql) sem `fields` no input: {rodeio['jira_busca_sem_fields']}.")
    L.append(f"- Total de sinais: {rodeio['total']}. Sessões com pelo menos um sinal: {sum(1 for v in rod_sessao.values() if v)}.")
    L.append("")

    L.append("## Tokens")
    L.append("")
    L.append(f"Total = entrada + saída + cache lido + cache criado. Subagentes: {fmt_int(tot_sub)} de {fmt_int(tot_geral)} "
             f"({fmt_pct(tot_sub, tot_geral)}).")
    L.append("")
    L.append("### Por modelo")
    L.append("")
    L.append("| Modelo | Entrada | Saída | Cache lido | Cache criado | Total |")
    L.append("|---|---:|---:|---:|---:|---:|")
    for mod in sorted(por_modelo, key=lambda k: -sum(por_modelo[k].values())):
        v = por_modelo[mod]
        if not sum(v.values()):
            continue
        L.append(f"| {mod} | {fmt_int(v['ent'])} | {fmt_int(v['sai'])} | {fmt_int(v['cl'])} | "
                 f"{fmt_int(v['cc'])} | {fmt_int(sum(v.values()))} |")
    if por_modelo:
        L.append(f"| **Total** | {fmt_int(tot['ent'])} | {fmt_int(tot['sai'])} | {fmt_int(tot['cl'])} | "
                 f"{fmt_int(tot['cc'])} | {fmt_int(tot_geral)} |")
    else:
        L.append("| Nenhum uso de tokens no período | — | — | — | — | — |")
    L.append("")
    L.append("### Por sessão (top 10)")
    L.append("")
    L.append("| Sessão (início) | Início | Tokens | Em subagentes | Atividade |")
    L.append("|---|---|---:|---:|---|")
    for s in sorted(tok_sessao, key=lambda s: -tok_sessao[s]["total"])[:10]:
        d = tok_sessao[s]
        L.append(f"| {str(s)[:8]} | {d['ini']:%d/%m %H:%M} | {fmt_int(d['total'])} | {fmt_int(d['sub'])} | "
                 f"{txt_lista(d['rot'])} |")
    if not tok_sessao:
        L.append("| — | — | — | — | — |")
    L.append("")
    L.append("### Por atividade")
    L.append("")
    L.append("| Atividade | Sessões | Mensagens | Tokens | Em subagentes |")
    L.append("|---|---:|---:|---:|---:|")
    for k in sorted(tok_ativ, key=lambda k: (k == SEM, k)):
        a = tok_ativ[k]
        L.append(f"| {k} | {fmt_int(len(a['sess']))} | {fmt_int(a['msgs'])} | {fmt_int(a['total'])} | {fmt_int(a['sub'])} |")
    L.append("")

    L.append("## Escritas Sydle por atividade")
    L.append("")
    L.append("Fonte: `pegada.jsonl` ao lado de cada `notas.md`. Só contagens: ids de objetos e classes não são listados.")
    L.append("")
    if pegadas:
        L.append("| Atividade | Escritas | Falhas | Classes distintas |")
        L.append("|---|---:|---:|---:|")
        for k in sorted(pegadas, key=lambda k: (-pegadas[k]["escritas"], k)):
            v = pegadas[k]
            L.append(f"| {k} | {fmt_int(v['escritas'])} | {fmt_int(v['falhas'])} | {fmt_int(len(v['classes']))} |")
    else:
        L.append("Nenhuma escrita registrada no período.")
    L.append("")

    L.append("## Por atividade")
    L.append("")
    L.append("Vínculo pelo registro de sessões quando existe; sem registro, a atividade vem da heurística e aparece com \"(heurística)\".")
    L.append("")
    L.append("| Atividade | Sessões | Chamadas | Falhas | Caracteres de resultado |")
    L.append("|---|---:|---:|---:|---:|")
    grup = defaultdict(lambda: [set(), 0, 0, 0])
    for c in chamadas:
        g = grup[rotulo(c["chave"], c["origem"])]
        g[0].add(c["sessao"])
        g[1] += 1
        g[2] += int(c["falhou"])
        g[3] += c["tam"] or 0
    for k in sorted(grup, key=lambda k: (k == SEM, k)):
        ss, n, f, car = grup[k]
        L.append(f"| {k} | {fmt_int(len(ss))} | {fmt_int(n)} | {fmt_int(f)} | {fmt_int(car)} |")
    L.append("")

    L.append("## Por sessão")
    L.append("")
    L.append("| Sessão (início) | Início | Chamadas | Falhas | Caracteres | Sinais de rodeio | Atividade |")
    L.append("|---|---|---:|---:|---:|---:|---|")
    por_sessao = defaultdict(list)
    for c in chamadas:
        por_sessao[c["sessao"]].append(c)
    for s in sorted(por_sessao, key=lambda s: janelas[s][0]):
        lst = por_sessao[s]
        car = sum(c["tam"] or 0 for c in lst)
        rots = {rotulo(c["chave"], c["origem"]) for c in lst}
        L.append(f"| {str(s)[:8]} | {janelas[s][0]:%d/%m %H:%M} | {fmt_int(len(lst))} | "
                 f"{fmt_int(sum(c['falhou'] for c in lst))} | {fmt_int(car)} | {fmt_int(rod_sessao.get(s, 0))} | "
                 f"{txt_lista(rots)} |")
    L.append("")

    if args.comparar:
        L.append("## Comparação com o relatório anterior")
        L.append("")
        L.append(comparar(bloco, args.comparar))
        L.append("")

    L.append("## Métricas (JSON para comparação)")
    L.append("")
    L.append("```json")
    L.append(json.dumps(bloco, ensure_ascii=False, indent=2))
    L.append("```")
    L.append("")
    texto = "\n".join(L)
    texto, achados = redigir_final(texto)
    if achados:
        print(f"Aviso: {achados} possível(is) ObjectId removido(s) do texto final.", file=sys.stderr)
    return texto, bloco, desde, ate


def main():
    p = argparse.ArgumentParser(description="Relatório de métricas de uso dos MCPs pela IA.")
    p.add_argument("--desde", help="AAAA-MM-DD (padrão: 7 dias atrás)")
    p.add_argument("--ate", help="AAAA-MM-DD, inclusivo (padrão: hoje)")
    p.add_argument("--saida", help="arquivo .md de saída")
    p.add_argument("--comparar", help="relatório .md anterior, para comparar")
    args = p.parse_args()

    texto, bloco, desde, ate = construir(args)
    if args.saida:
        saida = Path(args.saida)
    else:
        ano, sem, _ = ate.isocalendar()
        saida = HUB / "scripts" / "benchmark" / f"metricas-{ano}-{sem:02d}.md"
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text(texto, encoding="utf-8", newline="\n")
    print(f"Relatório gravado em {saida}")
    print(f"Período {desde} a {ate}: {bloco['chamadas']} chamadas, {bloco['falhas']} falhas, "
          f"{bloco['sessoes']} sessões, {bloco['rodeios']['total']} sinais de rodeio, "
          f"{bloco['tokens']['total']} tokens ({bloco['tokens']['subagentes']} em subagentes).")


if __name__ == "__main__":
    main()
