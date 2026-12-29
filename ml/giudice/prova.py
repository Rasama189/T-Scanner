"""La prova in avanti: per ogni blocco i modelli imparano dal passato e giudicano mesi che non hanno mai visto.

Tre passi, ognuno salva il suo file in `data/ml/giudice/<gruppo>/`: previsioni all'ingresso, giudizi a trade aperto, esiti
con l'uscita del modello. Il periodo sigillato non si legge mai.
"""
from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from ml import settings
from ml.giudice import blocchi, insieme, modello, uscita, variabili as V
from ml.giudice.insieme import _scrivi
from ml.giudice.modello import Stima, matrice

SPINTA_MINIMA = 0.05  # R: il target iniziale sta sempre un po' oltre l'ingresso


def cartella(root: Path, gruppo: str) -> Path:
    return root / "giudice" / gruppo


def ingressi(d: pl.DataFrame, gruppo: str, colonne: list[str] = V.INGRESSO, log=lambda s: None,
             modelli: Path | None = None) -> tuple[pl.DataFrame, list[dict]]:
    """Previsioni per calibrazione e prova di ogni blocco (`uso`), e com'è andato l'allenamento."""
    d = d.with_columns(vinto=(pl.col("r_netto") > 0).cast(pl.Float64))
    out, info = [], []
    for k, b in enumerate(blocchi.schema(gruppo)):
        al, ca, pr = blocchi.dividi(d, b)
        r, p = Stima(colonne).allena(al, ca, "r_netto"), Stima(colonne, "binary").allena(al, ca, "vinto")
        q = modello.allena(matrice(al, colonne), al["mfe_r"].to_numpy(), colonne, "quantile")
        w = modello.platt(*p.fuori)
        if modelli:
            r.salva(modelli / f"{k:02d}_ingresso.json")
            p.salva(modelli / f"{k:02d}_vince.json")
            q.salva(modelli / f"{k:02d}_spinta.json")
        for uso, x in (("calibra", ca), ("prova", pr)):
            g = p.grezza(x)
            out.append(x.select("id", blocco=pl.lit(k), uso=pl.lit(uso)).with_columns(
                atteso=pl.Series(r.prevedi(x), dtype=pl.Float64), grezzo=pl.Series(r.grezza(x), dtype=pl.Float64),
                prob_grezza=pl.Series(g, dtype=pl.Float64), prob=pl.Series(modello.applica_platt(w, g), dtype=pl.Float64),
                spinta=pl.Series(np.maximum(q.prevedi(matrice(x, colonne)), SPINTA_MINIMA), dtype=pl.Float64)))
        info.append({"blocco": k, "righe": al.height, "media": r.media, "b": r.b, "platt": list(w), "importanza": r.modello.importanza(),
                     "importanza_prob": p.modello.importanza()})
        log(f"blocco {k + 1}: {al.height:,} esempi, b = {r.b:.2f}, {pr.height:,} occasioni giudicate")
    return pl.concat(out).with_row_index("n").with_columns(pl.col("n").cast(pl.Int64)), info


# ------------------------------------------------------------------ a trade aperto
def _mesi(d: pl.DataFrame) -> list[date]:
    return d.select(pl.from_epoch("t", time_unit="ms").dt.date().dt.truncate("1mo")).to_series().unique().sort().to_list()


def _altro_pieno(a: tuple[insieme.Lavoro, list[int]]) -> pl.DataFrame:
    w, ids = a
    r = insieme._altro(w, tutte=True)
    return r[1].filter(pl.col("id").is_in(ids)) if r and r[1].height else pl.DataFrame()


