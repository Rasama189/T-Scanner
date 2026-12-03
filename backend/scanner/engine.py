"""Scanner: riscaldamento, ciclo a ogni chiusura 3m, segnali dei profili attivi, posizioni seguite e uscite.

Profili (backend/scanner/profiles.py): EMA9/VWAP sul 3m e Trend 1h. Le candele 1h si ricavano dalle venti 3m
dell'ora (le stesse che lo scanner riceve già per tutti i perpetual); se ne manca qualcuna si scaricano da OKX."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import time

from backend.config import config
from backend.hub import hub
from backend.scanner.profiles import (H1, LEVEL_PROFILES, LIB_PROFILES, M15, PROFILES, TRAIL_LABEL, aggregate_15m,
                                      aggregate_hour, lib_params, lib_signals, soldiers_signals, stop_target_hit,
                                      trail_stop, trend_params, trend_signals)
from backend.supervise import keep
from backend.indicators.core import DAY_MS, IndicatorState, session_start
from backend.news.service import news
from backend.okx.market import market
from backend.okx.rest import rest
from backend.storage.db import db

log = logging.getLogger("scanner")
BAR = 180_000
WARMUP = 200
H1_KEEP = 700  # candele 1h in memoria: l'EMA200 ha bisogno di storia per allinearsi a TradingView
EMA_EXIT = "chiusura oltre EMA9"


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
        self.h1: dict[str, list[list[float]]] = {}  # candele 1h chiuse per il profilo Trend 1h
        self.h1_pending: set[str] = set()  # storico 1h ancora in download
        self.active_h1_ts: int = (now_ms() // H1) * H1 - H1
        self.active_15m_ts: int = (now_ms() // M15) * M15 - M15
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
        self.h1_pending |= set(insts)
        keep(self.warm_h1(insts))

    async def warm_h1(self, insts: list[str]):
        """Storico 1h per il profilo Trend 1h, dopo il 3m e con poche richieste alla volta: il grafico resta reattivo."""
        sem = asyncio.Semaphore(3)

        async def one(inst):
            async with sem:
                try:
                    cs = await rest.candles_range(inst, "1H", 600)
                    self.h1[inst] = [row(c) for c in cs if c["confirm"]]
                except Exception as e:
                    log.warning("riscaldamento 1h %s: %s", inst, e)
                finally:
                    self.h1_pending.discard(inst)

        t0 = time.monotonic()
        await asyncio.gather(*(one(i) for i in insts))
        log.info("storico 1h pronto: %d strumenti in %.0f s", len(insts), time.monotonic() - t0)

    def drop(self, insts: list[str]):
        for i in insts:
            self.ind.pop(i, None)
            self.h1.pop(i, None)

    @staticmethod
    def enabled(pid: str) -> bool:
        return bool(config["profiles"].get(pid, {}).get("enabled", True))

    def enabled_profiles(self) -> list[str]:
        return [p for p in PROFILES if self.enabled(p)]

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
        on3 = self.enabled("ema_vwap_3m")
        for inst in insts:
            st = self.ind[inst]
            if st.last_ts != closed_ts or not on3:
                continue
            ev = st.evaluate_entry()
            if not ev:
                continue
            c = st.candles[-1]
            rec = {"ts": closed_ts, "close_ts": closed_ts + BAR, "inst": inst, "side": ev["side"],
                   "confirmed": 1 if ev["confirmed"] else 0, "price": c[4], "ema": st.ema[-1], "vwap": st.vwap[-1],
                   "vol24h": market.vol24h.get(inst), "news": None, "profile": "ema_vwap_3m", "bar": "3m",
                   "stop": None, "target": None, "mtf": None}
            rec["id"] = db.x("""INSERT INTO signals(ts,close_ts,inst,side,confirmed,price,ema,vwap,vol24h,news)
                                VALUES(?,?,?,?,?,?,?,?,?,?)""",
                             (rec["ts"], rec["close_ts"], inst, rec["side"], rec["confirmed"], rec["price"],
                              rec["ema"], rec["vwap"], rec["vol24h"], None))
            if ev["confirmed"]:
                signals.append(rec)
            else:
                unconfirmed += 1
        self.active_ts = closed_ts
        n3 = len(signals)
        if (closed_ts + BAR) % M15 == 0:  # si è chiusa una candela da 15 minuti
            try:
                signals += await self._scan_15m(closed_ts + BAR - M15, insts)
            except Exception:
                log.exception("scansione 15m")
        n15 = len(signals) - n3
        if (closed_ts + BAR) % H1 == 0:  # si è chiusa anche un'ora
            try:
                signals += await self._scan_hour(closed_ts + BAR - H1, insts)
            except Exception:
                log.exception("scansione 1h")
        elapsed = time.monotonic() - t0
        self.last_scan = {"ts": closed_ts, "evaluated": sum(1 for i in insts if self.ind[i].last_ts == closed_ts),
                          "signals": len(signals), "signals_3m": n3, "signals_15m": n15,
                          "signals_1h": len(signals) - n3 - n15,
                          "unconfirmed": unconfirmed, "recovered": len(missing), "seconds": round(elapsed + 0.8, 2)}
        hub.push("scan", {"closed_ts": closed_ts, "signals": signals, "active": self.signals(active_only=True),
                          "stats": self.last_scan})
        self._push_status()
        await self.check_exits(closed_ts)
        for s in signals:
            keep(self._attach_news(s))
            if s["profile"] == "ema_vwap_3m":
                keep(self._attach_mtf(s))

    # ---------- profilo Trend 1h ----------
    async def _scan_15m(self, q_ts: int, insts: list[str]) -> list[dict]:
        """Chiusura di una candela da 15 minuti: profilo 3 soldati / 3 corvi. Le candele 15m si ricavano dalle 3m che lo
        scanner tiene già in memoria (fino a 1200, cioè 240 candele da 15 minuti): niente richieste in più a OKX."""
        lib_on = [pid for pid, d in LIB_PROFILES.items() if d["bar"] == "15m" and self.enabled(pid)]
        so_on = self.enabled("soldiers_15m")
        self.active_15m_ts = q_ts
        if not so_on and not lib_on:
            return []
        params = dict(config["profiles"].get("soldiers_15m", {}))
        sts = [(i, self.ind[i]) for i in insts if self.ind[i].last_ts == q_ts + M15 - BAR]

        def evaluate():
            out = []
            for inst, st in sts:
                cs = aggregate_15m(st.candles)
                if len(cs) < 40 or cs[-1][0] != q_ts:
                    continue
                if so_on:
                    out += [(inst, "soldiers_15m", s) for s in soldiers_signals(cs, params, only_last=True)]
                for pid in lib_on:
                    out += [(inst, pid, s) for s in lib_signals(pid, cs, config["profiles"].get(pid, {}), only_last=True)]
            return out
        found = await asyncio.to_thread(evaluate)
        return [self._insert_level_signal(inst, pid, "15m", q_ts, M15, s) for inst, pid, s in found]

    def _insert_level_signal(self, inst: str, pid: str, bar: str, ts: int, bar_ms: int, s: dict) -> dict:
        """Salva e restituisce un segnale di un profilo con stop/target (Trend 1h, 3 soldati, libreria)."""
        rec = {"ts": ts, "close_ts": ts + bar_ms, "inst": inst, "side": s["side"], "confirmed": 1, "price": s["price"],
               "ema": s.get("ema"), "vwap": s.get("vwap"), "vol24h": market.vol24h.get(inst), "news": None,
               "profile": pid, "bar": bar, "stop": s["stop"], "target": s["target"], "mtf": None}
        rec["id"] = db.x("""INSERT INTO signals(ts,close_ts,inst,side,confirmed,price,ema,vwap,vol24h,news,profile,bar,
                            stop,target) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (ts, ts + bar_ms, inst, s["side"], 1, s["price"], rec["ema"], rec["vwap"], rec["vol24h"], None,
                          pid, bar, s["stop"], s["target"]))
        return rec

    async def _scan_hour(self, hour_ts: int, insts: list[str]) -> list[dict]:
        """Chiusura dell'ora: aggiorna le candele 1h di ogni strumento e, se il profilo è acceso, cerca i segnali."""
        missing = []
        for inst in insts:
            if inst in self.h1_pending:
                continue  # lo scarica già il riscaldamento
            h = self.h1.get(inst)
            if h is None:
                missing.append(inst)
                continue
            if h and h[-1][0] >= hour_ts:
                continue
            c = aggregate_hour(self.ind[inst].candles, hour_ts)
            if c is None or (h and h[-1][0] != hour_ts - H1):
                missing.append(inst)  # buco: candele 1h da OKX
            else:
                h.append(c)
                del h[:-H1_KEEP]
        if missing:
            sem = asyncio.Semaphore(8)

            async def fetch(inst):
                async with sem:
                    try:
                        h = self.h1.get(inst) or []
                        gap = 600 if not h else min(600, int((hour_ts - h[-1][0]) // H1) + 2)
                        cs = await rest.candles_range(inst, "1H", gap)
                        merged = {int(r[0]): r for r in h}
                        for c in cs:
                            if c["confirm"] and c["ts"] <= hour_ts:
                                merged[c["ts"]] = row(c)
                        self.h1[inst] = [merged[k] for k in sorted(merged)][-H1_KEEP:]
                    except Exception as e:
                        log.warning("candele 1h %s: %s", inst, e)
            await asyncio.gather(*(fetch(i) for i in missing))
        lib_on = [pid for pid, d in LIB_PROFILES.items() if d["bar"] == "1H" and self.enabled(pid)]
        tr_on = self.enabled("trend_1h")
        self.active_h1_ts = hour_ts
        if not tr_on and not lib_on:
            return []
        params = dict(config["profiles"].get("trend_1h", {}))
        ready = [(i, self.h1[i]) for i in insts if self.h1.get(i) and self.h1[i][-1][0] == hour_ts]

        def evaluate():
            out = []
            for inst, h in ready:
                if tr_on:
                    out += [(inst, "trend_1h", s) for s in trend_signals(h, params, only_last=True)]
                for pid in lib_on:
                    out += [(inst, pid, s) for s in lib_signals(pid, h, config["profiles"].get(pid, {}), only_last=True)]
            return out
        found = await asyncio.to_thread(evaluate)
        return [self._insert_level_signal(inst, pid, "1H", hour_ts, H1, s) for inst, pid, s in found]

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
            c = st.candles[-1]
            hit = None
            if t.get("profile") in LEVEL_PROFILES and t.get("stop") is not None:
                # stop (fisso o mobile) e target controllati su ogni candela 3m chiusa dopo quella dell'ingresso
                if c[0] >= (t["entry_ts"] // BAR) * BAR + BAR:
                    hit = stop_target_hit(t["side"], t["stop"], t.get("target"), c[1], c[2], c[3],
                                          "stop" if t.get("target") is not None else TRAIL_LABEL)
            elif st.exit_triggered(t["side"], t["candle_ts"]):
                hit = (c[4], EMA_EXIT)
            if hit:
                px, why = hit
                db.x("UPDATE tracked SET exit_signal_ts=?, exit_signal_px=?, exit_reason=? WHERE id=?",
                     (closed_ts, px, why, t["id"]))
                t.update(exit_signal_ts=closed_ts, exit_signal_px=px, exit_reason=why)
                hub.push("exit_signal", t)
        if (closed_ts + BAR) % H1 == 0:  # chiusa l'ora: dopo i controlli si spostano gli stop mobili (valgono da ora)
            self.update_trails(closed_ts + BAR - H1)
        hub.push("tracked", self.tracked())

    def update_trails(self, hour_ts: int):
        """Stop mobile del Trend 1h (posizioni seguite senza target): chandelier sulle candele 1h chiuse dopo
        l'ingresso; se la posizione paper collegata è aperta il suo stop loss segue."""
        mult = trend_params(config["profiles"].get("trend_1h", {}))["trail_atr"]
        rows = db.q("""SELECT * FROM tracked WHERE status='open' AND exit_signal_ts IS NULL AND profile='trend_1h'
                       AND stop IS NOT NULL AND target IS NULL""")
        for t in rows:
            h = self.h1.get(t["inst"])
            if not h or h[-1][0] != hour_ts:
                continue
            new = trail_stop(h, t["side"], t["entry_px"], t["stop"], mult, (t["entry_ts"] // H1) * H1)
            if new == t["stop"]:
                continue
            db.x("UPDATE tracked SET stop=? WHERE id=?", (new, t["id"]))
            if t["paper_pos"]:
                try:
                    from backend.paper.engine import paper  # import qui: paper importa lo scanner
                    acc = paper.acc("live")
                    pp = acc.positions.get(t["inst"])
                    d = 1 if t["side"] == "long" else -1
                    if pp and pp.side == t["side"] and pp.sl is not None and d * (new - pp.sl) > 0:
                        acc.set_sltp(t["inst"], sl=new)
                        paper._dirty = True
                        paper.push("live")
                except Exception as e:
                    log.warning("stop mobile paper %s: %s", t["inst"], e)

    def tracked(self, include_closed: bool = False) -> list[dict]:
        sql = "SELECT * FROM tracked" + ("" if include_closed else " WHERE status='open'") + " ORDER BY entry_ts DESC"
        return db.q(sql)

    def recent_signal(self, inst: str, side: str, bars: int = 3) -> int | None:
        """Segnale confermato sulla stessa coppia e direzione nelle ultime candele (per collegarlo a un trade)."""
        now = now_ms()
        since = (now // BAR) * BAR - bars * BAR
        p1 = [k for k, v in PROFILES.items() if v["bar"] == "1H"]
        p15 = [k for k, v in PROFILES.items() if v["bar"] == "15m"]
        r = db.q(f"""SELECT id FROM signals WHERE inst=? AND side=? AND confirmed=1
                    AND ((COALESCE(profile,'ema_vwap_3m')='ema_vwap_3m' AND ts>=?)
                         OR (profile IN ({",".join("?" * len(p1))}) AND close_ts>=?)
                         OR (profile IN ({",".join("?" * len(p15))}) AND close_ts>=?))
                    ORDER BY close_ts DESC LIMIT 1""", (inst, side, since, *p1, now - H1, *p15, now - M15))
        return r[0]["id"] if r else None

    async def enter(self, inst: str, side: str, entry_px: float, entry_ts: int, signal_id: int | None,
                    paper_pos: bool = False) -> dict:
        st = self.ind.get(inst)
        candle_ts = (entry_ts // BAR) * BAR - BAR  # ultima candela chiusa al momento dell'ingresso
        profile, stop, target = "ema_vwap_3m", None, None
        if signal_id:
            sig = db.q("SELECT ts, side, profile, stop, target FROM signals WHERE id=?", (signal_id,))
            if sig:
                candle_ts = max(candle_ts, sig[0]["ts"])
                if sig[0]["profile"] in LEVEL_PROFILES and sig[0]["side"] == side:
                    profile, stop, target = sig[0]["profile"], sig[0]["stop"], sig[0]["target"]
        tid = db.x("""INSERT INTO tracked(signal_id,inst,side,entry_px,entry_ts,candle_ts,paper_pos,profile,stop,target)
                      VALUES(?,?,?,?,?,?,?,?,?,?)""",
                   (signal_id, inst, side, entry_px, entry_ts, candle_ts, 1 if paper_pos else 0, profile, stop, target))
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
            on = self.enabled_profiles()
            act = []
            if "ema_vwap_3m" in on:
                act.append("(COALESCE(profile,'ema_vwap_3m')='ema_vwap_3m' AND ts=?)")
                args.append(self.active_ts or -1)
            for pid in on:
                if pid == "ema_vwap_3m":
                    continue
                act.append("(profile=? AND ts=?)")
                args += [pid, self.active_h1_ts if PROFILES[pid]["bar"] == "1H" else self.active_15m_ts]
            where.append("(" + (" OR ".join(act) or "0") + ")")
        if before:
            where.append("ts<?")
            args.append(before)
        sql = "SELECT * FROM signals" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY ts DESC, id DESC LIMIT ?"
        rows = db.q(sql, tuple(args) + (limit,))
        for r in rows:
            r["profile"] = r.get("profile") or "ema_vwap_3m"
            r["bar"] = r.get("bar") or "3m"
            r["news"] = json.loads(r["news"]) if r["news"] else None
            r["mtf"] = json.loads(r["mtf"]) if r.get("mtf") else None
        return rows


scanner = Scanner()
