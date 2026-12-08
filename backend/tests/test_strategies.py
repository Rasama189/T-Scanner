"""Libreria di strategie, profili della libreria e metriche del conto."""
import math
import random
from datetime import datetime, timezone

import pytest

from backend.backtest import strategies as lib
from backend.backtest.engine import BAR_MS, Params, run_instrument
from backend.paper.metrics import account_metrics

H1 = 3_600_000
M15 = 900_000


def walk(n=3000, bar=M15, seed=3, start=None):
    """Passeggiata casuale con volumi: candele [ts,o,h,l,c,vol] allineate a UTC."""
    rng = random.Random(seed)
    ts = start or int(datetime(2026, 3, 2, tzinfo=timezone.utc).timestamp() * 1000)
    px = 100.0
    out = []
    for i in range(n):
        o = px
        c = o * (1 + rng.gauss(0, 0.004))
        h = max(o, c) * (1 + abs(rng.gauss(0, 0.002)))
        l = min(o, c) * (1 - abs(rng.gauss(0, 0.002)))
        v = rng.uniform(50, 150) * (3 if rng.random() < 0.05 else 1)
        buy = v * min(1.0, max(0.0, 0.5 + (c - o) / o * 60 + rng.gauss(0, 0.2)))
        big = v * rng.random() * 0.4
        out.append([ts + i * bar, o, h, l, c, v, buy, v - buy, big * rng.random(), big * rng.random()])
        px = c
    return out


def test_session_open_dst():
    d = lambda y, m, dd: int(datetime(y, m, dd, tzinfo=timezone.utc).timestamp() * 1000)
    # New York 9:30: 13:30 UTC d'estate, 14:30 d'inverno
    assert lib.session_open(d(2026, 7, 1), "us") == d(2026, 7, 1) + int(13.5 * H1)
    assert lib.session_open(d(2026, 1, 15), "us") == d(2026, 1, 15) + int(14.5 * H1)
    assert lib.session_open(d(2026, 3, 9), "us") == d(2026, 3, 9) + int(13.5 * H1)  # dopo la 2ª domenica di marzo
    assert lib.session_open(d(2026, 3, 7), "us") == d(2026, 3, 7) + int(14.5 * H1)
    # Londra 8:00: 7:00 UTC d'estate, 8:00 d'inverno
    assert lib.session_open(d(2026, 6, 1), "london") == d(2026, 6, 1) + 7 * H1
    assert lib.session_open(d(2026, 12, 1), "london") == d(2026, 12, 1) + 8 * H1
    assert lib.session_open(d(2026, 6, 1), "utc") == d(2026, 6, 1)


def test_clean_validates():
    assert lib.clean("orb", {"session": "london", "or_bars": 2.6})["or_bars"] == 3
    with pytest.raises(ValueError):
        lib.clean("orb", {"session": "tokyo"})
    with pytest.raises(ValueError):
        lib.clean("ema_ribbon", {"fast": 30, "mid": 21})
    with pytest.raises(ValueError):
        lib.clean("nope", {})
    with pytest.raises(ValueError):  # uscita ai livelli solo con le strategie della libreria
        Params.from_dict({"entry": "ema_vwap", "exit": "levels"})


@pytest.mark.parametrize("sid", list(lib.STRATEGIES))
def test_levels_are_on_the_right_side(sid):
    cs = walk()
    sigs = lib.signals(sid, cs, {}, M15)
    for s in sigs:
        d = 1 if s["side"] == "long" else -1
        assert d * (s["price"] - s["stop"]) > 0
        if s["target"] is not None:
            assert d * (s["target"] - s["price"]) > 0


@pytest.mark.parametrize("sid", list(lib.STRATEGIES))
def test_only_last_matches_full_series(sid):
    """Il segnale calcolato dal vivo sull'ultima candela è lo stesso dello storico (niente sguardi al futuro)."""
    cs = walk(1500, seed=11)
    full = {s["ts"]: s for s in lib.signals(sid, cs, {}, M15)}
    for k in range(400, len(cs), 7):
        last = lib.signals(sid, cs[:k + 1], {}, M15, only_last=True)
        want = full.get(int(cs[k][0]))
        assert (last[0] if last else None) == want


