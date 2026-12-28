"""Storico OKX dai file giornalieri pubblici: candele 1m e funding di tutti i perpetual USDT, anche rimossi.

Il file del giorno D copre da D-1 16:00 a D 15:59 UTC. Lo zip si legge in memoria e non resta su disco; si salva un
Parquet per giornata. Una giornata riuscita non si riscarica, una in errore si riprova al giro successivo.
"""
from __future__ import annotations

import io
import logging
import os
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import httpx
import polars as pl

from ml import settings
from ml.dati.names import parse
from ml.dati.registry import Registry

log = logging.getLogger("ml.bulk")
BASE = "https://static.okx.com/cdn/okex/traderecords"
KINDS = {"candele": ("candlesticks", "candlesticks"), "funding": ("swaprates", "fundingrates")}
MAX_CSV = 500_000_000  # un CSV più grande di così non è un file OKX normale
TRIES = 3
_NULL = ["None", ""]


def url(kind: str, day: date) -> str:
    folder, name = KINDS[kind]
    return f"{BASE}/{folder}/daily/{day:%Y%m%d}/allswap-{name}-{day:%Y-%m-%d}.zip"


def day_path(kind: str, day: date, root: Path = settings.DATA) -> Path:
    return root / "okx" / kind / f"{day:%Y-%m-%d}.parquet"


def _keep(df: pl.DataFrame) -> pl.DataFrame:
    """Solo i perpetual USDT veri (il nome si controlla una volta per strumento, non per riga)."""
    good = [n for n in df["key"].unique().to_list() if n and parse(n)]
    return df.filter(pl.col("key").is_in(good))


def parse_candles(raw: bytes) -> pl.DataFrame:
    """Il segno "confirm" non dice se la candela è completa: dal 2/9/2023 al 18/7/2024 OKX lo mette a 0 su candele
    uguali allo storico ufficiale. Serve solo a scegliere fra due versioni dello stesso minuto: vince la conclusa."""
    num = {c: pl.Float64 for c in ("open", "high", "low", "close", "vol", "vol_ccy")}
    df = pl.read_csv(raw, null_values=_NULL, schema_overrides={**num, "vol_quote": pl.Float64, "open_time": pl.Int64,
                                                               "confirm": pl.Int64, "instrument_name": pl.String})
    df = df.sort("confirm", maintain_order=True).select(
        key="instrument_name", ts="open_time", o="open", h="high", l="low", c="close", vol="vol", vol_ccy="vol_ccy")
    return _keep(df).unique(["key", "ts"], keep="last").sort("key", "ts")


def parse_funding(raw: bytes) -> pl.DataFrame:
    df = pl.read_csv(raw, null_values=_NULL, schema_overrides={"instrument_name": pl.String, "funding_rate": pl.Float64,
                                                               "funding_time": pl.Int64})
    df = df.select(key="instrument_name", ts="funding_time", rate="funding_rate").drop_nulls()
    return _keep(df).unique(["key", "ts"], keep="last").sort("key", "ts")


def _unzip(content: bytes) -> bytes:
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        first = z.infolist()[0]
        if first.file_size > MAX_CSV:
            raise ValueError(f"file troppo grande: {first.file_size} byte")
        return z.read(first)  # controlla anche il CRC


def fetch_day(client: httpx.Client, reg: Registry, kind: str, day: date, root: Path = settings.DATA) -> str:
    """Scarica una giornata e restituisce lo stato: ok, assente (OKX non ha il file) o errore (da rifare)."""
    path = day_path(kind, day, root)
    if reg.status(kind, day) == "ok" and path.exists():
        return "ok"
    err = ""
    for attempt in range(TRIES):
        if attempt:
            time.sleep(2 ** attempt)
        try:
            r = client.get(url(kind, day))
            if r.status_code == 404:
                reg.set(kind, day, "assente")
                return "assente"
            r.raise_for_status()
            df = (parse_candles if kind == "candele" else parse_funding)(_unzip(r.content))
            if df.is_empty():
                raise ValueError("nessun perpetual USDT nel file")
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            try:
                df.write_parquet(tmp, compression="zstd")
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)
            reg.set(kind, day, "ok", df.height, df["key"].n_unique(), path.stat().st_size)
            return "ok"
        except (httpx.HTTPError, zipfile.BadZipFile, ValueError, IndexError, OSError, pl.exceptions.PolarsError) as e:
            err = f"{type(e).__name__}: {e}"
    log.warning("%s %s: %s", kind, day, err)
    reg.set(kind, day, "errore", err=err)
    return "errore"


def used_bytes(root: Path) -> int:
    return sum(f.stat().st_size for f in root.rglob("*") if f.is_file()) if root.exists() else 0


def make_client() -> httpx.Client:
    # solo IPv4: da questo PC le connessioni IPv6 verso OKX restano appese
    return httpx.Client(headers={"User-Agent": "scanner-okx-local/1.0"}, timeout=httpx.Timeout(60, connect=10),
                        transport=httpx.HTTPTransport(local_address="0.0.0.0"))


def run(kind: str, start: date, end: date, workers: int, max_gb: float, root: Path = settings.DATA,
        reg: Registry | None = None, client: httpx.Client | None = None) -> dict:
    """Un giro su tutte le giornate, dalla più recente. Si ferma se data/ml supera il tetto di spazio."""
    reg = reg or Registry(root / "registro.db")
    client = client or make_client()
    days = [end - timedelta(n) for n in range((end - start).days + 1)]
    out: dict = {"ok": 0, "assente": 0, "errore": 0, "fermato": None}
    with ThreadPoolExecutor(workers) as ex:
        for i in range(0, len(days), workers * 4):
            if used_bytes(root) >= max_gb * 1e9:
                out["fermato"] = "spazio"
                log.warning("tetto di %s GB raggiunto: scaricamento fermo", max_gb)
                break
            for s in ex.map(lambda d: fetch_day(client, reg, kind, d, root), days[i:i + workers * 4]):
                out[s] += 1
            log.info("%s: fino a %s, %s", kind, days[min(i + workers * 4, len(days)) - 1], out)
    return out
