"""Diario e metriche del conto OKX reale, separati dal paper.

Le operazioni chiuse si leggono da OKX (storico delle posizioni, sola lettura: comprende anche i trade fatti
direttamente su OKX) e si salvano nel diario con account='okx_real'. Il P&L è quello realizzato da OKX, al netto di
commissioni e funding. Le istantanee dell'equity si salvano al massimo ogni 5 minuti.
"""
from __future__ import annotations

import asyncio
import logging
import time

from backend.live.okx_map import to_base
from backend.storage.db import db

log = logging.getLogger("okx.journal")

ACCOUNT = "okx_real"
SNAP_MS = 300_000
SYNC_EVERY_S = 30  # una lettura dello storico al massimo ogni 30 s (all'apertura del diario o delle metriche)
SIGNAL_WINDOW_MS = 2 * 3_600_000  # un segnale nelle 2 ore prima dell'apertura collega il trade alla sua strategia
REASONS = {"1": "chiusura parziale", "2": "chiusura", "3": "liquidazione", "4": "liquidazione parziale", "5": "ADL"}

_last_sync = 0.0
_lock = asyncio.Lock()
_last_snap = 0


def _f(v, d=0.0) -> float:
    try:
        return float(v) if v not in (None, "") else d
    except (TypeError, ValueError):
        return d


def _signal_for(inst: str, side: str, open_ts: int) -> int | None:
    r = db.q("""SELECT id FROM signals WHERE inst=? AND side=? AND confirmed=1
                AND COALESCE(close_ts, ts) BETWEEN ? AND ? ORDER BY COALESCE(close_ts, ts) DESC LIMIT 1""",
             (inst, side, open_ts - SIGNAL_WINDOW_MS, open_ts + 60_000))
    return r[0]["id"] if r else None


def row_from_history(h: dict, inst_spec: dict | None) -> dict:
    """Una riga dello storico posizioni di OKX → riga del diario (stesse convenzioni del paper: commissioni e
    funding positivi quando sono costi, P&L netto)."""
    side = h.get("direction") if h.get("direction") in ("long", "short") else (
        "short" if h.get("posSide") == "short" else "long")
    sz = _f(h.get("closeTotalPos"))
    qty = abs(to_base(sz, inst_spec)) if inst_spec else None
    open_ts, close_ts = int(_f(h.get("cTime"))), int(_f(h.get("uTime")))
    return {
        # una riga per posizione: con una chiusura parziale OKX aggiorna la stessa voce (P&L cumulato)
        "ext_id": f'{h.get("instId")}:{h.get("posId") or ""}:{open_ts}',
        "inst": h.get("instId"), "side": side,
        "entry_px": _f(h.get("openAvgPx")), "exit_px": _f(h.get("closeAvgPx")), "qty": qty,
        "open_ts": open_ts, "close_ts": close_ts,
        "fees": -_f(h.get("fee")), "funding": -_f(h.get("fundingFee")),
        "pnl": _f(h.get("realizedPnl"), _f(h.get("pnl"))),
        "reason": REASONS.get(str(h.get("type")), "chiusura"),
    }


