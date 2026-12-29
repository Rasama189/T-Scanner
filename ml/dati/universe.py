"""Universo mensile delle crypto: le più scambiate nei 30 giorni PRIMA del mese, comprese quelle poi rimosse da OKX.

Le giornate sono quelle dei file OKX (16:00-16:00 UTC): il file dell'ultimo giorno prima del mese è già chiuso quando
il mese comincia.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import polars as pl

from ml.dati.names import parse, series

NEAR = "45d"  # una fotografia più lontana di così non dice nulla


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
    names = [n for n in out["key"].unique().to_list() if parse(n)]  # via gli strumenti di prova già archiviati
    return out.filter(pl.col("key").is_in(names)).with_columns(pl.col("key").replace({n: series(n) for n in names})).sort("key", "day")


def with_value(s: pl.DataFrame, snaps: pl.DataFrame) -> pl.DataFrame:
    """Aggiunge `ct`, la moneta per contratto di quella giornata: misurata dal file OKX se c'è, altrimenti dall'ultima
    fotografia dei contratti (o dalla prima successiva, per chi era appena arrivato). Altrimenti resta vuota."""
    inst = {k: f"{parse(k).base}-USDT-SWAP" for k in s["key"].unique().to_list()}
    f = snaps.sort("day")
    d = s.with_columns(inst=pl.col("key").replace_strict(inst, return_dtype=pl.String)).sort("day")
    for how, name in (("backward", "before"), ("forward", "after")):
        d = d.join_asof(f.rename({"ct_val": name}), on="day", by="inst", strategy=how, tolerance=NEAR, check_sortedness=False)
    measured = pl.when(pl.col("ccy_ok") & (pl.col("vol") > 0)).then(pl.col("ccy") / pl.col("vol"))
    return d.with_columns(ct=pl.coalesce(measured, "before", "after")).drop("inst", "before", "after").sort("key", "day")


def unknown(s: pl.DataFrame, snaps: pl.DataFrame) -> list[str]:
    """Strumenti scambiati in giornate di cui non si conosce il valore del contratto."""
    return with_value(s, snaps).filter(pl.col("ct").is_null() & (pl.col("vol") > 0))["key"].unique().sort().to_list()


def daily_usd(s: pl.DataFrame, snaps: pl.DataFrame) -> pl.DataFrame:
    return (with_value(s, snaps).filter(pl.col("ct").is_not_null())
            .select("key", "day", usd=pl.col("vol_px") * pl.col("ct")))


def monthly(daily: pl.DataFrame, top: int = 40, lookback: int = 30, min_age: int = 90,
            exclude: set[str] | frozenset[str] = frozenset()) -> pl.DataFrame:
    """Le `top` crypto di ogni mese, scelte solo con ciò che si sapeva al suo inizio: chi era già fuori listino non
    entra, chi è stata tolta e poi riquotata riparte da zero con l'età."""
    d = daily.filter(~pl.col("key").str.split("-").list.first().is_in(list(exclude)))
    schema = {"month": pl.Date, "key": pl.String, "rank": pl.Int64, "usd": pl.Float64}
    if d.is_empty():
        return pl.DataFrame(schema=schema)
    d = d.sort("key", "day").with_columns(
        run=(pl.col("day").diff().over("key") > pl.duration(days=1)).fill_null(False).cum_sum().over("key"))
    runs = d.group_by("key", "run").agg(first=pl.col("day").min(), last=pl.col("day").max())
    m, end, out = d["day"].min().replace(day=1), d["day"].max(), []
    while m <= end:
        ok = runs.filter((pl.col("first") <= m - timedelta(min_age)) & (pl.col("last") >= m - timedelta(1)))
        w = (d.filter((pl.col("day") >= m - timedelta(lookback)) & (pl.col("day") < m))
             .join(ok.select("key", "run"), on=["key", "run"])
             .group_by("key").agg(usd=pl.col("usd").sum() / lookback).filter(pl.col("usd") > 0)
             .sort(["usd", "key"], descending=[True, False]).head(top))
        out += [(m, k, i + 1, u) for i, (k, u) in enumerate(w.select("key", "usd").iter_rows())]
        m = (m + timedelta(32)).replace(day=1)
    return pl.DataFrame(out, schema=schema, orient="row")
