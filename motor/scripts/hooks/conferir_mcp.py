"""Hook SessionStart: avisa qual ambiente do MCP do Sydle precisa de novo login.

Lê só o arquivo local de login do MCP (~/.sydle/mcp/auth.json, ou o caminho da variável
HUB_CBM_SYDLE_AUTH), sem rede. Por ambiente (development, homologation, production):
  - `expiresIn` com valor de época em segundos (> 1e9) é o instante de vencimento;
    valor pequeno é duração em segundos a partir de `savedAt`;
  - sem `expiresIn` (token fixo): validade desconhecida, não avisa;
  - `validation.state` diferente de VERIFIED também gera aviso.
Nunca imprime token, senha ou usuário; só o nome do ambiente. Erro do próprio script: saída 0 e
uma linha em hooks-erros.log. Não está registrado em nenhum settings.json (ver o plano do hub-cbm).
"""

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from registrar_sydle import registrar_erro  # noqa: E402

AMBIENTES = {"development": "dev", "homologation": "hom", "production": "prd"}
MARGEM_S = 15 * 60  # avisa quando faltam menos de 15 min


def caminho_auth():
    return Path(os.environ.get("HUB_CBM_SYDLE_AUTH") or Path.home() / ".sydle" / "mcp" / "auth.json")


def vencimento(entrada):
    """Instante de vencimento (epoch, segundos) do login; None se o formato não diz."""
    exp = entrada.get("expiresIn")
    if isinstance(exp, bool) or not isinstance(exp, (int, float)) or exp <= 0:
        return None
    if exp > 1e9:
        return float(exp)
    try:
        salvo = datetime.fromisoformat(str(entrada.get("savedAt")).replace("Z", "+00:00"))
    except ValueError:
        return None
    return salvo.timestamp() + float(exp)


def avisos(auth, agora=None):
    """Lista de textos curtos, um por ambiente com login vencido, perto de vencer ou não verificado."""
    agora = time.time() if agora is None else agora
    saida = []
    if not isinstance(auth, dict):
        return saida
    for chave, amb in AMBIENTES.items():
        entrada = auth.get(chave)
        if not isinstance(entrada, dict):
            continue
        # Com refreshToken e oauthClientId o MCP renova sozinho: vencimento do token não é aviso.
        renova = bool(entrada.get("refreshToken") and entrada.get("oauthClientId"))
        venc = None if renova else vencimento(entrada)
        if venc is not None and venc <= agora:
            saida.append(f"{amb}: login vencido em {datetime.fromtimestamp(venc):%d/%m %H:%M}")
        elif venc is not None and venc - agora < MARGEM_S:
            saida.append(f"{amb}: login vence às {datetime.fromtimestamp(venc):%H:%M}")
        estado = (entrada.get("validation") or {}).get("state")
        if estado and estado != "VERIFIED":
            saida.append(f"{amb}: login não verificado ({estado})")
    return saida


def main():
    try:
        try:
            auth = json.loads(caminho_auth().read_text(encoding="utf-8"))
        except FileNotFoundError:
            print("MCP do Sydle: sem login gravado; faça o login (sydle mcp status).")
            return
        achados = avisos(auth)
        if achados:
            print("MCP do Sydle precisa de novo login em: " + "; ".join(achados) + ". Rode: sydle mcp status")
    except Exception as e:
        registrar_erro("conferir_mcp", e)  # nunca falha a sessão


if __name__ == "__main__":
    main()
