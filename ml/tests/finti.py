"""Serie finte per le prove: movimenti casuali con tratti di tendenza, volumi e orari come quelli veri."""
import numpy as np
import polars as pl

from ml.dati import serie

M15, H, DAY = 900_000, 3_600_000, 86_400_000
T0 = 1_700_006_400_000  # 2023-11-15 00:00 UTC


def quarti(giorni: int, seme: int = 1, vol: float = 0.004) -> pl.DataFrame:
    n, r = giorni * 96, np.random.default_rng(seme)
    deriva = np.repeat(r.normal(0, vol / 4, n // 192 + 1), 192)[:n]
    c = 100 * np.exp(np.cumsum(r.normal(0, vol, n) + deriva))
    o = np.concatenate([[100.0], c[:-1]])
    h = np.maximum(o, c) * (1 + np.abs(r.normal(0, vol / 3, n)))
    l = np.minimum(o, c) * (1 - np.abs(r.normal(0, vol / 3, n)))
    d = pl.DataFrame({"ts": T0 + np.arange(n) * M15, "o": o, "h": h, "l": l, "c": c, "vol": np.exp(r.normal(5, 1, n))})
    return serie.con_chiusura(d, M15)


def barre(q: pl.DataFrame) -> dict[str, pl.DataFrame]:
    return {"15m": q, "1h": serie.allunga(q, H), "4h": serie.allunga(q, 4 * H), "1d": serie.allunga(q, DAY)}


def fino_a(b: dict[str, pl.DataFrame], t: int) -> dict[str, pl.DataFrame]:
    return {k: v.filter(pl.col("close_ts") <= t) for k, v in b.items()}
