"""Registrazione dell'order flow dello strumento aperto nel grafico: trade singoli e istantanee del book.

- Trade: salvati tutti su SQLite (ts, prezzo, quantità in valuta base, lato aggressore).
- Book: ogni 5 secondi un'istantanea raggruppata in fasce di prezzo, per la heatmap storica.
- Verso il browser: trade raggruppati ogni 250 ms, book ogni 500 ms.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import time

from backend.hub import hub
from backend.okx.market import market
from backend.storage.db import db

BOOK_SNAPSHOT_MS = 5000
FULL_BOOK_EVERY = 3.0  # secondi tra due letture del book completo (REST) per la heatmap
HEAT_NEAR = 0.012  # fasce fini fino a ±1,2% dal prezzo medio
HEAT_DEPTH = 0.10  # la heatmap arriva a ±10%, con fasce larghe HEAT_FAR_MULT volte oltre HEAT_NEAR
HEAT_FAR_MULT = 5
CANDLE_MS = 180_000
WEEK_MS = 7 * 86_400_000
WEEK_OFFSET_MS = 4 * 86_400_000  # le candele settimanali OKX (1Wutc) partono il lunedì, l'epoca Unix è un giovedì
MIN_MS = 60_000
ORDER_MIN_USD = 50.0  # ordini più piccoli non servono né ai big trades né alla soglia automatica (minimo 250 USDT)
log = logging.getLogger("orderflow")
AGG_KEY = "of_agg"  # kv: {"t0": inizio dell'aggregazione dal vivo, "done": storico precedente già aggregato}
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


def fp_step(px: float, tick: float) -> float:
    """Fascia di prezzo degli aggregati del footprint: circa lo 0,001% del prezzo (BTC 0,5), multiplo del tick.
    Il grafico raggruppa comunque i livelli in righe di almeno 14 pixel, molto più larghe."""
    raw = px * 1e-5
    if raw <= tick:
        return tick
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if step >= raw:
            break
    return max(tick, round(step / tick) * tick)


def bucket(px: float, step: float) -> float:
    return round(math.floor(px / step + 1e-9) * step, 10)


def merge_books(ws: dict, full: dict | None) -> dict:
    """Book del canale in diretta (preciso vicino al prezzo, ~400 livelli) completato con il book completo letto via
    REST (fino a 5000 livelli, aggiornato ogni pochi secondi) oltre i livelli che il canale copre."""
    if not full or not ws["bids"] or not ws["asks"]:
        return ws
    lo, hi = min(ws["bids"]), max(ws["asks"])
    bids = {p: s for p, s in full["bids"].items() if p < lo}
    bids.update(ws["bids"])
    asks = {p: s for p, s in full["asks"].items() if p > hi}
    asks.update(ws["asks"])
    return {"bids": bids, "asks": asks, "ts": ws["ts"]}


def bin_book_wide(bk: dict, step: float, near_pct: float = HEAT_NEAR, depth_pct: float = HEAT_DEPTH,
                  far_mult: int = HEAT_FAR_MULT) -> dict:
    """Come bin_book fino a ±near_pct (fasce di step), poi fino a ±depth_pct in fasce di step × far_mult
    ("fb"/"fa", fascia "fs"): così la heatmap copre ±10% senza riempire il database."""
    out = bin_book(bk, step, near_pct)
    if not bk["bids"] or not bk["asks"]:
        return out
    fs = step * far_mult
    mid = (max(bk["bids"]) + min(bk["asks"])) / 2
    n_lo, n_hi = mid * (1 - near_pct), mid * (1 + near_pct)
    lo, hi = mid * (1 - depth_pct), mid * (1 + depth_pct)
    for key, levels, fn, inside in (("fb", bk["bids"], math.floor, lambda p: lo <= p < n_lo),
                                    ("fa", bk["asks"], math.ceil, lambda p: n_hi < p <= hi)):
        acc: dict[float, float] = {}
        for px, sz in levels.items():
            if inside(px):
                b = round(fn(px / fs) * fs, 10)
                acc[b] = acc.get(b, 0.0) + sz
        out[key] = sorted(([p, round(s, 6)] for p, s in acc.items()), key=lambda x: x[0], reverse=key == "fb")
    out["fs"] = fs
    return out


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


BIG_HIST_MAX = 3000  # big trade storici mandati al grafico, al massimo


def keep_largest(rows: list[dict], n: int) -> list[dict]:
    """Le n esecuzioni più grandi per valore, rimesse in ordine di tempo (tutte se sono già meno di n)."""
    if len(rows) <= n:
        return rows
    return sorted(sorted(rows, key=lambda r: r["usd"], reverse=True)[:n], key=lambda r: r["ts"])



def scale_rows(rows: list, k: float) -> list:
    """Righe [ts, px, ...] con il prezzo moltiplicato per k (order flow preso da un altro strumento)."""
    if k == 1.0:
        return rows
    return [[r[0], r[1] * k, *r[2:]] for r in rows]


def scale_px(items: list[dict], k: float, key: str = "px") -> list[dict]:
    if k == 1.0:
        return items
    return [{**d, key: d[key] * k} for d in items]


def scale_footprint(fp: list[dict], k: float) -> list[dict]:
    if k == 1.0:
        return fp
    return [{"t": c["t"], "levels": [[lv[0] * k, *lv[1:]] for lv in c["levels"]]} for c in fp]

class Recorder:
    def __init__(self):
        self.buf: list[tuple] = []
        self.push_trades: list[list] = []
        self.last_book_push = 0.0
        self.last_snapshot = 0
        self.full: dict[str, dict] = {}  # inst -> book completo (REST) della coppia aperta, per la heatmap
        self.step: dict[str, float] = {}
        self.fstep: dict[str, float] = {}
        agg = db.get(AGG_KEY)
        if not agg:
            agg = {"t0": int(time.time() * 1000), "done": False}
            db.set(AGG_KEY, agg)
        self.agg_t0: int = agg["t0"]
        self.agg_done: bool = bool(agg["done"])
        market.listeners_trades.append(self._on_trades)
        market.listeners_book.append(self._on_book)
        market.listeners_liq.append(self._on_liq)

    def _on_liq(self, inst: str, rows: list):
        db.many("INSERT OR IGNORE INTO liquidations(inst,ts,px,sz,pos_side) VALUES(?,?,?,?,?)",
                [(inst, r[0], r[1], r[2], r[3]) for r in rows])
        if inst == market.of_focus and market.focus:
            k = market.of_ratio(market.focus)
            hub.push("liquidations", {"inst": market.focus, "rows": scale_rows(rows, k)})

    @staticmethod
    def liquidations(inst: str, start: int, end: int | None = None) -> list[list]:
        rows = db.conn.execute("SELECT ts, px, sz, pos_side FROM liquidations WHERE inst=? AND ts>=? AND ts<? ORDER BY ts",
                               (inst, start, end if end is not None else 1 << 62)).fetchall()
        return [list(r) for r in rows]

    def _on_trades(self, inst: str, trades: list):
        self.buf.extend((inst, t[0], t[1], t[2], t[3]) for t in trades)
        if inst == market.of_focus:
            self.push_trades.extend(trades)

    def _on_book(self, inst: str, bk: dict):
        if inst != market.focus:
            return
        now = time.monotonic()
        tick = (market.spec(inst) or {}).get("tickSz", 0.0001)
        if inst not in self.step and bk["bids"] and bk["asks"]:
            self.step[inst] = nice_step((max(bk["bids"]) + min(bk["asks"])) / 2, tick)
        step = self.step.get(inst, tick)
        push = now - self.last_book_push >= 0.5
        snap = bk["ts"] - self.last_snapshot >= BOOK_SNAPSHOT_MS
        if not (push or snap):
            return
        fb = self.full.get(inst)
        wide = merge_books(bk, fb if fb and bk["ts"] - fb["ts"] < 30_000 else None)
        binned = bin_book_wide(wide, step)
        if push:
            self.last_book_push = now
            bids = sorted(bk["bids"].items(), key=lambda x: -x[0])[:40]
            asks = sorted(bk["asks"].items(), key=lambda x: x[0])[:40]
            hub.push("of_book", {"inst": inst, "ts": bk["ts"], "step": step, "bids": bids, "asks": asks,
                                 "heat": binned})
        if snap:
            self.last_snapshot = bk["ts"]
            db.x("INSERT INTO of_book(inst,ts,step,data) VALUES(?,?,?,?)",
                 (inst, bk["ts"], step, json.dumps(binned, separators=(",", ":"))))

    async def full_book_loop(self):
        """Legge il book completo della coppia aperta ogni pochi secondi: la heatmap copre così fino a ±10% dal prezzo
        (entro i 5000 livelli per lato di OKX), non solo i pochi dollari del canale in diretta."""
        from backend.okx.rest import rest
        while True:
            await asyncio.sleep(FULL_BOOK_EVERY)
            inst = market.focus
            if not inst:
                continue
            try:
                ct = (market.spec(inst) or {}).get("ctVal", 1.0)
                bids, asks = await rest.books_full(inst)
                self.full = {inst: {"bids": {p: s * ct for p, s in bids if s > 0},
                                    "asks": {p: s * ct for p, s in asks if s > 0}, "ts": int(time.time() * 1000)}}
            except Exception as e:
                log.debug("book completo %s: %s", inst, e)

    async def run(self):
        while True:
            await asyncio.sleep(0.25)
            if self.push_trades and market.focus:
                hub.push("of_trades", {"inst": market.focus, "trades": scale_rows(self.push_trades, market.of_ratio(market.focus)),
                                       "source": market.of_focus})
                self.push_trades = []
            if len(self.buf) and (len(self.buf) > 500 or int(time.time() * 4) % 4 == 0):
                rows, self.buf = self.buf, []
                await asyncio.to_thread(self._write, rows)

    def _fstep(self, inst: str, px: float) -> float:
        st = self.fstep.get(inst)
        if st is None:
            tick = float((market.spec(inst) or {}).get("tickSz", 0) or 0) or px * 1e-6
            st = self.fstep[inst] = fp_step(px, tick)
        return st

    def _write(self, rows: list[tuple]):
        """Salva i trade e aggiorna gli aggregati nella stessa transazione."""
        fp: dict[tuple, list[float]] = {}
        orders: dict[tuple, list[float]] = {}
        mins: dict[tuple, list[int]] = {}
        for inst, ts, px, sz, side in rows:
            if ts < self.agg_t0:  # prima dell'avvio dell'aggregazione: ci pensa il recupero dello storico
                continue
            t = ts - ts % MIN_MS
            k = (inst, t, bucket(px, self._fstep(inst, px)))
            a = fp.get(k)
            if a is None:
                a = fp[k] = [0.0, 0.0]
            a[0 if side > 0 else 1] += sz
            o = orders.get((inst, ts, side))
            if o is None:
                o = orders[(inst, ts, side)] = [0.0, 0.0]
                m = mins.setdefault((inst, t), [0, 0])
                m[1] += 1
            o[0] += px * sz
            o[1] += sz
            mins.setdefault((inst, t), [0, 0])[0] += 1
        with db.lock:
            db.conn.execute("BEGIN")
            try:
                db.conn.executemany("INSERT INTO of_trades(inst,ts,px,sz,side) VALUES(?,?,?,?,?)", rows)
                db.conn.executemany(
                    "INSERT INTO of_fp1m(inst,t,px,b,s) VALUES(?,?,?,?,?) "
                    "ON CONFLICT(inst,t,px) DO UPDATE SET b=b+excluded.b, s=s+excluded.s",
                    [(k[0], k[1], k[2], v[0], v[1]) for k, v in fp.items()])
                db.conn.executemany(
                    "INSERT INTO of_orders(inst,ts,side,usd,sz) VALUES(?,?,?,?,?) "
                    "ON CONFLICT(inst,ts,side) DO UPDATE SET usd=usd+excluded.usd, sz=sz+excluded.sz",
                    [(k[0], k[1], k[2], v[0], v[1]) for k, v in orders.items() if v[0] >= ORDER_MIN_USD])
                db.conn.executemany(
                    "INSERT INTO of_min(inst,t,trades,orders) VALUES(?,?,?,?) "
                    "ON CONFLICT(inst,t) DO UPDATE SET trades=trades+excluded.trades, orders=orders+excluded.orders",
                    [(k[0], k[1], v[0], v[1]) for k, v in mins.items()])
                db.conn.execute("COMMIT")
            except Exception:
                db.conn.execute("ROLLBACK")
                raise

    async def backfill(self):
        """Una volta sola: aggrega i trade registrati prima dell'avvio dell'aggregazione dal vivo, a blocchi di 3 ore.
        Ogni blocco è una transazione breve che salva anche fin dove è arrivato: se il programma si chiude a metà,
        al riavvio riprende da lì senza contare due volte."""
        try:
            if self.agg_done:
                return
            await asyncio.sleep(15)  # i trade con ts appena prima di t0 arrivano entro pochi secondi
            for _ in range(120):
                if market.instruments:
                    break
                await asyncio.sleep(1)
            agg = db.get(AGG_KEY) or {}
            t0 = self.agg_t0
            cur = agg.get("until")
            if cur is None:
                first = db.conn.execute("SELECT MIN(ts) FROM of_trades").fetchone()[0]
                cur = (first // MIN_MS) * MIN_MS if first is not None else t0
            chunk = 3 * 3_600_000
            t_start = time.monotonic()
            while cur < t0:
                end = min(t0, cur + chunk)
                await asyncio.to_thread(self._backfill_chunk, cur, end, t0)
                cur = end
            self.agg_done = True
            db.set(AGG_KEY, {"t0": t0, "done": True, "until": t0})
            log.info("aggregati order flow pronti (storico recuperato in %.0f s)", time.monotonic() - t_start)
        except Exception:
            log.exception("aggregati order flow: recupero dello storico fallito (il grafico usa i trade singoli)")

    def _backfill_chunk(self, a: int, b: int, t0: int):
        insts = [r[0] for r in db.conn.execute(
            "SELECT DISTINCT inst FROM of_trades WHERE ts>=? AND ts<?", (a, b)).fetchall()]
        steps = {}
        for inst in insts:
            px0 = db.conn.execute("SELECT px FROM of_trades WHERE inst=? AND ts>=? LIMIT 1", (inst, a)).fetchone()
            if px0:
                steps[inst] = self._fstep(inst, px0[0])
        with db.lock:
            db.conn.execute("BEGIN")
            try:
                for inst, st in steps.items():
                    db.conn.execute(
                        f"""INSERT INTO of_fp1m(inst,t,px,b,s)
                            SELECT inst, ts - ts % {MIN_MS} AS t, ROUND(CAST(px / ? + 1e-9 AS INTEGER) * ?, 10) AS p,
                                   SUM(CASE WHEN side > 0 THEN sz ELSE 0 END), SUM(CASE WHEN side > 0 THEN 0 ELSE sz END)
                            FROM of_trades WHERE inst=? AND ts>=? AND ts<? GROUP BY t, p
                            ON CONFLICT(inst,t,px) DO UPDATE SET b=b+excluded.b, s=s+excluded.s""",
                        (st, st, inst, a, b))
                    db.conn.execute(
                        """INSERT INTO of_orders(inst,ts,side,usd,sz)
                           SELECT inst, ts, side, SUM(px*sz) AS usd, SUM(sz) FROM of_trades
                           WHERE inst=? AND ts>=? AND ts<? GROUP BY ts, side HAVING usd >= ?
                           ON CONFLICT(inst,ts,side) DO UPDATE SET usd=usd+excluded.usd, sz=sz+excluded.sz""",
                        (inst, a, b, ORDER_MIN_USD))
                    db.conn.execute(
                        f"""INSERT INTO of_min(inst,t,trades,orders)
                            SELECT inst, ts - ts % {MIN_MS} AS t, COUNT(*), COUNT(DISTINCT ts * 2 + (side > 0))
                            FROM of_trades WHERE inst=? AND ts>=? AND ts<? GROUP BY t
                            ON CONFLICT(inst,t) DO UPDATE SET trades=trades+excluded.trades, orders=orders+excluded.orders""",
                        (inst, a, b))
                db.conn.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                                (AGG_KEY, json.dumps({"t0": t0, "done": False, "until": b})))
                db.conn.execute("COMMIT")
            except Exception:
                db.conn.execute("ROLLBACK")
                raise

    # ---------- storico ----------
    def footprint(self, inst: str, start: int, end: int, bar_ms: int = CANDLE_MS, px_step: float = 0.0) -> list[dict]:
        """Footprint per candela del timeframe (3m di default) dagli aggregati per minuto. Le candele OKX iniziano a
        multipli esatti della loro durata (UTC; la settimanale dal lunedì), quindi ogni minuto cade in una sola candela.
        px_step > 0 raggruppa i prezzi in fasce più larghe (candele lunghe: servono delta e profili, non le celle)."""
        bar_ms = int(bar_ms)
        off = WEEK_OFFSET_MS if bar_ms == WEEK_MS else 0
        if not self.agg_done:
            return self._footprint_raw(inst, start, end, bar_ms)
        pxe = f"CAST(px / {px_step!r} AS INTEGER) * {px_step!r}" if px_step > 0 else "px"
        rows = db.conn.execute(
            f"""SELECT (t - {off}) - (t - {off}) % {bar_ms} + {off} AS c, {pxe} AS p, SUM(b), SUM(s) FROM of_fp1m
                WHERE inst=? AND t>=? AND t<? GROUP BY c, p ORDER BY c, p""",
            (inst, start - start % MIN_MS, end)).fetchall()
        out: list[dict] = []
        for c, px, b, sl in rows:
            if not out or out[-1]["t"] != c:
                out.append({"t": c, "levels": []})
            out[-1]["levels"].append([px, round(b, 8), round(sl, 8)])
        return out

    @staticmethod
    def _footprint_raw(inst: str, start: int, end: int, bar_ms: int) -> list[dict]:
        """Come footprint, ma dai singoli trade (finché gli aggregati non sono pronti)."""
        rows = db.conn.execute(
            f"""SELECT (ts - {WEEK_OFFSET_MS if bar_ms == WEEK_MS else 0}) - (ts - {WEEK_OFFSET_MS if bar_ms == WEEK_MS else 0}) % {bar_ms}
                       + {WEEK_OFFSET_MS if bar_ms == WEEK_MS else 0} AS t, px, SUM(CASE WHEN side > 0 THEN sz ELSE 0 END),
                       SUM(CASE WHEN side > 0 THEN 0 ELSE sz END)
                FROM of_trades WHERE inst=? AND ts>=? AND ts<? GROUP BY t, px ORDER BY t, px""", (inst, start, end)
        ).fetchall()
        out: list[dict] = []
        for t, px, b, sl in rows:
            if not out or out[-1]["t"] != t:
                out.append({"t": t, "levels": []})
            out[-1]["levels"].append([px, round(b, 8), round(sl, 8)])
        return out

    def auto_big_threshold(self, inst: str, vol24h: float | None, now: int) -> float:
        """Soglia big trade per la coppia: l’1% più grande delle esecuzioni delle ultime 3 ore.
        Con pochi dati: stima dal volume delle 24 ore. Arrotondata a 1, 2 o 5 × 10^n, minimo 250 USDT."""
        if self.agg_done:
            since = now - 3 * 3_600_000
            n = db.conn.execute("SELECT COALESCE(SUM(orders),0) FROM of_min WHERE inst=? AND t>=?",
                                (inst, since - since % MIN_MS)).fetchone()[0]
            k = min(1999, max(0, int(n * 0.01)))
            rows = db.conn.execute("SELECT usd FROM of_orders WHERE inst=? AND ts>=? ORDER BY usd DESC LIMIT ?",
                                   (inst, since, k + 1)).fetchall()
            raw = rows[-1][0] if n >= 300 and len(rows) == k + 1 else (vol24h or 0) * 1e-5
            return self._round_thr(raw)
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
        return self._round_thr(raw)

    @staticmethod
    def _round_thr(raw: float) -> float:
        raw = max(250.0, raw)
        mag = 10 ** math.floor(math.log10(raw))
        for m in (1, 2, 5, 10):
            if m * mag >= raw * 0.85:
                return float(m * mag)
        return float(raw)

    def big_trades(self, inst: str, start: int, end: int, min_usd: float) -> list[dict]:
        """Esecuzioni aggregate (stesso millisecondo e stesso lato = un ordine a mercato) sopra una soglia, da tutto il registrato."""
        if self.agg_done and min_usd >= ORDER_MIN_USD:
            # tratti lunghi: conviene partire dagli ordini grandi; tratti corti (una candela del replay): dalla chiave (inst, ts)
            idx = "INDEXED BY ix_ord_usd" if end - start > 6 * 3_600_000 else "NOT INDEXED"
            rows = db.conn.execute(
                f"""SELECT ts, side, usd, sz, usd / sz FROM of_orders {idx}
                   WHERE inst=? AND usd>=? AND ts>=? AND ts<? ORDER BY ts""", (inst, min_usd, start, end)).fetchall()
            return [{"ts": r[0], "side": r[1], "usd": r[2], "sz": r[3], "px": r[4]} for r in rows]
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
    def heatmap(inst: str, start: int, end: int, max_cols: int = 1000) -> list[dict]:
        rows = db.conn.execute("SELECT ts,step,data FROM of_book WHERE inst=? AND ts>=? AND ts<? ORDER BY ts",
                               (inst, start, end)).fetchall()
        if len(rows) > max_cols:
            k = math.ceil(len(rows) / max_cols)
            rows = rows[::k]
        return [{"ts": ts, "step": step, **json.loads(data)} for ts, step, data in rows]

    def coverage(self, inst: str) -> dict:
        """Periodo registrato (esatto) e numero di trade (in cache per un minuto: contarli costa secondi su BTC)."""
        # MIN e MAX in due query: insieme SQLite non usa l'indice e scorre tutti i trade della coppia
        lo = db.conn.execute("SELECT MIN(ts) FROM of_trades WHERE inst=?", (inst,)).fetchone()[0]
        hi = db.conn.execute("SELECT MAX(ts) FROM of_trades WHERE inst=?", (inst,)).fetchone()[0]
        r = (lo, hi)
        now = time.monotonic()
        hit = _COUNT_CACHE.get(inst)
        if not hit or now - hit[0] > 60:
            n = (db.conn.execute("SELECT COALESCE(SUM(trades),0) FROM of_min WHERE inst=?", (inst,)).fetchone()[0]
                 if self.agg_done else
                 db.conn.execute("SELECT COUNT(*) FROM of_trades WHERE inst=?", (inst,)).fetchone()[0])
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
