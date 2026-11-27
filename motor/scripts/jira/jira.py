"""Consultas de leitura ao Jira para o hub.

Uso:
  python scripts/jira/jira.py login            grava e-mail e API token no Cofre de Credenciais do Windows
  python scripts/jira/jira.py logout           remove a credencial do Cofre
  python scripts/jira/jira.py atividades [--abertas]   minhas atividades do GDP (padrão: sprint atual)
  python scripts/jira/jira.py concluidas [--dias N]    atividades GDP concluídas (padrão: últimos 90 dias); base do /retro
  python scripts/jira/jira.py chamados [--fila]       meus chamados abertos do GDAG (--fila: todos os abertos)
  python scripts/jira/jira.py atividade <CHAVE>        cria (ou abre) o notas.md e marca como atividade ativa
  python scripts/jira/jira.py pull [CHAVE]             atualiza o cabeçalho do notas.md com o Jira
  python scripts/jira/jira.py plano [CHAVE]            mostra em JSON o que o /jira-sync vai enviar (não escreve)
  python scripts/jira/jira.py feito [CHAVE]            após o envio pelo MCP, move a atualização para o histórico
  python scripts/jira/jira.py pendentes                lista notas com atualização ainda não enviada

Só leitura: escrever no Jira (status, comentário, horas, campos) é feito pelo MCP da Atlassian,
com confirmação do usuário. O token nunca é impresso.
"""

import argparse
import getpass
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

import keyring
import requests

HUB = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(HUB / "scripts" / "lib"))
import hubdados  # noqa: E402
CONFIG = hubdados.config_do_hub() or hubdados.config()  # hub.config.json (legado) ou ~/.hub-cbm/config.json
if "jira" not in CONFIG:
    sys.exit("Configuração do Jira ausente: rode /hub-init ou crie ~/.hub-cbm/config.json (ver exemplo.config.json).")
JIRA = CONFIG["jira"]
CAMPOS = JIRA["campos"]
API = f"https://api.atlassian.com/ex/jira/{JIRA['cloudId']}/rest/api/3"
SERVICO = "hub-jira"


# ---------------------------------------------------------------- credencial

def credencial():
    email = keyring.get_password(SERVICO, "email")
    token = keyring.get_password(SERVICO, "token") if email else None
    if not email or not token:
        sys.exit("Sem credencial do Jira. Rode: python scripts/jira/jira.py login")
    return email, token


def login():
    email = input("E-mail da conta Atlassian: ").strip()
    token = getpass.getpass("API token (não aparece ao digitar): ").strip()
    if not email or not token:
        sys.exit("E-mail e token são obrigatórios.")
    if any(c.isspace() for c in token) or len(token) < 20:
        sys.exit("O token parece incompleto (tem espaço ou é curto demais). Copie de novo e repita. Nada foi gravado.")
    # Testa com a mesma busca que os scripts usam (escopos read:jql:jira + read:issue:jira).
    r = requests.post(f"{API}/search/jql", json={"jql": "assignee = currentUser()", "fields": ["summary"], "maxResults": 1},
                      auth=(email, token), timeout=30)
    if r.status_code != 200:
        motivo = r.text[:300].replace(token, "***")
        dica = {
            401: "e-mail ou token errados, token expirado/revogado, ou token sem escopo criado para outro site",
            403: "o token não tem os escopos necessários para a busca",
            404: "o cloudId do hub.config.json não corresponde ao site do token",
        }.get(r.status_code, "veja a resposta abaixo")
        sys.exit(f"O Jira recusou a credencial (HTTP {r.status_code}: {dica}). Nada foi gravado.\nResposta: {motivo}")
    keyring.set_password(SERVICO, "email", email)
    keyring.set_password(SERVICO, "token", token)
    achados = len(r.json().get("issues", []))
    print(f"Credencial gravada no Cofre do Windows para {email} (busca de teste ok, {achados} item).")


