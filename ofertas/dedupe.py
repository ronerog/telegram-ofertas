"""Evita avisar a mesma oferta repetidas vezes (reposts em varios grupos)."""

from __future__ import annotations

import hashlib
import re
import time
from collections.abc import Callable

URL_RE = re.compile(r"https?://\S+")
WHITESPACE_RE = re.compile(r"\s+")


def dedupe_key(text: str) -> str:
    """Mesma oferta = mesmos links; sem link, mesmo texto (ignorando espacos e maiusculas)."""
    urls = URL_RE.findall(text)
    base = "|".join(sorted(urls)) if urls else WHITESPACE_RE.sub(" ", text.lower())
    return hashlib.sha256(base.encode()).hexdigest()


class Deduper:
    def __init__(self, window_seconds: float, clock: Callable[[], float] = time.time):
        self.window = window_seconds
        self.clock = clock
        self._seen: dict[str, float] = {}

    def seen(self, key: str) -> bool:
        """True se a chave ja apareceu dentro da janela; senao registra e retorna False."""
        now = self.clock()
        for k in [k for k, t in self._seen.items() if now - t > self.window]:
            del self._seen[k]
        if key in self._seen:
            return True
        self._seen[key] = now
        return False
