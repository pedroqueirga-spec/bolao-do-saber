import pytest

from app.domain.names import normalize, player_search_text


@pytest.mark.parametrize("raw,expected", [
    ("Gabriel Verón", "gabriel veron"),
    ("  ARRASCAETA  ", "arrascaeta"),
    ("Pulgar E.", "pulgar e"),
    ("São-Paulo", "sao paulo"),
    ("Givanildo   Vieira de Sousa", "givanildo vieira de sousa"),
    ("", ""),
    (None, ""),
])
def test_normalize(raw, expected):
    assert normalize(raw) == expected


def test_search_text_dedupes_variants():
    assert player_search_text(["Hulk", "hulk", None, "Givanildo Vieira"]) == "hulk | givanildo vieira"
