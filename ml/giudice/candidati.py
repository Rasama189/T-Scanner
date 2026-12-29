"""Le occasioni: i segnali dei profili dello scanner, con le sue stesse funzioni, su candele chiuse.

I parametri sono quelli predefiniti nel codice dello scanner. `ema_vwap_3m` resta fuori: a 3 minuti i costi superano il
movimento. I segnali a 15 minuti usano la candela da 1 ora per lo stop.
"""
from __future__ import annotations

import polars as pl

from backend.scanner import profiles, triple_rsi

TUTTE = ("crypto", "azioni", "materie")
# profilo: (candela del segnale, candela di riferimento, classi)
PROFILI: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "trend_1h": ("1h", "1h", TUTTE),
    "revert_1h": ("1h", "1h", TUTTE),
    "soldiers_15m": ("15m", "1h", TUTTE),
    "orb_ny_15m": ("15m", "1h", TUTTE),
    "alphatrend_4h": ("4h", "4h", ("crypto",)),
    "trsi_crypto": ("1d", "1d", ("crypto",)),
    "trsi_stock": ("1d", "1d", ("azioni",)),
}
SCHEMA = {"t": pl.Int64, "lato": pl.Int64, "fonte": pl.String, "rif": pl.String, "prezzo": pl.Float64}


def _segnali(pid: str, righe: list[list[float]]) -> list[dict]:
    if pid == "trend_1h":
        return profiles.trend_signals(righe, {})
    if pid == "soldiers_15m":
        return profiles.soldiers_signals(righe, {})
    if pid in triple_rsi.TRSI_PROFILES:
        return triple_rsi.signals(pid, triple_rsi.daily_rows(pid, righe))
    return profiles.lib_signals(pid, righe)


def trova(barre: dict[str, pl.DataFrame], classe: str) -> pl.DataFrame:
    """Tutti i segnali di un asset. `t` è la chiusura della candela che li ha generati, `lato` +1 long e -1 short."""
    out = []
    for pid, (bar, rif, classi) in PROFILI.items():
        d = barre.get(bar)
        if classe not in classi or d is None or d.is_empty():
            continue
        chiude = dict(d.select("ts", "close_ts").rows())
        righe = [list(r) for r in d.select("ts", "o", "h", "l", "c", "vol").rows()]
        out += [(chiude[s["ts"]], 1 if s["side"] == "long" else -1, f"segnale:{pid}", rif, s["price"])
                for s in _segnali(pid, righe)]
    return pl.DataFrame(out, schema=SCHEMA, orient="row").sort("t", "fonte", "lato")


def nell_universo(c: pl.DataFrame, key: str, universo: pl.DataFrame) -> pl.DataFrame:
    """Solo le occasioni nei mesi in cui la moneta era fra le più scambiate; aggiunge `rango`, il suo posto in classifica."""
    u = universo.filter(pl.col("key") == key).select("month", rango="rank")
    return (c.with_columns(month=pl.from_epoch("t", time_unit="ms").dt.date().dt.truncate("1mo"))
            .join(u, on="month", how="inner", maintain_order="left").drop("month"))
