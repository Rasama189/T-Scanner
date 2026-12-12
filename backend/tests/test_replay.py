"""Replay: tempo simulato senza sbirciare il futuro, timeframe, esecuzioni al prezzo giusto, operazioni con le date simulate."""
import asyncio
import math
from types import SimpleNamespace

import pytest

from backend.paper import engine as paper_engine
from backend.paper import replay as rp
from backend.paper.account import PaperAccount
from backend.storage.db import DB

MIN = 60_000
BASE = 1_700_000_000_000 - 1_700_000_000_000 % 86_400_000  # mezzanotte UTC
N = 60 * 24 * 12  # 12 giorni di minuti
X = "BTC-USDT-SWAP"
SET = {"initial_balance": 10_000, "maker_fee": 0.0, "taker_fee": 0.0, "leverage": 5, "margin_mode": "isolated",
       "maint_margin": 0.5, "funding": True}


def px(i):
    return 100 + 5 * math.sin(i / 90) + 2 * math.sin(i / 7)


def agg(inst, bar):
    """Candele del timeframe formate dai minuti: l'unica fonte di verità della simulazione."""
    ms = rp.BAR_MS[bar]
    out = {}
    for i in range(N):
        ts, o, c = BASE + i * MIN, px(i), px(i + 1)
        b = out.setdefault(rp.bar_start(ts, ms), {"ts": rp.bar_start(ts, ms), "o": o, "h": o, "l": o, "c": c, "vol": 0.0, "confirm": True})
        b["h"], b["l"], b["c"] = max(b["h"], o + 0.1, c + 0.1), min(b["l"], o - 0.1, c - 0.1), c
        b["vol"] += 1.0
    return [out[k] for k in sorted(out)]


CANDLES = {b: agg(X, b) for b in ("1m", "3m", "5m", "15m", "1H", "4H")}


@pytest.fixture
def env(monkeypatch, tmp_path):
    db = DB(tmp_path / "t.db")
    monkeypatch.setattr(paper_engine, "db", db)
    monkeypatch.setattr(rp, "db", db)
    cfg = {"paper": dict(SET), "orderflow": {"big_trade_auto": True}}
    monkeypatch.setattr(paper_engine, "config", cfg)
    monkeypatch.setattr(rp, "config", cfg)
    pushed = []
    hub = SimpleNamespace(push=lambda kind, data: pushed.append((kind, data)))
    monkeypatch.setattr(paper_engine, "hub", hub)
    monkeypatch.setattr(rp, "hub", hub)

    async def candles_range(inst, bar, count, end=None, max_pages=0):
        return [dict(c) for c in CANDLES[bar] if end is None or c["ts"] < end][-count:]

    async def candles_between(inst, bar, a, b):
        return [dict(c) for c in CANDLES[bar] if a <= c["ts"] <= b]

    async def oi(inst, period, limit, end=None):
        ts = [BASE + k * 3_600_000 for k in range(24 * 12) if BASE + k * 3_600_000 < end][-100:]
        return [[t, 1.0, 100.0] for t in ts]

    async def funding(inst, a, b):
        return [[t, 0.001] for t in range(BASE, BASE + N * MIN, 8 * 3_600_000) if a <= t < b]

    monkeypatch.setattr(rp, "rest", SimpleNamespace(candles_range=candles_range, candles_between=candles_between,
                                                    open_interest_history=oi, funding_history=funding))
    monkeypatch.setattr(rp, "market", SimpleNamespace(spec=lambda i: {"instId": i}, of_source=lambda i: i))
    asked = []

    def fp(src, a, b, ms, coarse):
        asked.append(b)
        return [{"t": a, "levels": [[100.0, 1.0, 2.0]]}]

    def big(src, a, b, thr):
        asked.append(b)
        return [{"ts": t, "px": 100.0, "usd": 5e5, "sz": 1.0, "side": 1} for t in range(a - a % MIN, b, MIN) if t >= a]
    monkeypatch.setattr(rp, "recorder", SimpleNamespace(
        footprint=fp, big_trades=big, liquidations=lambda src, a, b: asked.append(b) or [[BASE + k * MIN, 100.0, 1.0, "long"] for k in range(0, N, 60) if a <= BASE + k * MIN < b],
        heatmap=lambda *a: [], coverage=lambda src: {"from": BASE, "to": None, "trades": 1}))
    monkeypatch.setattr(rp.time, "time", lambda: (BASE + N * MIN) / 1000)
    p = paper_engine.paper
    acc = PaperAccount("replay", SET)
    acc.on_event = lambda kind, data: p._on_event("replay", kind, data)
    monkeypatch.setattr(p, "accounts", {"replay": acc, "live": PaperAccount("live", SET)})
    r = rp.Replay()
    return SimpleNamespace(r=r, acc=acc, db=db, pushed=pushed, asked=asked, paper=p)


