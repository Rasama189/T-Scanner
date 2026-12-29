"""Quanto si può prevedere la direzione a 5, 15, 60 e 240 minuti. Si misura una volta, per sapere dove cercare idee.

Stesse variabili orarie del giudice, stesso schema dei blocchi, stessi parametri. Qui non ci sono trade: solo su o giù.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from ml.giudice import blocchi, criteri, insieme, modello, variabili as V
from ml.giudice.insieme import H1, _scrivi
from ml.giudice.prova import cartella
from ml.giudice.esiti import ATTESA, Percorso
from ml.giudice.regole import MIN

MINUTI = {"crypto": (5, 15, 60, 240), "altri": (60, 240)}
COLONNE = [c for c in V.INGRESSO if c not in ("lato", "fonte", "rif")]
FIDUCIA = 0.9875  # quattro orizzonti, come nella specifica di Leo


def rendimenti(p: Percorso, t: np.ndarray, minuti: int) -> np.ndarray:
    """Dall'apertura del primo minuto dopo `t` all'ultimo prezzo entro `minuti`. Vuoto se all'inizio o alla fine mancano candele."""
    i, fine = np.searchsorted(p.ts, t), t + minuti * MIN
    j = np.searchsorted(p.fine, fine, "right") - 1
    ok = (i < len(p.ts)) & (j >= 0)
    i, j = np.minimum(i, len(p.ts) - 1), np.maximum(j, 0)
    ok &= (p.ts[i] - t <= ATTESA) & (fine - p.fine[j] <= ATTESA) & (j >= i) & (p.fine[-1] >= fine)
    return np.where(ok, p.c[j] / p.o[i] - 1, np.nan)


def _righe(b: dict[str, pl.DataFrame], sfasa: int, rango: pl.Expr) -> pl.DataFrame:
    """Una chiusura oraria ogni quattro, diversa da un asset all'altro."""
    h = b["1h"].select(t="close_ts").with_row_index("k")
    q = pl.col("k") if "dati_yahoo" in b else pl.col("t") // H1
    return h.filter((q + sfasa) % 4 == 0).select("t", lato=pl.lit(1, pl.Int64), fonte=pl.lit("idea"), rif=pl.lit("1h"), rango=rango)


def _crypto(a: tuple[Path, str, int]) -> pl.DataFrame:
    root, key, n = a
    u = insieme._universo(root).filter(pl.col("key") == key).select("month", rango="rank")
    merc = pl.read_parquet(root / "occasioni" / "crypto" / "mercato.parquet")
    f, out = insieme.funding(root).filter(pl.col("key") == key), []
    for b in insieme._vite(root, key):
        q = _righe(b, n, pl.lit(None, pl.Int64)).drop("rango").with_columns(month=pl.from_epoch("t", time_unit="ms").dt.date().dt.truncate("1mo"))
        q = q.join(u, on="month", maintain_order="left").drop("month").filter(pl.col("t") < blocchi.SIGILLO["crypto"] - 4 * H1)
        if q.height:
            out.append(pl.concat([q.select("t", asset=pl.lit(key), costo=pl.lit(2 * insieme.costo_lato(root, key.split("-")[0], "crypto"))),
                                  V.calcola(q, b, merc, f, "crypto").select(COLONNE)], how="horizontal"))
    return pl.concat(out) if out else pl.DataFrame()


def _prezzi_crypto(a: tuple[Path, date, pl.DataFrame]) -> pl.DataFrame:
    root, mese, q = a
    out = []
    for key, p, _ in insieme.percorsi_crypto(root, mese, q["asset"].unique().to_list()):
        x = q.filter(pl.col("asset") == key)
        out.append(x.with_columns(**{f"r_{m}": rendimenti(p, x["t"].to_numpy(), m) for m in MINUTI["crypto"]}))
    return pl.concat(out)