def logout():
    for chave in ("token", "email"):
        try:
            keyring.delete_password(SERVICO, chave)
        except keyring.errors.PasswordDeleteError:
            pass
    print("Credencial do Jira removida do Cofre do Windows.")


# ---------------------------------------------------------------- API

def buscar(jql, campos, limite=100):
    auth = credencial()
    itens, pagina = [], None
    while True:
        corpo = {"jql": jql, "fields": campos, "maxResults": min(limite, 100)}
        if pagina:
            corpo["nextPageToken"] = pagina
        r = requests.post(f"{API}/search/jql", json=corpo, auth=auth, timeout=60)
        if r.status_code != 200:
            sys.exit(f"Erro na busca (HTTP {r.status_code}): {r.text[:300]}")
        dados = r.json()
        itens += dados.get("issues", [])
        pagina = dados.get("nextPageToken")
        if not pagina or len(itens) >= limite:
            return itens[:limite]


def issue(chave):
    r = requests.get(f"{API}/issue/{chave}", auth=credencial(), timeout=60)
    if r.status_code == 404:
        sys.exit(f"{chave} não encontrada (ou sem permissão).")
    if r.status_code != 200:
        sys.exit(f"Erro ao ler {chave} (HTTP {r.status_code}).")
    return r.json()


# ---------------------------------------------------------------- helpers

def sprint_atual(campos):
    sprints = campos.get(CAMPOS["sprint"]) or []
    ativa = next((s for s in sprints if s.get("state") == "active"), None) or (sprints[-1] if sprints else None)
    if not ativa:
        return None, None
    numero = re.search(r"(\d+)\s*$", ativa.get("name", ""))
    return ativa.get("name"), numero.group(1) if numero else None


def projeto_hub(chave, campos):
    proj = JIRA["projetos"].get(chave.split("-")[0], {})
    epico = (campos.get("parent") or {}).get("key")
    return proj.get("projetoPorEpico", {}).get(epico, proj.get("projetoPadrao", "?"))


def nome(usuario):
    return (usuario or {}).get("displayName", "—")


def opcao(valor):
    return (valor or {}).get("value", "") if isinstance(valor, dict) else ""


def adf_texto(no):
    """Converte o ADF (Atlassian Document Format) da descrição em texto simples."""
    if not no:
        return ""
    if isinstance(no, str):
        return no
    tipo, filhos = no.get("type"), no.get("content", [])
    if tipo == "text":
        return no.get("text", "")
    if tipo == "hardBreak":
        return "\n"
    texto = "".join(adf_texto(f) for f in filhos)
    if tipo == "listItem":
        return f"- {texto.strip()}\n"
    if tipo in ("paragraph", "heading", "blockquote", "codeBlock"):
        return texto.strip() + "\n\n"
    return texto


def tabela(linhas, colunas):
    larguras = [max(len(str(l[i])) for l in [colunas] + linhas) for i in range(len(colunas))]
    fmt = "  ".join(f"{{:<{w}}}" for w in larguras)
    print(fmt.format(*colunas))
    for linha in linhas:
        print(fmt.format(*[str(c) for c in linha]))


# ---------------------------------------------------------------- comandos

def atividades(abertas, sprint=None):
    if sprint:
        # sprint escolhida (fechadas inclusive): filtra o número da sprint depois de buscar
        jql = "project = GDP AND assignee = currentUser() AND sprint is not EMPTY ORDER BY updated DESC"
    else:
        filtro = "statusCategory != Done" if abertas else "sprint in openSprints()"
        jql = f"project = GDP AND assignee = currentUser() AND {filtro} ORDER BY status, updated DESC"
    itens = buscar(jql, ["summary", "status", "parent", CAMPOS["sprint"]])
    linhas = []
    for i in itens:
        f = i["fields"]
        _, n = sprint_atual(f)
        if sprint and n != str(sprint):
            continue
        linhas.append((n, [i["key"], f["status"]["name"], projeto_hub(i["key"], f), n or "—", f["summary"][:70]]))
    if not linhas:
        print("Nenhuma atividade encontrada.")
        return
    # por sprint (decrescente); sem sprint por último
    linhas.sort(key=lambda par: (par[0] is None, -int(par[0] or 0)))
    tabela([linha for _, linha in linhas], ["CHAVE", "STATUS", "PROJETO", "SPRINT", "RESUMO"])
    print(f"\n{len(linhas)} atividade(s).")