START = BASE + 5 * 86_400_000 + 9 * 3_600_000


def run(coro):
    return asyncio.run(coro)


def test_nothing_from_the_future(env):
    async def go():
        r = env.r
        await r.start(X, START, bar="15m")
        await asyncio.sleep(0.05)  # contesto 4h, open interest e funding
        for _ in range(9):
            now = r.now
            ch = await r.chart()
            assert all(c["ts"] + 900_000 <= now for c in ch["candles"] if c["confirm"])
            assert all(b["ts"] < now for b in ch["big"]) and all(x[0] < now for x in ch["liquidations"])
            assert all(o[0] + r.oi_lag <= now for o in ch["oi_history"]) and all(s[0] <= now for s in ch["ctx4h"])
            assert max(env.asked) <= now  # nemmeno chiesto al database
            await r.control("step")
        await r.stop()
    run(go())


@pytest.mark.parametrize("bar", ["3m", "5m", "15m", "1H", "4H"])
def test_bars_equal_the_real_ones(env, bar):
    """Le candele formate dal replay sono le stesse di OKX, anche sul 5m che non è multiplo del 3m."""
    async def go():
        r = env.r
        await r.start(X, START, bar=bar)
        n = len(r.hist)
        for _ in range(12):
            await r.control("step")
        real = {c["ts"]: c for c in CANDLES[bar]}
        new = r.hist[n:]
        assert len(new) == 12
        for c in new:
            for k in ("o", "h", "l", "c", "vol"):
                assert c[k] == pytest.approx(real[c["ts"]][k]), (bar, k)
        assert r.now == new[-1]["ts"] + rp.BAR_MS[bar]
        await r.stop()
    run(go())


def test_timeframe_change_keeps_the_instant(env):
    async def go():
        r = env.r
        await r.start(X, START, bar="3m")
        for _ in range(7):
            await r.control("step")
        now, price = r.now, r.px
        for bar in ("1H", "5m", "4H", "15m"):
            await r.control("bar", bar)
            assert r.now == now and r.bar == bar
            ch = await r.chart()
            assert ch["candles"][-1]["c"] == pytest.approx(price)  # la candela in corso arriva proprio fin qui
            assert ch["candles"][-1]["confirm"] is (rp.bar_start(now, rp.BAR_MS[bar]) == now)
        await r.control("step")  # finisce la candela da 15 minuti in corso
        assert r.now == rp.bar_start(now, 900_000) + 900_000
        real = {c["ts"]: c for c in CANDLES["15m"]}[r.hist[-1]["ts"]]
        assert r.hist[-1]["h"] == pytest.approx(real["h"]) and r.hist[-1]["vol"] == pytest.approx(real["vol"])
        await r.stop()
    run(go())


def test_order_before_play_and_simulated_dates(env):
    async def go():
        r = env.r
        await r.start(X, START, bar="15m")
        last = env.acc.marks[X]
        assert last == pytest.approx(r.px)
        env.paper.place("replay", X, "buy", "market", 1, bid=last, ask=last)  # si può entrare prima di premere play
        pos = env.acc.positions[X]
        assert START - 900_000 <= pos.open_ts < START
        for _ in range(4):
            await r.control("step")
        await r.stop()  # uscendo la posizione si chiude all'ultimo prezzo
        row = env.db.q("SELECT * FROM journal")[0]
        assert row["account"] == "replay" and row["reason"] == "fine replay"
        assert row["close_ts"] == START + 3_600_000 - 1
        assert not env.acc.positions and env.acc.clock is None
        m = env.paper.metrics("replay")
        assert m["account"] == "replay"
        env.db.set("paper_reset:replay", BASE + N * MIN)  # azzerato "oggi": le date simulate contano lo stesso
        assert len(env.paper.journal("replay")["trades"]) == 1 and env.paper.journal("replay")["stats"]["count"] == 1
    run(go())


