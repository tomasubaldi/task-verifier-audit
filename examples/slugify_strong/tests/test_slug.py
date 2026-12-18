import pytest

from textutil.slug import slugify


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Hello World", "hello-world"),
        ("  Hello   World  ", "hello-world"),
        ("Crème Brûlée!", "creme-brulee"),
        ("C'est la vie", "c-est-la-vie"),
        ("rock & roll", "rock-roll"),
        ("--already--slugged--", "already-slugged"),
        ("Ünïcödé 2026", "unicode-2026"),
        ("a_b", "a-b"),
        ("ＦＵＬＬ　ＷＩＤＴＨ", "full-width"),
        ("", ""),
        ("!!!", ""),
    ],
)
def test_slugify(text, expected):
    assert slugify(text) == expected
