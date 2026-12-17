import math

import pytest

from backend.scanner import triple_rsi as t
from backend.scanner.profiles import LEVEL_PROFILES, PROFILES, clean_profiles

DAY = t.DAY


def ref_rsi(close, n):
    """RSI di Wilder scritto per esteso, come riferimento."""
    gains = [max(b - a, 0) for a, b in zip(close, close[1:])]
    losses = [max(a - b, 0) for a, b in zip(close, close[1:])]
    out = [math.nan] * len(close)
    ag, al = sum(gains[:n]) / n, sum(losses[:n]) / n
    out[n] = 100 - 100 / (1 + ag / al) if al else 100.0
    for i in range(n + 1, len(close)):
        ag = (ag * (n - 1) + gains[i - 1]) / n
        al = (al * (n - 1) + losses[i - 1]) / n
        out[i] = 100 - 100 / (1 + ag / al) if al else 100.0
    return out


def candles(closes, start=0):
    return [[start + i * DAY, c, c * 1.01, c * 0.99, c, 1.0] for i, c in enumerate(closes)]


def test_rsi_matches_wilder():
    cl = [100, 102, 101, 104, 103, 99, 98, 100, 97, 95, 96, 99, 101, 100, 98]
    for n in (2, 3, 5):
        a, b = t.rsi_series(cl, n), ref_rsi(cl, n)
        assert all((math.isnan(x) and math.isnan(y)) or abs(x - y) < 1e-9 for x, y in zip(a, b))


def test_weekday_and_weekday_filter():
    assert t.weekday(0) == 3  # 1/1/1970 giovedì
    rows = candles([1] * 7)  # gio, ven, sab, dom, lun, mar, mer
    assert [t.weekday(r[0]) for r in t.daily_rows("trsi_stock", rows)] == [3, 4, 0, 1, 2]
    assert len(t.daily_rows("trsi_crypto", rows)) == 7


def test_signal_after_three_declines_and_filters(monkeypatch):
    up = [100 + i * 0.5 for i in range(170)]  # sopra la SMA150
    cl = up + [up[-1] - 4, up[-1] - 9, up[-1] - 15]  # tre chiusure in calo: RSI(3) crolla
    s = t.signals("trsi_crypto", candles(cl))
    assert s and s[-1]["ts"] == (len(cl) - 1) * DAY and s[-1]["side"] == "long"
    p = t.TRSI_PROFILES["trsi_crypto"]
    a = s[-1]["atr"]
    assert s[-1]["stop"] == pytest.approx(cl[-1] - p["trail_atr"] * a)
    assert s[-1]["target"] == pytest.approx(cl[-1] + p["target_atr"] * a)
    assert t.signals("trsi_crypto", candles(cl), only_last=True)[0]["ts"] == s[-1]["ts"]
    # solo due cali: niente segnale sull'ultima candela
    assert not t.signals("trsi_crypto", candles(cl[:-1] + [cl[-2] + 1]), only_last=True)
    # sotto la SMA150: niente segnale
    down = [200 - i * 0.5 for i in range(170)]
    assert not t.signals("trsi_crypto", candles(down + [down[-1] - 4, down[-1] - 9, down[-1] - 15]))
    # azioni: nessun filtro trend ma serve l'RSI di 3 candele fa sotto 60 (dopo una salita è sopra: scartato)
    assert not t.signals("trsi_stock", candles(cl), only_last=True)
    monkeypatch.setitem(t.TRSI_PROFILES["trsi_stock"], "prior", 100.0)
    st = t.signals("trsi_stock", candles(cl), only_last=True)
    a = st[0]["atr"]
    assert st[0]["stop"] == pytest.approx(cl[-1] - 5 * a) and st[0]["target"] == pytest.approx(cl[-1] + 2 * a)
    # titolo appena quotato (meno di 14 giorni): il segnale resta, senza livelli
    new = t.signals("trsi_stock", candles(cl[-10:]), only_last=True)
    assert new and new[0]["stop"] is None and new[0]["target"] is None


def test_split_is_not_a_crash():
    # SanDisk, 20/11/2026: 748,3 -> 81 con uno split 10:1 a metà giornata
    rows = [[0, 780, 846, 736, 748.3, 1], [DAY, 750, 752.18, 78.25, 81, 1], [2 * DAY, 84.3, 100.67, 81.35, 88, 1]]
    a = t.adjust_splits(rows)
    assert a[0][1:5] == pytest.approx([78, 84.6, 73.6, 74.83])
    assert a[1][1:5] == pytest.approx([75, 81, 75, 81]) and a[2] == rows[2]
    assert rows[0][4] == 748.3  # gli originali non cambiano
    # due split: i prezzi più vecchi li prendono entrambi
    b = t.adjust_splits([[0, 800, 800, 800, 800, 1], [DAY, 400, 404, 396, 400, 1], [2 * DAY, 100, 101, 99, 100, 1]])
    assert b[0][4] == pytest.approx(100) and b[1][1:5] == pytest.approx([100, 101, 99, 100])
    # raggruppamento 1:8
    assert t.split_factor(2.02, 15.6) == 8
    # movimenti veri: non si toccano
    for p, c in ((100, 58.4), (100, 42), (100, 170), (100, 235), (81, 88)):
        assert t.split_factor(p, c) is None, (p, c)