def test_play_runs_and_pauses(env):
    async def go():
        r = env.r
        await r.start(X, START, speed=50, bar="3m")
        n = len(r.hist)
        await r.control("play")
        await asyncio.sleep(0.5)
        await r.control("pause")
        await asyncio.sleep(0.1)
        seen, now = len(r.hist), r.now
        assert seen > n + 5 and not r.info()["playing"]
        await asyncio.sleep(0.1)
        assert r.now == now  # fermo davvero
        closed = [d for k, d in env.pushed if k == "replay_bar" and d["closed"]]
        assert [d["candle"]["ts"] for d in closed] == [c["ts"] for c in r.hist[n:]]
        big = [b["ts"] for k, d in env.pushed if k == "replay_bar" for b in d.get("big", [])]
        assert big == sorted(set(big))  # ogni big trade arriva una volta sola
        await r.stop()
    run(go())


def test_signal_pauses(env):
    async def marks(bar, spec, rows):
        return [{"ts": r[0], "side": "long", "price": r[4], "profile": "x", "stop": 90, "target": 120} for r in rows
                if r[0] == START + 3 * 180_000]

    async def go():
        r = env.r
        r.marks_fn = marks
        await r.start(X, START, speed=50, bar="3m")
        await r.control("pause_on_signal", True)
        await r.control("play")
        await asyncio.sleep(0.5)
        assert not r.playing and r.now == START + 4 * 180_000  # alla chiusura della candela del segnale
        assert r.info()["signal"]["stop"] == 90 and r.markers[-1]["ts"] == START + 3 * 180_000
        await r.stop()
    run(go())


def test_funding_paid_at_simulated_time(env):
    async def go():
        r = env.r
        await r.start(X, START, bar="4H")
        await asyncio.sleep(0.05)
        last = env.acc.marks[X]
        env.paper.place("replay", X, "buy", "market", 1, bid=last, ask=last)
        for _ in range(3):
            await r.control("step")
        assert env.acc.positions[X].funding == pytest.approx(0.1, rel=0.1)  # un solo regolamento (16:00), 0,1% di ~100
        await r.stop()
    run(go())


def test_bad_start(env):
    async def go():
        with pytest.raises(ValueError):
            await env.r.start(X, BASE + N * MIN + 86_400_000)
        with pytest.raises(ValueError):
            await env.r.start(X, START, bar="7m")
        with pytest.raises(ValueError):
            await env.r.control("play")
        assert not env.r.info()["active"]
    run(go())


# ------------------------------------------------------------------ prezzo che scorre dentro la candela
def account():
    return PaperAccount("replay", SET)


def test_stop_and_target_fill_at_their_price():
    for sl, tp, b, want in ((95, None, 90, 95), (None, 110, 120, 110)):
        a = account()
        a.place(X, "buy", "market", 1, sl=sl, tp=tp, bid=100, ask=100)
        a.walk(X, 100, b)
        assert a.closed[0]["exit_px"] == want


def test_first_level_on_the_way_wins():
    a = account()
    a.place(X, "buy", "market", 1, sl=95, tp=105, bid=100, ask=100)
    a.walk(X, 100, 106)  # prima su, poi giù: vale il target
    a.walk(X, 106, 90)
    assert len(a.closed) == 1 and a.closed[0]["reason"] == "take profit"


def test_limit_then_its_own_stop_in_one_move():
    a = account()
    a.place(X, "buy", "limit", 1, px=98, sl=95, bid=100, ask=100)
    a.walk(X, 100, 90)
    t = a.closed[0]
    assert (t["entry_px"], t["exit_px"], t["reason"]) == (98, 95, "stop loss")


def test_gap_is_suffered_in_full():
    a = account()
    a.place(X, "buy", "market", 1, sl=95, bid=100, ask=100)
    a.on_price(X, 92, 92, 92)  # apertura già oltre lo stop
    assert a.closed[0]["exit_px"] == 92
