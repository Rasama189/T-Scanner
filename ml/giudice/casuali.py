"""Ingressi a caso con cui confrontare il giudice: stesso asset, lato, blocco, candela di riferimento e uscita di ogni trade
preso, ma in un istante qualunque. Se il giudice non li batte, il merito è del mercato e non suo."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from ml.giudice import blocchi, esiti, insieme

QUANTI, SIMULAZIONI = 20, 200
_SCHEMA = {"per": pl.Int64, "t": pl.Int64, "lato": pl.Int64, "rif": pl.String, "prezzo": pl.Float64}


def estrai(b: dict[str, pl.DataFrame], trade: list[dict], finestre: dict[int, tuple[int, int]], quanti: int,
           mesi: list[date] | None = None) -> pl.DataFrame:
    """`quanti` chiusure orarie a caso per ogni trade, nel suo blocco e (crypto) nei mesi in cui la moneta era fra le più scambiate."""
    h = b["1h"].select("close_ts", "c")
    if mesi is not None:
        h = h.filter(pl.from_epoch("close_ts", time_unit="ms").dt.date().dt.truncate("1mo").is_in(mesi))
    t, c, out = h["close_ts"].to_numpy(), h["c"].to_numpy(), []
    for x in trade:
        a, z = np.searchsorted(t, finestre[x["blocco"]])
        if z > a:
            i = np.random.default_rng([x["id"], 7]).integers(a, z, quanti)
            out += [(x["id"], int(t[j]), x["lato"], x["rif"], float(c[j])) for j in i]
    return pl.DataFrame(out, schema=_SCHEMA, orient="row")


def simulazioni(p: pl.DataFrame, n: int = SIMULAZIONI, seme: int = 3) -> np.ndarray:
    """Rendimento medio di n copie del conto, ognuna con un ingresso a caso al posto di ogni trade."""
    r, medie = np.random.default_rng(seme), np.zeros(n)
    gruppi = [x["r_netto"].to_numpy() for x in p.partition_by("per", maintain_order=True)]
    for g in gruppi:
        medie += g[r.integers(0, len(g), n)]
    return medie / len(gruppi) if gruppi else np.empty(0)


def _finestre(gruppo: str) -> dict[int, tuple[int, int]]:
    return {k: b.prova for k, b in enumerate(blocchi.schema(gruppo))}


def _estrai_crypto(a: tuple[Path, str, list[dict], int]) -> pl.DataFrame:
    root, key, trade, quanti = a
    mesi = insieme._universo(root).filter(pl.col("key") == key)["month"].to_list()
    parti = []
    for b in insieme._vite(root, key):  # una moneta tornata in listino: ogni vita è a sé
        c = estrai(b, trade, _finestre("crypto"), quanti, mesi)
        if c.height:
            parti.append(insieme._con_atr(c.with_columns(fonte=pl.lit("caso")), b).with_columns(asset=pl.lit(key)))
    return pl.concat(parti) if parti else pl.DataFrame()


def _segui_crypto(a: tuple[Path, date, pl.DataFrame]) -> pl.DataFrame:
    root, mese, c = a
    return pl.concat([esiti.calcola(c.filter(pl.col("asset") == key), p, chiusure={}, **com)[0]
                      for key, p, com in insieme.percorsi_crypto(root, mese, c["asset"].unique().to_list())])


def _segui_altro(a: tuple[insieme.Lavoro, list[dict], int]) -> pl.DataFrame:
    w, trade, quanti = a
    b, rotture, f = insieme.barre_altro(w)
    c = estrai(b, trade, _finestre("altri"), quanti)
    if c.is_empty():
        return pl.DataFrame()
    c = insieme._con_atr(c.with_columns(fonte=pl.lit("caso")), b).with_columns(id=pl.int_range(pl.len()))
    e = pl.concat([esiti.calcola(c.filter(q), p, chiusure={}, **com)[0] for q, p, com in insieme.percorsi_altro(w, b, f)])
    e = c.select("id", "per", "t").join(e, on="id")
    return insieme.senza_stacchi(e, rotture, b["1h"]["close_ts"].to_list())


def pesca(root: Path, gruppo: str, presi: pl.DataFrame, quanti: int = QUANTI) -> pl.DataFrame:
    """Esiti (uscita di controllo) degli ingressi a caso; `per` è il trade preso a cui corrispondono."""
    if presi.is_empty():
        return pl.DataFrame(schema={"per": pl.Int64, "r_netto": pl.Float64})
    righe = presi.select("id", "lato", "rif", "blocco", "asset", "dati")
    with ProcessPoolExecutor(3) as ex:
        if gruppo == "altri":
            lavori = [(w, righe.filter((pl.col("asset") == w.base) & (pl.col("dati") == w.dati)).to_dicts(), quanti) for w in insieme.lavori_altri(root)]
            e = pl.concat([x for x in ex.map(_segui_altro, [x for x in lavori if x[1]]) if x.height])
        else:
            c = pl.concat([x for x in ex.map(_estrai_crypto, [(root, k, x.to_dicts(), quanti) for (k,), x in righe.partition_by("asset", as_dict=True).items()]) if x.height])
            c = c.with_columns(id=pl.int_range(pl.len()), mese=pl.from_epoch("t", time_unit="ms").dt.date().dt.truncate("1mo"))
            e = pl.concat(list(ex.map(_segui_crypto, [(root, m, x.drop("mese")) for (m,), x in sorted(c.partition_by("mese", as_dict=True).items())])))
            e = c.select("id", "per", "t").join(e, on="id")
    return e.filter(pl.col("uscita_ts") < blocchi.SIGILLO[gruppo]).drop("id")
