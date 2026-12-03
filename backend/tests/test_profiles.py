import math

import pytest

from backend.backtest.engine import Params, run_instrument
from backend.backtest.engine import atr_series
from backend.scanner.profiles import (H1, TRAIL_LABEL, aggregate_hour, clean_profiles, stop_target_hit, trail_stop,
                                      trend_signals)

DAY = 86_400_000


def hourly(n=900, amp=3.0, period=37, drift=0.004):
    out = []
    for i in range(n):
        c = 100 + amp * math.sin(i * 2 * math.pi / period) + i * drift
        o = 100 + amp * math.sin((i - 1) * 2 * math.pi / period) + (i - 1) * drift
        out.append([DAY + i * H1, o, max(o, c) * 1.002, min(o, c) * 0.998, c, 1.0 + (i % 7)])
    return out


@pytest.mark.parametrize("sides", ["both", "long"])
def test_trend_signals_match_backtest_entries(sides):
    cs = hourly()
    params = {"ema_len": 9, "sides": sides, "atr_stop": 1.5, "atr_target": 3, "trend_len": 200, "vwap_slope": True}
    sigs = trend_signals(cs, params)
    bt = run_instrument("X", cs, Params(bar="1H", exit="atr", fee_pct=0, **params))
    taken = {t["entry_ts"] - H1 for t in bt["trades"]}
    sig_ts = {s["ts"] for s in sigs}
    assert taken and taken <= sig_ts  # ogni ingresso del backtest è un segnale del profilo
    # i segnali in più sono solo quelli arrivati con una posizione già aperta
    f = bt["funnel"]
    assert f["taken"] <= len(sig_ts) <= f["taken"] + f["in_position"]
    t0 = bt["trades"][0]
    s0 = next(s for s in sigs if s["ts"] == t0["entry_ts"] - H1)
    assert s0["price"] == pytest.approx(t0["entry_px"])


def test_only_last_equals_full_series():
    cs = hourly()
    params = {"ema_len": 9, "sides": "both"}
    full = {s["ts"] for s in trend_signals(cs, params)}
    last = set()
    for k in range(250, len(cs)):
        last |= {s["ts"] for s in trend_signals(cs[:k + 1], params, only_last=True)}
    assert last == {t for t in full if t >= cs[250][0]}


def test_stop_target_order_and_gaps():
    assert stop_target_hit("long", 95, 110, 100, 111, 94) == (95, "stop")
    assert stop_target_hit("long", 95, 110, 100, 111, 99) == (110, "target")
    assert stop_target_hit("long", 95, 110, 93, 96, 92) == (93, "stop (gap)")
    assert stop_target_hit("short", 105, 90, 100, 104, 89) == (90, "target")
    assert stop_target_hit("short", 105, 90, 100, 104, 95) is None


def test_aggregate_hour_needs_all_twenty():
    cs = [[i * 180_000, 1, 2 + i, 0.5, 1.5, 1] for i in range(20)]
    h = aggregate_hour(cs, 0)
    assert h == [0.0, 1, 21, 0.5, 1.5, 20]
    assert aggregate_hour(cs[:-1], 0) is None


def test_clean_profiles_validates():
    assert clean_profiles({"trend_1h": {"enabled": False, "atr_stop": "2"}}) == {"trend_1h": {"enabled": False, "atr_stop": 2.0}}
    with pytest.raises(ValueError):
        clean_profiles({"nope": {"enabled": True}})
    with pytest.raises(ValueError):
        clean_profiles({"trend_1h": {"sides": "up"}})


# ---------- uscita del Trend 1h: stop mobile chandelier ----------
def test_trend_signals_default_exit_is_trailing_stop():
    cs = hourly()
    sigs = trend_signals(cs, {"trend_len": 0})
    assert sigs
    for s in sigs:
        d = 1 if s["side"] == "long" else -1
        assert s["target"] is None
        assert s["stop"] == pytest.approx(s["price"] - d * 2.0 * s["atr"])
    fixed = trend_signals(cs, {"trend_len": 0, "exit": "atr"})
    assert all(s["target"] is not None for s in fixed)


def test_stop_target_hit_without_target_checks_only_stop():
    assert stop_target_hit("long", 95, None, 100, 200, 96) is None
    assert stop_target_hit("long", 95, None, 100, 101, 94, TRAIL_LABEL) == (95, TRAIL_LABEL)
    assert stop_target_hit("short", 105, None, 107, 108, 100, TRAIL_LABEL) == (107, TRAIL_LABEL + " (gap)")


def test_trail_stop_ratchets_and_is_idempotent():
    cs = hourly()
    atr = atr_series(cs)
    i0 = 300
    ep = cs[i0][4]
    stop0 = ep - 2 * atr[i0]
    prev = stop0
    for j in range(i0 + 1, i0 + 60):
        st = trail_stop(cs[:j + 1], "long", ep, stop0, 2.0, cs[i0 + 1][0])
        assert st >= prev  # mai a sfavore
        assert trail_stop(cs[:j + 1], "long", ep, st, 2.0, cs[i0 + 1][0]) == st
        prev = st
    hi = max(c[2] for c in cs[i0 + 1:i0 + 60])
    assert prev <= hi - 2 * min(atr[i0 + 1:i0 + 60]) + 1e-9
    # short speculare: lo stop scende
    s_short = trail_stop(cs[:i0 + 40], "short", ep, ep + 2 * atr[i0], 2.0, cs[i0 + 1][0])
    assert s_short <= ep + 2 * atr[i0]