def concluidas(dias):
    """Atividades GDP concluídas (categoria Done) atualizadas nos últimos N dias; base do /retro."""
    jql = (f"project = GDP AND assignee = currentUser() AND statusCategory = Done "
           f"AND updated >= -{int(dias)}d ORDER BY updated DESC")
    itens = buscar(jql, ["summary", "status", "parent", CAMPOS["sprint"]])
    if not itens:
        print("Nenhuma atividade concluída no período.")
        return
    linhas = []
    for i in itens:
        f = i["fields"]
        _, n = sprint_atual(f)
        linhas.append([i["key"], f["status"]["name"], n or "—", f["summary"][:70]])
    tabela(linhas, ["CHAVE", "STATUS", "SPRINT", "RESUMO"])
    print(f"\n{len(linhas)} atividade(s) concluída(s) nos últimos {int(dias)} dias.")


def chamados(fila):
    gdag = JIRA["projetos"]["GDAG"]["consultas"]
    itens = buscar(gdag["fila" if fila else "meus"], ["summary", "status", "assignee", "created", "description"])
    if not itens:
        print("Nenhum chamado aberto.")
        return
    linhas = [[i["key"], i["fields"]["status"]["name"], nome(i["fields"].get("assignee")),
               i["fields"]["created"][:10], i["fields"]["summary"][:70]] for i in itens]
    tabela(linhas, ["CHAVE", "STATUS", "RESPONSÁVEL", "CRIADO", "RESUMO"])
    for i in itens:
        print(f"\n{i['key']} - Descrição:\n{adf_texto(i['fields'].get('description')).strip() or '—'}")
    print(f"\n{len(itens)} chamado(s).")


ATIVA = hubdados.arquivo_atividade_ativa()
SECAO_ATUALIZACAO = "Atualização para o Jira"
SECAO_REGISTRO = "Alterações registradas (automático)"
SECAO_HISTORICO = "Histórico de sincronização"
SECAO_CRITERIOS = "Critérios de aceite"
SECAO_VERIFICACAO = "Verificação"
AJUDA_CRITERIOS = ("<!-- Um critério por linha, verificável, com quem valida. Ex.: \"- O robô lê as admissões do dia sem "
                   "duplicar (validador: <nome>)\". -->")
AJUDA_VERIFICACAO = ("<!-- Uma linha por teste: o que foi rodado, ambiente (DEV/HOM/PRD), data e resultado. Ex.: "
                     "\"- Execução com admissão de menor, DEV, 12/11, ok\". -->")
# a partir de Testando, avisa se "Verificação" estiver vazia (Impedimento não conta)
ETAPAS_COM_VERIFICACAO = ("testando", "testando qa", "em homologação", "sybox produção", "concluído")
AJUDA_ATUALIZACAO = ("<!-- Preencha e rode /jira-sync. Linhas opcionais: \"Status: <etapa do fluxo>\" e "
                     "\"Horas: 1h 30m\". O resto do texto vira comentário na issue. -->")


def pasta_notas(chave, tipo, n):
    if tipo == "chamados":
        return hubdados.chamados_dir() / chave
    return hubdados.atividades_dir() / (f"sprint-{n}" if n else "sem-sprint") / chave


def localizar_notas(chave):
    achados = list(hubdados.chamados_dir().glob(f"{chave}/notas.md")) + list(hubdados.atividades_dir().glob(f"*/{chave}/notas.md"))
    return achados[0] if achados else None


