"""Mascara dados sensíveis em texto antes de ele sair de um script do hub.

Detecta com segurança o que tem formato (CPF e CNPJ com dígito verificador, e-mail, telefone,
CEP, cartão com Luhn, tokens e senhas). Nomes de pessoas não têm formato: só são mascarados
quando vêm depois de palavras como "colaborador", "candidato", "Sr." — não é garantia.

Uso em outro script:  from sensivel import mascarar ;  texto, contagem = mascarar(texto)
Linha de comando:     echo "texto" | python scripts/filtro/sensivel.py
"""

import re
import sys
from collections import Counter


def _cpf_valido(d):
    if len(set(d)) == 1:
        return False
    for n in (9, 10):
        s = sum(int(d[i]) * (n + 1 - i) for i in range(n))
        if (s * 10 % 11) % 10 != int(d[n]):
            return False
    return True


def _cnpj_valido(d):
    if len(set(d)) == 1:
        return False
    for n in (12, 13):
        pesos = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2][13 - n:]
        s = sum(int(d[i]) * pesos[i] for i in range(n))
        r = s % 11
        if (0 if r < 2 else 11 - r) != int(d[n]):
            return False
    return True


def _luhn(d):
    total, par = 0, False
    for c in reversed(d):
        n = int(c)
        if par:
            n = n * 2 - 9 if n * 2 > 9 else n * 2
        total, par = total + n, not par
    return total % 10 == 0


def _digitos(s):
    return re.sub(r"\D", "", s)


# (rótulo, regex, validação opcional sobre os dígitos)
REGRAS = [
    ("segredo", re.compile(r"\b(?:senha|password|pwd|token|secret|api[_-]?key)\s*[:=]\s*\S+", re.I), None),
    ("segredo", re.compile(r"\bBearer\s+[A-Za-z0-9._~+/-]{16,}=*", re.I), None),
    ("segredo", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}"), None),
    ("e-mail", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), None),
    ("CNPJ", re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b"), lambda d: len(d) == 14 and _cnpj_valido(d)),
    ("CPF", re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b"), lambda d: len(d) == 11 and _cpf_valido(d)),
    ("cartão", re.compile(r"\b(?:\d[ -]?){13,19}\b"), lambda d: 13 <= len(d) <= 19 and _luhn(d)),
    ("telefone", re.compile(r"(?:\+?55\s?)?\(?\b\d{2}\)?\s?9?\d{4}[-\s]?\d{4}\b"), lambda d: 10 <= len(d) <= 13),
    ("CEP", re.compile(r"\b\d{5}-\d{3}\b"), None),
    ("pessoa", re.compile(r"\b(?:colaborador[a]?|funcion[áa]ri[oa]|candidat[oa]|solicitante|Sr\.?|Sra\.?)\s+"
                          r"((?:[A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]+|[A-ZÁÉÍÓÚÂÊÔÃÕÇ]{2,})"
                          r"(?:\s+(?:d[aeo]s?\s+)?(?:[A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]+|[A-ZÁÉÍÓÚÂÊÔÃÕÇ]{2,}))+)"), "grupo"),
]


def mascarar(texto):
    """Devolve (texto_mascarado, Counter com o que foi mascarado por tipo)."""
    contagem = Counter()
    for rotulo, regex, validar in REGRAS:
        def troca(m, rotulo=rotulo, validar=validar):
            if validar == "grupo":
                contagem[rotulo] += 1
                return m.group(0)[: m.start(1) - m.start(0)] + f"[{rotulo}]"
            if validar and not validar(_digitos(m.group(0))):
                return m.group(0)
            contagem[rotulo] += 1
            return f"[{rotulo}]"
        texto = regex.sub(troca, texto)
    return texto, contagem


if __name__ == "__main__":
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    saida, cont = mascarar(sys.stdin.read())
    print(saida, end="")
    if cont:
        print("\n[filtro] " + ", ".join(f"{k}: {v}" for k, v in cont.items()), file=sys.stderr)
