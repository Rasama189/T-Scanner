"""“Analizza il trade”: cosa ci si può aspettare da un trade con lo stop e il target scelti da chi lo apre.

Il giudice conosce solo lo stop a 2 ATR, quindi qui c'è un modello a parte. Impara da istanti a caso, long e short, con SL
e TP a caso, seguiti sulle candele finché toccano uno dei due livelli o per 10 giorni. Dà due stime: quanto spesso chiude in
utile e quanto rende prima dei costi. I costi si tolgono dopo, con lo spread e la distanza dello stop veri.
"""
from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from ml import settings
from ml.giudice import blocchi, insieme, modello, variabili as V
from ml.giudice.esiti import ATTESA, Percorso, _Funding
from ml.giudice.modello import Stima
from ml.giudice.regole import DAY, MASSIMO

SL, TP, SENZA_TP = (0.5, 12.0), (0.5, 30.0), 0.15  # in ATR delle candele da 1 ora
COLONNE = [c for c in V.INGRESSO if c not in ("fonte", "rif", "rango")] + ["sl_atr", "tp_atr", "caso"]
PER_MESE = {"crypto": 50, "yahoo": 25, "okx": 40}
ESITO = {"id": pl.Int64, "uscita_ts": pl.Int64, "motivo": pl.String, "lordo": pl.Float64, "costo": pl.Float64}


def cartella(root: Path, gruppo: str) -> Path:
    return root / "vivo" / "analisi" / gruppo


