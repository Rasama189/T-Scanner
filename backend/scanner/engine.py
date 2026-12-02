"""Scanner EMA9/VWAP: riscaldamento, ciclo a ogni chiusura 3m, segnali, posizioni seguite e uscite."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import time

from backend.hub import hub
from backend.supervise import keep
from backend.indicators.core import DAY_MS, IndicatorState, session_start
from backend.news.service import news
from backend.okx.market import market
from backend.okx.rest import rest
from backend.storage.db import db

log = logging.getLogger("scanner")
BAR = 180_000
WARMUP = 200


def now_ms() -> int:
    return int(time.time() * 1000)


def row(c: dict) -> list[float]:
    return [c["ts"], c["o"], c["h"], c["l"], c["c"], c["vol"]]


class Scanner:
    def __init__(self):
        self.ind: dict[str, IndicatorState] = {}
        self.warm_total = 0
        self.warm_done = 0
        self.last_scan: dict = {}
        self.active_ts: int | None = (now_ms() // BAR) * BAR - BAR  # candela dei segnali attivi
        self._warm_sem = asyncio.Semaphore(8)

    # ---------- riscaldamento ----------
    async def warm(self, insts: list[str]):
        self.warm_total += len(insts)
        self._push_status()

        async def one(inst):
            async with self._warm_sem:
                try:
                    n = max(WARMUP, (now_ms() - session_start(now_ms())) // BAR + 3)
                    cs = await rest.candles_range(inst, "3m", int(n))
                    closed = [c for c in cs if c["confirm"]]
                    self.ind[inst] = IndicatorState.from_history([row(c) for c in closed])
                except Exception as e:
                    log.warning("riscaldamento %s: %s", inst, e)
                finally:
                    self.warm_done += 1
                    if self.warm_done % 10 == 0 or self.warm_done == self.warm_total:
                        self._push_status()

        await asyncio.gather(*(one(i) for i in insts))

    def drop(self, insts: list[str]):
        for i in insts:
            self.ind.pop(i, None)

    def _push_status(self):
        hub.push("status", self.status())

    def status(self) -> dict:
        nxt = (now_ms() // BAR + 1) * BAR
        return {"connected": market.connected, "instruments": len(market.instruments), "ready": len(self.ind),
                "warm_total": self.warm_total, "warm_done": self.warm_done, "next_close": nxt,
                "last_scan": self.last_scan, "server_time": now_ms(), "focus": market.focus}

    # ---------- ciclo ----------
    async def run(self):
        while True:
            now = now_ms()
            boundary = (now // BAR + 1) * BAR
            await asyncio.sleep((boundary - now) / 1000 + 0.8)
            try:
                await self.scan(boundary - BAR)
            except Exception:
                log.exception("scansione")

    async def _closed_candle(self, inst: str, ts: int, deadline: float) -> dict | None:
        while True:
            book = market.live.get(inst, {})
            c = book.get(ts)
            if c and (c["confirm"] or any(k > ts for k in book)):
                return c
            if time.monotonic() > deadline:
                return None
            await asyncio.sleep(0.25)

    async def scan(self, closed_ts: int):
        t0 = time.monotonic()
        deadline = t0 + 3.0
        insts = [i for i in list(self.ind) if i in market.instruments]
        results = await asyncio.gather(*(self._closed_candle(i, closed_ts, deadline) for i in insts))
        missing = []
        for inst, c in zip(insts, results):
            st = self.ind[inst]
            if st.last_ts is not None and st.last_ts < closed_ts - BAR:
                missing.append(inst)  # buco: recupero via REST
            elif c is None:
                missing.append(inst)
            else:
                st.push(row(c))
        if missing:
            async def fetch(inst):
                try:
                    st = self.ind[inst]
                    gap = 2 if st.last_ts is None else int((closed_ts - st.last_ts) // BAR) + 1
                    cs = await rest.candles_range(inst, "3m", min(max(gap, 2), 600))
                    for c in cs:
                        if c["confirm"] and c["ts"] <= closed_ts:
                            st.push(row(c))
                except Exception as e:
                    log.warning("recupero %s: %s", inst, e)
            await asyncio.gather(*(fetch(i) for i in missing))

        signals, unconfirmed = [], 0
        for inst in insts:
            st = self.ind[inst]
            if st.last_ts != closed_ts:
                continue
            ev = st.evaluate_entry()
            if not ev:
                continue
            c = st.candles[-1]
            rec = {"ts": closed_ts, "close_ts": closed_ts + BAR, "inst": inst, "side": ev["side"],
                   "confirmed": 1 if ev["confirmed"] else 0, "price": c[4], "ema": st.ema[-1], "vwap": st.vwap[-1],
                   "vol24h": market.vol24h.get(inst), "news": None}
            rec["id"] = db.x("""INSERT INTO signals(ts,close_ts,inst,side,confirmed,price,ema,vwap,vol24h,news)
                                VALUES(?,?,?,?,?,?,?,?,?,?)""",
                             (rec["ts"], rec["close_ts"], inst, rec["side"], rec["confirmed"], rec["price"],
                              rec["ema"], rec["vwap"], rec["vol24h"], None))
            if ev["confirmed"]:
                signals.append(rec)
            else:
                unconfirmed += 1
        self.active_ts = closed_ts
        elapsed = time.monotonic() - t0
        self.last_scan = {"ts": closed_ts, "evaluated": sum(1 for i in insts if self.ind[i].last_ts == closed_ts),
                          "signals": len(signals), "unconfirmed": unconfirmed, "recovered": len(missing),
                          "seconds": round(elapsed + 0.8, 2)}
        hub.push("scan", {"closed_ts": closed_ts, "signals": signals, "stats": self.last_scan})
        self._push_status()
        await self.check_exits(closed_ts)
        for s in signals:
            keep(self._attach_news(s))
            keep(self._attach_mtf(s))

    async def _attach_mtf(self, s: dict):
        """Allineamento del segnale con i timeframe superiori: chiusura ed EMA9 rispetto al VWAP su 15m e 1h."""
        from backend.indicators.core import ema_series, vwap_series
        out = {}
        for bar in ("15m", "1H"):
            try:
                cs = [c for c in await rest.candles(s["inst"], bar, 120) if c["confirm"]]
                rows = [[c["ts"], c["o"], c["h"], c["l"], c["c"], c["vol"]] for c in cs]
                if len(rows) < 12:
                    continue
                ema = ema_series([r[4] for r in rows])[-1]
                vw = vwap_series(rows)[-1]
                close = rows[-1][4]
                want = 1 if s["side"] == "long" else -1
                a = (1 if close > vw else -1) == want
                b = (1 if ema > vw else -1) == want
                out[bar] = "pro" if a and b else "contro" if not a and not b else "misto"
            except Exception as e:
                log.warning("mtf %s %s: %s", s["inst"], bar, e)
        if out:
            db.x("UPDATE signals SET mtf=? WHERE id=?", (json.dumps(out), s["id"]))
            hub.push("signal_mtf", {"id": s["id"], "mtf": out})

    async def _attach_news(self, s: dict):
        base = s["inst"].split("-")[0]
        items = await news.for_currency(base)
        db.x("UPDATE signals SET news=? WHERE id=?", (json.dumps(items), s["id"]))
        hub.push("signal_news", {"id": s["id"], "news": items})

    # ---------- posizioni seguite ----------
    async def check_exits(self, closed_ts: int):
        for t in db.q("SELECT * FROM tracked WHERE status='open' AND exit_signal_ts IS NULL"):
            st = self.ind.get(t["inst"])
            if not st or st.last_ts != closed_ts:
                continue
            if st.exit_triggered(t["side"], t["candle_ts"]):
                c = st.candles[-1]
                db.x("UPDATE tracked SET exit_signal_ts=?, exit_signal_px=? WHERE id=?", (closed_ts, c[4], t["id"]))
                t.update(exit_signal_ts=closed_ts, exit_signal_px=c[4])
                hub.push("exit_signal", t)
        hub.push("tracked", self.tracked())

    def tracked(self, include_closed: bool = False) -> list[dict]:
        sql = "SELECT * FROM tracked" + ("" if include_closed else " WHERE status='open'") + " ORDER BY entry_ts DESC"
        return db.q(sql)

    def recent_signal(self, inst: str, side: str, bars: int = 3) -> int | None:
        """Segnale confermato sulla stessa coppia e direzione nelle ultime candele (per collegarlo a un trade)."""
        since = (now_ms() // BAR) * BAR - bars * BAR
        r = db.q("SELECT id FROM signals WHERE inst=? AND side=? AND confirmed=1 AND ts>=? ORDER BY ts DESC LIMIT 1",
                 (inst, side, since))
        return r[0]["id"] if r else None

    async def enter(self, inst: str, side: str, entry_px: float, entry_ts: int, signal_id: int | None,
                    paper_pos: bool = False) -> dict:
        st = self.ind.get(inst)
        candle_ts = (entry_ts // BAR) * BAR - BAR  # ultima candela chiusa al momento dell'ingresso
        if signal_id:
            sig = db.q("SELECT ts FROM signals WHERE id=?", (signal_id,))
            if sig:
                candle_ts = max(candle_ts, sig[0]["ts"])
        tid = db.x("""INSERT INTO tracked(signal_id,inst,side,entry_px,entry_ts,candle_ts,paper_pos)
                      VALUES(?,?,?,?,?,?,?)""",
                   (signal_id, inst, side, entry_px, entry_ts, candle_ts, 1 if paper_pos else 0))
        await market.need_ticker(inst, "tracked", True)
        hub.push("tracked", self.tracked())
        return db.q("SELECT * FROM tracked WHERE id=?", (tid,))[0]

    async def exit(self, tid: int, px: float | None, reason: str | None = None) -> dict:
        t = db.q("SELECT * FROM tracked WHERE id=?", (tid,))
        if not t:
            raise ValueError("Posizione seguita non trovata")
        t = t[0]
        if px is None:
            tk = market.tickers.get(t["inst"])
            px = tk["last"] if tk else t["entry_px"]
        now = now_ms()
        db.x("UPDATE tracked SET status='closed', closed_ts=?, closed_px=? WHERE id=?", (now, px, tid))
        pnl_pct = (px / t["entry_px"] - 1) * (1 if t["side"] == "long" else -1)
        db.x("""INSERT INTO journal(account,inst,side,entry_px,exit_px,qty,open_ts,close_ts,fees,funding,pnl,signal_id,reason)
                VALUES('tracked',?,?,?,?,NULL,?,?,0,0,?,?,?)""",
             (t["inst"], t["side"], t["entry_px"], px, t["entry_ts"], now, pnl_pct * 100, t["signal_id"],
              reason or ("uscita su segnale" if t["exit_signal_ts"] else "uscita manuale")))
        if not db.q("SELECT 1 FROM tracked WHERE inst=? AND status='open'", (t["inst"],)):
            await market.need_ticker(t["inst"], "tracked", False)
        hub.push("tracked", self.tracked())
        return {"ok": True, "pnl_pct": pnl_pct}

    async def resume_tracking(self):
        for t in self.tracked():
            await market.need_ticker(t["inst"], "tracked", True)

    # ---------- dati per il grafico ----------
    def signals(self, active_only=False, limit=300, include_unconfirmed=False, before: int | None = None) -> list[dict]:
        where, args = [], []
        if not include_unconfirmed:
            where.append("confirmed=1")
        if active_only:
            where.append("ts=?")
            args.append(self.active_ts or -1)
        if before:
            where.append("ts<?")
            args.append(before)
        sql = "SELECT * FROM signals" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY ts DESC, id DESC LIMIT ?"
        rows = db.q(sql, tuple(args) + (limit,))
        for r in rows:
            r["news"] = json.loads(r["news"]) if r["news"] else None
            r["mtf"] = json.loads(r["mtf"]) if r.get("mtf") else None
        return rows


scanner = Scanner()
