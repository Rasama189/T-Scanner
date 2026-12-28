"""Spread reali degli X-Perp (gli strumenti che Leo può operare): fotografie ripetute, poi la mediana per strumento."""
from __future__ import annotations

import sqlite3
import statistics
import time
from pathlib import Path

import httpx

from ml.dati.catalog import API


def _open(db: Path) -> sqlite3.Connection:
    db.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(db))
    c.execute("""CREATE TABLE IF NOT EXISTS spread (ts INTEGER NOT NULL, inst TEXT NOT NULL, bid REAL NOT NULL,
                 ask REAL NOT NULL, last REAL, usd24h REAL)""")
    return c


def sample(client: httpx.Client, db: Path) -> int:
    r = client.get(f"{API}/market/tickers", params={"instType": "FUTURES"})
    r.raise_for_status()
    now, rows = int(time.time() * 1000), []
    for t in r.json().get("data", []):
        if "_XPERP" not in t["instId"]:
            continue
        bid, ask, last = (float(t.get(k) or 0) for k in ("bidPx", "askPx", "last"))
        if 0 < bid < ask:
            rows.append((now, t["instId"], bid, ask, last, float(t.get("volCcy24h") or 0) * last))
    c = _open(db)
    with c:
        c.executemany("INSERT INTO spread VALUES(?,?,?,?,?,?)", rows)
    c.close()
    return len(rows)


def medians(db: Path) -> dict[str, dict]:
    c = _open(db)
    by: dict[str, list] = {}
    for inst, bid, ask, usd in c.execute("SELECT inst, bid, ask, usd24h FROM spread"):
        by.setdefault(inst, []).append((200 * (ask - bid) / (ask + bid), usd))
    c.close()
    return {k: {"spread_pct": statistics.median(x[0] for x in v), "usd24h": statistics.median(x[1] for x in v), "n": len(v)}
            for k, v in sorted(by.items())}
