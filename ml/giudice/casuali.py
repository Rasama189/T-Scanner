"""Ingressi a caso con cui confrontare il giudice: stesso asset, lato, blocco, candela di riferimento e uscita di ogni trade
preso, ma in un istante qualunque. Se il giudice non li batte, il merito è del mercato e non suo."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from ml.giudice import blocchi, esiti, insieme, modello, prova, variabili as V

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


def _righe(presi: pl.DataFrame) -> pl.DataFrame:
    return presi.select("id", "lato", "rif", "blocco", "asset", "dati", "fonte")


def _candidati_crypto(root: Path, righe: pl.DataFrame, quanti: int, ex: ProcessPoolExecutor) -> pl.DataFrame:
    c = pl.concat([x for x in ex.map(_estrai_crypto, [(root, k, x.to_dicts(), quanti) for (k,), x in righe.partition_by("asset", as_dict=True).items()]) if x.height])
    return c.with_columns(id=pl.int_range(pl.len()))


def pesca(root: Path, gruppo: str, presi: pl.DataFrame, quanti: int = QUANTI) -> pl.DataFrame:
    """Esiti con l'uscita di controllo degli ingressi a caso; `per` è il trade preso a cui corrispondono."""
    if presi.is_empty():
        return pl.DataFrame(schema={"per": pl.Int64, "r_netto": pl.Float64})
    righe = _righe(presi)
    with ProcessPoolExecutor(3) as ex:
        if gruppo == "altri":
            lavori = [(w, righe.filter((pl.col("asset") == w.base) & (pl.col("dati") == w.dati)).to_dicts(), quanti) for w in insieme.lavori_altri(root)]
            e = pl.concat([x for x in ex.map(_segui_altro, [x for x in lavori if x[1]]) if x.height])
        else:
            c = _candidati_crypto(root, righe, quanti, ex).with_columns(mese=pl.from_epoch("t", time_unit="ms").dt.date().dt.truncate("1mo"))
            e = pl.concat(list(ex.map(_segui_crypto, [(root, m, x.drop("mese")) for (m,), x in sorted(c.partition_by("mese", as_dict=True).items())])))
            e = c.select("id", "per", "t").join(e, on="id")
    return e.filter(pl.col("uscita_ts") < blocchi.SIGILLO[gruppo]).drop("id")


# ------------------------------------------------------------------ con l'uscita del modello (crypto)
def _variabili(a: tuple[Path, str, pl.DataFrame]) -> pl.DataFrame:
    """Le variabili del giudice all'istante a caso, come se fosse arrivato lì lo stesso segnale del trade preso."""
    root, key, c = a
    merc, f = pl.read_parquet(root / "occasioni" / "crypto" / "mercato.parquet"), insieme.funding(root).filter(pl.col("key") == key)
    out = []
    for v, b in enumerate(insieme._vite(root, key)):
        x = c.filter(pl.col("t").is_between(b["1h"]["ts"][0], b["1h"]["close_ts"][-1]))
        if x.height:
            y = V.calcola(x, b, merc, f, "crypto")
            out.append(pl.concat([x.select("id", "per", "blocco", "asset", "t", "atr", vita=pl.lit(v)), y], how="horizontal"))
    return pl.concat(out)


def pesca_col_modello(root: Path, presi: pl.DataFrame, quanti: int = QUANTI, log=lambda s: None, mod: Path | None = None, dove: Path | None = None) -> pl.DataFrame:
    """Come `pesca`, ma ogni ingresso a caso esce quando lo decide il modello del suo blocco. `mod`: cartella dei modelli, `dove`: di lavoro."""
    righe = _righe(presi)
    dove, mod = dove or prova.cartella(root, "crypto") / "casuali", mod or prova.cartella(root, "crypto") / "modelli"
    occasioni = dove / "occasioni.parquet"
    u = insieme._universo(root).select("month", rango="rank", asset="key")
    with ProcessPoolExecutor(insieme.PROCESSI) as ex:
        c = _candidati_crypto(root, righe, quanti, ex).drop("fonte").join(righe.select("fonte", "blocco", per="id"), on="per")
        c = c.with_columns(month=pl.from_epoch("t", time_unit="ms").dt.date().dt.truncate("1mo")).join(u, on=["month", "asset"], how="left").drop("month")
        c = pl.concat(list(ex.map(_variabili, [(root, k, x) for (k,), x in c.partition_by("asset", as_dict=True).items()]))).sort("id")
    insieme._scrivi(c, occasioni)
    log(f"ingressi a caso: {c.height:,}")
    parti = [x.select("id", "blocco").with_columns(spinta=pl.Series(np.maximum(modello.Modello.leggi(mod / f"{k:02d}_spinta.json").prevedi(
        modello.matrice(x, V.INGRESSO)), prova.SPINTA_MINIMA))) for (k,), x in c.partition_by("blocco", as_dict=True).items()]
    insieme._scrivi(pl.concat(parti).with_columns(n="id"), dove / "previsioni.parquet")
    mesi = prova._mesi(c)
    with ProcessPoolExecutor(3) as ex:
        t = pl.concat([x[1] for x in ex.map(insieme._esiti_crypto, [(root, m, occasioni, True) for m in mesi])])
    insieme._scrivi(t.sort("asset", "t"), dove / "righe.parquet")
    with ProcessPoolExecutor(insieme.PROCESSI) as ex:
        t = pl.concat([x.with_columns(pl.col(pl.Float64).cast(pl.Float32)) for x in ex.map(insieme._tenuta_crypto, [(root, k, dove / "righe.parquet") for k in t["asset"].unique().sort().to_list()])])
    log(f"momenti a trade aperto: {t.height:,}")
    for (k,), x in t.join(c.select("id", "blocco"), on="id").partition_by("blocco", as_dict=True).items():
        g = prova.giudica(x, modello.Stima.leggi(mod / f"{k:02d}_residuo.json"), modello.Modello.leggi(mod / f"{k:02d}_oltre.json"))
        insieme._scrivi(g.rename({"id": "n"}).sort("n", "t"), dove / "giudizi" / f"{k:02d}.parquet")
    with ProcessPoolExecutor(3) as ex:
        e = pl.concat(list(ex.map(prova.uscite_crypto, [(root, m, occasioni, dove) for m in mesi])))
    e = c.select("id", "per", "t").join(e, on="id").filter(pl.col("uscita_ts") < blocchi.SIGILLO["crypto"]).drop("id")
    insieme._scrivi(e, dove / "esiti.parquet")
    return e
