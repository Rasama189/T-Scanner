import numpy as np
import polars as pl
import pytest

from ml.giudice import modello

DAY = 86_400_000
COL = ["a", "b", "fonte"]


def dati(n=12_000, legame=0.4, seme=0):
    r = np.random.default_rng(seme)
    a = r.normal(size=n)
    t = np.sort(r.integers(0, 900 * DAY, n))
    return pl.DataFrame({"t": t, "uscita_ts": t + r.integers(1, 9 * DAY, n), "a": a, "b": r.normal(size=n),
                         "fonte": r.choice(["segnale:trend_1h", "segnale:revert_1h"], n), "y": -0.1 + legame * a + r.normal(0, 1.5, n)})


def tagli(d):
    return d.filter(pl.col("uscita_ts") < 600 * DAY), d.filter(pl.col("t").is_between(620 * DAY, 680 * DAY)), d.filter(pl.col("t") > 700 * DAY)


def test_ritrova_un_legame_vero():
    al, ca, pr = tagli(dati())
    s = modello.Stima(COL).allena(al, ca, "y")
    p = s.prevedi(pr)
    assert s.b > 0.5 and np.corrcoef(p, pr["a"])[0, 1] > 0.9
    assert p[pr["a"].to_numpy() > 1].mean() == pytest.approx(pr.filter(pl.col("a") > 1)["y"].mean(), abs=0.15)


def test_senza_legame_resta_alla_media():
    d = dati(legame=0.0, seme=3)
    al, ca, pr = tagli(d)
    s = modello.Stima(COL).allena(al, ca, "y")
    p = s.prevedi(pr)
    assert np.abs(p - s.media).mean() < 0.03 and abs(s.media + 0.1) < 0.05


def test_ripetibile_e_risponde_anche_a_cio_che_non_conosce():
    al, ca, pr = tagli(dati(4_000))
    strana = pl.DataFrame({"a": [None, 1.0], "b": [None, None], "fonte": ["idea", "segnale:trend_1h"]}, schema={"a": pl.Float64, "b": pl.Float64, "fonte": pl.String})
    x, y = (modello.Stima(COL).allena(al, ca, "y") for _ in range(2))
    assert np.array_equal(x.prevedi(pr), y.prevedi(pr))
    assert np.isfinite(x.prevedi(strana)).all()


def test_un_valore_sconosciuto_e_vuoto():
    m = modello.matrice(pl.DataFrame({"fonte": ["idea", "leo", "segnale:trend_1h"], "a": [1.0, None, 2.0]}), ["a", "fonte"])
    assert m.dtype == np.float32 and np.isnan(m[1, 0]) and np.isnan(m[:2, 1]).all() and m[2, 1] >= 0


def test_le_pieghe_vanno_solo_in_avanti():
    d = dati(5_000)
    t, u = d["t"].to_numpy(), d["uscita_ts"].to_numpy()
    pz = modello.pieghe(t, u)
    assert len(pz) == 3
    for al, pr in pz:
        assert u[al].max() < t[pr].min() and t[al].max() <= t[pr].min() - 11 * DAY
    assert len(np.unique(np.concatenate([p for _, p in pz]))) == sum(len(p) for _, p in pz)


def test_quantile():
    al, _, pr = tagli(dati())
    m = modello.allena(modello.matrice(al, COL), al["y"].to_numpy(), COL, "quantile")
    assert (pr["y"].to_numpy() < m.prevedi(modello.matrice(pr, COL))).mean() == pytest.approx(0.75, abs=0.04)
    assert max(m.importanza(), key=m.importanza().get) == "a"


def test_platt_raddrizza_le_probabilita():
    r = np.random.default_rng(5)
    x = r.normal(size=20_000)
    y = (r.random(20_000) < 1 / (1 + np.exp(-(0.5 * x - 1)))).astype(float)
    p = modello.applica_platt(modello.platt(1 / (1 + np.exp(-2 * x)), y), 1 / (1 + np.exp(-2 * x)))
    for giu, su in ((-9, -0.5), (-0.5, 0.5), (0.5, 9)):
        m = (x > giu) & (x <= su)
        assert p[m].mean() == pytest.approx(y[m].mean(), abs=0.015)


def test_platt_con_esiti_tutti_uguali_non_si_rompe():
    p = modello.applica_platt(modello.platt(np.array([0.2, 0.3, 0.4]), np.zeros(3)), np.array([0.3]))
    assert 0 <= p[0] < 0.5


def test_salvato_e_riletto_risponde_uguale(tmp_path):
    al, ca, pr = tagli(dati(4_000))
    s = modello.Stima(COL).allena(al, ca, "y")
    s.salva(tmp_path / "x" / "stima.json")
    r = modello.Stima.leggi(tmp_path / "x" / "stima.json")
    assert np.array_equal(r.prevedi(pr), s.prevedi(pr)) and (r.b, r.media, r.colonne) == (s.b, s.media, COL)
    s.modello.salva(tmp_path / "m.json")
    assert np.array_equal(modello.Modello.leggi(tmp_path / "m.json").prevedi(modello.matrice(pr, COL)), s.grezza(pr))
