"""Candele dall'archivio 1m: caricamento, candele più lunghe allineate a UTC, buchi e anomalie (segnalati, mai corretti)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import polars as pl

from ml.dati import bulk

MIN = 60_000
FILE_SHIFT = 8 * 3_600_000  # il file del giorno D inizia alle 16:00 UTC di D-1
JUMP = 0.30  # oltre il 30% in un minuto: da guardare


def file_day(ts: int) -> date:
    return datetime.fromtimestamp((ts + FILE_SHIFT) / 1000, timezone.utc).date()


def load(root: Path, start_ms: int, end_ms: int, keys: list[str] | None = None) -> pl.DataFrame:
    """Candele 1m con start_ms <= ts < end_ms, dalle giornate presenti in archivio."""
    a, b = file_day(start_ms), file_day(end_ms - 1)
    files = [p for n in range((b - a).days + 1) if (p := bulk.day_path("candele", a + timedelta(n), root)).exists()]
    if not files:
        return pl.DataFrame(schema={"key": pl.String, "ts": pl.Int64, "o": pl.Float64, "h": pl.Float64, "l": pl.Float64,
                                    "c": pl.Float64, "vol": pl.Float64, "vol_ccy": pl.Float64})
    q = pl.scan_parquet(files).filter(pl.col("ts").is_between(start_ms, end_ms - 1))
    if keys is not None:
        q = q.filter(pl.col("key").is_in(keys))
    return q.sort("key", "ts").collect()


def resample(df: pl.DataFrame, bar_ms: int) -> pl.DataFrame:
    """Candele da bar_ms. `n` = minuti presenti, `full` = nessun minuto mancante.

    Nei minuti senza scambi OKX ripete l'ultimo prezzo: non contano per apertura, massimo e minimo, come nelle candele
    lunghe di OKX. Se in tutta la candela non c'è stato nessuno scambio resta l'ultimo prezzo."""
    traded = pl.col("vol") > 0
    pick = lambda c, f: pl.coalesce(f(pl.col(c).filter(traded)), f(pl.col(c))).alias(c)
    return (df.sort("key", "ts").with_columns(bar=pl.col("ts") // bar_ms * bar_ms)
            .group_by("key", "bar", maintain_order=True)
            .agg(pick("o", pl.Expr.first), pick("h", pl.Expr.max), pick("l", pl.Expr.min), pl.col("c").last(),
                 pl.col("vol").sum(), pl.col("vol_ccy").sum(), n=pl.len())
            .rename({"bar": "ts"}).with_columns(full=pl.col("n") == bar_ms // MIN))


def problems(df: pl.DataFrame) -> pl.DataFrame:
    """Per strumento: buchi, minuti mancanti, candele impossibili, salti oltre JUMP fra due minuti consecutivi."""
    d = df.sort("key", "ts").with_columns(step=pl.col("ts").diff().over("key"), prev=pl.col("c").shift().over("key"))
    bad = ((pl.col("h") < pl.max_horizontal("o", "c", "l")) | (pl.col("l") > pl.min_horizontal("o", "c"))
           | (pl.min_horizontal("o", "h", "l", "c") <= 0) | pl.any_horizontal(pl.col("o", "h", "l", "c").is_null()))
    return d.group_by("key", maintain_order=True).agg(
        rows=pl.len(), first=pl.col("ts").min(), last=pl.col("ts").max(),
        gaps=(pl.col("step") > MIN).sum(), missing=(pl.col("step") // MIN - 1).fill_null(0).sum(), bad=bad.sum(),
        jumps=((pl.col("step") == MIN) & ((pl.col("o") / pl.col("prev") - 1).abs() > JUMP)).sum())
