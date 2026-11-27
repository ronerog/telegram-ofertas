import pytest

from ofertas.matcher import MatcherConfig, TextIndex, exclude_terms, term_tokens
from ofertas.text import singular, tokenize


@pytest.mark.parametrize(
    ("text", "tokens"),
    [
        ("RX7600", ["rx", "7600"]),
        ("1TB", ["1", "tb"]),
        ("Mecânico", ["mecanico"]),
        ("cupons promoções notebooks", ["cupom", "promocao", "notebook"]),
        ("USB 3,0", ["usb", "3.0"]),
    ],
)
def test_tokenize(text, tokens):
    assert tokenize(text) == tokens


@pytest.mark.parametrize(("word", "expected"), [("asus", "asus"), ("cupons", "cupom"), ("express", "express")])
def test_singular(word, expected):
    assert singular(word) == expected


@pytest.mark.parametrize(
    ("term", "text"),
    [
        ("rx 7600", "🔥 Placa de Vídeo RX7600 8GB Gigabyte por R$ 1.299"),
        ("rx 7600", "Radeon RX-7600 OC"),
        ("rx 7600", "AMD RX Radeon 7600"),
        ("ssd nvme 1tb", "SSD Kingston NV2 1TB NVMe M.2"),
        ("monitor gamer", "Monitores Gamers LG 24' 144hz"),
        ("teclado mecanico", "Teclado Mecanicoo Redragon"),
        ("playstation 5", "Console Play Station 5 Slim"),
        ("play station", "PlayStation Plus"),
        ("notebook", "Notbook Lenovo Ideapad"),
        ("cupons", "🎟️ CUPOM: BLACK50 na Amazon"),
        ("Cupom mercado livre", "CUPONS MERCADO LIVRE 🔥"),
    ],
)
def test_matches(term, text):
    assert TextIndex(text).contains(term_tokens(term))


@pytest.mark.parametrize(
    ("term", "text"),
    [
        ("rx 7600", "Placa RX 7700 XT"),
        ("rx 7600", "RX 76000"),
        ("ssd nvme 1tb", "SSD Kingston 2TB NVMe"),
        ("mouse", "House of the Dragon box"),
        ("xt", "x"),
        ("rx 7600", "RX barata, estoque limitado, frete gratis para todo o Brasil hoje 7600"),
        ("", "qualquer coisa"),
    ],
)
def test_does_not_match(term, text):
    assert not TextIndex(text).contains(term_tokens(term))


def test_max_gap_is_configurable():
    text = "rx placa nova 7600"
    assert TextIndex(text, MatcherConfig(max_gap=2)).contains(term_tokens("rx 7600"))
    assert not TextIndex(text, MatcherConfig(max_gap=0)).contains(term_tokens("rx 7600"))


def test_exclude():
    index = TextIndex("Placa RX 7600 XT 8GB")
    assert exclude_terms("xt, usado") == (("xt",), ("usado",))
    assert index.matches("rx 7600")
    assert not index.matches("rx 7600", "xt, usado")
    assert index.matches("rx 7600", "usado")