@pytest.mark.parametrize("mult", [1.5, 2.0, 3.0])
def test_scanner_trailing_matches_backtest_trail_exit(mult):
    """Ingresso dal segnale del profilo, stop controllato su ogni candela e spostato a fine candela con trail_stop:
    stesse uscite (prezzo e candela) dell'uscita "trail" del Backtest."""
    cs = hourly(amp=4.0, period=53)
    params = {"ema_len": 9, "sides": "both", "trend_len": 0, "vwap_slope": False, "trail_atr": mult}
    bt = run_instrument("X", cs, Params(bar="1H", exit="trail", fee_pct=0, **params))
    trades = [t for t in bt["trades"] if t["reason"] != "fine periodo"]
    assert len(trades) >= 5
    sigs = {s["ts"]: s for s in trend_signals(cs, params)}
    idx = {c[0]: k for k, c in enumerate(cs)}
    for t in trades:
        s = sigs[t["entry_ts"] - H1]
        i0 = idx[s["ts"]]
        stop, hit = s["stop"], None
        for j in range(i0 + 1, len(cs)):
            hit = stop_target_hit(s["side"], stop, s["target"], cs[j][1], cs[j][2], cs[j][3], TRAIL_LABEL)
            if hit:
                break
            stop = trail_stop(cs[:j + 1], s["side"], s["price"], stop, mult, cs[i0 + 1][0])
        assert hit is not None
        assert hit[0] == pytest.approx(t["exit_px"])
        assert hit[1] == t["reason"]
        assert cs[j][0] + H1 == t["exit_ts"]


def test_backtest_trail_exit_validation_and_reason():
    p = Params.from_dict({"bar": "1H", "exit": "trail", "trail_atr": 50})
    assert p.trail_atr == 20.0
    with pytest.raises(ValueError):
        Params.from_dict({"exit": "chandelier"})
    bt = run_instrument("X", hourly(), Params(bar="1H", exit="trail", fee_pct=0, trend_len=0))
    reasons = {t["reason"] for t in bt["trades"]}
    assert reasons <= {"stop mobile", "stop mobile (gap)", "fine periodo"}
    assert "stop mobile" in reasons


def test_clean_profiles_exit():
    assert clean_profiles({"trend_1h": {"exit": "atr", "trail_atr": "0.1"}}) == {"trend_1h": {"exit": "atr", "trail_atr": 0.5}}
    with pytest.raises(ValueError):
        clean_profiles({"trend_1h": {"exit": "ema"}})


def _random_15m(n=3000, seed=3):
    import random
    rng = random.Random(seed)
    out, c = [], 100.0
    for i in range(n):
        o = c
        c = o * (1 + rng.gauss(0, 0.004) + (0.003 if (i // 3) % 17 == 0 else 0))  # qualche serie di candele forti
        h = max(o, c) * (1 + abs(rng.gauss(0, 0.0015)))
        lo = min(o, c) * (1 - abs(rng.gauss(0, 0.0015)))
        out.append([DAY + i * 900_000, o, h, lo, c, 1 + rng.random() * (3 if (i // 3) % 17 == 0 else 1)])
    return out


def test_soldiers_signals_match_backtest():
    from backend.scanner.profiles import soldiers_signals
    cs = _random_15m()
    params = {"sides": "both", "body_atr": 0.3, "wick_max": 0.5, "context": "none", "r_target": 2, "rvol_min": 1.2}
    sigs = soldiers_signals(cs, params)
    bt = run_instrument("X", cs, Params(bar="15m", entry="soldiers", exit="pattern", fee_pct=0, **params))
    assert len(bt["trades"]) >= 5
    by_ts = {s["ts"]: s for s in sigs}
    for t in bt["trades"]:
        s = by_ts[t["entry_ts"] - 900_000]  # ogni ingresso del backtest è un segnale del profilo
        assert s["side"] == t["side"] and s["price"] == pytest.approx(t["entry_px"])
        if t["reason"] == "target":
            assert s["target"] == pytest.approx(t["exit_px"])
        if t["reason"] == "stop":
            assert s["stop"] == pytest.approx(t["exit_px"])
    f = bt["funnel"]
    assert f["taken"] <= len(sigs) <= f["taken"] + f["in_position"]
    # valutare solo l'ultima candela dà gli stessi segnali
    last = set()
    for k in range(100, len(cs)):
        last |= {s["ts"] for s in soldiers_signals(cs[k - 99:k + 1], params, only_last=True)}
    assert {t for t in by_ts if t >= cs[100][0]} <= last | {t for t in by_ts if t < cs[100][0]}


def test_aggregate_15m_only_complete_bars():
    from backend.scanner.profiles import aggregate_15m
    cs = [[i * 180_000, 1, 2 + i, 0.5, 1.5 + i, 1] for i in range(12)]
    out = aggregate_15m(cs)
    assert [c[0] for c in out] == [0.0, 900_000.0]  # la terza (2 candele 3m) non è completa
    assert out[0] == [0.0, 1, 6, 0.5, 5.5, 5]


def test_clean_profiles_soldiers():
    assert clean_profiles({"soldiers_15m": {"enabled": False, "body_atr": "0.8", "rvol_min": 2}}) == \
        {"soldiers_15m": {"enabled": False, "body_atr": 0.8, "rvol_min": 2.0}}
    with pytest.raises(ValueError):
        clean_profiles({"soldiers_15m": {"context": "boh"}})
