import numpy as np
import polars as pl
import pytest

from ml.giudice import verdetto

SETT = 7 * 86_400_000


def due_uscite(guadagno, n=3_000, seme=0):
    r = np.random.default_rng(seme)
    return pl.DataFrame({"t": np.sort(r.integers(0, 100 * SETT, n)), "r_netto": r.normal(-0.1, 1, n)}).with_columns(
        r_modello=pl.col("r_netto") + pl.Series(r.normal(guadagno, 0.5, n)))


def test_l_uscita_del_modello_si_usa_solo_se_batte_quella_di_controllo():
    assert verdetto.confronta_uscite(due_uscite(0.1))["usa_modello"]
    assert not verdetto.confronta_uscite(due_uscite(0.005))["usa_modello"]
    assert not verdetto.confronta_uscite(due_uscite(-0.1))["usa_modello"]


def test_fasce_ordinate_dentro_ogni_blocco():
    """Un blocco andato bene non deve sembrare bravura: le fasce si fanno blocco per blocco."""
    d = pl.DataFrame({"blocco": [0] * 50 + [1] * 50, "grezzo": list(range(50)) + list(range(100, 150)),
                      "r_netto": [0.0] * 40 + [1.0] * 10 + [5.0] * 50, "t": range(100)})
    d = d.with_columns(r_lordo=pl.col("r_netto") + 0.1)
    f = verdetto.fasce(d)
    assert f["fascia"].to_list() == [1, 2, 3, 4, 5] and f["righe"].to_list() == [20] * 5
    assert f["r_netto"].to_list() == [2.5, 2.5, 2.5, 2.5, 3.0] and f["r_lordo"].to_list() == pytest.approx([2.6, 2.6, 2.6, 2.6, 3.1])


def test_auc():
    assert verdetto.auc(np.array([0.1, 0.2, 0.8, 0.9]), np.array([0, 0, 1, 1])) == 1
    assert verdetto.auc(np.array([0.5, 0.5, 0.5, 0.5]), np.array([0, 1, 0, 1])) == pytest.approx(0.5)
