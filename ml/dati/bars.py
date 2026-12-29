"""Candele dall'archivio 1m: caricamento, candele più lunghe allineate a UTC, buchi e anomalie (segnalati, mai corretti)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import polars as pl

from ml.dati import bulk
from ml.dati.names import series

MIN, DAY = 60_000, 86_400_000
FILE_SHIFT = 8 * 3_600_000  # il file del giorno D inizia alle 16:00 UTC di D-1
JUMP = 0.30  # oltre il 30% in un minuto: da guardare


RENAME_DAY = "2023-08-20"  # ultimo file con i nomi #OLD#


def file_day(ts: int) -> date:
    return datetime.fromtimestamp((ts + FILE_SHIFT) / 1000, timezone.utc).date()


def scan(files: list[Path], keys: list[str] | None = None) -> pl.LazyFrame:
    """Le giornate chieste, con le serie spezzate dal cambio dei nomi del 2023 riunite sotto il nome attuale."""
    q = pl.scan_parquet(files)
    old = [f for f in files if f.stem <= RENAME_DAY]
    names = pl.scan_parquet(old).select(pl.col("key").unique()).collect()["key"].to_list() if old else []
    new = {n: series(n) for n in names if series(n) != n}
    if keys is not None:
        q = q.filter(pl.col("key").is_in([*keys, *(n for n, k in new.items() if k in keys)]))
    return q.with_columns(pl.col("key").replace(new)) if new else q


def load(root: Path, start_ms: int, end_ms: int, keys: list[str] | None = None) -> pl.DataFrame:
    """Candele 1m con start_ms <= ts < end_ms, dalle giornate presenti in archivio."""
    a, b = file_day(start_ms), file_day(end_ms - 1)
    files = [p for n in range((b - a).days + 1) if (p := bulk.day_path("candele", a + timedelta(n), root)).exists()]
    if not files:
        return pl.DataFrame(schema={"key": pl.String, "ts": pl.Int64, "o": pl.Float64, "h": pl.Float64, "l": pl.Float64,
                                    "c": pl.Float64, "vol": pl.Float64, "vol_ccy": pl.Float64})
    return scan(files, keys).filter(pl.col("ts").is_between(start_ms, end_ms - 1)).sort("key", "ts").collect()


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


def _holes(step: pl.Expr) -> dict[str, pl.Expr]:
    hole = step.is_between(MIN + 1, DAY)
    return {"gaps": hole.sum(), "missing": (step.filter(hole) // MIN - 1).sum(), "stops": (step > DAY).sum()}


def _jump(step: pl.Expr, o: pl.Expr, prev: pl.Expr) -> pl.Expr:
    return (step == MIN) & ((o / prev - 1).abs() > JUMP)


def join_blocks(parts: list[pl.DataFrame]) -> pl.DataFrame:
    """Somma i controlli fatti a blocchi, contando anche ciò che succede fra la fine di uno e l'inizio del successivo."""
    d = pl.concat(parts).sort("key", "first").with_columns(step=pl.col("first") - pl.col("last").shift().over("key"),
                                                           prev=pl.col("cn").shift().over("key"))
    edge = _holes(pl.col("step")) | {"jumps": _jump(pl.col("step"), pl.col("o1"), pl.col("prev")).sum()}
    return d.group_by("key", maintain_order=True).agg(
        pl.col("rows", "bad").sum(), pl.col("first").min(), pl.col("last").max(),
        **{c: pl.col(c).sum() + e.cast(pl.Int64) for c, e in edge.items()})


def problems(df: pl.DataFrame) -> pl.DataFrame:
    """Per strumento: buchi e minuti mancanti, interruzioni oltre un giorno (moneta fuori listino), candele impossibili,
    salti oltre JUMP fra due minuti consecutivi. `o1` e `cn` servono ad accostare due blocchi."""
    d = df.sort("key", "ts").with_columns(step=pl.col("ts").diff().over("key"), prev=pl.col("c").shift().over("key"))
    bad = ((pl.col("h") < pl.max_horizontal("o", "c", "l")) | (pl.col("l") > pl.min_horizontal("o", "c"))
           | (pl.min_horizontal("o", "h", "l", "c") <= 0) | pl.any_horizontal(pl.col("o", "h", "l", "c").is_null()))
    return d.group_by("key", maintain_order=True).agg(
        rows=pl.len(), first=pl.col("ts").min(), last=pl.col("ts").max(),
        **_holes(pl.col("step")), bad=bad.sum(), jumps=_jump(pl.col("step"), pl.col("o"), pl.col("prev")).sum(),
        o1=pl.col("o").first(), cn=pl.col("c").last())
