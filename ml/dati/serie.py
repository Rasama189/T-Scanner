"""Candele da 15 minuti delle crypto dell'universo, ricavate una volta dall'archivio 1m, e quelle più lunghe.

Ogni serie ha `ts, close_ts, o, h, l, c, vol`. `close_ts` è l'istante da cui la candela si conosce.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import polars as pl

from ml.dati import bars

M15, H1, H4, DAY = 900_000, 3_600_000, 14_400_000, 86_400_000
COLONNE = ["ts", "close_ts", "o", "h", "l", "c", "vol"]
BLOCCO = 30 * DAY


def giorno(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d")


def con_chiusura(d: pl.DataFrame, bar_ms: int) -> pl.DataFrame:
    return d.with_columns(close_ts=pl.col("ts") + bar_ms).select(COLONNE)


def allunga(d: pl.DataFrame, bar_ms: int) -> pl.DataFrame:
    """Candele da bar_ms allineate a UTC. Come quelle di OKX, gli intervalli senza scambi non fanno apertura, massimo o
    minimo. L'ultima esce solo se è finita."""
    if d.is_empty():
        return d
    traded = pl.col("vol") > 0
    pick = lambda c, f: pl.coalesce(f(pl.col(c).filter(traded)), f(pl.col(c))).alias(c)
    out = (d.group_by(pl.col("ts") // bar_ms * bar_ms, maintain_order=True)
           .agg(pick("o", pl.Expr.first), pick("h", pl.Expr.max), pick("l", pl.Expr.min), pl.col("c").last(), pl.col("vol").sum()))
    return con_chiusura(out, bar_ms).filter(pl.col("close_ts") <= d["close_ts"][-1])


def vite(d: pl.DataFrame) -> list[pl.DataFrame]:
    """Una moneta tolta dal listino e poi tornata è un'altra storia: si spezza dove manca più di un giorno."""
    v = d.with_columns(vita=(pl.col("ts").diff() > DAY).fill_null(False).cum_sum())
    return [x.drop("vita") for x in v.partition_by("vita", maintain_order=True)]


def sostituisci(d: pl.DataFrame, p: Path) -> None:
    """Salva un blocco e toglie quello più corto con lo stesso inizio, rimasto da quando i dati finivano prima."""
    tmp = p.with_suffix(".tmp")
    d.write_parquet(tmp)
    tmp.replace(p)
    for vecchio in p.parent.glob(f"{p.stem.split('_')[0]}_*.parquet"):
        if vecchio != p:
            vecchio.unlink()


def costruisci(root: Path, da_ms: int, a_ms: int, log=lambda s: None) -> None:
    """Candele 15m delle monete dell'universo, a blocchi di 30 giorni. Un blocco già presente non si rifà."""
    keys = pl.read_parquet(root / "universo.parquet")["key"].unique().to_list()
    out = root / "serie" / "15m"
    out.mkdir(parents=True, exist_ok=True)
    for a in range(da_ms, a_ms, BLOCCO):
        b = min(a + BLOCCO, a_ms)
        p = out / f"{giorno(a)}_{giorno(b)}.parquet"
        if p.exists():
            continue
        d = bars.resample(bars.load(root, a, b, keys), M15)
        sostituisci(d.with_columns(close_ts=pl.col("ts") + M15).select("key", *COLONNE), p)
        log(f"15m {p.stem}: {d.height:,} candele")


def crypto(root: Path, key: str, da_ms: int, a_ms: int) -> pl.DataFrame:
    return (pl.scan_parquet(sorted((root / "serie" / "15m").glob("*.parquet")))
            .filter((pl.col("key") == key) & (pl.col("ts") >= da_ms) & (pl.col("close_ts") <= a_ms))
            .select(COLONNE).sort("ts").collect())
