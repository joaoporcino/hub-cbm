"""Onde ficam os dados do hub (notas, registros, pegada), separados do motor (código).

Ordem: variável HUB_CBM_DADOS; senão "dados" em ~/.hub-cbm/config.json (caminho trocável por
HUB_CBM_CONFIG); senão modo legado (dados dentro do hub). Sem efeito colateral ao importar.
"""

import json
import os
import subprocess
from pathlib import Path

HUB = Path(__file__).resolve().parents[2]


def config():
    """Conteúdo do config.json do dev; {} se o arquivo não existir ou for inválido."""
    caminho = Path(os.environ.get("HUB_CBM_CONFIG") or Path.home() / ".hub-cbm" / "config.json")
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dados if isinstance(dados, dict) else {}


def dados_dir():
    """Pasta de dados configurada (Path) ou None no modo legado."""
    valor = os.environ.get("HUB_CBM_DADOS") or config().get("dados")
    return Path(str(valor)).expanduser() if valor else None


def raiz_dados():
    return dados_dir() or HUB


def atividades_dir():
    return raiz_dados() / "atividades"


def chamados_dir():
    return raiz_dados() / "chamados"


def registro_dir():
    """Pasta de registro: <dados>/registro, ou .claude/registro do hub no modo legado."""
    d = dados_dir()
    return d / "registro" if d else HUB / ".claude" / "registro"


def config_do_hub():
    """hub.config.json do hub pessoal (modo legado); {} se não existir. Configuração, não dado."""
    try:
        dados = json.loads((HUB / "hub.config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dados if isinstance(dados, dict) else {}


def responsavel():
    """Nome do dev nas notas novas: config do dev, depois hub.config.json, depois git user.name; "" se nada."""
    nome = config().get("responsavel") or config_do_hub().get("responsavel")
    if nome:
        return str(nome)
    try:
        saida = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, encoding="utf-8", timeout=5)
        return saida.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def termos_pessoais():
    """Termos que não podem aparecer no código compartilhável (nome, matrícula...), definidos por cada dev."""
    termos = []
    for fonte in (config(), config_do_hub()):
        valor = fonte.get("termosPessoais")
        if isinstance(valor, list):
            termos += [str(t) for t in valor if t]
    return sorted(set(termos))


def erros_dir():
    """Contagens de erros da fila e do RPA: <dados>/erros, ou scripts/fila/registros do hub no modo legado."""
    d = dados_dir()
    return d / "erros" if d else HUB / "scripts" / "fila" / "registros"


def arquivo_atividade_ativa():
    """Legado: .claude/atividade-ativa.json; com dados configurados: <dados>/registro/atividade-ativa.json."""
    d = dados_dir()
    return d / "registro" / "atividade-ativa.json" if d else HUB / ".claude" / "atividade-ativa.json"
