"""Registrazione dell'order flow dello strumento aperto nel grafico: trade singoli e istantanee del book.

- Trade: salvati tutti su SQLite (ts, prezzo, quantità in valuta base, lato aggressore).
- Book: ogni 5 secondi un'istantanea raggruppata in fasce di prezzo, per la heatmap storica.
- Verso il browser: trade raggruppati ogni 250 ms, book ogni 500 ms.
"""
from __future__ import annotations

import asyncio
import json
import math
import time

from backend.hub import hub
from backend.okx.market import market
from backend.storage.db import db

BOOK_SNAPSHOT_MS = 5000
CANDLE_MS = 180_000
_COUNT_CACHE: dict[str, tuple[float, int]] = {}


def nice_step(mid: float, tick: float) -> float:
    """Fascia di prezzo per la heatmap: circa lo 0,02% del prezzo, multiplo del tick."""
    raw = mid * 0.0002
    if raw <= tick:
        return tick
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if step >= raw:
            break
    return max(tick, round(step / tick) * tick)


def bin_book(bk: dict, step: float, depth_pct: float = 0.03) -> dict:
    if not bk["bids"] or not bk["asks"]:
        return {"b": [], "a": []}
    mid = (max(bk["bids"]) + min(bk["asks"])) / 2
    lo, hi = mid * (1 - depth_pct), mid * (1 + depth_pct)
    out = {}
    for key, levels, fn in (("b", bk["bids"], math.floor), ("a", bk["asks"], math.ceil)):
        acc: dict[float, float] = {}
        for px, sz in levels.items():
            if lo <= px <= hi:
                b = round(fn(px / step) * step, 10)
                acc[b] = acc.get(b, 0.0) + sz
        out[key] = sorted(([p, round(s, 6)] for p, s in acc.items()), key=lambda x: x[0], reverse=key == "b")
    return out