# ------------------------------------------------------------------ esempi
def livelli(r: np.random.Generator, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Distanze di SL e TP in ATR; TP vuoto quando il trade non ne ha uno."""
    a = lambda lim: np.exp(r.uniform(np.log(lim[0]), np.log(lim[1]), n))
    sl, tp = a(SL), a(TP)
    return sl, np.where(r.random(n) < SENZA_TP, np.nan, tp)


def segui(p: Percorso, i0: int, lato: int, sl: float, tp: float | None) -> tuple[int, int, float, str] | None:
    """(candele, istante, prezzo, motivo) della prima uscita. Nella stessa candela conta lo stop. None se i dati finiscono prima."""
    k = slice(i0, int(np.searchsorted(p.ts, p.ts[i0] + MASSIMO)) + 1)
    ts, o = p.ts[k], p.o[k]
    contro, favore = (p.l[k], p.h[k]) if lato > 0 else (p.h[k], p.l[k])
    prima = lambda m: int(np.argmax(m)) if m.any() else len(ts)
    js = prima((lato * (o - sl) <= 0) | (lato * (contro - sl) <= 0))
    jt = len(ts) if tp is None else prima((lato * (o - tp) >= 0) | (lato * (favore - tp) >= 0))
    jm = prima(ts - ts[0] >= MASSIMO)
    j = min(js, jt, jm)
    if j == len(ts):
        return None
    if j == jm:
        return j, int(ts[j]), float(o[j]), "tempo"
    livello, motivo = (sl, "stop") if js <= jt else (tp, "target")
    oltre = lato * (o[j] - livello) <= 0 if motivo == "stop" else lato * (o[j] - livello) >= 0
    return (j, int(ts[j]), float(o[j]), motivo) if oltre else (j, int(p.fine[k][j]), float(livello), motivo)


def esiti(c: pl.DataFrame, p: Percorso, costo_lato: float, fine_dati: int, funding: pl.DataFrame | None = None, stima_giorno: float = 0.0,
          attesa: int = ATTESA, continuo: bool = True, orologio=None) -> pl.DataFrame:
    """`lordo` comprende il funding, `costo` è a parte; tutto in R, cioè in distanze dallo stop."""
    paga, out = _Funding(funding, p, stima_giorno), []
    fermate = p.ts[np.flatnonzero(np.diff(p.ts) > DAY)] if continuo else np.empty(0)
    for id_, t, lato, atr, sl_a, tp_a in c.select("id", "t", "lato", "atr", "sl_atr", "tp_atr").iter_rows():
        i0 = int(np.searchsorted(p.ts, t))
        if i0 >= len(p.ts) or p.ts[i0] - t > attesa or not (atr is not None and atr > 0):
            continue
        t0, px, rischio = int(p.ts[i0]), float(p.o[i0]), sl_a * atr
        if px - lato * rischio <= 0:
            continue
        u = segui(p, i0, lato, px - lato * rischio, None if tp_a is None else px + lato * tp_a * atr)
        if u is None or ((fermate >= t0) & (fermate < u[1])).any():
            continue
        f = float(paga.fino(u[1]) - paga.fino(t0)) if paga.coperto(t0, u[1]) else stima_giorno * px * (u[1] - t0) / DAY
        out.append((id_, u[1], u[3], (lato * (u[2] - px) - lato * f) / rischio, costo_lato * (px + u[2]) / rischio))
    return pl.DataFrame(out, schema=ESITO, orient="row")


def momenti(b: dict[str, pl.DataFrame], per_mese: int, seme: list[int], primo_id: int, mesi: pl.DataFrame | None = None) -> pl.DataFrame:
    """Chiusure orarie a caso, `per_mese` per ogni mese (crypto: solo i mesi in cui la moneta era fra le più scambiate)."""
    h = b["1h"].select(t="close_ts", prezzo="c").with_columns(month=pl.from_epoch("t", time_unit="ms").dt.date().dt.truncate("1mo"))
    h = h.join(mesi, on="month", how="inner") if mesi is not None else h.with_columns(rango=pl.lit(None, pl.Int64))
    r = np.random.default_rng(seme)
    parti = [x[np.sort(r.choice(x.height, min(per_mese, x.height), replace=False))] for _, x in sorted(h.partition_by("month", as_dict=True).items())]
    if not parti:
        return pl.DataFrame()
    c = pl.concat(parti).drop("month")
    sl, tp = livelli(r, c.height)
    return c.with_columns(id=pl.int_range(pl.len()) + primo_id, lato=pl.Series(r.choice([-1, 1], c.height), dtype=pl.Int64), rif=pl.lit("1h"),
                          fonte=pl.lit(None, pl.String), sl_atr=pl.Series(sl), tp_atr=pl.Series(tp).fill_nan(None))


def _con_variabili(c: pl.DataFrame, b: dict, merc: pl.DataFrame, f: pl.DataFrame | None, classe: str) -> pl.DataFrame:
    v = V.calcola(c, b, merc, f, classe).drop("fonte", "rif", "rango", "lato")
    return pl.concat([insieme._con_atr(c, b).select("id", "t", "lato", "atr", "sl_atr", "tp_atr"), v], how="horizontal")


def _crypto(a: tuple[Path, str, int]) -> pl.DataFrame:
    root, key, n = a
    u = insieme._universo(root).filter(pl.col("key") == key).select("month", rango="rank")
    merc, f = pl.read_parquet(root / "occasioni" / "crypto" / "mercato.parquet"), insieme.funding(root).filter(pl.col("key") == key)
    out = []
    for v, b in enumerate(insieme._vite(root, key)):
        c = momenti(b, PER_MESE["crypto"], [n, v, 11], (n * 10 + v) * 100_000, u)
        if c.height:
            out.append(_con_variabili(c.sort("t"), b, merc, f, "crypto").with_columns(asset=pl.lit(key), dati=pl.lit("okx")))
    return pl.concat(out) if out else pl.DataFrame()


def _segui_crypto(a: tuple[Path, date, pl.DataFrame]) -> pl.DataFrame:
    root, mese, c = a
    return pl.concat([esiti(c.filter(pl.col("asset") == key), p, **com) for key, p, com in insieme.percorsi_crypto(root, mese, c["asset"].unique().to_list())])


def _altro(w: insieme.Lavoro) -> pl.DataFrame:
    b, rotture, f = insieme.barre_altro(w)
    if b["1h"].height < 30:
        return pl.DataFrame()
    c = momenti(b, PER_MESE[w.dati], [w.n, 0, 12], w.n * 100_000)
    if w.dati == "yahoo":  # candele da un'ora: con uno stop più stretto della candela non si sa cosa sia successo prima
        c = c.with_columns(pl.col("sl_atr", "tp_atr").clip(lower_bound=1.5))
    d = _con_variabili(c.sort("t"), b, insieme._guida(w.root, w.dati), f, w.cat)
    quali, p, com = insieme.percorsi_altro(w, b, f)[0]
    e = esiti(d.filter(quali), p, **com)
    e = insieme.senza_stacchi(d.select("id", "t").join(e, on="id"), rotture, b["1h"]["close_ts"].to_list()).drop("t")
    return d.join(e, on="id").with_columns(asset=pl.lit(w.base), dati=pl.lit(w.dati))


def _finito(d: pl.DataFrame, gruppo: str) -> pl.DataFrame:
    """Aggiunge il paragone col caso e tiene solo i mesi non sigillati."""
    s = blocchi.SIGILLO[gruppo]
    return d.filter((pl.col("t") < s) & (pl.col("uscita_ts") < s)).with_columns(
        caso=pl.col("sl_atr") / (pl.col("sl_atr") + pl.col("tp_atr")), vinto=(pl.col("lordo") > pl.col("costo")).cast(pl.Float64)).sort("t", "id")


def costruisci(root: Path, gruppo: str) -> pl.DataFrame:
    if gruppo == "altri":
        with ProcessPoolExecutor(insieme.PROCESSI) as ex:
            d = pl.concat([x for x in ex.map(_altro, insieme.lavori_altri(root)) if x.height])
    else:
        keys = insieme._universo(root)["key"].unique().sort().to_list()
        with ProcessPoolExecutor(insieme.PROCESSI) as ex:
            d = pl.concat([x for x in ex.map(_crypto, [(root, k, n) for n, k in enumerate(keys)]) if x.height])
        d = d.filter(pl.col("t") < blocchi.SIGILLO[gruppo]).with_columns(mese=pl.from_epoch("t", time_unit="ms").dt.date().dt.truncate("1mo"))
        with ProcessPoolExecutor(3) as ex:
            e = pl.concat(list(ex.map(_segui_crypto, [(root, m, x.select("id", "asset", "t", "lato", "atr", "sl_atr", "tp_atr"))
                                                      for (m,), x in sorted(d.partition_by("mese", as_dict=True).items())])))
        d = d.drop("mese").join(e, on="id")
    d = _finito(d, gruppo)
    insieme._scrivi(d, cartella(root, gruppo) / "esempi.parquet")
    return d


# ------------------------------------------------------------------ modello
def allena(al: pl.DataFrame, ca: pl.DataFrame, dove: Path, scheda: dict) -> None:
    p, g = Stima(COLONNE, "binary").allena(al, ca, "vinto"), Stima(COLONNE).allena(al, ca, "lordo")
    p.salva(dove / "vince.json")
    g.salva(dove / "lordo.json")
    modello._salva(scheda | {"platt": list(modello.platt(*p.fuori)), "b": g.b, "esempi": al.height + ca.height}, dove / "scheda.json")


class Analista:
    def __init__(self, p: Stima, g: Stima, info: dict):
        self.p, self.g, self.info = p, g, info

    @classmethod
    def leggi(cls, d: Path) -> "Analista":
        return cls(Stima.leggi(d / "vince.json"), Stima.leggi(d / "lordo.json"), json.loads((d / "scheda.json").read_text(encoding="utf-8")))

    def giudica(self, d: pl.DataFrame) -> pl.DataFrame:
        return pl.DataFrame({"prob": pl.Series(modello.applica_platt(tuple(self.info["platt"]), self.p.grezza(d)), dtype=pl.Float64),
                             "lordo": pl.Series(self.g.prevedi(d), dtype=pl.Float64)})


def prova(root: Path, gruppo: str, log=print) -> pl.DataFrame:
    """Prova in avanti sugli stessi blocchi del giudice: ogni blocco è previsto da un modello che non lo ha visto."""
    d, out = pl.read_parquet(cartella(root, gruppo) / "esempi.parquet"), []
    for k, b in enumerate(blocchi.schema(gruppo)):
        al, ca, pr = blocchi.dividi(d, b)
        dove = cartella(root, gruppo) / "prova" / f"{k:02d}"
        allena(al, ca, dove, {"blocco": k})
        a = Analista.leggi(dove)
        out.append(pl.concat([pr.select("id", "asset", "dati", "t", "sl_atr", "tp_atr", "caso", "vinto", "lordo", "costo", blocco=pl.lit(k)),
                              a.giudica(pr).rename({"lordo": "previsto"})], how="horizontal"))
        log(f"blocco {k + 1}: {al.height:,} esempi, {pr.height:,} giudicati, b = {a.info['b']:.2f}")
    r = pl.concat(out)
    insieme._scrivi(r, cartella(root, gruppo) / "prova.parquet")
    return r


def definitivo(root: Path, gruppo: str) -> None:
    from ml.vivo.modelli import dividi
    d = pl.read_parquet(cartella(root, gruppo) / "esempi.parquet")
    allena(*dividi(d, blocchi.SIGILLO[gruppo]), cartella(root, gruppo) / "modello", {"gruppo": gruppo, "al": blocchi.SIGILLO[gruppo]})


# ------------------------------------------------------------------ richieste
def controlla(lato: int, prezzo: float, sl: float | None, tp: float | None) -> str | None:
    """Cosa non va nei livelli, in parole; None se vanno bene."""
    if not sl:
        return "Manca lo stop loss: senza non si sa quanto rischi."
    if lato * (prezzo - sl) <= 0:
        return f"Lo stop di un {'long' if lato > 0 else 'short'} deve stare {'sotto' if lato > 0 else 'sopra'} il prezzo d'ingresso."
    if tp and lato * (tp - prezzo) <= 0:
        return f"Il target di un {'long' if lato > 0 else 'short'} deve stare {'sopra' if lato > 0 else 'sotto'} il prezzo d'ingresso."
    return None
