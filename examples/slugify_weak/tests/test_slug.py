from textutil.slug import slugify


def test_accents_and_punctuation():
    assert slugify("Crème Brûlée!") == "creme-brulee"


def test_extra_spaces():
    assert slugify("  Hello   World  ") == "hello-world"
