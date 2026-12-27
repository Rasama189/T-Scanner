"""Candele più vecchie per il grafico (comando chart_more): blocco giusto, niente doppioni, fine dello storico."""
import asyncio
from types import SimpleNamespace

import pytest

from backend import main

BAR = 900_000
T0 = 1_700_000_000_000 - 1_700_000_000_000 % BAR


def candle(i):
    px = 100 + (i % 40) * 0.5
    return {"ts": T0 + i * BAR, "o": px, "h": px + 1, "l": px - 1, "c": px + 0.3, "vol": 5.0, "confirm": True}


@pytest.fixture
def env(monkeypatch):
    asked = []

    def setup(total):
        async def candles_range(inst, bar, count, end=None):
            asked.append((inst, bar, count, end))
            cs = [candle(i) for i in range(total) if end is None or candle(i)["ts"] < end]
            return cs[-count:]
        monkeypatch.setattr(main, "rest", SimpleNamespace(candles_range=candles_range))
    monkeypatch.setattr(main, "market", SimpleNamespace(
        spec=lambda inst: {"instId": inst, "tickSz": 0.1, "category": "1"} if inst.startswith("BTC") else None,
        of_source=lambda inst: inst, of_ratio=lambda inst: 1.0, tickers={}, vol24h={}))
    monkeypatch.setattr(main, "recorder", SimpleNamespace(
        footprint=lambda src, a, b, ms, coarse: [{"t": a, "levels": [[100.0, 1.0, 2.0]]}],
        big_trades=lambda src, a, b, thr: [{"ts": a + 1, "px": 100.0, "usd": 5e5, "side": "buy"}],
        liquidations=lambda src, a: [[a + 5, 100.0, 1.0, "long"], [T0 + 10_000 * BAR, 100.0, 1.0, "long"]],
        auto_big_threshold=lambda src, vol, now: 250_000.0))
    monkeypatch.setattr(main, "scanner", SimpleNamespace(enabled=lambda pid: False, tracked=lambda include_closed=False: []))
    return SimpleNamespace(setup=setup, asked=asked)


def test_chunk_is_the_candles_right_before(env):
    env.setup(2000)
    before = T0 + 1500 * BAR
    r = asyncio.run(main.cmd_chart_more("BTC-USDT-SWAP", "15m", before, 600))
    ts = [c["ts"] for c in r["candles"]]
    assert len(ts) == 600 and ts == sorted(ts)
    assert ts[-1] == before - BAR and ts[0] == before - 600 * BAR  # attaccate al grafico, senza buchi né doppioni
    assert r["done"] is False
    assert env.asked == [("BTC-USDT-SWAP", "15m", 600 + main.MORE_WARM, before)]
    assert r["footprint"][0]["t"] == ts[0]
    assert [x[0] for x in r["liquidations"]] == [ts[0] + 5]  # solo quelle del tratto, non quelle più recenti


def test_end_of_history(env):
    env.setup(2000)
    r = asyncio.run(main.cmd_chart_more("BTC-USDT-SWAP", "15m", T0 + 400 * BAR, 600))
    assert len(r["candles"]) == 400 and r["candles"][0]["ts"] == T0 and r["done"] is True
    r = asyncio.run(main.cmd_chart_more("BTC-USDT-SWAP", "15m", T0, 600))
    assert r["candles"] == [] and r["done"] is True


def test_unknown_instrument_or_bar(env):
    env.setup(10)
    with pytest.raises(ValueError):
        asyncio.run(main.cmd_chart_more("XXX-USDT-SWAP", "15m", T0, 600))
    with pytest.raises(ValueError):
        asyncio.run(main.cmd_chart_more("BTC-USDT-SWAP", "7m", T0, 600))


def test_bars_only_closed_highs_and_lows(env):
    env.setup(500)
    before = T0 + 400 * BAR
    r = asyncio.run(main.cmd_bars("BTC-USDT-SWAP", "15m", before, 20))
    assert [b[0] for b in r["bars"]] == [T0 + i * BAR for i in range(380, 400)]
    c = candle(399)
    assert r["bars"][-1] == [c["ts"], c["h"], c["l"], c["c"], c["vol"], c["o"]] and r["done"] is False
    assert asyncio.run(main.cmd_bars("BTC-USDT-SWAP", "15m", T0 + 5 * BAR, 20))["done"] is True
    asyncio.run(main.cmd_bars("BTC-USDT-SWAP", "1m", before, 5))
    assert env.asked[-1][1] == "1m"
    with pytest.raises(ValueError):
        asyncio.run(main.cmd_bars("BTC-USDT-SWAP", "7m", before, 20))