def _altro(w: insieme.Lavoro) -> pl.DataFrame:
    """Yahoo è orario: 60 e 240 minuti sono una e quattro candele di borsa aperta."""
    b, _, _ = insieme.barre_altro(w)
    q = _righe(b | {"dati_yahoo": None}, w.n // 2, pl.lit(None, pl.Int64))
    h = b["1h"].select(t="close_ts", **{f"r_{60 * k}": pl.col("c").shift(-k) / pl.col("o").shift(-1) - 1 for k in (1, 4)}, chiude=pl.col("close_ts").shift(-4))
    v = V.calcola(q, b, insieme._guida(w.root, "yahoo"), None, w.cat).select(COLONNE)
    testa = q.select("t", asset=pl.lit(w.base), costo=pl.lit(2 * insieme.costo_lato(w.root, w.base, w.cat)))
    return pl.concat([testa, v], how="horizontal").join(h, on="t", maintain_order="left").filter(pl.col("chiude") < blocchi.SIGILLO["altri"])


def costruisci(root: Path, gruppo: str, log=print) -> None:
    with ProcessPoolExecutor(insieme.PROCESSI) as ex:
        if gruppo == "crypto":
            keys = insieme._universo(root)["key"].unique().sort().to_list()
            d = pl.concat([x for x in ex.map(_crypto, [(root, k, n) for n, k in enumerate(keys)]) if x.height])
        else:
            d = pl.concat([x for x in ex.map(_altro, [w for w in insieme.lavori_altri(root) if w.dati == "yahoo"]) if x.height])
    if gruppo == "crypto":
        mese = pl.from_epoch("t", time_unit="ms").dt.date().dt.truncate("1mo")
        q = d.select("asset", "t").with_columns(_m=mese).partition_by("_m", as_dict=True)
        with ProcessPoolExecutor(3) as ex:
            r = pl.concat(list(ex.map(_prezzi_crypto, [(root, m, x.drop("_m")) for (m,), x in sorted(q.items())])))
        d = d.join(r, on=["asset", "t"]).with_columns(chiude=pl.col("t") + 4 * H1)
    _scrivi(d.with_columns(pl.col(COLONNE).exclude("classe").cast(pl.Float32)).rename({"chiude": "uscita_ts"}).sort("t", "asset"),
            cartella(root, gruppo) / "orizzonti.parquet")
    log(f"orizzonti: {d.height:,} momenti")


def prevedi(root: Path, gruppo: str, log=print) -> None:
    d, parti = pl.read_parquet(cartella(root, gruppo) / "orizzonti.parquet"), []
    for m in MINUTI[gruppo]:
        x = d.filter(pl.col(f"r_{m}").is_finite() & (pl.col(f"r_{m}") != 0)).with_columns(rend=f"r_{m}")
        for k, b in enumerate(blocchi.schema(gruppo)):
            al, ca, pr = blocchi.dividi(x, b)
            mod = modello.allena(modello.matrice(al, COLONNE), (al["rend"] > 0).to_numpy(), COLONNE, "binary")
            soglia = np.quantile(np.abs(mod.prevedi(modello.matrice(ca, COLONNE)) - 0.5), 0.9)
            p = mod.prevedi(modello.matrice(pr, COLONNE))
            parti.append(pr.select("t", "asset", "rend", "costo", minuti=pl.lit(m), blocco=pl.lit(k)).with_columns(p=pl.Series(p), sicura=pl.Series(np.abs(p - 0.5) >= soglia)))
        log(f"orizzonte {m} minuti fatto: {x.height:,} momenti")
    _scrivi(pl.concat(parti), cartella(root, gruppo) / "orizzonti_previsti.parquet")


def riassumi(d: pl.DataFrame) -> dict[str, float]:
    """`pareggio`: quota da indovinare perché il movimento medio paghi i costi. `cattura`: movimento medio guadagnato, prima dei costi."""
    segno = pl.when(pl.col("p") >= 0.5).then(1).otherwise(-1)
    d = d.with_columns(preso=segno * pl.col("rend")).with_columns(giusta=(pl.col("preso") > 0).cast(pl.Float64))
    s, mov = d.filter("sicura"), d["rend"].abs().mean()
    basso, alto = criteri.intervallo(d["giusta"].to_numpy(), d["t"].to_numpy(), FIDUCIA)
    bs, as_ = criteri.intervallo(s["giusta"].to_numpy(), s["t"].to_numpy(), FIDUCIA) if s.height else (float("nan"),) * 2
    return {"righe": d.height, "indovinate": d["giusta"].mean(), "basso": basso, "alto": alto, "pareggio": 0.5 + d["costo"].mean() / (2 * mov),
            "movimento": mov, "cattura": d["preso"].mean(), "costo": d["costo"].mean(), "righe_sicure": s.height,
            "indovinate_sicure": s["giusta"].mean(), "basso_sicure": bs, "alto_sicure": as_,
            "pareggio_sicure": 0.5 + s["costo"].mean() / (2 * s["rend"].abs().mean()) if s.height else None, "cattura_sicure": s["preso"].mean()}


def misura(root: Path, gruppo: str) -> pl.DataFrame:
    d = pl.read_parquet(cartella(root, gruppo) / "orizzonti_previsti.parquet")
    return pl.DataFrame([{"minuti": m} | riassumi(x) for (m,), x in sorted(d.partition_by("minuti", as_dict=True).items())])
