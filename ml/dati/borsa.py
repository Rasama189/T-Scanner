"""Asset con un orario di borsa: candele Yahoo ripulite, sedute, candele OKX negli stessi orari."""
from __future__ import annotations

from pathlib import Path

import polars as pl

from ml.dati import bars, yahoo
from ml.dati.serie import BLOCCO, COLONNE, DAY, H1, M15, giorno

M30 = H1 // 2
PAUSA_LUNGA = 20 * H1
MIN_ORE = 3  # una giornata con meno ore non dice nulla (la domenica sera dei future)


def pulisci(d: pl.DataFrame, cat: str) -> pl.DataFrame:
    """Aggiunge `close_ts` e toglie le candele fantasma: senza scambi e fuori dalla griglia oraria della seduta.
    L'ultima candela della seduta delle azioni dura mezz'ora."""
    step, dopo = pl.col("ts").diff(), pl.col("ts").shift(-1) - pl.col("ts")
    fantasma = (pl.col("vol") == 0) & (step < 2 * H1) & (step != H1) & (dopo.is_null() | (dopo > H1))
    x = d.sort("ts").filter(~fantasma.fill_null(False))
    fine = pl.when((pl.col("ts").shift(-1) - pl.col("ts")) == H1).then(H1).otherwise(M30 if cat == "azioni" else H1)
    return x.with_columns(close_ts=pl.col("ts") + fine).select(COLONNE)


def stacchi(d: pl.DataFrame) -> list[int]:
    """Istanti in cui un future continuo cambia prezzo di colpo senza una pausa lunga: scadenza nuova o dato sbagliato."""
    limite = 3 * (d["h"] / d["l"] - 1).median()
    salto = (pl.col("o") / pl.col("c").shift() - 1).abs() > limite
    return d.filter(salto & (pl.col("ts").diff() < PAUSA_LUNGA))["ts"].to_list()


def sedute(d: pl.DataFrame) -> pl.DataFrame:
    """Intervalli di borsa aperta, dalle candele orarie."""
    n = (pl.col("ts") > pl.col("close_ts").shift()).fill_null(False).cum_sum()
    return d.group_by(n.alias("n"), maintain_order=True).agg(da=pl.col("ts").first(), a=pl.col("close_ts").last()).select("da", "a")


def da_minuti(m1: pl.DataFrame, s: pl.DataFrame, bar_ms: int) -> pl.DataFrame:
    """Candele dello strumento OKX dentro le sedute, contate dall'apertura."""
    traded = pl.col("vol") > 0
    pick = lambda c, f: pl.coalesce(f(pl.col(c).filter(traded)), f(pl.col(c))).alias(c)
    d = (m1.sort("ts").join_asof(s.sort("da"), left_on="ts", right_on="da", strategy="backward")
         .filter(pl.col("ts") < pl.col("a")).with_columns(b=pl.col("da") + (pl.col("ts") - pl.col("da")) // bar_ms * bar_ms))
    return (d.group_by("b", maintain_order=True)
            .agg(pick("o", pl.Expr.first), pick("h", pl.Expr.max), pick("l", pl.Expr.min), pl.col("c").last(), pl.col("vol").sum(),
                 a=pl.col("a").first())
            .with_columns(ts=pl.col("b"), close_ts=pl.min_horizontal(pl.col("b") + bar_ms, "a")).select(COLONNE).sort("ts"))


def giorni(h1: pl.DataFrame) -> pl.DataFrame:
    """Candele giornaliere per data UTC, note da mezzanotte. Il giorno in corso non esce."""
    if h1.is_empty():
        return h1
    d = (h1.group_by(pl.col("ts") // DAY * DAY, maintain_order=True)
         .agg(pl.col("o").first(), pl.col("h").max(), pl.col("l").min(), pl.col("c").last(), pl.col("vol").sum(), n=pl.len())
         .with_columns(close_ts=pl.col("ts") + DAY))
    noto = max(h1["ts"][-1] // DAY * DAY, h1["close_ts"][-1])
    return d.filter((pl.col("n") >= MIN_ORE) & (pl.col("close_ts") <= noto)).select(COLONNE)


SEMPRE = pl.DataFrame({"da": [0], "a": [2**62]})  # senza titolo quotato (OpenAI, Anthropic) non c'è un orario di borsa


def orario(root: Path, base: str, cat: str) -> pl.DataFrame:
    p = yahoo.path(base, "1h", root)
    return sedute(pulisci(pl.read_parquet(p), cat)) if p.exists() else SEMPRE


def costruisci(root: Path, classi: dict[str, str], da_ms: int, a_ms: int, log=lambda s: None) -> None:
    """Candele 15m e 1h degli strumenti OKX non crypto negli orari di borsa, a blocchi. `classi`: asset -> categoria."""
    out = root / "serie" / "altri"
    out.mkdir(parents=True, exist_ok=True)
    ore = {b: orario(root, b, c) for b, c in classi.items()}
    for a in range(da_ms, a_ms, BLOCCO):
        z = min(a + BLOCCO, a_ms)
        p = out / f"{giorno(a)}_{giorno(z)}.parquet"
        if p.exists():
            continue
        m1 = bars.load(root, a, z, [f"{b}-USDT-SWAP" for b in classi])
        parti = [da_minuti(x, ore[k.split("-")[0]], ms).with_columns(base=pl.lit(k.split("-")[0]), bar=pl.lit(n))
                 for (k,), x in m1.partition_by("key", as_dict=True).items() for n, ms in (("15m", M15), ("1h", H1))]
        if not parti:
            continue
        d, tmp = pl.concat(parti), p.with_suffix(".tmp")
        d.write_parquet(tmp)
        tmp.replace(p)
        log(f"altri {p.stem}: {d.height:,} candele")


def okx(root: Path, base: str, da_ms: int, a_ms: int) -> dict[str, pl.DataFrame]:
    d = (pl.scan_parquet(sorted((root / "serie" / "altri").glob("*.parquet")))
         .filter((pl.col("base") == base) & (pl.col("ts") >= da_ms) & (pl.col("close_ts") <= a_ms)).sort("ts").collect())
    return {b: d.filter(pl.col("bar") == b).select(COLONNE) for b in ("15m", "1h")}
