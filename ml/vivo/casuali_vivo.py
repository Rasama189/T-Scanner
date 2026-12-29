"""Il paragone col caso, dal vivo: per ogni trade chiuso del conto principale, stesso asset e stesso lato ma entrando in
un'ora qualunque degli ultimi 30 giorni prima dell'avvio o dopo, con l'uscita semplice, sulle candele da 15 minuti."""
from __future__ import annotations

import numpy as np
import polars as pl

from ml.giudice import esiti, variabili as V

DAY, MINIMO, QUANTI, SIMULAZIONI = 86_400_000, 10, 20, 200


def pesca(b: dict[str, pl.DataFrame], r: dict, da: int, a: int, continuo: bool) -> np.ndarray:
    """Risultati netti di ingressi a caso con le caratteristiche del trade `r`. Quelli ancora aperti non contano."""
    h = b[r["rif"]].with_columns(atr=V.atr(b[r["rif"]]) / pl.col("c")).select(t="close_ts", atr="atr")
    ore = b["1h"].select(t="close_ts", prezzo="c").filter(pl.col("t").is_between(da, a)).join_asof(h, on="t", strategy="backward").drop_nulls()
    if ore.is_empty():
        return np.empty(0)
    x = ore[np.random.default_rng([r["id"], 9]).integers(0, ore.height, QUANTI)]
    c = x.select(id=pl.int_range(pl.len()), t="t", lato=pl.lit(r["lato"]), rif=pl.lit(r["rif"]), atr=pl.col("atr") * pl.col("prezzo"))
    p = esiti.Percorso.da(b["15m"])
    e, _ = esiti.calcola(c, p, None, r["costo_lato"], int(p.fine[-1]) + DAY, {}, attesa=5 * DAY, continuo=continuo)
    return e["r_netto"].to_numpy()


def simula(gruppi: list[tuple[int, np.ndarray]], capitale: float, rischio: float) -> list[tuple[int, float, float]]:
    """(istante, 5° e 95° percentile del capitale) dopo ogni trade, su 200 storie a caso."""
    g = np.random.default_rng(3)
    m = np.array([x[g.integers(0, len(x), SIMULAZIONI)] for _, x in gruppi])
    c = capitale * np.cumprod(1 + rischio * m, axis=0)
    return [(t, *map(float, np.quantile(c[i], (0.05, 0.95)))) for i, (t, _) in enumerate(gruppi)]


def banda(m) -> list[tuple[int, float, float]] | None:
    """Per la scheda; None finché i trade chiusi sono meno di 10."""
    from ml.giudice.conto import CAPITALE
    from ml.vivo.conti import RISCHIO
    r = m.archivio.righe("SELECT id, key, lato, rif, costo_lato, uscita_ts FROM trade WHERE conto='principale' AND uscita_ts IS NOT NULL ORDER BY uscita_ts")
    if len(r) < MINIMO:
        return None
    inizio, out = m.archivio.leggi("inizio"), []
    for x in r:
        if x["key"] in m.mercato.serie:
            e = pesca(m.mercato.barre(x["key"]), x, inizio - 30 * DAY, m.ora(), m.gruppo(x["key"]) == "crypto")
            if len(e):
                out.append((x["uscita_ts"], e))
    return [(inizio, CAPITALE, CAPITALE), *simula(out, CAPITALE, RISCHIO["principale"])] if len(out) >= MINIMO else None