def test_old_stock_signals_get_levels(monkeypatch, tmp_path):
    from backend.scanner import engine
    from backend.storage.db import DB
    db = DB(tmp_path / "t.db")
    monkeypatch.setattr(engine, "db", db)
    monkeypatch.setitem(t.TRSI_PROFILES["trsi_stock"], "prior", 100.0)
    monkeypatch.setattr(t, "weekday", lambda ts: 0)
    cl = [100 + i * 0.5 for i in range(30)] + [110, 105, 99]
    sc = engine.Scanner()
    sc.d1["AAPL"] = candles(cl)
    ts = (len(cl) - 1) * DAY
    for inst in ("AAPL", "ALTRO"):  # il secondo non ha candele: resta com'è
        db.x("INSERT INTO signals(ts,close_ts,inst,side,confirmed,price,profile,bar) VALUES(?,?,?,'long',1,99,'trsi_stock','1D')",
             (ts, ts + DAY, inst))
    assert sc.fill_trsi_levels() == 1 and sc.fill_trsi_levels() == 0
    a, b = db.q("SELECT stop, target FROM signals ORDER BY id")
    assert a["stop"] < 99 < a["target"] and b["stop"] is None


def test_rsi_exit_and_trail():
    cl = [100 - i for i in range(10)] + [95, 99, 104]
    hit = t.rsi_exit("trsi_crypto", candles(cl))
    assert hit and hit[0] == 104 and hit[1].startswith(t.RSI_EXIT)
    assert t.rsi_exit("trsi_crypto", candles([100 - i for i in range(10)])) is None
    rows = candles([100] * 20 + [101, 103, 102, 106])
    entry_day = rows[19][0]
    s1 = t.trail_stop("trsi_crypto", rows, 100, 90, entry_day)
    assert s1 > 90
    assert t.trail_stop("trsi_crypto", rows, 100, s1, entry_day) == s1  # idempotente
    assert t.trail_stop("trsi_crypto", rows, 100, 200, entry_day) == 200  # mai all'indietro
    assert t.trail_stop("trsi_stock", rows, 100, 90, entry_day) == 90  # azioni: stop mobile spento


def test_aggregate_day():
    h1 = [[i * 3_600_000, 10 + i, 11 + i, 9 + i, 10.5 + i, 2.0] for i in range(24)]
    assert t.aggregate_day(h1, 0) == [0.0, 10, 34, 9, 33.5, 48.0]
    assert t.aggregate_day(h1[:-1], 0) is None


def test_registered_as_profiles():
    for pid in t.TRSI_PROFILES:
        assert PROFILES[pid]["bar"] == "1D" and pid in LEVEL_PROFILES
    assert clean_profiles({"trsi_stock": {"enabled": False}}) == {"trsi_stock": {"enabled": False}}


def test_stock_stop_capped_at_20pct(monkeypatch, tmp_path):
    # titolo molto volatile: 5 ATR sarebbero oltre il 20% dall'ingresso, lo stop si ferma al 20%
    monkeypatch.setitem(t.TRSI_PROFILES["trsi_stock"], "prior", 100.0)
    up = [100 + i * 0.5 for i in range(30)]
    cl = up + [up[-1] * 0.8, up[-1] * 0.62, up[-1] * 0.5]
    rows = [[i * DAY, c, c * 1.12, c * 0.88, c, 1] for i, c in enumerate(cl)]
    s = t.signals("trsi_stock", rows, only_last=True)[0]
    assert 5 * s["atr"] > 0.2 * s["price"]
    assert s["stop"] == pytest.approx(s["price"] * 0.8) and s["target"] == pytest.approx(s["price"] + 2 * s["atr"])
    # titolo tranquillo: resta 5 ATR
    calm = t.signals("trsi_stock", candles([100 + i * 0.5 for i in range(30)] + [110, 105, 99]), only_last=True)[0]
    assert calm["stop"] == pytest.approx(99 - 5 * calm["atr"]) and calm["stop"] > 99 * 0.8
    # segnali già salvati con lo stop oltre il 20%: si avvicinano all'avvio, gli altri non cambiano
    from backend.scanner import engine
    from backend.storage.db import DB
    db = DB(tmp_path / "t.db")
    monkeypatch.setattr(engine, "db", db)
    for stop in (15.02, 50.0):
        db.x("INSERT INTO signals(ts,close_ts,inst,side,confirmed,price,stop,target,profile,bar) "
             "VALUES(0,1,'MSTR','long',1,54.43,?,70.19,'trsi_stock','1D')", (stop,))
    sc = engine.Scanner()
    assert sc.fill_trsi_levels() == 1 and sc.fill_trsi_levels() == 0
    a, b = db.q("SELECT stop FROM signals ORDER BY id")
    assert a["stop"] == pytest.approx(54.43 * 0.8) and b["stop"] == 50.0
