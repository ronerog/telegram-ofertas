"""Contagem de mensagens lidas por grupo, registrada periodicamente no log."""

from __future__ import annotations

import asyncio
import logging
from collections import Counter

log = logging.getLogger(__name__)


class ReadStats:
    def __init__(self) -> None:
        self._counts: Counter[str] = Counter()

    def hit(self, chat_title: str) -> None:
        self._counts[chat_title] += 1

    def flush(self, top: int = 10) -> tuple[int, list[tuple[str, int]]]:
        total = sum(self._counts.values())
        ranking = self._counts.most_common(top)
        self._counts.clear()
        return total, ranking


async def stats_loop(stats: ReadStats, minutes: float) -> None:
    if minutes <= 0:
        return
    while True:
        await asyncio.sleep(minutes * 60)
        total, ranking = stats.flush()
        detail = ", ".join(f"{title}: {n}" for title, n in ranking)
        log.info("Mensagens lidas nos ultimos %g min: %d%s", minutes, total, f" ({detail})" if detail else "")
