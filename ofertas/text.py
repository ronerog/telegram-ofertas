"""Normalizacao de texto usada pela busca."""

from __future__ import annotations

import re
import unicodedata

# Letras e numeros viram tokens separados: "RX7600" -> ["rx", "7600"], "1TB" -> ["1", "tb"]
TOKEN_RE = re.compile(r"[a-z]+|\d+(?:[.,]\d+)?")


def singular(word: str) -> str:
    """Plural simples do portugues: cupons -> cupom, promocoes -> promocao, notebooks -> notebook."""
    if len(word) <= 4 or not word.isalpha():
        return word
    if word.endswith("ns"):
        return word[:-2] + "m"
    if word.endswith("oes"):
        return word[:-3] + "ao"
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def tokenize(text: str) -> list[str]:
    """Minusculas, sem acento, no singular, separando letras de numeros."""
    return [singular(t.replace(",", ".")) for t in TOKEN_RE.findall(strip_accents(text.lower()))]