class Recorder:
    def __init__(self):
        self.buf: list[tuple] = []
        self.push_trades: list[list] = []
        self.last_book_push = 0.0
        self.last_snapshot = 0
        self.step: dict[str, float] = {}
        market.listeners_trades.append(self._on_trades)
        market.listeners_book.append(self._on_book)
        market.listeners_liq.append(self._on_liq)

    def _on_liq(self, inst: str, rows: list):
        db.many("INSERT OR IGNORE INTO liquidations(inst,ts,px,sz,pos_side) VALUES(?,?,?,?,?)",
                [(inst, r[0], r[1], r[2], r[3]) for r in rows])
        if inst == market.focus:
            hub.push("liquidations", {"inst": inst, "rows": rows})

    @staticmethod
    def liquidations(inst: str, start: int) -> list[list]:
        rows = db.conn.execute("SELECT ts, px, sz, pos_side FROM liquidations WHERE inst=? AND ts>=? ORDER BY ts",
                               (inst, start)).fetchall()
        return [list(r) for r in rows]

    def _on_trades(self, inst: str, trades: list):
        self.buf.extend((inst, t[0], t[1], t[2], t[3]) for t in trades)
        if inst == market.focus:
            self.push_trades.extend(trades)

    def _on_book(self, inst: str, bk: dict):
        if inst != market.focus:
            return
        now = time.monotonic()
        tick = market.instruments.get(inst, {}).get("tickSz", 0.0001)
        if inst not in self.step and bk["bids"] and bk["asks"]:
            self.step[inst] = nice_step((max(bk["bids"]) + min(bk["asks"])) / 2, tick)
        step = self.step.get(inst, tick)
        if now - self.last_book_push >= 0.5:
            self.last_book_push = now
            bids = sorted(bk["bids"].items(), key=lambda x: -x[0])[:40]
            asks = sorted(bk["asks"].items(), key=lambda x: x[0])[:40]
            binned = bin_book(bk, step)
            hub.push("of_book", {"inst": inst, "ts": bk["ts"], "step": step, "bids": bids, "asks": asks,
                                 "heat": binned})
        if bk["ts"] - self.last_snapshot >= BOOK_SNAPSHOT_MS:
            self.last_snapshot = bk["ts"]
            db.x("INSERT INTO of_book(inst,ts,step,data) VALUES(?,?,?,?)",
                 (inst, bk["ts"], step, json.dumps(bin_book(bk, step), separators=(",", ":"))))

    async def run(self):
        while True:
            await asyncio.sleep(0.25)
            if self.push_trades and market.focus:
                hub.push("of_trades", {"inst": market.focus, "trades": self.push_trades})
                self.push_trades = []
            if len(self.buf) and (len(self.buf) > 500 or int(time.time() * 4) % 4 == 0):
                rows, self.buf = self.buf, []
                await asyncio.to_thread(db.many, "INSERT INTO of_trades(inst,ts,px,sz,side) VALUES(?,?,?,?,?)", rows)

    # ---------- storico ----------
    @staticmethod
    def footprint(inst: str, start: int, end: int, bar_ms: int = CANDLE_MS) -> list[dict]:
        """Footprint per candela del timeframe (3m di default), ricostruito dai trade registrati. Le somme si fanno in
        SQLite (raggruppate per candela, prezzo e lato): con milioni di trade registrati rileggerli uno per uno in
        Python bloccava il grafico. Le candele OKX fino a 30m iniziano a multipli esatti della loro durata (UTC)."""
        bar_ms = int(bar_ms)
        rows = db.conn.execute(
            f"""SELECT ts - ts % {bar_ms} AS t, px, SUM(CASE WHEN side > 0 THEN sz ELSE 0 END),
                       SUM(CASE WHEN side > 0 THEN 0 ELSE sz END), MIN(ts), MAX(ts)
                FROM of_trades WHERE inst=? AND ts>=? AND ts<? GROUP BY t, px ORDER BY t, px""", (inst, start, end)
        ).fetchall()
        out: list[dict] = []
        for t, px, b, sl, first, last in rows:
            if not out or out[-1]["t"] != t:
                out.append({"t": t, "first": first, "last": last, "levels": []})
            c = out[-1]
            c["first"], c["last"] = min(c["first"], first), max(c["last"], last)
            c["levels"].append([px, round(b, 8), round(sl, 8)])
        return out

    @staticmethod
    def auto_big_threshold(inst: str, vol24h: float | None, now: int) -> float:
        """Soglia big trade per la coppia: l’1% più grande delle esecuzioni delle ultime 3 ore.
        Con pochi dati: stima dal volume delle 24 ore. Arrotondata a 1, 2 o 5 × 10^n, minimo 250 USDT."""
        rows = db.conn.execute(
            """SELECT SUM(px*sz) AS usd FROM of_trades WHERE inst=? AND ts>=?
               GROUP BY ts, side ORDER BY usd DESC LIMIT 2000""", (inst, now - 3 * 3_600_000)).fetchall()
        n = db.conn.execute("SELECT COUNT(*) FROM (SELECT 1 FROM of_trades WHERE inst=? AND ts>=? GROUP BY ts, side)",
                            (inst, now - 3 * 3_600_000)).fetchone()[0]
        if n >= 300 and rows:
            k = min(len(rows) - 1, max(0, int(n * 0.01)))
            raw = rows[k][0]
        else:
            raw = (vol24h or 0) * 1e-5
        raw = max(250.0, raw)
        mag = 10 ** math.floor(math.log10(raw))
        for m in (1, 2, 5, 10):
            if m * mag >= raw * 0.85:
                return float(m * mag)
        return float(raw)

    @staticmethod
    def big_trades(inst: str, start: int, end: int, min_usd: float) -> list[dict]:
        """Esecuzioni aggregate (stesso millisecondo e stesso lato = un ordine a mercato) sopra una soglia, da tutto il registrato."""
        rows = db.conn.execute(
            """SELECT ts, side, SUM(px*sz) AS usd, SUM(sz) AS sz, SUM(px*sz)/SUM(sz) AS px FROM of_trades
               WHERE inst=? AND ts>=? AND ts<? GROUP BY ts, side HAVING SUM(px*sz) >= ? ORDER BY ts""",
            (inst, start, end, min_usd)).fetchall()
        return [{"ts": r[0], "side": r[1], "usd": r[2], "sz": r[3], "px": r[4]} for r in rows]

    @staticmethod
    def recent_trades(inst: str, n: int = 300) -> list[list]:
        rows = db.conn.execute("SELECT ts,px,sz,side FROM of_trades WHERE inst=? ORDER BY ts DESC LIMIT ?",
                               (inst, n)).fetchall()
        return [list(r) for r in reversed(rows)]

    @staticmethod
    def heatmap(inst: str, start: int, end: int, max_cols: int = 1500) -> list[dict]:
        rows = db.conn.execute("SELECT ts,step,data FROM of_book WHERE inst=? AND ts>=? AND ts<? ORDER BY ts",
                               (inst, start, end)).fetchall()
        if len(rows) > max_cols:
            k = math.ceil(len(rows) / max_cols)
            rows = rows[::k]
        return [{"ts": ts, "step": step, **json.loads(data)} for ts, step, data in rows]

    @staticmethod
    def coverage(inst: str) -> dict:
        """Periodo registrato (esatto) e numero di trade (in cache per un minuto: contarli costa secondi su BTC)."""
        r = db.conn.execute("SELECT MIN(ts), MAX(ts) FROM of_trades WHERE inst=?", (inst,)).fetchone()
        now = time.monotonic()
        hit = _COUNT_CACHE.get(inst)
        if not hit or now - hit[0] > 60:
            n = db.conn.execute("SELECT COUNT(*) FROM of_trades WHERE inst=?", (inst,)).fetchone()[0]
            hit = _COUNT_CACHE[inst] = (now, n)
        return {"from": r[0], "to": r[1], "trades": hit[1]}


    @staticmethod
    def bar_flow(inst: str, start: int, end: int, bar_ms: int, big_usd: float) -> dict[int, list[float]]:
        """Order flow registrato per candela: {inizio candela: [acquisti, vendite, big buy, big sell]} in valuta base.
        Big = ordine a mercato (fill con stesso millisecondo e lato) con nozionale >= big_usd. Stesse colonne che il
        Backtest ricava dai file dei trade OKX (strategie Big trades, Divergenza di CVD, Assorbimento)."""
        rows = db.conn.execute(
            """SELECT ts, side, SUM(sz) AS q, SUM(px*sz) AS usd FROM of_trades WHERE inst=? AND ts>=? AND ts<?
               GROUP BY ts, side""", (inst, start, end)).fetchall()
        out: dict[int, list[float]] = {}
        for ts, side, q, usd in rows:
            b = out.setdefault(ts - ts % bar_ms, [0.0, 0.0, 0.0, 0.0])
            k = 0 if side > 0 else 1
            b[k] += q
            if usd >= big_usd:
                b[2 + k] += q
        return out


def big_usd_for(vol24h: float | None) -> float:
    """Soglia dei big trade per i profili order flow: volume 24 h × 10⁻⁵ (BTC circa 100k, ETH 50k, SOL 25k USDT),
    arrotondata a 1, 2 o 5 × 10^n, minimo 250 USDT. È la scala usata nel test sui file dei trade OKX."""
    raw = max(250.0, (vol24h or 0) * 1e-5)
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 5, 10):
        if m * mag >= raw * 0.85:
            return float(m * mag)
    return float(raw)


recorder = Recorder()
