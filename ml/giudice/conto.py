"""Il conto principale simulato: quali occasioni avrebbe preso davvero, con posti, limite di valore e rischio fisso."""
from __future__ import annotations

import polars as pl

from ml.giudice.regole import STOP_ATR

CAPITALE = 10_000.0


def simula(d: pl.DataFrame, soglia: float | None = 0.05, posti: int = 5, leva: float = 3.0, rischio: float = 0.01,
           capitale: float = CAPITALE) -> pl.DataFrame:
    """Trade presi, in ordine d'ingresso, con `quota` (valore della posizione sul capitale), `utile` e `capitale` dopo l'uscita.
    Le uscite di un minuto liberano il posto prima degli ingressi dello stesso minuto. `soglia` None: tutto come arriva."""
    d = d if soglia is None else d.filter(pl.col("atteso") >= soglia)
    d = d.sort("ingresso_ts", "atteso", descending=[False, True], maintain_order=True)
    aperte: list[tuple[int, str, float, float, int]] = []  # uscita, asset, valore, utile, posto nella lista
    scelti, quote, utili, dopo = [], [], [], []

    def chiudi(fino: float) -> None:
        nonlocal capitale
        for p in sorted(x for x in aperte if x[0] <= fino):
            capitale += p[3]
            dopo[p[4]] = capitale
            aperte.remove(p)

    for i, (asset, t0, t1, px, atr, r) in enumerate(d.select("asset", "ingresso_ts", "uscita_ts", "ingresso", "atr", "r_netto").iter_rows()):
        chiudi(t0)
        quota = rischio * px / (STOP_ATR * atr)
        if len(aperte) >= posti or any(p[1] == asset for p in aperte) or sum(p[2] for p in aperte) + quota * capitale > leva * capitale:
            continue
        aperte.append((t1, asset, quota * capitale, rischio * capitale * r, len(scelti)))
        scelti.append(i)
        quote.append(quota)
        utili.append(rischio * capitale * r)
        dopo.append(0.0)
    chiudi(float("inf"))
    s = lambda v: pl.Series(v, dtype=pl.Float64)
    return d[scelti].with_columns(quota=s(quote), utile=s(utili), capitale=s(dopo))


def calo_massimo(capitale: pl.Series, inizio: float = CAPITALE) -> float:
    """Discesa più grande dal massimo, sul capitale in ordine di chiusura dei trade."""
    c = pl.concat([pl.Series([inizio]), capitale.cast(pl.Float64)])
    return float((1 - c / c.cum_max()).max())


def curva(presi: pl.DataFrame) -> pl.DataFrame:
    """Capitale nel tempo, in ordine di chiusura."""
    return presi.sort("uscita_ts", "asset").select("uscita_ts", capitale=CAPITALE + pl.col("utile").cum_sum())
