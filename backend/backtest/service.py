"""Backtest dalla dashboard: scarica (e tiene in cache) le candele storiche OKX, esegue il motore, invia l'avanzamento.

Le candele da 15m, 30m, 1H e 4H si ottengono aggregando quelle da 3m (allineate a UTC): una sola cache serve
quasi tutti i timeframe. Il 5m non è multiplo del 3m e viene scaricato a parte.
"""
from __future__ import annotations

import asyncio
import logging
import time

from backend.backtest import strategies as lib
from backend.backtest.engine import BAR_MS, Params, aggregate, run_instrument, summarize
from backend.config import config
from backend.hub import hub
from backend.okx.market import market
from backend.okx.rest import rest
from backend.storage.db import db

log = logging.getLogger("backtest")
DAY = 86_400_000
MAX_INSTS = 25
MAX_DAYS = 180
SOURCE = {"3m": "3m", "5m": "5m", "15m": "3m", "30m": "3m", "1H": "3m", "4H": "3m"}


def now_ms() -> int:
    return int(time.time() * 1000)


async def load_candles(inst: str, bar: str, start: int, end: int, progress=None) -> list[list[float]]:
    """Candele confermate [ts,o,h,l,c,vol] tra start ed end, scaricando solo quello che manca in cache."""
    bar_ms = BAR_MS[bar]
    have = db.q("SELECT MIN(ts) a, MAX(ts) b FROM bt_candles WHERE inst=? AND bar=?", (inst, bar))[0]
    floor_key = f"bt_floor:{inst}:{bar}"
    floor = db.get(floor_key)  # prima candela esistente su OKX (lo strumento è nato dopo)
    ranges = []
    if have["a"] is None:
        ranges.append((start, end, True))
    else:
        if start < have["a"] and not (floor is not None and floor >= have["a"]):
            ranges.append((start, have["a"] - bar_ms, True))
        if have["b"] + bar_ms < end:
            ranges.append((have["b"] + bar_ms, end, False))
    total = sum(e - s for s, e, _ in ranges) or 1
    got = 0
    chunk = 2000 * bar_ms  # circa 20 pagine di OKX: l'avanzamento si muove durante il download
    for s, e, older in ranges:
        cs = []
        hi = e
        while hi >= s:  # dal più recente al più vecchio, come pagina OKX
            lo = max(s, hi - chunk + bar_ms)
            part = await rest.candles_between(inst, bar, lo, hi)
            cs = part + cs
            got += hi - lo + bar_ms
            if progress:
                progress(min(1.0, got / total))
            if backtester.cancel:
                raise ValueError("Backtest annullato")
            if not part and older:
                break  # prima della quotazione: niente di più vecchio
            hi = lo - bar_ms
        cs = [c for c in sorted({c["ts"]: c for c in cs}.values(), key=lambda c: c["ts"]) if c["confirm"]]
        await asyncio.to_thread(db.many, "INSERT OR REPLACE INTO bt_candles(inst,bar,ts,o,h,l,c,vol) VALUES(?,?,?,?,?,?,?,?)",
                                [(inst, bar, c["ts"], c["o"], c["h"], c["l"], c["c"], c["vol"]) for c in cs])
        if older:
            first = cs[0]["ts"] if cs else have["a"]
            if first is not None and first > s + 2 * bar_ms:
                db.set(floor_key, first)
    rows = await asyncio.to_thread(db.q, "SELECT ts,o,h,l,c,vol FROM bt_candles WHERE inst=? AND bar=? AND ts>=? AND ts<? ORDER BY ts",
                                   (inst, bar, start, end))
    return [[r["ts"], r["o"], r["h"], r["l"], r["c"], r["vol"]] for r in rows]


