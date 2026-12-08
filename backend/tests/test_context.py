import math

from backend.scanner.context import H4, STALE_MS, relation, segments, state_at, states
from backend.scanner import context as ctx
from backend.scanner.profiles import LIB_PROFILES, lib_signals

DAY = 86_400_000


def h4_candles(n=700, amp=6.0, period=90, drift=0.02, turn=None):
    """Candele 4h sintetiche: onda lenta più deriva; da `turn` in poi la deriva si inverte."""
    out, base = [], 100.0
    for i in range(n):
        d = drift if turn is None or i < turn else -drift * 3
        prev = base + amp * math.sin((i - 1) * 2 * math.pi / period)
        base += d
        c = base + amp * math.sin(i * 2 * math.pi / period)
        out.append([DAY + i * H4, prev, max(prev, c) * 1.003, min(prev, c) * 0.997, c, 10.0 + (i % 5)])
    return out


def test_states_need_ema200_and_a_first_alphatrend_signal():
    cs = h4_candles()
    st = states(cs)
    assert len(st) == len(cs)
    assert all(s is None for s in st[:199])  # l'EMA200 non esiste prima di 200 candele
    assert set(st[250:]) <= {1, 0, -1}
    assert 1 in st and -1 in st or 0 in st


def test_trend_up_then_down():
    cs = h4_candles(n=900, amp=1.5, period=60, drift=0.15, turn=500)
    st = states(cs)
    assert st[480] == 1  # salita lunga: sopra l'EMA200 e AlphaTrend long
    assert st[-1] == -1  # dopo l'inversione: sotto l'EMA200 e AlphaTrend short


def test_context_keeps_the_tested_rules_whatever_the_profile_sends():
    """Il contesto resta sulla variante che ha retto il test (EMA200, AlphaTrend 1,0 e 42), anche ora che il profilo
    AlphaTrend 4h manda i segnali dell'indicatore con altri parametri: i due non devono più muoversi insieme."""
    assert (ctx.EMA_LEN, ctx.AT_MULT, ctx.AT_PERIOD) == (200, 1.0, 42)
    assert LIB_PROFILES["alphatrend_4h"]["sp"]["mult"] != ctx.AT_MULT
    cs = h4_candles(n=900, amp=4.0, period=70, drift=0.05, turn=450)
    st = states(cs)
    idx = {int(c[0]): i for i, c in enumerate(cs)}
    sigs = lib_signals("alphatrend_4h", cs)
    # senza il filtro EMA200 il profilo dà anche segnali contro il contesto o con contesto misto
    assert any(st[idx[s["ts"]]] != (1 if s["side"] == "long" else -1) for s in sigs)


def test_state_at_uses_only_closed_candles():
    cs = h4_candles()
    st = states(cs)
    i = next(k for k in range(260, len(cs)) if st[k] != st[k - 1])  # un cambio di stato
    open_i = int(cs[i][0])
    assert state_at(cs, st, open_i + H4 - 1) == st[i - 1]  # la candela i non è ancora chiusa
    assert state_at(cs, st, open_i + H4) == st[i]  # appena chiusa vale il suo stato
    assert state_at(cs, st, int(cs[0][0])) is None  # prima della prima chiusura
    last_close = int(cs[-1][0]) + H4
    assert state_at(cs, st, last_close + STALE_MS) == st[-1]
    assert state_at(cs, st, last_close + STALE_MS + 1) is None  # candele ferme da troppo: nessun contesto


def test_segments_are_compressed_and_match_state_at():
    cs = h4_candles(n=900, amp=4.0, period=70, drift=0.05, turn=450)
    st = states(cs)
    segs = segments(cs, st)
    assert all(a[1] != b[1] for a, b in zip(segs, segs[1:]))  # stati uguali di fila uniti
    assert [s[0] for s in segs] == sorted(s[0] for s in segs)
    for i in range(0, len(cs), 7):
        t = int(cs[i][0]) + H4 + 60_000
        cur = [s for s in segs if s[0] <= t]
        assert (cur[-1][1] if cur else None) == st[i]


def test_relation_to_the_trade_side():
    assert relation(1, "long") == "pro" and relation(-1, "short") == "pro"
    assert relation(1, "short") == "contro" and relation(-1, "long") == "contro"
    assert relation(0, "long") == "misto"
    assert relation(None, "long") is None


# ------------------------------------------------------------------ scanner: segnali, diario, strumenti senza candele
import asyncio
from types import SimpleNamespace

import pytest

from backend.scanner import engine as scanner_engine
from backend.storage.db import DB


@pytest.fixture
def sc(monkeypatch, tmp_path):
    db = DB(tmp_path / "t.db")
    monkeypatch.setattr(scanner_engine, "db", db)
    # BTC-USDT-SWAP è seguito dallo scanner; l'X-Perp BTC-USD-PERP no: prende le candele 4h dal perpetual USDT
    monkeypatch.setattr(scanner_engine, "market", SimpleNamespace(
        instruments={"BTC-USDT-SWAP": {}}, focus=None,
        of_source=lambda inst: "BTC-USDT-SWAP" if inst.startswith("BTC-") else inst))
    s = scanner_engine.Scanner()
    s.h4["BTC-USDT-SWAP"] = h4_candles(n=900, amp=4.0, period=70, drift=0.05, turn=450)
    return SimpleNamespace(scanner=s, db=db, cs=s.h4["BTC-USDT-SWAP"], st=states(s.h4["BTC-USDT-SWAP"]))


