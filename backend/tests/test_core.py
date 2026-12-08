import math

import pytest

from backend.indicators.core import IndicatorState, ema_series, evaluate_series, vwap_series
from backend.paper.account import PaperAccount, PaperError, stats

DAY = 86_400_000
BAR = 180_000

SETTINGS = {"initial_balance": 10000.0, "leverage": 1, "margin_mode": "isolated", "maker_fee": 0.02,
            "taker_fee": 0.05, "funding": True, "market_at_book": True, "maint_margin": 0.5}


# ------------------------------------------------------------------ indicatori
def test_ema_matches_pine_definition():
    vals = [float(x) for x in range(1, 21)]
    e = ema_series(vals, 9)
    assert all(math.isnan(x) for x in e[:8])
    assert e[8] == pytest.approx(sum(vals[:9]) / 9)  # inizializzata con la SMA
    a = 2 / 10
    assert e[9] == pytest.approx(a * 10 + (1 - a) * e[8])


def test_vwap_resets_at_utc_midnight_and_uses_ohlc4():
    t0 = 10 * DAY - 2 * BAR
    cs = [[t0, 10, 12, 8, 10, 1], [t0 + BAR, 20, 20, 20, 20, 3],  # sessione A
          [10 * DAY, 100, 104, 96, 100, 2]]  # nuova sessione
    v = vwap_series(cs)
    assert v[0] == pytest.approx(10)
    assert v[1] == pytest.approx((10 * 1 + 20 * 3) / 4)
    assert v[2] == pytest.approx(100)


def test_incremental_state_equals_batch():
    import random
    random.seed(1)
    cs, px = [], 100.0
    for i in range(700):
        o = px
        px *= 1 + random.uniform(-0.004, 0.004)
        h, l = max(o, px) * 1.001, min(o, px) * 0.999
        cs.append([9 * DAY + i * BAR, o, h, l, px, random.uniform(1, 50)])
    st = IndicatorState.from_history(cs)
    e = ema_series([c[4] for c in cs])
    v = vwap_series(cs)
    assert st.ema[-1] == pytest.approx(e[-1])
    assert st.vwap[-1] == pytest.approx(v[-1])


def _mk(closes, emas_from=None):
    return [[DAY + i * BAR, c, c, c, c, 1.0] for i, c in enumerate(closes)]


def test_signals_need_close_confirmation():
    # prezzo che scende sotto il VWAP e poi risale forte: EMA incrocia il VWAP dal basso
    closes = [100] * 20 + [95] * 15 + [110] * 10
    sigs = evaluate_series(_mk(closes))
    longs = [s for s in sigs if s["side"] == "long"]
    assert longs and longs[0]["confirmed"]
    assert any(s["side"] == "short" for s in sigs)


def test_exit_rule():
    st = IndicatorState.from_history(_mk([100] * 30))
    entry_ts = int(st.candles[-1][0])
    st.push([entry_ts + BAR, 99, 99, 99, 99, 1])
    assert st.exit_triggered("long", entry_ts)
    assert not st.exit_triggered("short", entry_ts)
    assert not st.exit_triggered("long", entry_ts + BAR)  # solo candele successive all'ingresso


# ------------------------------------------------------------------ paper trading
def test_market_long_pnl_with_fees():
    a = PaperAccount("t", dict(SETTINGS))
    a.place("BTC-USDT-SWAP", "buy", "market", 0.05, bid=99_990, ask=100_000)
    p = a.positions["BTC-USDT-SWAP"]
    assert p.entry == 100_000
    fee_open = 0.05 * 100_000 * 0.0005  # 2.5 USDT
    assert a.balance == pytest.approx(10_000 - fee_open)
    a.on_price("BTC-USDT-SWAP", 101_000, 101_000, 101_010)
    a.close_position("BTC-USDT-SWAP", 1.0, bid=101_000, ask=101_010)
    fee_close = 0.05 * 101_000 * 0.0005  # 2.525
    assert a.balance == pytest.approx(10_000 + 50 - fee_open - fee_close)
    assert a.closed[-1]["pnl"] == pytest.approx(50 - fee_open - fee_close)


def test_limit_fills_as_maker_and_sltp():
    a = PaperAccount("t", dict(SETTINGS))
    a.place("ETH-USDT-SWAP", "buy", "limit", 1, px=3000, bid=3010, ask=3011, sl=2900, tp=3200)
    assert a.orders and not a.positions
    a.on_price("ETH-USDT-SWAP", 2999, 2999, 3000)
    p = a.positions["ETH-USDT-SWAP"]
    assert p.fees == pytest.approx(3000 * 0.0002)
    assert (p.sl, p.tp) == (2900, 3200)
    a.on_price("ETH-USDT-SWAP", 3201, 3201, 3202)
    assert not a.positions and a.closed[-1]["reason"] == "take profit"