class Backtester:
    def __init__(self):
        self.running = False
        self.cancel = False

    def universe(self, insts: list[str] | None, top: int) -> list[str]:
        if top:
            ranked = sorted(market.instruments, key=lambda i: market.vol24h.get(i) or 0, reverse=True)
            return ranked[:max(1, min(MAX_INSTS, int(top)))]
        out = []
        for i in insts or []:
            i = str(i).strip().upper()
            if i and i not in out:
                if market.instruments and i not in market.instruments:
                    raise ValueError(f"Strumento non disponibile: {i}")
                out.append(i)
        if not out:
            raise ValueError("Scegli almeno uno strumento")
        if len(out) > MAX_INSTS:
            raise ValueError(f"Al massimo {MAX_INSTS} strumenti per test")
        return out

    async def run(self, params: dict, insts: list[str] | None = None, top: int = 0, days: int = 30) -> dict:
        if self.running:
            raise ValueError("C'è già un backtest in corso")
        p = Params.from_dict({"fee_pct": config["paper"]["taker_fee"], **(params or {})})
        days = max(1, min(MAX_DAYS, int(days)))
        names = self.universe(insts, top)
        self.running, self.cancel = True, False
        t0 = time.monotonic()
        try:
            bar_ms = BAR_MS[p.bar]
            src = SOURCE[p.bar]
            end = (now_ms() // BAR_MS[src]) * BAR_MS[src]  # candela in formazione esclusa
            start = (end // DAY - days) * DAY  # inizio a mezzanotte UTC: VWAP di sessione completo
            warm_bars = max(250, p.trend_len + 50, lib.warm_bars(p.entry, p.sp) if p.entry in lib.STRATEGIES else 0)
            load_from = (start - warm_bars * bar_ms) // DAY * DAY
            results = []
            for k, inst in enumerate(names):
                if self.cancel:
                    raise ValueError("Backtest annullato")
                hub.push("backtest_progress", {"done": k, "total": len(names), "inst": inst, "phase": "dati"})
                try:
                    def prog(frac, k=k, inst=inst, n=len(names)):
                        hub.push("backtest_progress", {"done": k, "total": n, "inst": inst, "phase": "dati", "frac": frac})
                    cs = await load_candles(inst, src, load_from, end, prog)
                except Exception as e:
                    log.warning("candele %s: %s", inst, e)
                    results.append({"inst": inst, "trades": [], "funnel": {"signals": 0, "in_position": 0, "taken": 0,
                                                                         "blocked": {}}, "error": str(e)})
                    continue
                if src != p.bar:
                    cs = aggregate(cs, bar_ms)
                    cs = [c for c in cs if c[0] + bar_ms <= end]  # solo candele aggregate complete
                run_from = start
                if p.entry in lib.STRATEGIES and (lib.STRATEGIES[p.entry].get("orderflow") or p.sp.get("delta_confirm")):
                    # order flow: solo dove lo scanner ha registrato i trade della coppia
                    from backend.scanner.profiles import with_orderflow
                    from backend.storage.orderflow import big_usd_for, recorder
                    cov = recorder.coverage(inst)["from"]
                    if not cov or cov >= end:
                        results.append({"inst": inst, "trades": [], "funnel": {"signals": 0, "in_position": 0,
                                        "taken": 0, "blocked": {}}, "error": "nessun order flow registrato"})
                        continue
                    run_from = max(start, (cov // bar_ms + 1) * bar_ms)
                    flow = await asyncio.to_thread(recorder.bar_flow, inst, run_from, end, bar_ms,
                                                   big_usd_for(market.vol24h.get(inst)))
                    ct = float((market.instruments.get(inst) or {}).get("ctVal") or 1.0)
                    cs = with_orderflow(cs, flow, ct)
                results.append(await asyncio.to_thread(run_instrument, inst, cs, p, run_from))
            hub.push("backtest_progress", {"done": len(names), "total": len(names), "inst": None, "phase": "calcolo"})
            out = await asyncio.to_thread(summarize, results, p)
            out.update({"insts": names, "days": days, "start": start, "end": end,
                        "errors": {r["inst"]: r["error"] for r in results if r.get("error")},
                        "seconds": round(time.monotonic() - t0, 1)})
            return out
        finally:
            self.running = False


backtester = Backtester()


@hub.command("backtest")
async def cmd_backtest(params: dict | None = None, insts: list[str] | None = None, top: int = 0, days: int = 30):
    return await backtester.run(params or {}, insts, top, days)


@hub.command("backtest_cancel")
async def cmd_backtest_cancel():
    backtester.cancel = True
    return {"ok": True}