def test_orb_one_breakout_per_session():
    cs = walk(96 * 20, seed=5)
    sigs = lib.signals("orb", cs, {"session": "utc", "or_bars": 4, "window_h": 20, "vwap_filter": False}, M15)
    days = [s["ts"] // 86_400_000 for s in sigs]
    assert len(days) == len(set(days)) and len(sigs) > 5
    for s in sigs:  # mai durante il range d'apertura
        assert s["ts"] % 86_400_000 >= 4 * M15


@pytest.mark.parametrize("sid", list(lib.STRATEGIES))
def test_backtest_uses_strategy_levels(sid):
    cs = walk(2500, seed=7)
    p = Params.from_dict({"bar": "15m", "entry": sid, "exit": "levels", "fee_pct": 0.05})
    r = run_instrument("X", cs, p)
    sigs = {s["ts"] + M15: s for s in lib.signals(sid, cs, {}, M15)}
    assert r["trades"]
    for t in r["trades"]:
        s = sigs[t["entry_ts"]]
        assert t["entry_px"] == s["price"]
        if t["reason"] == "stop":
            assert t["exit_px"] == s["stop"]
        if t["reason"] == "target":
            assert t["exit_px"] == s["target"]


def test_lib_profile_matches_backtest(monkeypatch):
    from backend.scanner import profiles as pr
    monkeypatch.setitem(pr.LIB_PROFILES, "test_1h", {"name": "T", "short": "t", "bar": "1H", "strategy": "breakout",
                                                     "exit": "levels", "params": {"rvol_min": 1.2, "trend_len": 50},
                                                     "sp": {"lookback": 20}})
    cs = walk(3000, bar=H1, seed=9)
    sigs = pr.lib_signals("test_1h", cs)
    p = pr.lib_params("test_1h")
    r = run_instrument("X", cs, p)
    taken = {t["entry_ts"] - H1 for t in r["trades"]}
    ts = {s["ts"] for s in sigs}
    assert taken and taken <= ts  # ogni trade del backtest è un segnale del profilo (con la posizione aperta si salta)
    shorts = pr.lib_signals("test_1h", cs, {"sides": "short"})
    assert shorts and all(s["side"] == "short" for s in shorts)


def test_account_metrics():
    t0 = 1_780_000_000_000
    trades = [
        {"inst": "BTC-USDT-SWAP", "side": "long", "open_ts": t0, "close_ts": t0 + H1, "fees": 1, "funding": 0, "pnl": 100, "signal_id": 1, "reason": "take profit"},
        {"inst": "BTC-USDT-SWAP", "side": "short", "open_ts": t0 + 2 * H1, "close_ts": t0 + 3 * H1, "fees": 1, "funding": 0, "pnl": -50, "signal_id": None, "reason": "stop loss"},
        {"inst": "ETH-USDT-SWAP", "side": "long", "open_ts": t0 + 86_400_000, "close_ts": t0 + 86_400_000 + H1, "fees": 1, "funding": 0.5, "pnl": -50, "signal_id": 2, "reason": "chiusura manuale"},
        {"inst": "ETH-USDT-SWAP", "side": "long", "open_ts": t0 + 2 * 86_400_000, "close_ts": t0 + 2 * 86_400_000 + H1, "fees": 1, "funding": 0, "pnl": 30, "signal_id": 2, "reason": "take profit"},
    ]
    m = account_metrics(trades, 1000.0, [], {"balance": 1030, "equity": 1030, "positions": []},
                        {1: "trend_1h", 2: "soldiers_15m"}, now_ms=t0 + 3 * 86_400_000)
    assert m["count"] == 4 and m["net"] == 30
    assert m["win_rate"] == 0.5
    assert m["profit_factor"] == pytest.approx(130 / 100)
    assert m["max_drawdown_abs"] == pytest.approx(100)  # da 1100 a 1000
    assert m["max_drawdown"] == pytest.approx(100 / 1100 * 100)
    assert m["max_loss_streak"] == 2 and m["max_win_streak"] == 1 and m["current_streak"] == 1
    assert m["total_return"] == pytest.approx(3.0)
    assert {g["key"] for g in m["by_profile"]} == {"trend_1h", "soldiers_15m", "manuale"}
    assert {g["key"] for g in m["by_reason"]} == {"take profit", "stop loss", "manuale"}
    assert m["balance_curve"][-1][1] == pytest.approx(1030)
    assert len(m["daily"]) == 3 and m["days_positive"] == 2
    assert sum(b["count"] for b in m["hist"]) == 4
    empty = account_metrics([], 1000.0, [], {"balance": 1000, "equity": 1000, "positions": []})
    assert empty["count"] == 0 and empty["win_rate"] is None and empty["max_drawdown"] == 0


def test_alphatrend_signals_alternate_and_line_ratchets():
    cs = walk(2000, seed=21)
    at, sig = lib.alphatrend(cs, 0.2, 28)
    s = [x for x in sig if x]
    assert len(s) > 10 and all(a != b for a, b in zip(s, s[1:]))  # BUY e SELL sempre alternati
    p = Params.from_dict({"bar": "15m", "entry": "alphatrend", "exit": "strategy", "fee_pct": 0.05, "sp": {"exit_mode": "reverse"}})
    r = run_instrument("X", cs, p)
    assert r["trades"] and all(t["reason"] in ("segnale opposto", "fine periodo") for t in r["trades"])
    # uscita al tocco: il prezzo d'uscita è la linea più vicina all'ultima chiusura (o l'apertura in gap)
    p = Params.from_dict({"bar": "15m", "entry": "alphatrend", "exit": "strategy", "fee_pct": 0.05})
    r = run_instrument("X", cs, p)
    ts = {int(c[0]): k for k, c in enumerate(cs)}
    for t in r["trades"]:
        if t["reason"] == "AlphaTrend toccato":
            i = ts[t["exit_ts"] - M15]
            lvl = max(at[i - 1], at[i - 3]) if t["side"] == "long" else min(at[i - 1], at[i - 3])
            assert t["exit_px"] == lvl and cs[i][3] <= lvl <= cs[i][2]


def test_alphatrend_4h_profile_matches_backtest():
    from backend.scanner import profiles as pr
    assert pr.PROFILES["alphatrend_4h"]["bar_ms"] == 4 * H1 and "alphatrend_4h" in pr.LEVEL_PROFILES
    cs = walk(1500, bar=4 * H1, seed=33)
    sigs = {s["ts"]: s for s in pr.lib_signals("alphatrend_4h", cs)}
    r = run_instrument("X", cs, pr.lib_params("alphatrend_4h"))
    assert r["trades"] and all(t["entry_ts"] - 4 * H1 in sigs for t in r["trades"])
    for s in sigs.values():  # stop mobile: niente target, stop iniziale a 4 ATR
        assert s["target"] is None and abs(abs(s["price"] - s["stop"]) - 4 * s["atr"]) < 1e-9 * s["price"]


def test_alphatrend_4h_profile_sends_exactly_the_indicator_signals():
    """Il profilo manda i BUY e i SELL dell'indicatore con moltiplicatore 0,1 e periodo 11 (MFI): uno per ogni
    etichetta a candela chiusa, nessuno in più e nessuno tolto da altri filtri (niente EMA200)."""
    from backend.scanner import profiles as pr
    cs = walk(1500, bar=4 * H1, seed=33)
    _, sig = lib.alphatrend(cs, 0.1, 11)
    want = {int(cs[i][0]): ("long" if s == 1 else "short") for i, s in enumerate(sig) if s}
    got = {s["ts"]: s["side"] for s in pr.lib_signals("alphatrend_4h", cs)}
    assert len(want) > 20 and got == want
    # solo l'ultima candela, come fa lo scanner a ogni chiusura delle 4 ore
    last = max(i for i, s in enumerate(sig) if s)
    one = pr.lib_signals("alphatrend_4h", cs[:last + 1], only_last=True)
    assert [(s["ts"], s["side"]) for s in one] == [(int(cs[last][0]), want[int(cs[last][0])])]