def tenuta_piena(root: Path, gruppo: str, log=print) -> None:
    """Tutte le chiusure di candela dei trade di calibrazione e di prova. Per imparare ne basta una su quattro, per
    simulare l'uscita servono tutte."""
    d, dove = insieme.leggi(gruppo, root=root), cartella(root, gruppo) / "tenuta"
    d = d.filter(pl.col("t") >= blocchi.schema(gruppo)[0].calibra[0])
    if gruppo == "altri":
        lavori = [(w, d.filter(pl.col("id") // 1_000_000 == w.n)["id"].to_list()) for w in insieme.lavori_altri(root)]
        with ProcessPoolExecutor(insieme.PROCESSI) as ex:
            parti = [x for x in ex.map(_altro_pieno, [x for x in lavori if x[1]]) if x.height]
        _scrivi(pl.concat(parti).sort("id", "t"), dove / "altri.parquet")
        return
    file = root / "occasioni" / "crypto" / "variabili.parquet"
    with ProcessPoolExecutor(3) as ex:
        t = pl.concat([x[1] for x in ex.map(insieme._esiti_crypto, [(root, m, file, True) for m in _mesi(d)])])
    t = t.join(d.select("id"), on="id", how="semi").sort("asset", "t")
    log(f"chiusure a trade aperto: {t.height:,}")
    tmp = dove / "_righe.parquet"
    _scrivi(t, tmp)
    with ProcessPoolExecutor(insieme.PROCESSI) as ex:
        for x in ex.map(insieme._tenuta_crypto, [(root, k, tmp) for k in t["asset"].unique().sort().to_list()]):
            _scrivi(x.with_columns(pl.col(pl.Float64).cast(pl.Float32)).sort("id", "t"), dove / f"{x['asset'][0]}.parquet")
    tmp.unlink()


def giudica(x: pl.DataFrame, s: Stima, q: modello.Modello) -> pl.DataFrame:
    """`id, t, residuo, target` per ogni momento a trade aperto."""
    g = x.select("id", "t", "r_ora").with_columns(residuo=pl.Series(s.prevedi(x)), oltre=pl.Series(q.prevedi(matrice(x, V.TENUTA))))
    return g.select("id", "t", "residuo", target=pl.col("r_ora") + pl.col("oltre").clip(lower_bound=0))


def giudizi(root: Path, gruppo: str, log=print, dove: Path | None = None, imparo: pl.DataFrame | None = None) -> list[dict]:
    """Quanto conviene restare, a ogni chiusura di candela. Un file per blocco. `dove` e `imparo`: per le idee (tappa 5)."""
    dove = dove or cartella(root, gruppo)
    imparo = (insieme.leggi(gruppo, "tenuta", root=root) if imparo is None else imparo).with_columns(oltre=pl.col("mfe_residuo") - pl.col("r_ora"))
    prev = pl.read_parquet(dove / "previsioni.parquet")
    piene, info = pl.scan_parquet(sorted((dove / "tenuta").glob("*.parquet"))), []
    for k, b in enumerate(blocchi.schema(gruppo)):
        al, ca, _ = blocchi.dividi(imparo, b)
        s = Stima(V.TENUTA).allena(al, ca, "r_residuo")
        q = modello.allena(matrice(al, V.TENUTA), al["oltre"].to_numpy(), V.TENUTA, "quantile")
        s.salva(dove / "modelli" / f"{k:02d}_residuo.json")
        q.salva(dove / "modelli" / f"{k:02d}_oltre.json")
        mio = prev.filter(pl.col("blocco") == k).select("n", "id")
        x = piene.filter((pl.col("t") >= b.calibra[0]) & pl.col("id").is_in(mio["id"].implode())).collect()
        g = mio.join(giudica(x, s, q), on="id").drop("id")
        _scrivi(g.sort("n", "t"), dove / "giudizi" / f"{k:02d}.parquet")
        info.append({"blocco": k, "righe": al.height, "media": s.media, "b": s.b, "importanza": s.modello.importanza()})
        log(f"blocco {k + 1}: {al.height:,} momenti, b = {s.b:.2f}, {x.height:,} giudizi, {(g['residuo'] < 0).mean():.0%} dicono di uscire")
    return info


def per_trade(g: pl.DataFrame, prev: pl.DataFrame) -> dict[int, uscita.Giudizio]:
    """Giudizi di ogni trade `n`; chi non ne ha tiene solo il target iniziale."""
    parti = {n: x for (n,), x in g.sort("n", "t").partition_by("n", as_dict=True).items()}
    vuoto = g.clear()
    return {n: uscita.Giudizio(sp, *(parti.get(n, vuoto)[c].to_numpy() for c in ("t", "residuo", "target")))
            for n, sp in prev.select("n", "spinta").iter_rows()}


# ------------------------------------------------------------------ esiti con l'uscita del modello
def _da_seguire(occasioni: Path, dove: Path, filtro: pl.Expr) -> tuple[pl.DataFrame, dict]:
    """Occasioni da seguire, una per riga `n` delle previsioni in `dove`, con i loro giudizi."""
    c = pl.scan_parquet(occasioni).select("id", "asset", "t", "lato", "rif", "atr").filter(filtro).collect()
    p = pl.read_parquet(dove / "previsioni.parquet").select("n", "id", "spinta").join(c, on="id")
    g = pl.scan_parquet(sorted((dove / "giudizi").glob("*.parquet"))).filter(pl.col("n").is_in(p["n"].implode())).collect()
    return p.with_columns(id="n"), per_trade(g, p)


def uscite_crypto(a: tuple[Path, date, Path, Path]) -> pl.DataFrame:
    root, mese, occasioni, dove = a
    c, g = _da_seguire(occasioni, dove, pl.from_epoch("t", time_unit="ms").dt.date().dt.truncate("1mo") == mese)
    return pl.concat([uscita.esiti(c.filter(pl.col("asset") == key), p, giudizi=g, **com)
                      for key, p, com in insieme.percorsi_crypto(root, mese, c["asset"].unique().to_list())])


def _uscite_altro(w: insieme.Lavoro) -> pl.DataFrame:
    c, g = _da_seguire(insieme._file(w.root, "altri", "ingressi", False), cartella(w.root, "altri"), pl.col("id") // 1_000_000 == w.n)
    if c.is_empty():
        return pl.DataFrame()
    b, _, f = insieme.barre_altro(w)
    return pl.concat([uscita.esiti(c.filter(quali), p, giudizi=g, **com) for quali, p, com in insieme.percorsi_altro(w, b, f)])


def uscite(root: Path, gruppo: str) -> pl.DataFrame:
    """Esiti con l'uscita del modello, per ogni riga `n` delle previsioni."""
    if gruppo == "crypto":
        d = insieme.leggi(gruppo, root=root)
        file = insieme._file(root, gruppo, "ingressi", False)
        fn, lavori, quanti = uscite_crypto, [(root, m, file, cartella(root, gruppo)) for m in _mesi(d.filter(pl.col("t") >= blocchi.schema(gruppo)[0].calibra[0]))], 3
    else:
        fn, lavori, quanti = _uscite_altro, insieme.lavori_altri(root), insieme.PROCESSI
    with ProcessPoolExecutor(quanti) as ex:
        return pl.concat([x for x in ex.map(fn, lavori) if x.height]).rename({"id": "n"}).sort("n")


def esegui(gruppo: str, passo: str, root: Path = settings.DATA, log=print) -> None:
    dove = cartella(root, gruppo)
    if passo == "ingressi":
        p, info = ingressi(insieme.leggi(gruppo, root=root), gruppo, log=log, modelli=dove / "modelli")
        _scrivi(p, dove / "previsioni.parquet")
        (dove / "ingressi.json").write_text(json.dumps(info), encoding="utf-8")
    elif passo == "tenuta":
        tenuta_piena(root, gruppo, log)
    elif passo == "giudizi":
        (dove / "giudizi.json").write_text(json.dumps(giudizi(root, gruppo, log)), encoding="utf-8")
    elif passo == "uscite":
        _scrivi(uscite(root, gruppo), dove / "uscite.parquet")
    elif passo == "orizzonti":
        from ml.giudice import orizzonti
        orizzonti.costruisci(root, gruppo, log)
        orizzonti.prevedi(root, gruppo, log)
