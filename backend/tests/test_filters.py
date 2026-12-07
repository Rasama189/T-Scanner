"""Filtro comune a tutti i profili: volume minimo scambiato nelle 24 ore, in dollari."""
import pytest

from backend.config import DEFAULTS, clean_filters, passes_min_vol


def test_default_minimum_volume_is_150k():
    assert DEFAULTS["filters"]["min_vol24h"] == 150_000


def test_signal_passes_only_at_or_above_the_minimum():
    f = {"min_vol24h": 150_000}
    assert passes_min_vol(244_100, f) and passes_min_vol(150_000, f)
    assert not passes_min_vol(48_500, f) and not passes_min_vol(0, f)


def test_zero_turns_the_filter_off_and_unknown_volume_is_not_hidden():
    assert passes_min_vol(0, {"min_vol24h": 0}) and passes_min_vol(10, {})
    assert passes_min_vol(None, {"min_vol24h": 150_000})  # volume non ancora letto: non si nasconde ciò che non si conosce


def test_clean_filters_keeps_a_valid_number_and_refuses_the_rest():
    assert clean_filters({"min_vol24h": "250000", "altro": 1}) == {"min_vol24h": 250000.0}
    assert clean_filters({}) == {}
    for bad in (-1, "abc", float("nan"), float("inf"), None):
        with pytest.raises(ValueError, match="Volume minimo"):
            clean_filters({"min_vol24h": bad})
