import numpy as np
import polars as pl
import pytest

from ml.giudice.esiti import Percorso
from ml.vivo import analisi

MIN, H, DAY = 60_000, 3_600_000, 86_400_000


def strada(prezzi, ampiezza=0.0):
    """Candele da 1 minuto che passano per questi prezzi."""
    c = np.array(prezzi, float)
    o = np.concatenate([[c[0]], c[:-1]])
    ts = np.arange(len(c), dtype=np.int64) * MIN
    return Percorso(ts, o, np.maximum(o, c) + ampiezza, np.minimum(o, c) - ampiezza, c, ts + MIN)


def test_long_arriva_al_target():
    assert analisi.segui(strada([100, 101, 103, 106]), 0, 1, 98, 105) == (3, 4 * MIN, 105.0, "target")


def test_short_tocca_lo_stop():
    assert analisi.segui(strada([100, 99, 101, 103]), 0, -1, 102, 90) == (3, 4 * MIN, 102.0, "stop")


def test_nella_stessa_candela_conta_lo_stop():
    assert analisi.segui(strada([100, 100, 100], ampiezza=5), 0, 1, 98, 102)[3] == "stop"


def test_se_apre_oltre_lo_stop_paga_l_apertura():
    p = strada([100, 100, 100, 100])
    p.o[2] = p.l[2] = 90
    assert analisi.segui(p, 0, 1, 98, 110) == (2, 2 * MIN, 90.0, "stop")


def test_senza_target_chiude_dopo_dieci_giorni():
    ts = np.arange(300, dtype=np.int64) * H
    p = Percorso(ts, *(np.full(300, 100.0) for _ in range(4)), ts + H)
    assert analisi.segui(p, 0, 1, 90, None) == (240, 10 * DAY, 100.0, "tempo")


def test_dati_finiti_prima_dell_uscita():
    assert analisi.segui(strada([100, 101]), 0, 1, 90, 120) is None


def test_livelli_a_caso_sensati_e_ripetibili():
    a, b = (analisi.livelli(np.random.default_rng(4), 5_000) for _ in range(2))
    assert np.array_equal(a[0], b[0]) and a[0].min() >= 0.5 and a[0].max() <= 12
    assert 0.1 < np.isnan(a[1]).mean() < 0.2 and np.nanmin(a[1]) >= 0.5 and np.nanmax(a[1]) <= 30


def test_controlla_i_livelli_di_chi_chiede():
    ok = dict(lato=1, prezzo=100.0, sl=98.0, tp=104.0)
    assert analisi.controlla(**ok) is None
    assert "stop" in analisi.controlla(**ok | {"sl": 101.0})
    assert "target" in analisi.controlla(**ok | {"tp": 99.0})
    assert "stop" in analisi.controlla(**ok | {"sl": None})
    assert analisi.controlla(**ok | {"tp": None}) is None
    assert analisi.controlla(-1, 100.0, 102.0, 95.0) is None


def _esempi(n=6_000, seme=0, bravo=0.8):
    r = np.random.default_rng(seme)
    sl, tp = analisi.livelli(r, n)
    d = {c: r.normal(size=n) for c in analisi.COLONNE if c not in ("sl_atr", "tp_atr", "caso", "classe")}
    caso = np.where(np.isnan(tp), np.nan, sl / (sl + tp))
    q = np.clip(np.nan_to_num(caso, nan=0.4) + 0.12 * bravo * d["mov_1"], 0.02, 0.98)
    vinto = r.random(n) < q
    t = np.sort(r.integers(0, 900 * DAY, n))
    lordo = np.where(vinto, np.nan_to_num(tp, nan=2.0) / sl, -1.0)
    return pl.DataFrame({"t": t, "uscita_ts": t + DAY, "sl_atr": sl, "tp_atr": tp, "caso": caso, "classe": ["crypto"] * n, "lordo": lordo,
                         "costo": np.full(n, 0.05), "vinto": vinto.astype(float), **d}).with_columns(pl.col("tp_atr", "caso").fill_nan(None))


def test_impara_probabilita_vere_e_mette_il_costo_a_parte(tmp_path):
    d = _esempi()
    analisi.allena(d.filter(pl.col("t") < 600 * DAY), d.filter(pl.col("t").is_between(610 * DAY, 700 * DAY)), tmp_path, {"nome": "x"})
    m = analisi.Analista.leggi(tmp_path)
    q = _esempi(3_000, seme=8)
    g = m.giudica(q)
    assert g.columns == ["prob", "lordo"]
    alti = g["prob"] > g["prob"].quantile(0.8)
    assert g.filter(alti)["prob"].mean() == pytest.approx(q.filter(alti)["vinto"].mean(), abs=0.06)
