import pytest

from backend.config import DEFAULTS, clean_chart


def test_chart_defaults_are_hex_colors():
    assert set(DEFAULTS["chart"]) == {"up_body", "down_body", "up_wick", "down_wick", "up_border", "down_border"}
    assert clean_chart(DEFAULTS["chart"]) == DEFAULTS["chart"]


def test_clean_chart_normalizes_and_drops_unknown_keys():
    assert clean_chart({"up_body": "#A855F7", "foo": "#000000"}) == {"up_body": "#a855f7"}


@pytest.mark.parametrize("bad", ["red", "#fff", "#12345g", "rgba(0,0,0,1)", 5, None])
def test_clean_chart_rejects_invalid_colors(bad):
    with pytest.raises(ValueError):
        clean_chart({"down_body": bad})