async def sync(acc, force: bool = False) -> int:
    """Legge da OKX le posizioni chiuse non ancora nel diario. Restituisce quante ne ha aggiunte."""
    global _last_sync
    if acc.rest is None:
        return 0
    if not force and time.time() - _last_sync < SYNC_EVERY_S:
        return 0
    async with _lock:
        _last_sync = time.time()
        last = db.q("SELECT MAX(close_ts) m FROM journal WHERE account=?", (ACCOUNT,))[0]["m"] or 0
        rows, after = [], None
        for _ in range(30):  # 100 per pagina; OKX tiene gli ultimi 3 mesi
            params = {"limit": "100"}
            if after:
                params["after"] = str(after)
            try:
                page = await acc._call("GET", "/api/v5/account/positions-history", params=params)
            except ValueError as e:
                log.warning("storico posizioni OKX: %s", e)
                break
            if not page:
                break
            rows += page
            oldest = min(int(_f(h.get("uTime"))) for h in page)
            if oldest <= last or len(page) < 100:
                break
            after = oldest
        added = 0
        for h in sorted(rows, key=lambda h: int(_f(h.get("uTime")))):
            try:
                spec = acc.inst(h["instId"])
            except ValueError:
                spec = None
            r = row_from_history(h, spec)
            old = db.q("SELECT id, close_ts FROM journal WHERE ext_id=?", (r["ext_id"],))
            if old:
                if r["close_ts"] > (old[0]["close_ts"] or 0):  # posizione chiusa a rate: vale l'ultimo stato
                    db.x("""UPDATE journal SET exit_px=?, qty=?, close_ts=?, fees=?, funding=?, pnl=?, reason=?
                            WHERE id=?""", (r["exit_px"], r["qty"], r["close_ts"], r["fees"], r["funding"], r["pnl"],
                                            r["reason"], old[0]["id"]))
                    added += 1
                continue
            db.x("""INSERT INTO journal(account,inst,side,entry_px,exit_px,qty,open_ts,close_ts,fees,funding,pnl,signal_id,
                    reason,ext_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (ACCOUNT, r["inst"], r["side"], r["entry_px"], r["exit_px"], r["qty"], r["open_ts"], r["close_ts"],
                  r["fees"], r["funding"], r["pnl"], _signal_for(r["inst"], r["side"], r["open_ts"]), r["reason"],
                  r["ext_id"]))
            added += 1
        log.info("storico posizioni OKX: %d righe lette, %d nuove o aggiornate nel diario reale", len(rows), added)
        return added


def snap(acc):
    """Istantanea dell'equity reale per la curva e il drawdown (una ogni 5 minuti)."""
    global _last_snap
    eq = acc.totals.get("equity") or 0
    if acc.rest is None or not eq:
        return
    ts = int(time.time() * 1000) // SNAP_MS * SNAP_MS
    if ts == _last_snap:
        return
    _last_snap = ts
    db.x("INSERT OR REPLACE INTO equity_hist(account,ts,balance,equity) VALUES(?,?,?,?)",
         (ACCOUNT, ts, acc.totals.get("balance") or eq, eq))


def journal(limit: int = 1000) -> dict:
    from backend.paper.account import stats
    rows = db.q("SELECT * FROM journal WHERE account=? ORDER BY close_ts DESC LIMIT ?", (ACCOUNT, limit))
    return {"trades": rows, "stats": stats(rows, _initial(rows)) if rows else None}


def _initial(rows: list[dict], now: dict | None = None) -> float:
    """Capitale di partenza implicito: saldo di oggi meno il P&L realizzato nel diario (senza contare versamenti e
    prelievi, che OKX non distingue qui); senza conto collegato, la prima istantanea salvata."""
    net = sum(_f(r["pnl"]) for r in rows)
    if now and now.get("balance"):
        return float(now["balance"]) - net
    first = db.q("SELECT balance FROM equity_hist WHERE account=? ORDER BY ts LIMIT 1", (ACCOUNT,))
    return float(first[0]["balance"]) if first else 0.0


def metrics(acc) -> dict:
    from backend.paper.metrics import account_metrics
    rows = db.q("SELECT * FROM journal WHERE account=? ORDER BY close_ts", (ACCOUNT,))
    now = acc.snapshot() if acc.rest is not None else None
    if not rows and not now:
        raise ValueError("Conto OKX non collegato e nessuna operazione reale nel diario")
    snaps = db.q("SELECT ts, balance, equity FROM equity_hist WHERE account=? ORDER BY ts", (ACCOUNT,))
    ids = sorted({r["signal_id"] for r in rows if r["signal_id"]})
    prof = {}
    if ids:
        q = ",".join("?" * len(ids))
        prof = {r["id"]: r["profile"] or "ema_vwap_3m"
                for r in db.q(f"SELECT id, profile FROM signals WHERE id IN ({q})", tuple(ids))}
    init = _initial(rows, now)
    out = account_metrics(rows, init, snaps, now, prof)
    out.update({"account": ACCOUNT, "reset_ts": None, "real": True})
    return out
