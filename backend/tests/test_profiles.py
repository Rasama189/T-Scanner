import math

import pytest

from backend.backtest.engine import Params, run_instrument
from backend.scanner.profiles import H1, aggregate_hour, clean_profiles, stop_target_hit, trend_signals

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
