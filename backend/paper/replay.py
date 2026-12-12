"""Replay: rivive lo storico di uno strumento su qualunque timeframe, con un conto paper suo.

Il tempo è simulato: il grafico, gli indicatori, i segnali dei profili e il conto vedono solo ciò che si sapeva in quel
momento. La candela del grafico si forma da candele più fini (SUB: 1 minuto fino al 15m), così stop, target e ordini
scattano nell'ordine giusto e al loro prezzo, e cambiando timeframe si resta allo stesso istante.
Velocità: 1x = una candela del grafico al secondo (come il bar replay di TradingView), poi 2x, 5x, 10x; oppure passo a passo.
"""
from __future__ import annotations

import asyncio
import itertools
import logging
import time
from bisect import bisect_right
from collections import deque

from backend.config import config
from backend.hub import hub
from backend.indicators.core import ema_series, vwap_series
from backend.okx.market import market
from backend.okx.rest import BAR_MS, rest
from backend.paper.engine import paper
from backend.scanner import context as ctx4
from backend.storage.db import db
from backend.storage.orderflow import BIG_HIST_MAX, keep_largest, recorder, scale_footprint, scale_px, scale_rows

log = logging.getLogger("replay")

OKX_BAR = {"3m": "3m", "5m": "5m", "15m": "15m", "30m": "30m", "1H": "1H", "4H": "4H", "1D": "1Dutc", "1W": "1Wutc"}
# candele fini con cui si forma quella del grafico: abbastanza da muoversi bene, poche da scaricare in fretta
SUB = {"3m": "1m", "5m": "1m", "15m": "1m", "30m": "5m", "1H": "5m", "4H": "15m", "1D": "1H", "1W": "4H"}
COUNT = {"3m": 1000, "1W": 400}  # candele di storia, come il grafico in diretta (600 sugli altri timeframe)
KEEP = 3000  # candele tenute in memoria
CHUNK = 600  # candele fini per ogni scarico
LOW = 400  # sotto questa scorta parte lo scarico successivo, senza fermare la riproduzione
MIN = 60_000
DAY = 86_400_000
H4 = 14_400_000
WEEK_OFF = 4 * DAY  # le settimanali partono il lunedì, l'epoca Unix è un giovedì
HEAT_COLS = 12  # colonne di heatmap per aggiornamento

_sessions = itertools.count(int(time.time()))


def bar_start(ts: int, bar_ms: int) -> int:
    off = WEEK_OFF if bar_ms == 7 * DAY else 0
    return (ts - off) // bar_ms * bar_ms + off


def rows_of(cs: list[dict]) -> list[list[float]]:
    return [[c["ts"], c["o"], c["h"], c["l"], c["c"], c["vol"]] for c in cs]


def merge(ts: int, subs: list[dict]) -> dict | None:
    """Candela (ancora aperta) formata dalle candele fini date."""
    if not subs:
        return None
    return {"ts": ts, "o": subs[0]["o"], "h": max(c["h"] for c in subs), "l": min(c["l"] for c in subs),
            "c": subs[-1]["c"], "vol": sum(c["vol"] for c in subs), "confirm": False}


async def _no_marks(bar, spec, rows):
    return []


async def _no_threshold(src):
    return 0.0