def test_scanner_context_for_instruments_outside_the_scanner(sc):
    t = int(sc.cs[600][0]) + H4 + 1000
    assert sc.scanner.ctx_at("BTC-USDT-SWAP", t) == sc.st[600]
    assert sc.scanner.ctx_at("BTC-USD-PERP", t) == sc.st[600]  # stesse candele del perpetual USDT
    assert sc.scanner.ctx_at("ETH-USDT-SWAP", t) is None  # nessuna candela 4h: nessun contesto
    assert sc.scanner.ctx_segments("ETH-USDT-SWAP") is None
    assert sc.scanner.ctx_segments("BTC-USD-PERP") == segments(sc.cs, sc.st)


def test_fill_ctx_completes_signals_and_journal(sc, monkeypatch):
    now = int(sc.cs[-1][0]) + H4 + 5000
    monkeypatch.setattr(scanner_engine, "now_ms", lambda: now)
    t_sig, t_open = int(sc.cs[700][0]) + H4, int(sc.cs[820][0]) + H4 + 60_000
    sid = sc.db.x("INSERT INTO signals(ts,close_ts,inst,side,confirmed) VALUES(?,?,?,?,1)",
                  (t_sig - 180_000, t_sig, "BTC-USDT-SWAP", "long"))
    other = sc.db.x("INSERT INTO signals(ts,close_ts,inst,side,confirmed) VALUES(?,?,?,?,1)",
                    (t_sig - 180_000, t_sig, "ETH-USDT-SWAP", "long"))
    jid = sc.db.x("INSERT INTO journal(account,inst,side,open_ts,close_ts,pnl) VALUES('okx_real',?,?,?,?,1.0)",
                  ("BTC-USD-PERP", "short", t_open, t_open + 3_600_000))
    assert asyncio.run(sc.scanner.fill_ctx()) == 2
    assert sc.db.q("SELECT ctx4h FROM signals WHERE id=?", (sid,))[0]["ctx4h"] == sc.st[700]
    assert sc.db.q("SELECT ctx4h FROM signals WHERE id=?", (other,))[0]["ctx4h"] is None
    assert sc.db.q("SELECT ctx4h FROM journal WHERE id=?", (jid,))[0]["ctx4h"] == sc.st[820]
    assert asyncio.run(sc.scanner.fill_ctx()) == 0  # già fatto: non si riscrive


def test_stale_candles_of_an_unscanned_instrument_give_no_label(sc, monkeypatch):
    """Strumento fuori dallo scanner aperto nel grafico ore fa: le sue candele 4h non si aggiornano da sole, quindi
    non si usano per etichettare finché non vengono riscaricate."""
    cs = h4_candles(n=400)
    last_close = int(cs[-1][0]) + H4
    sc.scanner.h4x["DOGE-USDT-SWAP"] = cs
    monkeypatch.setattr(scanner_engine, "market", SimpleNamespace(instruments={}, focus=None, of_source=lambda i: i))
    monkeypatch.setattr(scanner_engine, "now_ms", lambda: last_close + 60_000)
    assert sc.scanner.ctx_at("DOGE-USDT-SWAP", last_close + 30_000) == states(cs)[-1]
    monkeypatch.setattr(scanner_engine, "now_ms", lambda: last_close + 3 * H4)  # nel frattempo sono chiuse altre candele
    assert sc.scanner.ctx_at("DOGE-USDT-SWAP", last_close + 2 * H4 + 30_000) is None
    assert sc.scanner.ctx_segments("DOGE-USDT-SWAP")  # la fascia resta, finché arriva quella aggiornata


def test_fill_ctx_downloads_candles_for_journal_rows_only(sc, monkeypatch):
    cs = h4_candles(n=400)
    now = int(cs[-1][0]) + H4 + 5000
    monkeypatch.setattr(scanner_engine, "now_ms", lambda: now)
    monkeypatch.setattr(scanner_engine.hub, "push", lambda *a, **k: None)
    asked = []

    async def candles_range(inst, bar, count):
        asked.append(inst)
        return [{"ts": c[0], "o": c[1], "h": c[2], "l": c[3], "c": c[4], "vol": c[5], "confirm": True} for c in cs]
    monkeypatch.setattr(scanner_engine, "rest", SimpleNamespace(candles_range=candles_range))
    t = int(cs[300][0]) + H4 + 1000
    sc.db.x("INSERT INTO signals(ts,close_ts,inst,side,confirmed) VALUES(?,?,?,?,1)", (t - 180_000, t, "ETH-USDT-SWAP", "long"))
    jid = sc.db.x("INSERT INTO journal(account,inst,side,open_ts,close_ts,pnl) VALUES('live',?,?,?,?,1.0)",
                  ("SOL-USDT-SWAP", "long", t, t + 60_000))
    assert asyncio.run(sc.scanner.fill_ctx()) == 0 and asked == []  # senza fetch non si chiede niente a OKX
    assert asyncio.run(sc.scanner.fill_ctx(fetch=True)) == 1
    assert asked == ["SOL-USDT-SWAP"]  # solo lo strumento del diario, non quello del segnale
    assert sc.db.q("SELECT ctx4h FROM journal WHERE id=?", (jid,))[0]["ctx4h"] == states(cs)[300]
    asyncio.run(sc.scanner.fill_ctx(fetch=True))
    assert asked == ["SOL-USDT-SWAP"]  # non si riscarica a ogni apertura del diario
