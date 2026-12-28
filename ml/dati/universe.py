"""Universo mensile delle crypto: le più scambiate nei 30 giorni PRIMA del mese, comprese quelle poi rimosse da OKX.

Le giornate sono quelle dei file OKX (16:00-16:00 UTC): il file dell'ultimo giorno prima del mese è già chiuso quando
il mese comincia.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import polars as pl


def summary(root: Path) -> pl.DataFrame:
    """Per strumento e giornata: scambi in contratti, in valuta (se c'è) e contratti × prezzo. Tenuto in un file a parte."""
    cache = root / "okx" / "riassunto.parquet"
    old = pl.read_parquet(cache) if cache.exists() else None
    done = set(old["day"].unique().to_list()) if old is not None else set()
    parts = [old] if old is not None else []
    for p in sorted((root / "okx" / "candele").glob("*.parquet")):
        day = date.fromisoformat(p.stem)
        if day in done:
            continue
        parts.append(pl.read_parquet(p).group_by("key").agg(
            n=pl.len(), vol=pl.col("vol").sum(), vol_px=(pl.col("vol") * pl.col("c")).sum(),
            ccy=pl.col("vol_ccy").sum(), ccy_ok=pl.col("vol_ccy").is_not_null().all()).select(
            "key", pl.lit(day).alias("day"), "n", "vol", "vol_px", "ccy", "ccy_ok"))
    if not parts:
        return pl.DataFrame(schema={"key": pl.String, "day": pl.Date, "n": pl.UInt32, "vol": pl.Float64,
                                    "vol_px": pl.Float64, "ccy": pl.Float64, "ccy_ok": pl.Boolean})
    out = pl.concat(parts).sort("key", "day")
    if len(parts) > 1 or old is None:
        tmp = cache.with_suffix(".tmp")
        out.write_parquet(tmp)
        tmp.replace(cache)
    return out


def contract_values(s: pl.DataFrame, live: dict[str, float]) -> dict[str, float]:
    """Valuta base per contratto, misurata dai file. Se i file non lo dicono vale il dato di oggi, ma mai per una
    moneta rimossa: il suo valore non si conosce e non si inventa."""
    known = (s.filter(pl.col("ccy_ok") & (pl.col("vol") > 0)).group_by("key")
             .agg(v=(pl.col("ccy") / pl.col("vol")).median()))
    out = dict(known.select("key", "v").iter_rows())
    for k in s["key"].unique().to_list():
        if k not in out and k in live and "OLD" not in k.split("-USDT-SWAP")[-1]:
            out[k] = live[k]
    return out


def unknown(s: pl.DataFrame, ctv: dict[str, float]) -> list[str]:
    return sorted(set(s["key"].unique().to_list()) - set(ctv))


def daily_usd(s: pl.DataFrame, ctv: dict[str, float]) -> pl.DataFrame:
    v = pl.DataFrame({"key": list(ctv), "v": list(ctv.values())}, schema={"key": pl.String, "v": pl.Float64})
    return s.join(v, on="key").select("key", "day", usd=pl.col("vol_px") * pl.col("v"))


def monthly(daily: pl.DataFrame, top: int = 40, lookback: int = 30, min_age: int = 90,
            exclude: set[str] | frozenset[str] = frozenset()) -> pl.DataFrame:
    """Le `top` crypto di ogni mese, scelte solo con ciò che si sapeva al suo inizio."""
    d = daily.filter(~pl.col("key").str.split("-").list.first().is_in(list(exclude)))
    schema = {"month": pl.Date, "key": pl.String, "rank": pl.Int64, "usd": pl.Float64}
    if d.is_empty():
        return pl.DataFrame(schema=schema)
    first = d.group_by("key").agg(first=pl.col("day").min())
    m, end, out = d["day"].min().replace(day=1), d["day"].max(), []
    while m <= end:
        old = first.filter(pl.col("first") <= m - timedelta(min_age)).select("key")
        w = (d.filter((pl.col("day") >= m - timedelta(lookback)) & (pl.col("day") < m)).join(old, on="key")
             .group_by("key").agg(usd=pl.col("usd").sum() / lookback).filter(pl.col("usd") > 0)
             .sort(["usd", "key"], descending=[True, False]).head(top))
        out += [(m, k, i + 1, u) for i, (k, u) in enumerate(w.select("key", "usd").iter_rows())]
        m = (m + timedelta(32)).replace(day=1)
    return pl.DataFrame(out, schema=schema, orient="row")