def ler_notas(caminho):
    """Separa o frontmatter (dict) e as seções (lista de [título, linhas])."""
    texto = caminho.read_text(encoding="utf-8")
    meta, corpo = {}, texto
    if texto.startswith("---"):
        _, bruto, corpo = texto.split("---", 2)
        for linha in bruto.strip().splitlines():
            if ":" in linha:
                k, v = linha.split(":", 1)
                v = v.strip()
                meta[k.strip()] = json.loads(v) if v.startswith('"') else v
    secoes, atual = [["", []]], None
    for linha in corpo.lstrip("\n").splitlines():
        if linha.startswith("## "):
            atual = [linha[3:].strip(), []]
            secoes.append(atual)
        else:
            (atual or secoes[0])[1].append(linha)
    return meta, secoes


def gravar_notas(caminho, meta, secoes):
    cab = ["---"] + [f"{k}: {json.dumps(v, ensure_ascii=False) if k in ('titulo', 'epico') else v}" for k, v in meta.items()] + ["---", ""]
    corpo = list(secoes[0][1])
    for titulo, linhas in secoes[1:]:
        while linhas and not linhas[-1].strip():
            linhas = linhas[:-1]
        corpo += [f"## {titulo}", ""] + [l for l in linhas if l.strip() or True][1 if linhas and not linhas[0].strip() else 0:] + [""]
    caminho.write_text("\n".join(cab + corpo).rstrip() + "\n", encoding="utf-8")


def secao(secoes, titulo, criar=False):
    for s in secoes:
        if s[0] == titulo:
            return s
    if not criar:
        return None
    nova = [titulo, ["", ""]]
    secoes.append(nova)
    return nova


def sem_comentarios(linhas):
    texto = re.sub(r"<!--.*?-->", "", "\n".join(linhas), flags=re.S)
    return [l for l in texto.splitlines()]


def secao_vazia(secoes, titulo):
    """True se a seção não existe ou só tem comentários HTML e linhas em branco."""
    s = secao(secoes, titulo)
    return not s or not any(l.strip() for l in sem_comentarios(s[1]))


def avisos_do_plano(status, secoes):
    """Avisos (sem bloquear) do /jira-sync: status de Testando em diante com a Verificação vazia."""
    if status and status.lower() in ETAPAS_COM_VERIFICACAO and secao_vazia(secoes, SECAO_VERIFICACAO):
        return [f"A seção \"{SECAO_VERIFICACAO}\" do notas.md está vazia e o status enviado é {status}: "
                "registre o teste rodado, o ambiente, a data e o resultado (o envio não é bloqueado)."]
    return []


def normalizar_horas(valor):
    v = valor.lower().replace(" ", "")
    m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m?)?", v)
    if not m or not (m.group(1) or m.group(2)):
        sys.exit(f"Horas inválidas: '{valor}'. Use, por exemplo, 1h 30m, 2h ou 45m.")
    partes = []
    if m.group(1):
        partes.append(f"{int(m.group(1))}h")
    if m.group(2):
        partes.append(f"{int(m.group(2))}m")
    return " ".join(partes)


