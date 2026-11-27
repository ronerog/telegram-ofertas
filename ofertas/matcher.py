"""Busca aproximada (fuzzy) dos termos cadastrados dentro de uma mensagem."""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from functools import lru_cache

from rapidfuzz import fuzz, process

from ofertas.text import tokenize

# Palavras com ate esse tamanho precisam ser exatas ("xt" nao pode casar com "x").
EXACT_MAX_LEN = 3


@dataclass(frozen=True, slots=True)
class MatcherConfig:
    threshold: float = 85  # similaridade minima (0-100) para palavras com erro de digitacao
    max_gap: int = 3  # palavras extras permitidas entre os tokens do termo


@lru_cache(maxsize=4096)
def term_tokens(term: str) -> tuple[str, ...]:
    return tuple(tokenize(term))


@lru_cache(maxsize=2048)
def exclude_terms(exclude: str) -> tuple[tuple[str, ...], ...]:
    """'xt, usado' -> (('xt',), ('usado',))"""
    return tuple(t for t in (term_tokens(p) for p in exclude.split(",")) if t)


def _is_fuzzy(word: str) -> bool:
    return word.isalpha() and len(word) > EXACT_MAX_LEN


class TextIndex:
    """Indice de uma mensagem para testar varios termos de forma eficiente.

    Regras:
    - numeros e palavras de ate 3 letras precisam ser exatos ("7600" nao casa "7700");
    - palavras maiores toleram erro de digitacao, plural e acento (fuzz.ratio >= threshold);
    - palavras quebradas tambem casam ("play station" ~ "playstation");
    - todos os tokens do termo precisam estar proximos (janela de len(termo) + max_gap palavras).
    """

    def __init__(self, text: str, config: MatcherConfig | None = None):
        self.config = config or MatcherConfig()
        self.words = tokenize(text)
        # (posicao, palavra): palavras isoladas e pares alfabeticos concatenados
        candidates = list(enumerate(self.words))
        candidates += [
            (i, a + b) for i, (a, b) in enumerate(itertools.pairwise(self.words)) if a.isalpha() and b.isalpha()
        ]
        self._exact: dict[str, set[int]] = {}
        for i, word in candidates:
            self._exact.setdefault(word, set()).add(i)
        self._fuzzy = [(i, w) for i, w in candidates if _is_fuzzy(w)]
        self._fuzzy_words = [w for _, w in self._fuzzy]
        self._cache: dict[str, set[int]] = {}

    def positions(self, token: str) -> set[int]:
        if token in self._cache:
            return self._cache[token]
        found = set(self._exact.get(token, ()))
        if _is_fuzzy(token) and self._fuzzy_words:
            for _, _, idx in process.extract(
                token, self._fuzzy_words, scorer=fuzz.ratio, score_cutoff=self.config.threshold, limit=None
            ):
                found.add(self._fuzzy[idx][0])
        self._cache[token] = found
        return found

    def contains(self, tokens: tuple[str, ...]) -> bool:
        if not tokens:
            return False
        if self._contains(tokens):
            return True
        # Termo quebrado ("play station") tambem casa com a palavra junta ("PlayStation").
        return any(
            self._contains((*tokens[:i], tokens[i] + tokens[i + 1], *tokens[i + 2 :]))
            for i in range(len(tokens) - 1)
            if tokens[i].isalpha() and tokens[i + 1].isalpha()
        )

    def _contains(self, tokens: tuple[str, ...]) -> bool:
        found: list[set[int]] = []
        for token in tokens:
            pos = self.positions(token)
            if not pos:
                return False
            found.append(pos)
        if len(found) == 1:
            return True
        span = len(tokens) + self.config.max_gap
        starts = sorted(set().union(*found))
        return any(all(any(s <= p < s + span for p in pos) for pos in found) for s in starts)

    def matches(self, term: str, exclude: str = "") -> bool:
        """True se o termo aparece e nenhum dos termos de exclusao aparece."""
        if not self.contains(term_tokens(term)):
            return False
        return not any(self.contains(t) for t in exclude_terms(exclude))
