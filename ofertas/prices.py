"""Leitura e formatacao de valores em reais."""

from __future__ import annotations

import math
import re

PRICE_RE = re.compile(r"R\$\s?(\d{1,3}(?:\.\d{3})*(?:,\d{2})?|\d+(?:,\d{2})?)")
THOUSANDS_RE = re.compile(r"\d{1,3}(?:\.\d{3})+")
MAX_PRICE = 10_000_000.0


def parse_prices(text: str) -> list[float]:
    """Todos os valores 'R$ ...' encontrados no texto."""
    prices = []
    for raw in PRICE_RE.findall(text):
        try:
            prices.append(float(raw.replace(".", "").replace(",", ".")))
        except ValueError:
            continue
    return prices


def parse_money(value: str) -> float:
    """Valor digitado pelo usuario ('1.300', '1.300,50', 'R$ 1300') -> float. Invalido ou negativo -> 0."""
    s = (value or "").replace("R$", "").strip()
    if not s:
        return 0.0
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif THOUSANDS_RE.fullmatch(s):
        s = s.replace(".", "")
    try:
        number = float(s)
    except ValueError:
        return 0.0
    if not math.isfinite(number) or number <= 0:
        return 0.0
    return min(number, MAX_PRICE)


def fmt_money(value: float) -> str:
    return f"R$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