class Replay:
    def __init__(self):
        # funzioni del grafico in diretta, collegate da main: il replay calcola segnali e order flow nello stesso modo
        self.marks_fn = _no_marks
        self.coarse_fn = lambda bar, src, px: 0.0
        self.threshold_fn = _no_threshold
        self.h4_key = lambda inst: inst
        self.lock = asyncio.Lock()
        self.task: asyncio.Task | None = None
        self._clear()

    def _clear(self):
        self.inst: str | None = None
        self.bar = "3m"
        self.session = 0
        self.speed = 1.0
        self.playing = False
        self.pause_on_signal = False
        self.error: str | None = None
        self.signal: dict | None = None  # ultimo segnale uscito durante la riproduzione
        self.journal_from = 0  # le operazioni di questa sessione sono le righe del diario dopo questa
        self.now = 0  # istante simulato: tutto ciò che è chiuso prima di qui è già visto
        self.clock = 0  # ora del conto, anche a metà di una candela fine
        self.end = 0
        self.px: float | None = None
        self.hist: list[dict] = []
        self.forming: dict | None = None
        self.markers: list[dict] = []
        self.queue: deque = deque()
        self.loaded_to = 0
        self.fetch: asyncio.Task | None = None
        self.extra: asyncio.Task | None = None
        self.ratio = 1.0
        self.coarse = 0.0
        self.big_thr = 0.0
        self.flow_to = 0
        self.oi: list[list] = []
        self.oi_lag = 0
        self.oi_sent = 0
        self.funding: list[list] = []
        self.segs: list[list] = []
        self.segs_sent = -1
        self._due = self._pushed = self._flowed = 0.0

    # ---------- stato ----------
    @property
    def bar_ms(self) -> int:
        return BAR_MS[self.bar]

    def info(self) -> dict:
        return {"active": self.inst is not None, "inst": self.inst, "bar": self.bar, "session": self.session,
                "speed": self.speed, "playing": self.playing, "pause_on_signal": self.pause_on_signal,
                "cursor_ts": self.now or None, "end_ts": self.end or None,
                "remaining": max(0, (self.end - self.now) // self.bar_ms) if self.inst else 0,
                "journal_from": self.journal_from, "signal": self.signal, "error": self.error}

    def _state(self):
        hub.push("replay_state", self.info())

    # ---------- avvio e comandi ----------
    async def start(self, inst: str, start_ts: int, speed: float = 1.0, bar: str = "3m", reset: bool = False) -> dict:
        if bar not in OKX_BAR:
            raise ValueError(f"Timeframe non supportato: {bar}")
        async with self.lock:
            await self._stop()
            end = int(time.time() * 1000) // MIN * MIN
            # si parte dall'inizio di una candela; sul giornaliero e oltre l'ora scelta resta
            now = int(start_ts) // min(BAR_MS[bar], 3_600_000) * min(BAR_MS[bar], 3_600_000)
            if now >= end:
                raise ValueError("La data di partenza è nel futuro")
            self.inst, self.speed, self.now, self.end = inst, float(speed), now, end
            self.session = next(_sessions)
            try:
                await self._load(bar)
                if not self.hist and not self.forming:
                    raise ValueError("Nessuna candela disponibile per la data scelta")
                await self._more()
                if not self.queue and self.loaded_to >= self.end:
                    raise ValueError("Nessuna candela disponibile dalla data scelta")
            except BaseException:
                await self._cancel_fetch()
                self._clear()
                raise
            if reset:
                paper.reset("replay")
            acc = paper.accounts["replay"]
            # posizioni e ordini rimasti da un replay interrotto (programma spento): non c'entrano con questo
            acc.positions.clear()
            acc.orders.clear()
            acc.clock = lambda: self.clock
            self.clock = self.now - 1
            self.px = (self.forming or self.hist[-1])["c"]
            acc.marks[inst] = self.px
            acc.day = -1
            acc.roll_day()
            row = db.q("SELECT COALESCE(MAX(id), 0) m FROM journal")
            self.journal_from = row[0]["m"] if row else 0
            self.extra = asyncio.create_task(self._load_extra(self.session))
            paper.push("replay")
            self._state()
            return {"info": self.info()}

    async def control(self, action: str, value=None) -> dict:
        async with self.lock:
            if not self.inst:
                raise ValueError("Nessun replay attivo")
            self.error = None
            if action == "play":
                self.playing = True
                self._run()
            elif action == "pause":
                self.playing = False
            elif action == "speed":
                self.speed = min(50.0, max(0.1, float(value)))
            elif action == "pause_on_signal":
                self.pause_on_signal = bool(value)
            elif action == "step":
                await self._halt()
                self._due = 0.0
                while await self._play_sub(animated=False) == "open":
                    pass
            elif action == "bar":
                if value not in OKX_BAR:
                    raise ValueError(f"Timeframe non supportato: {value}")
                if value != self.bar:
                    was = self.playing
                    await self._halt()
                    await self._load(value)
                    if was:
                        self.playing = True
                        self._run()
            else:
                raise ValueError("Comando del replay sconosciuto")
            self._state()
            return self.info()

    async def stop(self) -> dict:
        async with self.lock:
            await self._stop()
            return self.info()

    async def _stop(self):
        if not self.inst:
            return
        await self._halt()
        await self._cancel_fetch()
        acc = paper.accounts["replay"]
        acc.orders.clear()
        if self.inst in acc.positions:  # la simulazione finisce qui: la posizione si chiude all'ultimo prezzo visto
            acc.close_position(self.inst, 1.0, reason="fine replay")
        acc.clock = None
        paper._dirty = True
        paper.push("replay")
        self._clear()
        self._state()

    def _run(self):
        if not self.task or self.task.done():
            self._due = 0.0
            self.task = asyncio.create_task(self._loop())

    async def _halt(self):
        """Ferma la riproduzione a fine candela fine: mai a metà, altrimenti il conto la rivedrebbe due volte."""
        self.playing = False
        if self.task and not self.task.done():
            await self.task
        self.task = None

    async def _cancel_fetch(self):
        for t in (self.fetch, self.extra):
            if t and not t.done():
                t.cancel()
                try:
                    await t
                except (asyncio.CancelledError, Exception):
                    pass
        self.fetch = None

    async def _loop(self):
        try:
            while self.playing:
                r = await self._play_sub(animated=True)
                if r == "end":
                    self.playing = False
                elif r == "signal" and self.pause_on_signal:
                    self.playing = False
        except Exception as e:
            log.warning("replay %s: %s", self.inst, e)
            self.playing = False
            self.error = f"Riproduzione in pausa: {e}"
        self._state()

    # ---------- candele ----------
    async def _subs(self, a: int, b: int, sub: str) -> list[dict]:
        """Candele fini chiuse fra a e b; i bordi non allineati a `sub` si coprono con candele da un minuto."""
        step = BAR_MS[sub]
        lo = min(b, -(-a // step) * step)
        hi = max(lo, b // step * step)
        out = []
        for x, y, tf in ((a, lo, "1m"), (lo, hi, sub), (hi, b, "1m")):
            if y > x:
                ms = BAR_MS[tf]
                out += [{**c, "dur": ms} for c in await rest.candles_between(self.inst, tf, x, y - 1)
                        if c["confirm"] and x <= c["ts"] and c["ts"] + ms <= y]
        return out

    async def _load(self, bar: str):
        """Storia del timeframe fino all'istante simulato, con la candela in corso fatta solo di ciò che è già passato."""
        ms, now = BAR_MS[bar], self.now
        bs = bar_start(now, ms)
        cs = [c for c in await rest.candles_range(self.inst, OKX_BAR[bar], COUNT.get(bar, 600), end=bs)
              if c["confirm"] and c["ts"] < bs]
        forming = merge(bs, await self._subs(bs, now, SUB[bar])) if now > bs else None
        marks = await self.marks_fn(bar, market.spec(self.inst) or {}, rows_of(cs))
        src = market.of_source(self.inst) or self.inst
        ratio = 1.0
        if src != self.inst:  # rapporto fra i prezzi dei due strumenti in quel momento, non quello di oggi
            try:
                x, y = await asyncio.gather(*(rest.candles_range(i, "1m", 1, end=now) for i in (self.inst, src)))
                r = x[-1]["c"] / y[-1]["c"]
                ratio = r if 0.9 < r < 1.1 else 1.0
            except Exception as e:
                log.warning("rapporto prezzi %s/%s: %s", self.inst, src, e)
        thr = max(100.0, await self.threshold_fn(src))
        await self._cancel_more()
        self.bar, self.hist, self.forming, self.markers = bar, cs, forming, marks
        self.ratio, self.big_thr = ratio, thr
        last = (forming or (cs[-1] if cs else None) or {}).get("c") or 0
        self.coarse = self.coarse_fn(bar, src, last / ratio)
        self.queue.clear()
        self.loaded_to = now
        self.flow_to = now

    async def _cancel_more(self):
        if self.fetch and not self.fetch.done():
            self.fetch.cancel()
            try:
                await self.fetch
            except (asyncio.CancelledError, Exception):
                pass
        self.fetch = None

    async def _more(self):
        step = BAR_MS[SUB[self.bar]]
        while self.loaded_to < self.end:
            b = min(self.end, (self.loaded_to // step + CHUNK) * step)
            cs = await self._subs(self.loaded_to, b, SUB[self.bar])
            self.queue.extend(cs)
            self.loaded_to = b
            if cs:  # un tratto vuoto (mercato fermo, strumento sospeso) si salta
                return

    async def _next(self) -> dict | None:
        if self.fetch and self.fetch.done():
            t, self.fetch = self.fetch, None
            if not t.cancelled() and t.exception() and not self.queue:
                raise t.exception()
        while not self.queue:
            if self.fetch:
                t, self.fetch = self.fetch, None
                await t
            elif self.loaded_to >= self.end:
                return None
            else:
                await self._more()
        s = self.queue.popleft()
        if len(self.queue) < LOW and not self.fetch and self.loaded_to < self.end:
            self.fetch = asyncio.create_task(self._more())
        return s

    # ---------- riproduzione ----------
    async def _play_sub(self, animated: bool) -> str:
        """Riproduce una candela fine. Ritorna "end", "open" (candela del grafico in corso), "closed" o "signal"."""
        s = await self._next()
        if s is None:
            return "end"
        acc = paper.accounts["replay"]
        bs = bar_start(s["ts"], self.bar_ms)
        if self.forming and self.forming["ts"] != bs:  # buco nei dati: la candela precedente finisce dov'era arrivata
            await self._close_bar()
        o, h, l, c = s["o"], s["h"], s["l"], s["c"]
        f = self.forming
        if not f:
            f = self.forming = {"ts": bs, "o": o, "h": o, "l": o, "c": o, "vol": 0.0, "confirm": False}
        vol = f["vol"]
        dt = s["dur"] / self.bar_ms / 4
        path = [o, h, l, c] if c < o else [o, l, h, c]
        for k, px in enumerate(path):
            self.clock = s["ts"] + s["dur"] * k // 4
            if k:
                acc.walk(self.inst, path[k - 1], px)
            else:
                acc.on_price(self.inst, px, px, px)  # un salto fra una candela e l'altra si subisce per intero
            f["h"], f["l"], f["c"] = max(f["h"], px), min(f["l"], px), px
            f["vol"] = vol + s["vol"] * (k + 1) / 4
            self.px = px
            if animated:
                await self._push_forming()
                await self._pace(dt / self.speed)
        f["vol"] = vol + s["vol"]
        self.now = s["ts"] + s["dur"]
        self.clock = self.now - 1  # fermi alla chiusura: un ordine a mano cade sulla candela appena chiusa
        if config["paper"]["funding"]:
            while self.funding and self.funding[0][0] <= self.now:
                ts, rate = self.funding.pop(0)
                if ts > s["ts"] - DAY:
                    acc.apply_funding(self.inst, rate, ts)
        acc.roll_day()
        if acc.positions or acc.orders:
            paper._dirty = True
        if self.now >= bs + self.bar_ms:
            return "signal" if await self._close_bar() else "closed"
        return "open"

    async def _pace(self, dt: float):
        t = time.monotonic()
        self._due = max(self._due + dt, t - 0.25)
        await asyncio.sleep(self._due - t if self._due - t > 0.012 else 0)

    async def _push_forming(self):
        t = time.monotonic()
        if t - self._pushed < 0.06:
            return
        self._pushed = t
        msg = {"inst": self.inst, "bar": self.bar, "session": self.session, "now": self.clock,
               "candle": dict(self.forming), "closed": False}
        if t - self._flowed > 0.5:  # order flow della candela in corso, mezzo secondo alla volta
            msg.update(await self._flow(self.forming["ts"], self.now))
            self._flowed = time.monotonic()
        hub.push("replay_bar", msg)
        if paper.accounts["replay"].positions:
            paper.push("replay")

    async def _close_bar(self) -> bool:
        """Chiude la candela del grafico: segnali dei profili e order flow completo. True se c'è un segnale."""
        c = self.forming
        self.forming = None
        c["confirm"] = True
        self.hist.append(c)
        if len(self.hist) > KEEP:
            del self.hist[:len(self.hist) - KEEP]
        rows = rows_of(self.hist[-COUNT.get(self.bar, 600):])
        new = [m for m in await self.marks_fn(self.bar, market.spec(self.inst) or {}, rows) if m["ts"] == c["ts"]]
        self.markers += new
        if new:
            self.signal = {**new[-1], "bar": self.bar, "seen": self.now}
        self._pushed = self._flowed = time.monotonic()
        hub.push("replay_bar", {"inst": self.inst, "bar": self.bar, "session": self.session, "now": self.now,
                                "candle": c, "closed": True, "markers": new,
                                **await self._flow(c["ts"], min(self.now, c["ts"] + self.bar_ms)), **self._slow()})
        if new:
            self._state()
        if paper.accounts["replay"].positions:
            paper.push("replay")
        return bool(new)

    # ---------- indicatori ----------
    async def _flow(self, start: int, to: int) -> dict:
        """Order flow registrato: footprint della candela fino a `to`, il resto solo da dove si era arrivati."""
        if to <= start:
            return {}
        a, self.flow_to = min(self.flow_to, to), max(self.flow_to, to)
        src, k = market.of_source(self.inst) or self.inst, self.ratio
        inst, ms, coarse, thr = self.inst, self.bar_ms, self.coarse, self.big_thr

        def read():
            return {"footprint": scale_footprint(recorder.footprint(src, start, to, ms, coarse), k),
                    "big": scale_px(recorder.big_trades(src, a, to, thr), k) if to > a else [],
                    "liquidations": scale_rows(recorder.liquidations(src, a, to), k) if to > a else [],
                    "heatmap": recorder.heatmap(inst, a, to, HEAT_COLS) if to > a else []}
        return await asyncio.to_thread(read)

    def _oi_until(self, ts: int) -> list[list]:
        return self.oi[:bisect_right([r[0] + self.oi_lag for r in self.oi], ts)]

    def _slow(self) -> dict:
        """Open interest e contesto 4h nuovi rispetto all'ultimo invio."""
        out = {}
        oi = self._oi_until(self.now)
        if len(oi) > self.oi_sent:
            out["oi"] = oi[self.oi_sent:]
            self.oi_sent = len(oi)
        segs = [s for s in self.segs if s[0] <= self.now]
        if len(segs) != self.segs_sent:
            out["ctx4h"] = segs
            self.segs_sent = len(segs)
        return out

    async def _load_extra(self, session: int):
        """Contesto 4h, open interest e funding di tutto il periodo: arrivano dopo, senza ritardare l'avvio. Si tengono
        da parte e si mostrano solo man mano che il tempo simulato li raggiunge."""
        inst, now, end = self.inst, self.now, self.end
        src = market.of_source(inst) or inst

        async def h4():
            n = min(6000, (end - now) // H4 + 900)
            cs = await rest.candles_range(self.h4_key(inst), "4H", n, end=end)
            rows = [r for r, c in zip(rows_of(cs), cs) if c["confirm"]]
            self.segs = ctx4.segments(rows, ctx4.states(rows))

        async def oi():
            age = end - now
            per, back, lim = (("5m", 2 * DAY, 4.9 * DAY) if age < 4.5 * DAY else ("1H", 25 * DAY, 60 * DAY)
                              if age < 58 * DAY else ("1D", 365 * DAY, 1e15))
            start, at, got = max(now - back, end - lim), end, {}
            for _ in range(25):
                page = await rest.open_interest_history(src, per, 100, end=int(at))
                got.update({r[0]: r for r in page})
                if not page or page[0][0] <= start:
                    break
                at = page[0][0]
            # il punto si mostra quando il suo periodo è finito: prima non era ancora un dato noto
            self.oi_lag = BAR_MS[per]
            self.oi = [got[t] for t in sorted(got)]

        async def funding():
            self.funding = await rest.funding_history(inst, now, end)

        for name, fn in (("contesto 4h", h4), ("open interest", oi), ("funding", funding)):
            try:
                await fn()
            except Exception as e:
                log.info("replay, %s di %s non disponibile: %s", name, inst, e)
            if self.session != session:
                return
            hub.push("replay_extra", {"inst": inst, "session": session, **self._slow()})

    async def chart(self) -> dict:
        """Il grafico all'istante simulato, con gli stessi dati di quello in diretta."""
        if not self.inst:
            raise ValueError("Nessun replay attivo")
        inst, bar, session, ms = self.inst, self.bar, self.session, self.bar_ms
        cs, forming, now = list(self.hist), dict(self.forming) if self.forming else None, max(self.now, self.clock)
        src, k = market.of_source(inst) or inst, self.ratio
        coarse, thr = self.coarse, self.big_thr
        marks = list(self.markers)
        start = cs[0]["ts"] if cs else forming["ts"] if forming else now
        rows = rows_of(cs)
        oi = self._oi_until(now)
        segs = [s for s in self.segs if s[0] <= now]

        def read():
            return {"footprint": scale_footprint(recorder.footprint(src, start, now, ms, coarse), k),
                    "big": scale_px(keep_largest(recorder.big_trades(src, start, now, thr), BIG_HIST_MAX), k),
                    "liquidations": scale_rows(recorder.liquidations(src, start, now), k),
                    "heatmap": recorder.heatmap(inst, max(start, now - 6 * 3_600_000), now),
                    "coverage": recorder.coverage(src)}
        return {"inst": inst, "bar": bar, "session": session, "now": now, "candles": cs + ([forming] if forming else []),
                "ema": ema_series([r[4] for r in rows]), "vwap": vwap_series(rows), "markers": marks,
                "instrument": market.spec(inst), "ticker": {"last": self.px, "bid": self.px, "ask": self.px, "ts": now},
                "of_source": src if src != inst else None, "of_ratio": k, "trades": [], "tracked": [],
                "oi_history": oi, "ctx4h": segs, "big_threshold": thr,
                "big_auto": bool(config["orderflow"].get("big_trade_auto", True)), **await asyncio.to_thread(read)}


replay = Replay()
