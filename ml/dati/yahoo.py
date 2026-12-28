"""Storico di azioni, ETF, indici e materie prime da Yahoo Finance: è il titolo sottostante, non lo strumento OKX.

Servizio non ufficiale, solo per uso personale: se smette di rispondere, le candele già salvate restano.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import polars as pl

from ml import settings
from ml.dati.names import yahoo_symbol

URL = "https://query1.finance.yahoo.com/v8/finance/chart/"
BAR_MS = {"1h": 3_600_000, "1d": 86_400_000}
RANGES = {"1h": ["730d", "1y", "6mo", "3mo", "1mo"], "1d": ["10y", "5y", "1y", "6mo", "3mo", "1mo"]}
COLS = ["ts", "o", "h", "l", "c", "vol"]


def path(base: str, bar: str, root: Path = settings.DATA) -> Path:
    return root / "yahoo" / bar / f"{base}.parquet"


def parse(js: dict, bar: str, now_ms: int) -> pl.DataFrame:
    """Candele chiuse con tutti i prezzi; quelle vuote di Yahoo si scartano, non si riempiono."""
    r = js["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    ts = [int(t) * 1000 for t in r.get("timestamp") or []]
    n = len(ts)
    col = lambda k: [None if v is None else float(v) for v in (q.get(k) or [None] * n)]
    df = pl.DataFrame({"ts": ts, "o": col("open"), "h": col("high"), "l": col("low"), "c": col("close"), "vol": col("volume")},
                      schema={"ts": pl.Int64, **{c: pl.Float64 for c in COLS[1:]}})
    return (df.drop_nulls(["o", "h", "l", "c"]).filter(pl.col("ts") + BAR_MS[bar] <= now_ms)
            .unique("ts", keep="last").sort("ts"))


def fetch(client: httpx.Client, base: str, bar: str) -> tuple[pl.DataFrame | None, str]:
    """(candele, "") oppure (None, motivo). Un motivo che inizia con "errore" si può riprovare."""
    why = "nessun dato"
    for rng in RANGES[bar]:
        r = None
        for attempt in range(3):
            if attempt:
                time.sleep(2 ** attempt)
            try:
                r = client.get(URL + yahoo_symbol(base), params={"interval": bar, "range": rng})
                if r.status_code != 429 and r.status_code < 500:
                    break
                why = f"errore HTTP {r.status_code}"
            except httpx.HTTPError as e:
                r, why = None, f"errore di rete: {type(e).__name__}"
        if r is None or r.status_code == 429 or r.status_code >= 500:
            return None, why
        if r.status_code == 422:  # quotata da meno del periodo chiesto
            why = "422: periodo non disponibile"
            continue
        if r.status_code != 200:
            return None, f"HTTP {r.status_code}"
        try:
            df = parse(r.json(), bar, int(time.time() * 1000))
        except (KeyError, TypeError, IndexError, ValueError) as e:
            return None, f"errore nella risposta: {type(e).__name__}"
        if not df.is_empty():
            return df, ""
    return None, why


def save(df: pl.DataFrame, base: str, bar: str, root: Path = settings.DATA) -> int:
    """Unisce alle candele già salvate. Se i prezzi in comune sono cambiati (split) la serie riparte da quella nuova."""
    p = path(base, bar, root)
    if p.exists():
        old = pl.read_parquet(p)
        ratio = old.join(df, on="ts", suffix="_n").select((pl.col("c_n") / pl.col("c") - 1).abs().median()).item()
        if ratio is None or ratio < 0.01:
            df = pl.concat([old, df]).unique("ts", keep="last").sort("ts")
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    df.write_parquet(tmp)
    tmp.replace(p)
    return df.height


def run(bases: list[str], root: Path = settings.DATA) -> dict[str, dict]:
    client = httpx.Client(headers={"User-Agent": "Mozilla/5.0"}, timeout=15)

    def one(base: str) -> tuple[str, dict]:
        out = {}
        for bar in BAR_MS:
            df, why = fetch(client, base, bar)
            out[bar] = {"n": 0, "motivo": why} if df is None else {"n": save(df, base, bar, root), "da": df["ts"][0]}
        return base, out
    with ThreadPoolExecutor(3) as ex:
        return dict(ex.map(one, bases))
