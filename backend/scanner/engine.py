"""Scanner: riscaldamento, ciclo a ogni chiusura 3m, segnali dei profili attivi, posizioni seguite e uscite.

Profili (backend/scanner/profiles.py): EMA9/VWAP sul 3m, Trend 1h, 15m, libreria e Triple RSI 1D. Le candele 1h si
ricavano dalle venti 3m dell'ora, quelle giornaliere dalle 24 candele 1h del giorno (le stesse che lo scanner riceve già
per tutti i perpetual); se ne manca qualcuna si scaricano da OKX."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import time

from backend.config import config, passes_min_vol
from backend.hub import hub
from backend.scanner.profiles import (H1, LEVEL_PROFILES, LIB_PROFILES, M15, PROFILES, TRAIL_LABEL, TRAIL_PROFILES, aggregate_15m,
                                      aggregate_hour, lib_params, lib_signals, soldiers_signals, stop_target_hit,
                                      trail_stop, trend_params, trend_signals, with_orderflow)
from backend.scanner import context as ctx4
from backend.scanner import triple_rsi as trsi
from backend.supervise import keep
from backend.indicators.core import DAY_MS, IndicatorState, session_start
from backend.news.service import news
from backend.okx.market import market
from backend.okx.rest import rest
from backend.storage.db import db
from backend.storage.orderflow import big_usd_for, recorder

log = logging.getLogger("scanner")
BAR = 180_000
WARMUP = 200
H1_KEEP = 700  # candele 1h in memoria: l'EMA200 ha bisogno di storia per allinearsi a TradingView
D1_KEEP = 400  # candele giornaliere per la Triple RSI (SMA150 + margine)
H4 = 14_400_000
H4_KEEP = 800  # candele 4h per AlphaTrend 4h e contesto 4h: con 800 l'EMA200 coincide con quella calcolata su tutto lo storico
EMA_EXIT = "chiusura oltre EMA9"
MANUAL = "manual"  # posizione seguita aperta senza un segnale dello scanner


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
        self.d1: dict[str, list[list[float]]] = {}  # candele giornaliere chiuse (Triple RSI)
        self.active_d1_ts: int = (now_ms() // DAY_MS) * DAY_MS - DAY_MS
        self.h4: dict[str, list[list[float]]] = {}  # candele 4h chiuse (AlphaTrend 4h, contesto 4h)
        self.h4x: dict[str, list[list[float]]] = {}  # candele 4h di strumenti fuori dallo scanner aperti nel grafico
        self._ctx_cache: dict[str, tuple] = {}  # stati del contesto 4h per strumento, rifatti a ogni candela nuova
        self._h4_tried: dict[str, int] = {}  # strumenti del diario già cercati su OKX in queste 4 ore
        self.active_h4_ts: int = (now_ms() // H4) * H4 - H4
        self._warm_sem = asyncio.Semaphore(8)

    # ---------- riscaldamento ----------
    async def warm(self, insts: list[str]):
        self.warm_total += len(insts)
        self._push_status()
        if self.fill_trail_targets():
            hub.push("active", self.signals(active_only=True))

        async def one(inst):
            async with self._warm_sem:
                try:
                    if inst not in market.instruments:  # uscito dall'universo mentre aspettava
                        return
                    n = max(WARMUP, (now_ms() - session_start(now_ms())) // BAR + 3)
                    cs = await rest.candles_range(inst, "3m", int(n))
                    closed = [c for c in cs if c["confirm"]]
                    if inst not in market.instruments:
                        return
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
        insts = [i for i in insts if i in market.instruments]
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
        await self.warm_d1(insts)

    def trsi_universe(self, pid: str) -> set[str]:
        """Strumenti del profilo Triple RSI: perpetual della sua categoria (crypto o azioni)."""
        cat = trsi.TRSI_PROFILES[pid]["category"]
        return {i for i, d in market.instruments.items() if d.get("category", "1") == cat}

    async def warm_d1(self, insts: list[str]):
        """Storico giornaliero (1Dutc) per i profili Triple RSI, dopo l'1h e con poche richieste alla volta."""
        insts = [i for i in insts if i in market.instruments]
        cats = {p["category"] for p in trsi.TRSI_PROFILES.values()}
        todo = [i for i in insts if market.instruments.get(i, {}).get("category", "1") in cats]
        sem = asyncio.Semaphore(3)

        async def one(inst):
            async with sem:
                try:
                    cs = await rest.candles_range(inst, "1Dutc", D1_KEEP)
                    self.d1[inst] = [row(c) for c in cs if c["confirm"]][-D1_KEEP:]
                except Exception as e:
                    log.warning("riscaldamento 1D %s: %s", inst, e)

        t0 = time.monotonic()
        await asyncio.gather(*(one(i) for i in todo))
        log.info("storico 1D pronto: %d strumenti in %.0f s", len(todo), time.monotonic() - t0)
        if self.fill_trsi_levels():
            hub.push("active", self.signals(active_only=True))
        await self.warm_h4(insts)

    def fill_trail_targets(self) -> int:
        """Target sui segnali salvati prima che il profilo a stop mobile lo avesse (AlphaTrend 4h, 26/12/2026): lo stop
        salvato è a trail_atr × ATR dal prezzo, quindi il target è a trail_target / trail_atr volte quella distanza.
        Le posizioni già seguite non si toccano."""
        n = 0
        for pid in TRAIL_PROFILES:
            p = lib_params(pid)
            if not p.trail_target:
                continue
            for r in db.q("SELECT id, price, stop FROM signals WHERE profile=? AND target IS NULL AND stop IS NOT NULL", (pid,)):
                target = r["price"] + (r["price"] - r["stop"]) * p.trail_target / p.trail_atr
                if target > 0:
                    db.x("UPDATE signals SET target=? WHERE id=?", (target, r["id"]))
                    n += 1
        if n:
            log.info("target aggiunto a %d segnali a stop mobile", n)
        return n

    def fill_trsi_levels(self) -> int:
        """Stop e target sui segnali Triple RSI azioni salvati prima che il profilo li avesse (15/12/2026). Le posizioni
        già seguite non si toccano: restano con la regola con cui sono state aperte."""
        n = 0
        for r in db.q("SELECT id, inst, ts, target FROM signals WHERE profile='trsi_stock' AND stop IS NULL"):
            if not self.d1.get(r["inst"]):
                continue
            rows = trsi.daily_rows("trsi_stock", self.d1[r["inst"]])
            s = next((s for s in trsi.signals("trsi_stock", rows) if s["ts"] == r["ts"]), None)
            new = (s["stop"], s["target"]) if s else (None, None)
            if new != (None, r["target"]):
                db.x("UPDATE signals SET stop=?, target=? WHERE id=?", (*new, r["id"]))
                n += 1
        # tetto allo stop (17/12/2026): i segnali salvati con lo stop oltre il 20% dall'ingresso lo avvicinano
        cap = trsi.TRSI_PROFILES["trsi_stock"].get("stop_cap") or 0
        if cap:
            for r in db.q("""SELECT id, price, stop FROM signals WHERE profile='trsi_stock' AND stop IS NOT NULL
                             AND price > 0 AND stop < price * ? - 1e-9""", (1 - cap,)):
                db.x("UPDATE signals SET stop=? WHERE id=?", (r["price"] * (1 - cap), r["id"]))
                n += 1
        if n:
            log.info("stop e target aggiornati su %d segnali Triple RSI azioni", n)
        return n

    def lib_universe(self, pid: str, insts: list[str]) -> list[str]:
        """Strumenti di un profilo della libreria: tutti, oppure (universe "crypto_top100") le 100 crypto con più
        volume nelle ultime 24 ore."""
        if LIB_PROFILES[pid].get("universe") != "crypto_top100":
            return insts
        cr = [i for i in insts if market.instruments.get(i, {}).get("category", "1") == "1"]
        return sorted(cr, key=lambda i: market.vol24h.get(i) or 0, reverse=True)[:100]

    async def warm_h4(self, insts: list[str]):
        """Storico 4h per i profili sul 4h e per il contesto 4h (tutti gli strumenti: il contesto serve anche sulle
        azioni), dopo il giornaliero e con poche richieste alla volta."""
        todo = [i for i in insts if i in market.instruments]
        sem = asyncio.Semaphore(3)

        async def one(inst):
            async with sem:
                try:
                    cs = await rest.candles_range(inst, "4H", H4_KEEP)
                    self.h4[inst] = [row(c) for c in cs if c["confirm"]][-H4_KEEP:]
                except Exception as e:
                    log.warning("riscaldamento 4h %s: %s", inst, e)

        t0 = time.monotonic()
        await asyncio.gather(*(one(i) for i in todo))
        log.info("storico 4h pronto: %d strumenti in %.0f s", len(todo), time.monotonic() - t0)
        n = await self.fill_ctx(fetch=True)
        if n:
            log.info("contesto 4h aggiunto a %d segnali e operazioni che non l'avevano", n)
        if market.focus:  # grafico aperto prima che lo storico fosse pronto
            await self.push_ctx(market.focus)

    def drop(self, insts: list[str]):
        for i in insts:
            self.ind.pop(i, None)
            self.h1.pop(i, None)
            self.d1.pop(i, None)
            self.h4.pop(i, None)
            self._ctx_cache.pop(i, None)

    # ---------- contesto 4h ----------
    def _h4_key(self, inst: str) -> str:
        """Strumento di cui si usano le candele 4h: lo strumento stesso se lo scanner lo segue, altrimenti il
        perpetual USDT della stessa moneta (X-Perp e future in USD: stesso andamento, storico già in memoria)."""
        if inst in self.h4 or inst in market.instruments:
            return inst
        return market.of_source(inst) or inst

    def _ctx(self, inst: str) -> tuple[list[list[float]], list[int | None]] | None:
        """Candele 4h e stati del contesto dello strumento; None se le candele non ci sono (ancora)."""
        key = self._h4_key(inst)
        h = self.h4.get(key) or self.h4x.get(key)
        if not h:
            return None
        sig = (len(h), h[0][0], h[-1][0])
        hit = self._ctx_cache.get(key)
        if not hit or hit[0] != sig:
            hit = (sig, ctx4.states(h))
            self._ctx_cache[key] = hit
        return h, hit[1]

    def ctx_at(self, inst: str, ts: int) -> int | None:
        """Contesto 4h dello strumento all'istante ts: +1 rialzo, -1 ribasso, 0 misto, None se non si può dire
        (anche quando le candele 4h in memoria sono ferme: un contesto vecchio sarebbe un'etichetta sbagliata)."""
        c = self._ctx(inst) if self.h4_fresh(inst) else None
        return ctx4.state_at(c[0], c[1], ts) if c else None

    def ctx_segments(self, inst: str) -> list[list] | None:
        """Tratti del contesto 4h per la fascia del grafico; None se le candele 4h non ci sono."""
        c = self._ctx(inst)
        return ctx4.segments(c[0], c[1]) if c else None

    def h4_fresh(self, inst: str) -> bool:
        """Le candele 4h dello strumento ci sono e sono aggiornate (quelle dello scanner le tiene lui a ogni chiusura)."""
        key = self._h4_key(inst)
        if self.h4.get(key):
            return True
        h = self.h4x.get(key)
        return bool(h) and h[-1][0] >= (now_ms() // H4) * H4 - H4

    async def ensure_h4(self, inst: str) -> bool:
        """Scarica le candele 4h se mancano o sono ferme (strumento fuori dallo scanner, storico non ancora pronto)."""
        if self.h4_fresh(inst):
            return True
        key = self._h4_key(inst)
        try:
            cs = await rest.candles_range(key, "4H", H4_KEEP)
        except Exception as e:
            log.warning("candele 4h %s: %s", key, e)
            return False
        rows = [row(c) for c in cs if c["confirm"]][-H4_KEEP:]
        if not rows:
            return False
        if key in self.ind and key in market.instruments:
            self.h4.setdefault(key, rows)  # da qui lo scanner le aggiorna a ogni chiusura delle 4 ore
        else:
            self.h4x[key] = rows
            for k in list(self.h4x)[:-20]:  # restano gli ultimi 20 strumenti aperti
                del self.h4x[k]
        return True

    async def push_ctx(self, inst: str, fetch: bool = False):
        """Manda al grafico la fascia del contesto 4h dello strumento (quando cambia o quando arriva lo storico)."""
        if fetch:
            await self.ensure_h4(inst)
        hub.push("ctx4h", {"inst": inst, "segs": self.ctx_segments(inst)})

    async def fill_ctx(self, fetch: bool = False) -> int:
        """Contesto 4h dei segnali (alla chiusura della candela) e delle operazioni del diario (all'apertura) che non
        l'hanno ancora: creati prima che esistesse, a storico 4h non pronto, o chiusi su OKX a programma spento.
        Si guarda solo il periodo coperto dalle candele 4h in memoria. Con fetch, per le operazioni del diario su
        strumenti che lo scanner non segue le candele 4h si scaricano da OKX (una volta ogni 4 ore per strumento);
        per i segnali no: sarebbero centinaia di strumenti. Restituisce quanti ne ha completati."""
        since = now_ms() - H4_KEEP * H4
        n = nj = 0
        for table, col in (("signals", "close_ts"), ("journal", "open_ts")):
            by_inst: dict[str, list[dict]] = {}
            for r in db.q(f"SELECT id, inst, {col} ts FROM {table} WHERE ctx4h IS NULL AND {col}>=? AND inst IS NOT NULL",
                          (since,)):
                by_inst.setdefault(r["inst"], []).append(r)
            for inst, rows in by_inst.items():
                if fetch and table == "journal" and not self.h4_fresh(inst):
                    key, slot = self._h4_key(inst), now_ms() // H4
                    if self._h4_tried.get(key) != slot:
                        self._h4_tried[key] = slot
                        await self.ensure_h4(inst)
                upd = [(s, r["id"]) for r in rows if (s := self.ctx_at(inst, r["ts"])) is not None]
                db.many(f"UPDATE {table} SET ctx4h=? WHERE id=?", upd)
                n += len(upd)
                nj += len(upd) if table == "journal" else 0
                await asyncio.sleep(0)  # un passo per strumento: il resto del programma resta reattivo
        if fetch and nj:
            hub.push("journal_ctx", {"filled": nj})  # il diario aperto si ricarica con le etichette nuove
        return n

    @staticmethod
    def enabled(pid: str) -> bool:
        return bool(config["profiles"].get(pid, {}).get("enabled", True))

    @staticmethod
    def vol_ok(inst: str) -> bool:
        """Filtro comune: lo strumento scambia almeno il volume minimo nelle 24 ore (Filtri nella dashboard)."""
        return passes_min_vol(market.vol24h.get(inst), config["filters"])

    def enabled_profiles(self) -> list[str]:
        return [p for p in PROFILES if self.enabled(p)]

    def _push_status(self):
        hub.push("status", self.status())

    def status(self) -> dict:
        nxt = (now_ms() // BAR + 1) * BAR
        return {"connected": market.connected, "instruments": len(market.instruments), "ready": sum(1 for i in self.ind if i in market.instruments),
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
            if not ev or not self.vol_ok(inst):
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
        if (closed_ts + BAR) % H4 == 0:  # chiuse anche le 4 ore: candela 4h dalle quattro 1h appena aggiornate
            try:
                signals += await self._scan_4h(closed_ts + BAR - H4, insts)
            except Exception:
                log.exception("scansione 4h")
        n1h = len(signals) - n3 - n15
        if (closed_ts + BAR) % DAY_MS == 0:  # si è chiuso anche il giorno (UTC): dopo l'ora, che ne fornisce le candele
            try:
                signals += await self._scan_day(closed_ts + BAR - DAY_MS, insts)
            except Exception:
                log.exception("scansione 1D")
        for s in signals:  # contesto 4h alla chiusura della candela (le 4h sono già aggiornate qui sopra)
            s["ctx4h"] = self.ctx_at(s["inst"], s["close_ts"])
            if s["ctx4h"] is not None:
                db.x("UPDATE signals SET ctx4h=? WHERE id=?", (s["ctx4h"], s["id"]))
        elapsed = time.monotonic() - t0
        self.last_scan = {"ts": closed_ts, "evaluated": sum(1 for i in insts if self.ind[i].last_ts == closed_ts),
                          "signals": len(signals), "signals_3m": n3, "signals_15m": n15,
                          "signals_1h": n1h, "signals_1d": len(signals) - n3 - n15 - n1h,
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
                    out += [(inst, pid, s) for s in self._lib_eval(pid, inst, cs, M15)]
            return out
        found = await asyncio.to_thread(evaluate)
        return [self._insert_level_signal(inst, pid, "15m", q_ts, M15, s) for inst, pid, s in found if self.vol_ok(inst)]

    def _lib_eval(self, pid: str, inst: str, cs: list[list[float]], bar_ms: int) -> list[dict]:
        """Segnale di un profilo della libreria sull'ultima candela chiusa. I profili di order flow girano solo se i
        trade della coppia sono registrati per tutta la candela (grafico aperto, preferiti, posizioni)."""
        cfg = config["profiles"].get(pid, {})
        if LIB_PROFILES[pid].get("orderflow"):
            last = int(cs[-1][0])
            r = db.q("SELECT MIN(ts) a FROM of_trades WHERE inst=? AND ts>=? AND ts<?", (inst, last, last + bar_ms))
            if not r or r[0]["a"] is None or r[0]["a"] > last + 60_000:
                return []
            spec = market.instruments.get(inst) or {}
            flow = recorder.bar_flow(inst, session_start(last), last + bar_ms, bar_ms,
                                     big_usd_for(market.vol24h.get(inst)))
            cs = with_orderflow(cs, flow, float(spec.get("ctVal") or 1.0))
        return lib_signals(pid, cs, cfg, only_last=True)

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
                    out += [(inst, pid, s) for s in self._lib_eval(pid, inst, h, H1)]
            return out
        found = await asyncio.to_thread(evaluate)
        return [self._insert_level_signal(inst, pid, "1H", hour_ts, H1, s) for inst, pid, s in found if self.vol_ok(inst)]

    async def _scan_4h(self, h4_ts: int, insts: list[str]) -> list[dict]:
        """Chiusura delle 4 ore (00, 04, 08, 12, 16, 20 UTC, come le candele 4H di OKX): aggiorna le candele 4h dalle
        quattro candele 1h (da OKX se ne manca qualcuna), sposta gli stop mobili, poi cerca i segnali dei profili 4h."""
        on = [pid for pid, d in LIB_PROFILES.items() if d["bar"] == "4H" and self.enabled(pid)]
        want = [i for i in insts if i in self.h4]
        missing = []
        for inst in want:
            h = self.h4[inst]
            if h and h[-1][0] >= h4_ts:
                continue
            part = [c for c in (self.h1.get(inst) or [])[-6:] if h4_ts <= c[0] < h4_ts + H4]
            if len(part) != 4 or (h and h[-1][0] != h4_ts - H4):
                missing.append(inst)
            else:
                h.append([float(h4_ts), part[0][1], max(c[2] for c in part), min(c[3] for c in part), part[-1][4],
                          sum(c[5] for c in part)])
                del h[:-H4_KEEP]
        if missing:
            sem = asyncio.Semaphore(8)

            async def fetch(inst):
                async with sem:
                    try:
                        h = self.h4.get(inst) or []
                        gap = H4_KEEP if not h else min(H4_KEEP, int((h4_ts - h[-1][0]) // H4) + 2)
                        cs = await rest.candles_range(inst, "4H", gap)
                        merged = {int(r[0]): r for r in h}
                        for c in cs:
                            if c["confirm"] and c["ts"] <= h4_ts:
                                merged[c["ts"]] = row(c)
                        self.h4[inst] = [merged[k] for k in sorted(merged)][-H4_KEEP:]
                    except Exception as e:
                        log.warning("candele 4h %s: %s", inst, e)
            await asyncio.gather(*(fetch(i) for i in missing))
        self.active_h4_ts = h4_ts
        self.update_trails_bar(h4_ts, "4H")
        keep(self.fill_ctx(fetch=True))  # incroci non confermati e operazioni chiuse nel frattempo
        if market.focus:
            keep(self.push_ctx(market.focus, fetch=True))
        if not on:
            return []
        jobs = [(pid, inst, self.h4[inst]) for pid in on for inst in self.lib_universe(pid, insts)
                if self.h4.get(inst) and self.h4[inst][-1][0] == h4_ts]

        def evaluate():
            return [(inst, pid, s) for pid, inst, h in jobs for s in self._lib_eval(pid, inst, h, H4)]
        found = await asyncio.to_thread(evaluate)
        return [self._insert_level_signal(inst, pid, "4H", h4_ts, H4, s) for inst, pid, s in found if self.vol_ok(inst)]

    def update_trails_bar(self, bar_ts: int, bar: str):
        """Stop mobile dei profili della libreria con uscita "trail" su un timeframe superiore all'ora (4h): chandelier
        sulle candele chiuse dopo l'ingresso, come nel Backtest; la posizione paper collegata segue."""
        store, bar_ms = (self.h4, H4) if bar == "4H" else (None, None)
        mults = {pid: lib_params(pid).trail_atr for pid, d in LIB_PROFILES.items() if d["bar"] == bar and d.get("exit") == "trail"}
        if not mults or store is None:
            return
        rows = db.q(f"""SELECT * FROM tracked WHERE status='open' AND exit_signal_ts IS NULL
                       AND profile IN ({",".join("?" * len(mults))}) AND stop IS NOT NULL""", tuple(mults))
        moved = False
        for t in rows:
            h = store.get(t["inst"])
            if not h or h[-1][0] != bar_ts:
                continue
            new = trail_stop(h, t["side"], t["entry_px"], t["stop"], mults[t["profile"]], (t["entry_ts"] // bar_ms) * bar_ms)
            if new != t["stop"]:
                db.x("UPDATE tracked SET stop=? WHERE id=?", (new, t["id"]))
                self._follow_stop(t, new)
                moved = True
        if moved:  # il nuovo stop si vede subito in "In posizione", senza aspettare la candela 3m
            hub.push("tracked", self.tracked())

    async def _scan_day(self, day_ts: int, insts: list[str]) -> list[dict]:
        """Chiusura del giorno UTC: candela giornaliera di ogni strumento dei profili Triple RSI (dalle 24 candele 1h,
        da OKX se ne manca qualcuna), uscite sull'RSI e stop mobili delle posizioni seguite, poi i nuovi segnali."""
        uni = {pid: self.trsi_universe(pid) for pid in trsi.TRSI_PROFILES}
        want = [i for i in insts if any(i in u for u in uni.values()) and i in self.d1]
        missing = []
        for inst in want:
            d = self.d1[inst]
            if d and d[-1][0] >= day_ts:
                continue
            c = trsi.aggregate_day(self.h1.get(inst) or [], day_ts)
            if c is None or (d and d[-1][0] != day_ts - DAY_MS):
                missing.append(inst)
            else:
                d.append(c)
                del d[:-D1_KEEP]
        if missing:
            sem = asyncio.Semaphore(8)

            async def fetch(inst):
                async with sem:
                    try:
                        d = self.d1.get(inst) or []
                        gap = D1_KEEP if not d else min(D1_KEEP, int((day_ts - d[-1][0]) // DAY_MS) + 2)
                        cs = await rest.candles_range(inst, "1Dutc", gap)
                        merged = {int(r[0]): r for r in d}
                        for c in cs:
                            if c["confirm"] and c["ts"] <= day_ts:
                                merged[c["ts"]] = row(c)
                        self.d1[inst] = [merged[k] for k in sorted(merged)][-D1_KEEP:]
                    except Exception as e:
                        log.warning("candele 1D %s: %s", inst, e)
            await asyncio.gather(*(fetch(i) for i in missing))
        self.active_d1_ts = day_ts
        self.check_day_exits(day_ts)
        on = [pid for pid in trsi.TRSI_PROFILES if self.enabled(pid)]
        if not on:
            return []
        jobs = [(pid, inst, trsi.daily_rows(pid, self.d1[inst])) for pid in on for inst in uni[pid]
                if self.d1.get(inst) and self.d1[inst][-1][0] == day_ts]

        def evaluate():
            out = []
            for pid, inst, rows in jobs:
                if rows and rows[-1][0] == day_ts:  # azioni: il sabato e la domenica non generano segnali
                    out += [(inst, pid, s) for s in trsi.signals(pid, rows, only_last=True)]
            return out
        found = await asyncio.to_thread(evaluate)
        return [self._insert_level_signal(inst, pid, "1D", day_ts, DAY_MS, s) for inst, pid, s in found if self.vol_ok(inst)]

    def check_day_exits(self, day_ts: int):
        """Posizioni seguite dei profili Triple RSI: uscita se l'RSI chiude oltre la soglia, altrimenti stop mobile
        aggiornato sulla nuova candela giornaliera (la posizione paper collegata segue)."""
        rows = db.q(f"""SELECT * FROM tracked WHERE status='open' AND exit_signal_ts IS NULL
                        AND profile IN ({",".join("?" * len(trsi.TRSI_PROFILES))})""", tuple(trsi.TRSI_PROFILES))
        for t in rows:
            pid, d = t["profile"], self.d1.get(t["inst"])
            if not d or d[-1][0] != day_ts or d[-1][0] < (t["entry_ts"] // DAY_MS) * DAY_MS:
                continue
            days = trsi.daily_rows(pid, d)
            if not days or days[-1][0] != day_ts:
                continue  # azioni: la candela del weekend non conta
            hit = trsi.rsi_exit(pid, days) if day_ts > t["candle_ts"] else None
            if hit:
                px, why = hit
                db.x("UPDATE tracked SET exit_signal_ts=?, exit_signal_px=?, exit_reason=? WHERE id=?",
                     (day_ts + DAY_MS - BAR, px, why, t["id"]))
                t.update(exit_signal_ts=day_ts + DAY_MS - BAR, exit_signal_px=px, exit_reason=why)
                hub.push("exit_signal", t)
            elif t["stop"] is not None and t["target"] is not None and trsi.TRSI_PROFILES[pid]["trail_atr"]:
                new = trsi.trail_stop(pid, days, t["entry_px"], t["stop"], (t["entry_ts"] // DAY_MS) * DAY_MS)
                if new != t["stop"]:
                    db.x("UPDATE tracked SET stop=? WHERE id=?", (new, t["id"]))
                    self._follow_stop(t, new)
        hub.push("tracked", self.tracked())

    def _follow_stop(self, t: dict, new: float):
        """Lo stop mobile appena spostato va sulle posizioni collegate: paper e conto OKX reale."""
        self._paper_follow_stop(t, new)
        self._real_follow_stop(t, new)

    def _real_follow_stop(self, t: dict, new: float):
        """Sposta lo stop loss della posizione reale collegata su OKX, come per il paper: solo se ne ha già uno e solo
        a favore (riduce la perdita possibile, mai la aumenta). Errori e esito restano nel registro e negli avvisi."""
        if not t.get("real_pos"):
            return
        from backend.live.okx_account import okx_real  # import qui, come il paper
        p = okx_real.positions.get(t["inst"])
        if okx_real.rest is None or not p or p["side"] != t["side"]:
            return
        cur, _ = okx_real._current_sltp(t["inst"])
        d = 1 if t["side"] == "long" else -1
        if cur is None or d * (new - cur) <= 0:
            return

        async def go():
            try:
                await okx_real.set_sltp(t["inst"], sl=new)
                log.info("stop mobile reale %s: %s -> %s", t["inst"], cur, new)
                try:  # rilettura subito: grafico e pannello Posizioni mostrano il nuovo stop senza aspettare il canale
                    await okx_real.reload_orders()
                except ValueError:
                    pass
                okx_real._emit("sltp_moved", {"inst": t["inst"], "sl": new, "old": cur})
            except Exception as e:
                log.warning("stop mobile reale %s: %s", t["inst"], e)
                okx_real._emit("reject", {"inst": t["inst"], "error": f"Stop mobile non spostato su OKX: {e}"})
        from backend.supervise import keep
        keep(go())

    def _paper_follow_stop(self, t: dict, new: float):
        """Sposta lo stop loss della posizione paper collegata (solo a favore)."""
        if not t["paper_pos"]:
            return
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
                                          TRAIL_LABEL if t.get("target") is None or t["profile"] in TRAIL_PROFILES or (
                                              trsi.TRSI_PROFILES.get(t.get("profile"), {}).get("trail_atr")) else "stop")
            elif t.get("profile") in trsi.TRSI_PROFILES:
                hit = None  # uscita sull'RSI giornaliero (check_day_exits)
            elif t.get("profile") == "ema_vwap_3m" and t.get("signal_id") and st.exit_triggered(t["side"], t["candle_ts"]):
                # solo per i trade presi su un segnale EMA9/VWAP: le posizioni aperte senza un segnale dello
                # scanner ("manual") non hanno una regola d'uscita e non danno avvisi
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
        mults = {"trend_1h": trend_params(config["profiles"].get("trend_1h", {}))["trail_atr"]}
        for pid, d in LIB_PROFILES.items():
            if d["bar"] == "1H" and d.get("exit") == "trail":
                mults[pid] = lib_params(pid).trail_atr
        rows = db.q(f"""SELECT * FROM tracked WHERE status='open' AND exit_signal_ts IS NULL
                       AND profile IN ({",".join("?" * len(mults))}) AND stop IS NOT NULL AND target IS NULL""",
                    tuple(mults))
        for t in rows:
            mult = mults[t["profile"]]
            h = self.h1.get(t["inst"])
            if not h or h[-1][0] != hour_ts:
                continue
            new = trail_stop(h, t["side"], t["entry_px"], t["stop"], mult, (t["entry_ts"] // H1) * H1)
            if new == t["stop"]:
                continue
            db.x("UPDATE tracked SET stop=? WHERE id=?", (new, t["id"]))
            self._follow_stop(t, new)

    def tracked(self, include_closed: bool = False) -> list[dict]:
        sql = "SELECT * FROM tracked" + ("" if include_closed else " WHERE status='open'") + " ORDER BY entry_ts DESC"
        return db.q(sql)

    def recent_signal(self, inst: str, side: str, bars: int = 3) -> int | None:
        """Segnale confermato sulla stessa coppia e direzione nelle ultime candele (per collegarlo a un trade)."""
        now = now_ms()
        since = (now // BAR) * BAR - bars * BAR
        p1 = [k for k, v in PROFILES.items() if v["bar"] == "1H"]
        p15 = [k for k, v in PROFILES.items() if v["bar"] == "15m"]
        p1d = [k for k, v in PROFILES.items() if v["bar"] == "1D"]
        p4 = [k for k, v in PROFILES.items() if v["bar"] == "4H"]
        r = db.q(f"""SELECT id FROM signals WHERE inst=? AND side=? AND confirmed=1
                    AND ((COALESCE(profile,'ema_vwap_3m')='ema_vwap_3m' AND ts>=?)
                         OR (profile IN ({",".join("?" * len(p1))}) AND close_ts>=?)
                         OR (profile IN ({",".join("?" * len(p15))}) AND close_ts>=?)
                         OR (profile IN ({",".join("?" * len(p1d))}) AND close_ts>=?)
                         OR (profile IN ({",".join("?" * len(p4))}) AND close_ts>=?))
                    ORDER BY close_ts DESC LIMIT 1""",
                 (inst, side, since, *p1, now - H1, *p15, now - M15, *p1d, now - DAY_MS, *p4, now - H4))
        return r[0]["id"] if r else None

    async def enter(self, inst: str, side: str, entry_px: float, entry_ts: int, signal_id: int | None,
                    paper_pos: bool = False, real_pos: bool = False) -> dict:
        st = self.ind.get(inst)
        candle_ts = (entry_ts // BAR) * BAR - BAR  # ultima candela chiusa al momento dell'ingresso
        # senza un segnale dello scanner nella stessa direzione la posizione è "manual": nessun avviso d'uscita
        profile, stop, target = MANUAL, None, None
        if signal_id:
            sig = db.q("SELECT ts, side, profile, stop, target FROM signals WHERE id=?", (signal_id,))
            if sig and sig[0]["side"] == side:
                candle_ts = max(candle_ts, sig[0]["ts"])
                if sig[0]["profile"] in LEVEL_PROFILES:
                    profile, stop, target = sig[0]["profile"], sig[0]["stop"], sig[0]["target"]
                elif (sig[0]["profile"] or "ema_vwap_3m") == "ema_vwap_3m":
                    profile = "ema_vwap_3m"
        tid = db.x("""INSERT INTO tracked(signal_id,inst,side,entry_px,entry_ts,candle_ts,paper_pos,real_pos,profile,stop,target)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                   (signal_id, inst, side, entry_px, entry_ts, candle_ts, 1 if paper_pos else 0, 1 if real_pos else 0,
                    profile, stop, target))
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
                bar = PROFILES[pid]["bar"]
                args += [pid, self.active_h1_ts if bar == "1H" else self.active_d1_ts if bar == "1D"
                         else self.active_h4_ts if bar == "4H" else self.active_15m_ts]
            where.append("(" + (" OR ".join(act) or "0") + ")")
            min_vol = float(config["filters"].get("min_vol24h") or 0)
            if min_vol > 0:  # filtro cambiato dopo il segnale: gli attivi sotto soglia escono subito dall'elenco
                where.append("(vol24h IS NULL OR vol24h>=?)")
                args.append(min_vol)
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
