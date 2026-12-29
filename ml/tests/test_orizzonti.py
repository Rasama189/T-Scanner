import numpy as np
import polars as pl
import pytest

from ml.giudice import orizzonti
from ml.giudice.esiti import Percorso

M = 60_000
T0 = 1_700_006_400_000


def minuti(n, salta=()):
    o = 100.0 + np.arange(n)
    tieni = np.array([k not in salta for k in range(n)])
    ts = T0 + np.arange(n) * M
    return Percorso(*(x[tieni] for x in (ts, o, o + 1, o - 1, o + 0.5, ts + M)))


def test_rendimento_a_mano():
    """Si entra all'apertura del primo minuto dopo la chiusura e si esce all'ultimo prezzo dell'orizzonte."""
    r = orizzonti.rendimenti(minuti(400), np.array([T0 + 10 * M]), 5)
    assert r[0] == pytest.approx(114.5 / 110 - 1)
    assert orizzonti.rendimenti(minuti(400), np.array([T0 + 10 * M]), 60)[0] == pytest.approx(169.5 / 110 - 1)


def test_vuoto_se_mancano_i_minuti():
    t = np.array([T0 + 10 * M])
    assert np.isnan(orizzonti.rendimenti(minuti(400, salta=range(10, 17)), t, 60)[0])   # manca l'ingresso
    assert np.isnan(orizzonti.rendimenti(minuti(400, salta=range(60, 90)), t, 60)[0])   # manca l'uscita
    assert np.isnan(orizzonti.rendimenti(minuti(60), t, 60)[0])                          # i dati finiscono prima
    assert not np.isnan(orizzonti.rendimenti(minuti(400, salta=(10, 11)), t, 60)[0])


def test_misura():
    d = pl.DataFrame({"t": np.arange(1000) * 86_400_000, "blocco": [0] * 1000, "p": [0.6] * 500 + [0.51] * 500, "sicura": [True] * 500 + [False] * 500,
                      "rend": [0.01] * 300 + [-0.01] * 200 + [0.01] * 250 + [-0.01] * 250, "costo": [0.002] * 1000})
    m = orizzonti.riassumi(d)
    assert m["indovinate"] == 0.55 and m["indovinate_sicure"] == 0.6 and m["movimento"] == pytest.approx(0.01)
    assert m["cattura"] == pytest.approx(0.001) and m["pareggio"] == pytest.approx(0.6) and m["basso"] < 0.55 < m["alto"]
