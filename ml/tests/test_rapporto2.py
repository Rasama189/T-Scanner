import polars as pl
import pytest

from ml.giudice import rapporto

DAY = 86_400_000


def test_media_e_incertezza_per_settimane():
    """Trade della stessa settimana si muovono insieme: 100 copie dello stesso esito non sono 100 prove."""
    d = pl.DataFrame({"t": [k * 7 * DAY for k in range(10)], "x": [1.0, -1.0] * 5})
    m, inc = rapporto.media(d, "x")
    m2, inc2 = rapporto.media(pl.concat([d] * 100), "x")
    assert m == m2 == 0 and inc == pytest.approx(inc2) and 0.5 < inc < 0.8


def test_segnali_ritrovati():
    H = 3_600_000
    scanner = pl.DataFrame({"asset": ["BTC", "BTC", "ETH"], "fonte": ["a"] * 3, "lato": [1, -1, 1], "t": [10 * H, 20 * H, 10 * H]})
    nostri = pl.DataFrame({"asset": ["BTC", "BTC"], "fonte": ["a"] * 2, "lato": [1, 1], "t": [11 * H, 20 * H]})
    assert rapporto.ritrovati(scanner, nostri, H)["trovato"].to_list() == [True, False, False]
