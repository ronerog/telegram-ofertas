"""Mede o custo de comparar uma mensagem contra N buscas cadastradas.

python scripts/benchmark.py
"""

from __future__ import annotations

import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ofertas.matcher import TextIndex, term_tokens

TERMS = [
    "rx 7600", "ssd nvme 1tb", "monitor gamer", "teclado mecanico", "playstation 5", "notebook",
    "cupom amazon", "memoria ram ddr5", "geladeira frost free", "iphone 15", "air fryer", "rtx 4060",
    "cadeira gamer", "fone bluetooth", "smart tv 55", "kindle", "ryzen 5 5600", "mouse sem fio",
]  # fmt: skip
MESSAGE = (
    "🔥 OFERTA RELAMPAGO! Placa de Video RX7600 8GB Gigabyte Gaming OC por R$ 1.299 no PIX "
    "(10% OFF), frete gratis para todo o Brasil. Use o cupom GAMER10 https://loja.example/p/123"
)
RUNS = 30


def bench(n_watches: int) -> tuple[float, float]:
    terms = [term_tokens(TERMS[i % len(TERMS)] + ("" if i < len(TERMS) else f" {i}")) for i in range(n_watches)]
    samples = []
    for _ in range(RUNS):
        start = time.perf_counter()
        index = TextIndex(MESSAGE)
        for t in terms:
            index.contains(t)
        samples.append((time.perf_counter() - start) * 1000)
    samples.sort()
    return statistics.median(samples), samples[int(len(samples) * 0.95) - 1]


if __name__ == "__main__":
    print("| Buscas cadastradas | Mediana | p95 |")
    print("|---:|---:|---:|")
    for n in (100, 1_000, 3_000, 10_000):
        median, p95 = bench(n)
        print(f"| {n:,} | {median:.2f} ms | {p95:.2f} ms |".replace(",", "."))
