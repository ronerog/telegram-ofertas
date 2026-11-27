import pytest

from ofertas.prices import MAX_PRICE, fmt_money, parse_money, parse_prices


def test_parse_prices():
    assert parse_prices("De R$ 1.599,90 por R$1.299 ou R$ 50") == [1599.90, 1299.0, 50.0]
    assert parse_prices("sem preco") == []


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1.300,50", 1300.5),
        ("R$ 1300", 1300.0),
        ("1.300", 1300.0),
        ("1.299.999", 1299999.0),
        ("12.5", 12.5),
        ("", 0.0),
        ("abc", 0.0),
        ("-5", 0.0),
        ("nan", 0.0),
        ("inf", 0.0),
        ("1e309", 0.0),
        ("999999999999", MAX_PRICE),
    ],
)
def test_parse_money(value, expected):
    assert parse_money(value) == expected


def test_fmt_money():
    assert fmt_money(1234.5) == "R$ 1.234,50"