def ativar(chave, caminho):
    ATIVA.write_text(json.dumps({"chave": chave, "notas": str(caminho), "desde": datetime.now().isoformat(timespec="seconds")},
                                ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------- atividade

def atividade(chave):
    chave = chave.upper()
    existente = localizar_notas(chave)
    if existente:
        ativar(chave, existente)
        print(f"Já existe: {existente}\nAtividade ativa: {chave}")
        return

    if chave.startswith("HUB-"):
        # trabalho do hub sem chave no Jira: nota local em atividades/avulsas/
        caminho = hubdados.atividades_dir() / "avulsas" / chave / "notas.md"
        if not caminho.exists():
            meta = {"chave": chave, "tipo": "local", "projeto": "hub", "titulo": "Trabalho local do hub (sem Jira)",
                    "status": "Em andamento", "responsavel": hubdados.responsavel(), "criado_em": date.today().isoformat()}
            secoes = [["", [f"# {chave} — Trabalho local do hub (sem Jira)", ""]],
                      ["Contexto e decisões", ["", ""]], ["Alterações realizadas", ["", ""]], ["Próximos passos", ["", ""]],
                      [SECAO_CRITERIOS, ["", AJUDA_CRITERIOS, "", ""]], [SECAO_VERIFICACAO, ["", AJUDA_VERIFICACAO, "", ""]]]
            caminho.parent.mkdir(parents=True, exist_ok=True)
            gravar_notas(caminho, meta, secoes)
        ativar(chave, caminho)
        print(f"Atividade local: {caminho}" + chr(10) + f"Atividade ativa: {chave}")
        return

    f = issue(chave)["fields"]
    tipo = JIRA["projetos"].get(chave.split("-")[0], {}).get("tipo", "atividades")
    _, n = sprint_atual(f)
    epico = f.get("parent") or {}
    epico_txt = f"{epico.get('key')} {epico.get('fields', {}).get('summary', '').strip()}" if epico else "—"

    meta = {
        "chave": chave,
        "tipo": "chamado" if tipo == "chamados" else "atividade",
        "projeto": projeto_hub(chave, f),
        "titulo": f["summary"],
        "status": f["status"]["name"],
        "responsavel": nome(f.get("assignee")),
        "epico": epico_txt,
    }
    if tipo != "chamados":
        meta["sprint"] = n or "—"
    meta["link"] = f"{JIRA['site']}/browse/{chave}"
    meta["criado_em"] = date.today().isoformat()

    secoes = [["", [f"# {chave} — {f['summary']}", ""]],
              ["Descrição (Jira)", ["", adf_texto(f.get("description")).strip() or "—", ""]]]
    if tipo == "chamados":
        secoes += [
            ["Diagnóstico", ["", ""]],
            ["Solução", ["", ""]],
            ["Fechamento do chamado", [
                "",
                f"- **Descrição do Atendimento:** {(f.get(CAMPOS['descricaoAtendimento']) or '').strip()}",
                f"- **Impacto:** {opcao(f.get(CAMPOS['impacto']))}",
                f"- **LGPD, inclusão de dados pessoais:** {opcao(f.get(CAMPOS['lgpd']['inclusaoDadosPessoais']))}",
                f"- **LGPD, mudança de dados pessoais:** {opcao(f.get(CAMPOS['lgpd']['mudancaDadosPessoais']))}",
                f"- **LGPD, saída com dados pessoais:** {opcao(f.get(CAMPOS['lgpd']['saidaDadosPessoais']))}",
                f"- **Épico:** {epico_txt}",
                "",
            ]],
        ]
    else:
        secoes += [["Contexto e decisões", ["", ""]], ["Alterações realizadas", ["", ""]], ["Próximos passos", ["", ""]]]
    secoes += [[SECAO_CRITERIOS, ["", AJUDA_CRITERIOS, "", ""]], [SECAO_VERIFICACAO, ["", AJUDA_VERIFICACAO, "", ""]]]
    secoes += [[SECAO_ATUALIZACAO, ["", AJUDA_ATUALIZACAO, "", ""]], [SECAO_REGISTRO, ["", ""]]]

    caminho = pasta_notas(chave, tipo, n) / "notas.md"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    gravar_notas(caminho, meta, secoes)
    ativar(chave, caminho)
    print(f"Criado: {caminho}\nAtividade ativa: {chave}")


def pull(chave):
    """Atualiza o frontmatter do notas.md com os dados atuais do Jira (só leitura no Jira)."""
    chave = chave.upper()
    caminho = localizar_notas(chave) or sys.exit(f"Sem notas.md para {chave}. Rode: /atividade {chave}")
    f = issue(chave)["fields"]
    meta, secoes = ler_notas(caminho)
    antes = dict(meta)
    meta.update({"titulo": f["summary"], "status": f["status"]["name"], "responsavel": nome(f.get("assignee"))})
    if meta.get("tipo") == "atividade":
        meta["sprint"] = sprint_atual(f)[1] or "—"
    mudou = {k: (antes.get(k), v) for k, v in meta.items() if antes.get(k) != v}
    gravar_notas(caminho, meta, secoes)
    print("Sem mudanças." if not mudou else "\n".join(f"{k}: {a} -> {b}" for k, (a, b) in mudou.items()))


def plano(chave):
    """Monta, sem escrever no Jira, o que o /jira-sync vai propor. Saída em JSON."""
    chave = chave.upper()
    caminho = localizar_notas(chave) or sys.exit(f"Sem notas.md para {chave}. Rode: /atividade {chave}")
    meta, secoes = ler_notas(caminho)
    projeto = JIRA["projetos"][chave.split("-")[0]]
    s = secao(secoes, SECAO_ATUALIZACAO)
    linhas = sem_comentarios(s[1]) if s else []
    status, horas, comentario = None, None, []
    for l in linhas:
        m = re.match(r"^\s*(status|horas)\s*:\s*(.+)$", l, re.I)
        if m and m.group(1).lower() == "status":
            status = m.group(2).strip()
        elif m:
            horas = normalizar_horas(m.group(2).strip())
        else:
            comentario.append(l)
    comentario = "\n".join(comentario).strip()

    acoes = []
    if status:
        transicao = next((tid for nome_, tid in projeto["fluxo"].items() if nome_.lower() == status.lower()), None)
        if not transicao:
            sys.exit(f"Status '{status}' não existe no fluxo de {chave.split('-')[0]}: {', '.join(projeto['fluxo'])}")
        if status.lower() != str(meta.get("status", "")).lower():
            acoes.append({"acao": "transicao", "ferramenta": "transitionJiraIssue", "de": meta.get("status"), "para": status,
                          "args": {"transition": {"id": transicao}}})
    if comentario:
        acoes.append({"acao": "comentario", "ferramenta": "addCommentToJiraIssue", "args": {"commentBody": comentario, "contentFormat": "markdown"}})
    if horas:
        acoes.append({"acao": "horas", "ferramenta": "addWorklogToJiraIssue", "args": {"timeSpent": horas}})

    if projeto["tipo"] == "chamados" and status and status.lower() == "concluído":
        fech = secao(secoes, "Fechamento do chamado")
        valores = {}
        for l in (fech[1] if fech else []):
            m = re.match(r"^- \*\*(.+?):\*\*\s*(.*)$", l)
            if m:
                valores[m.group(1)] = m.group(2).strip()
        campos, faltando = {}, []
        mapa = {
            "Descrição do Atendimento": (CAMPOS["descricaoAtendimento"], False),
            "Impacto": (CAMPOS["impacto"], True),
            "LGPD, inclusão de dados pessoais": (CAMPOS["lgpd"]["inclusaoDadosPessoais"], True),
            "LGPD, mudança de dados pessoais": (CAMPOS["lgpd"]["mudancaDadosPessoais"], True),
            "LGPD, saída com dados pessoais": (CAMPOS["lgpd"]["saidaDadosPessoais"], True),
        }
        for rotulo, (campo, e_opcao) in mapa.items():
            v = valores.get(rotulo, "")
            if not v:
                faltando.append(rotulo)
            else:
                campos[campo] = {"value": v} if e_opcao else v
        if faltando:
            sys.exit("Para concluir o chamado, preencha em 'Fechamento do chamado': " + ", ".join(faltando))
        acoes.insert(0, {"acao": "campos de fechamento", "ferramenta": "editJiraIssue", "args": {"fields": campos}})
        if not horas:
            sys.exit("Para concluir o chamado, informe as horas na seção de atualização (ex.: 'Horas: 30m').")

    print(json.dumps({"chave": chave, "cloudId": JIRA["cloudId"], "notas": str(caminho),
                      "avisos": avisos_do_plano(status, secoes), "acoes": acoes}, ensure_ascii=False, indent=2))


def feito(chave):
    """Depois do envio pelo MCP: move a atualização para o histórico e limpa a seção."""
    chave = chave.upper()
    caminho = localizar_notas(chave) or sys.exit(f"Sem notas.md para {chave}.")
    meta, secoes = ler_notas(caminho)
    s = secao(secoes, SECAO_ATUALIZACAO)
    conteudo = [l for l in sem_comentarios(s[1]) if l.strip()] if s else []
    if not conteudo:
        sys.exit("Nada a registrar: a seção de atualização está vazia.")
    for l in conteudo:
        m = re.match(r"^\s*status\s*:\s*(.+)$", l, re.I)
        if m:
            meta["status"] = m.group(1).strip()
    hist = secao(secoes, SECAO_HISTORICO, criar=True)
    hist[1] = [l for l in hist[1] if l.strip()] + [f"- **{datetime.now():%Y-%m-%d %H:%M}**"] + [f"  {l}" for l in conteudo] + [""]
    s[1] = ["", AJUDA_ATUALIZACAO, "", ""]
    gravar_notas(caminho, meta, secoes)
    print(f"Sincronização registrada em {caminho}")


def pendentes():
    linhas = []
    for caminho in sorted(list(hubdados.atividades_dir().glob("*/*/notas.md")) + list(hubdados.chamados_dir().glob("*/notas.md"))):
        meta, secoes = ler_notas(caminho)
        s = secao(secoes, SECAO_ATUALIZACAO)
        if s and any(l.strip() for l in sem_comentarios(s[1])):
            linhas.append([meta.get("chave", "?"), meta.get("status", "?"), meta.get("projeto", "?"), str(meta.get("titulo", ""))[:60]])
    if not linhas:
        print("Nenhuma atualização pendente de envio ao Jira.")
        return
    tabela(linhas, ["CHAVE", "STATUS", "PROJETO", "TÍTULO"])


def main():
    ap = argparse.ArgumentParser(description="Consultas de leitura ao Jira para o hub.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("login")
    sub.add_parser("logout")
    a = sub.add_parser("atividades")
    a.add_argument("--abertas", action="store_true", help="todas as abertas, não só a sprint atual")
    a.add_argument("--sprint", metavar="N", help="só a sprint N (ex.: 162), abertas ou fechadas")
    k = sub.add_parser("concluidas")
    k.add_argument("--dias", type=int, default=90, help="janela de atualização (padrão 90 dias)")
    c = sub.add_parser("chamados")
    c.add_argument("--fila", action="store_true", help="todos os chamados abertos do GDAG")
    for nome_cmd in ("atividade", "pull", "plano", "feito"):
        sub.add_parser(nome_cmd).add_argument("chave", nargs="?")
    sub.add_parser("pendentes")
    args = ap.parse_args()

    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    if args.cmd in ("atividade", "pull", "plano", "feito") and not args.chave:
        if not ATIVA.exists():
            sys.exit("Informe a chave (ex.: GDP-4515) ou ative uma atividade com /atividade <CHAVE>.")
        args.chave = json.loads(ATIVA.read_text(encoding="utf-8"))["chave"]
    {
        "login": login,
        "logout": logout,
        "atividades": lambda: atividades(args.abertas, args.sprint),
        "concluidas": lambda: concluidas(args.dias),
        "chamados": lambda: chamados(args.fila),
        "atividade": lambda: atividade(args.chave),
        "pull": lambda: pull(args.chave),
        "plano": lambda: plano(args.chave),
        "feito": lambda: feito(args.chave),
        "pendentes": pendentes,
    }[args.cmd]()


if __name__ == "__main__":
    main()