def test_take_profit_never_fills_beyond_the_target_when_price_gaps():
    # il prezzo salta oltre il target in un solo aggiornamento: si incassa il target, non il prezzo del salto
    a = PaperAccount("t", dict(SETTINGS))
    a.place("OL", "sell", "market", 1000, bid=1.754, ask=1.755, tp=1.54)
    a.on_price("OL", 1.19, 1.186, 1.187)
    t = a.closed[-1]
    assert t["reason"] == "take profit" and t["exit_px"] == pytest.approx(1.54)
    b = PaperAccount("t", dict(SETTINGS))
    b.place("X", "buy", "market", 1, bid=99, ask=100, tp=110)
    b.on_price("X", 125, 124, 126)
    assert b.closed[-1]["exit_px"] == pytest.approx(110)
    # senza salto resta il prezzo del book (peggiore del target, mai migliore)
    c = PaperAccount("t", dict(SETTINGS))
    c.place("X", "buy", "market", 1, bid=99, ask=100, tp=110)
    c.on_price("X", 110, 109.5, 110.5)
    assert c.closed[-1]["exit_px"] == pytest.approx(109.5)
    # lo stop invece subisce il salto per intero
    d = PaperAccount("t", dict(SETTINGS))
    d.place("X", "buy", "market", 1, bid=99, ask=100, sl=95)
    d.on_price("X", 90, 89, 91)
    assert d.closed[-1]["reason"] == "stop loss" and d.closed[-1]["exit_px"] == pytest.approx(89)


def test_equity_seen_at_the_close_event_counts_the_gain_once():
    # l'istantanea dell'equity si prende sull'evento di chiusura: lì la posizione chiusa non deve più contare
    a = PaperAccount("t", dict(SETTINGS))
    seen = []
    a.on_event = lambda kind, data: seen.append((a.equity(), a.balance)) if kind == "closed" else None
    a.place("X", "buy", "market", 2, bid=100, ask=100)
    a.on_price("X", 110, 110, 110)
    a.close_position("X", 0.5, bid=110, ask=110)  # metà: resta 1 pezzo con +10 non realizzati
    eq, bal = seen[-1]
    assert eq == pytest.approx(bal + 10)
    a.close_position("X", 1.0, bid=110, ask=110)
    eq, bal = seen[-1]
    assert eq == pytest.approx(bal) and not a.positions


def test_stop_market_and_flip():
    a = PaperAccount("t", dict(SETTINGS))
    a.place("X", "buy", "market", 2, bid=10, ask=10)
    a.place("X", "sell", "stop_market", 3, trigger=9)
    a.on_price("X", 8.9, 8.9, 8.9)
    p = a.positions["X"]
    assert p.side == "short" and p.qty == pytest.approx(1)


def test_insufficient_margin_and_leverage_liq():
    s = dict(SETTINGS, leverage=10)
    a = PaperAccount("t", s)
    with pytest.raises(PaperError):
        a.place("X", "buy", "market", 2000, bid=100, ask=100)  # 200k nozionale con 10x = 20k margine
    a.place("X", "buy", "market", 500, bid=100, ask=100)
    p = a.positions["X"]
    assert a.liq_price(p) == pytest.approx(100 * (1 - 0.1 + 0.005))
    a.on_price("X", 90, 90, 90)
    assert not a.positions and a.closed[-1]["reason"] == "liquidazione"


def test_funding_sign():
    a = PaperAccount("t", dict(SETTINGS))
    a.place("X", "buy", "market", 10, bid=100, ask=100)
    bal = a.balance
    a.apply_funding("X", 0.0001, ts=a.positions["X"].open_ts + 1)
    assert a.balance == pytest.approx(bal - 10 * 100 * 0.0001)  # long paga funding positivo


def test_stats():
    tr = [{"pnl": 100, "fees": 1, "funding": 0, "open_ts": 1, "close_ts": 2},
          {"pnl": -50, "fees": 1, "funding": 0, "open_ts": 3, "close_ts": 4},
          {"pnl": 30, "fees": 1, "funding": 0, "open_ts": 5, "close_ts": 6}]
    s = stats(tr, 1000)
    assert s["win_rate"] == pytest.approx(2 / 3)
    assert s["profit_factor"] == pytest.approx(130 / 50)
    assert s["max_drawdown"] == pytest.approx(50 / 1100)
