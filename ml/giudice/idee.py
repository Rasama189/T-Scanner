"""Le idee proprie del giudice (tappa 5): a ogni chiusura della candela lunga, un long e uno short su ogni asset, senza
aspettare un segnale dello scanner. Regole e criterio di ammissione sono nel piano della tappa 5, fissati prima dei risultati.

Tutto il resto è quello della tappa 3: variabili, modelli, blocchi, uscite, costi, conto. I mesi sigillati non si toccano:
per quei mesi non si calcola nemmeno l'esito.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from ml import settings
from ml.giudice import blocchi, candidati, casuali, conto, criteri, esiti, insieme, modello, prova, variabili as V, verdetto
from ml.giudice.insieme import _scrivi

FONTE = "idea"
RIF = {"crypto": "4h"}  # gli altri asset non hanno candele da 4 ore: si usa la giornata
UNA_SU = {"crypto": 8, "altri": 4}
SOGLIA = 0.05
PROCESSI = 4  # con tutte le idee in memoria di più riempirebbe la RAM


def cartella(root: Path, gruppo: str) -> Path:
    return root / "giudice" / "idee" / gruppo


# ------------------------------------------------------------------ candidati
def primo_id(n: int) -> int:
    return 1_000_000_000 + n * 1_000_000


def trova(barre: dict[str, pl.DataFrame], classe: str, key: str | None = None, universo: pl.DataFrame | None = None) -> pl.DataFrame:
    rif = RIF.get(classe, "1d")
    d = barre[rif].select(t="close_ts", prezzo="c")
    c = pl.concat([d.select("t", lato=pl.lit(lato, pl.Int64), fonte=pl.lit(FONTE), rif=pl.lit(rif), prezzo="prezzo") for lato in (1, -1)]).sort("t", "lato", descending=[False, True])
    return candidati.nell_universo(c, key, universo) if universo is not None else c.with_columns(rango=pl.lit(None, pl.Int64))


def sorteggiata(gruppo: str) -> pl.Expr:
    """Le idee da cui si impara: una ogni tante, sempre le stesse."""
    return (pl.col("id") * 2_654_435_761 % 4_294_967_296 // 65_536) % UNA_SU[gruppo] == 0


# ------------------------------------------------------------------ costruzione
def _idee_crypto(a: tuple[Path, str, int]) -> int:
    root, key, n = a
    u, merc, f = insieme._universo(root), pl.read_parquet(root / "occasioni" / "crypto" / "mercato.parquet"), insieme.funding(root).filter(pl.col("key") == key)
    out = []
    for v, b in enumerate(insieme._vite(root, key)):
        c = trova(b, "crypto", key, u).filter(pl.col("t") < blocchi.SIGILLO["crypto"])
        if c.height:
            c = insieme._con_atr(c, b)
            out.append(pl.concat([c.select("t", "atr", "prezzo", vita=pl.lit(v)), V.calcola(c, b, merc, f, "crypto")], how="horizontal"))
    if not out:
        return 0
    d = pl.concat(out).filter(pl.col("atr") > 0)
    d = d.select(id=pl.int_range(pl.len()) + primo_id(n), asset=pl.lit(key), dati=pl.lit("okx"), *(pl.col(x) for x in d.columns))
    # prezzi e ATR restano a 64 bit: servono per i conti, non per il giudizio
    d = d.with_columns(pl.col(c).cast(pl.Float32) for c, t in d.schema.items() if t == pl.Float64 and c not in ("atr", "prezzo"))
    _scrivi(d, cartella(root, "crypto") / "idee" / f"{key}.parquet")
    return d.height


def _segui_crypto(a: tuple[Path, date, Path]) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Esiti di un mese; per imparare quando uscire basta un momento ogni quattro."""
    e, t = insieme._esiti_crypto((*a, True))
    return e, t.filter((pl.col("t") // 14_400_000 + pl.col("id")) % 4 == 0)


def _tutte(root: Path, gruppo: str) -> pl.LazyFrame:
    return pl.scan_parquet(sorted((cartella(root, gruppo) / "idee").glob("*.parquet")))


def _segui(root: Path, file: Path, fn, tenuta: Path) -> pl.DataFrame:
    """Esiti con l'uscita di controllo delle idee in `file`; i momenti a trade aperto, con le variabili, in `tenuta/<asset>`."""
    mesi = prova._mesi(pl.read_parquet(file, columns=["t"]))
    with ProcessPoolExecutor(3) as ex:
        r = list(ex.map(fn, [(root, m, file) for m in mesi]))
    e, t = pl.concat([x[0] for x in r]), pl.concat([x[1] for x in r]).sort("asset", "t")
    righe = tenuta.parent / f"_{tenuta.name}.parquet"
    _scrivi(t, righe)
    with ProcessPoolExecutor(PROCESSI) as ex:
        for x in ex.map(insieme._tenuta_crypto, [(root, k, righe) for k in t["asset"].unique().sort().to_list()]):
            if x.height:
                _scrivi(x.with_columns(pl.col(pl.Float64).cast(pl.Float32)).sort("id", "t"), tenuta / f"{x['asset'][0]}.parquet")
    righe.unlink()
    return e


def _tutti_i_momenti(a: tuple[Path, date, Path]) -> tuple[pl.DataFrame, pl.DataFrame]:
    return insieme._esiti_crypto((*a, True))


def _idee_altro(w: insieme.Lavoro) -> int:
    b, rotture, f = insieme.barre_altro(w)
    if b["1h"].height < 30 or b["1d"].height < 30:
        return 0
    c = insieme._con_atr(trova(b, w.cat).filter(pl.col("t") < blocchi.SIGILLO["altri"]), b).filter(pl.col("atr") > 0)
    c = c.with_columns(id=pl.int_range(pl.len()) + primo_id(w.n))
    if c.is_empty():
        return 0
    v = V.calcola(c, b, insieme._guida(w.root, w.dati), f, w.cat)
    e = pl.concat([esiti.calcola(c.filter(quali), p, chiusure={}, **com)[0] for quali, p, com in insieme.percorsi_altro(w, b, f)])
    e = insieme.senza_stacchi(c.select("id", "t").join(e, on="id"), rotture, b["1h"]["close_ts"].to_list()).drop("t")
    d = pl.concat([c.select("id", asset=pl.lit(w.base), dati=pl.lit(w.dati), t="t", atr="atr", prezzo="prezzo"), v], how="horizontal").join(e, on="id")
    d = d.filter(pl.col("uscita_ts") < blocchi.SIGILLO["altri"])
    if d.height:
        _scrivi(d, cartella(w.root, "altri") / "idee" / f"{w.base}_{w.dati}.parquet")
    return d.height


def costruisci(root: Path, gruppo: str, log=print) -> None:
    dove = cartella(root, gruppo)
    if gruppo == "altri":
        with ProcessPoolExecutor(PROCESSI) as ex:
            log(f"idee: {sum(ex.map(_idee_altro, insieme.lavori_altri(root))):,}")
        return
    keys = insieme._universo(root)["key"].unique().sort().to_list()
    with ProcessPoolExecutor(PROCESSI) as ex:
        log(f"idee: {sum(ex.map(_idee_crypto, [(root, k, n) for n, k in enumerate(keys)])):,}")
    campione = dove / "campione.parquet"
    _scrivi(_tutte(root, gruppo).filter(sorteggiata(gruppo)).collect().sort("t", "id"), campione)
    e = _segui(root, campione, _segui_crypto, dove / "imparo")
    d = pl.read_parquet(campione).join(e, on="id").filter(pl.col("uscita_ts") < blocchi.SIGILLO[gruppo])
    _scrivi(d.sort("t", "id"), campione)
    log(f"campione da cui imparare: {d.height:,}")


# ------------------------------------------------------------------ prova in avanti
def giudica_ingressi(campione: pl.DataFrame, leggi: Callable[[int, int], pl.DataFrame], gruppo: str, modelli: Path, log=lambda s: None, soglia: float = SOGLIA) -> pl.DataFrame:
    """Modelli allenati sul campione, poi il voto a tutte le idee di ogni blocco di prova. Restano quelle sopra la soglia,
    più quelle del campione, che dicono come vanno le idee in generale."""
    p, info = prova.ingressi(campione, gruppo, log=log, modelli=modelli)
    out, sorte = [p.drop("n").filter(pl.col("uso") == "calibra")], sorteggiata(gruppo)
    for k, b in enumerate(blocchi.schema(gruppo)):
        x = leggi(*b.prova)
        r, q, s = modello.Stima.leggi(modelli / f"{k:02d}_ingresso.json"), modello.Stima.leggi(modelli / f"{k:02d}_vince.json"), modello.Modello.leggi(modelli / f"{k:02d}_spinta.json")
        colonna = lambda v: pl.Series(v, dtype=pl.Float64)
        x = x.with_columns(blocco=pl.lit(k), uso=pl.lit("prova"), atteso=colonna(r.prevedi(x)))
        buone = x.filter((pl.col("atteso") >= soglia) | sorte)
        g = q.grezza(buone)
        out.append(buone.select("id", "blocco", "uso", "atteso").with_columns(
            grezzo=colonna(r.grezza(buone)), prob_grezza=colonna(g), prob=colonna(modello.applica_platt(tuple(info[k]["platt"]), g)),
            spinta=colonna(np.maximum(s.prevedi(modello.matrice(buone, V.INGRESSO)), prova.SPINTA_MINIMA))).select(p.drop("n").columns))
        log(f"blocco {k + 1}: {x.height:,} idee, {(x['atteso'] >= soglia).sum():,} sopra la soglia")
        info[k] |= {"idee": x.height, "sopra": int((x["atteso"] >= soglia).sum())}
    (modelli.parent / "ingressi.json").write_text(json.dumps(info), encoding="utf-8")
    return pl.concat(out).with_row_index("n").with_columns(pl.col("n").cast(pl.Int64))


def giudica(root: Path, gruppo: str, log=print) -> None:
    dove = cartella(root, gruppo)
    leggi = lambda a, z: _tutte(root, gruppo).filter(pl.col("t").is_between(a, z, closed="left")).collect()
    campione = pl.read_parquet(dove / "campione.parquet") if gruppo == "crypto" else _tutte(root, gruppo).filter(sorteggiata(gruppo)).collect().sort("t", "id")
    p = giudica_ingressi(campione, leggi, gruppo, dove / "modelli", log)
    _scrivi(p, dove / "previsioni.parquet")


def esci(root: Path, log=print) -> None:
    """Crypto: esiti con l'uscita di controllo e con quella del modello, per le idee scelte."""
    dove = cartella(root, "crypto")
    p = pl.read_parquet(dove / "previsioni.parquet")
    scelte = dove / "scelte.parquet"
    _scrivi(_tutte(root, "crypto").filter(pl.col("id").is_in(p["id"].unique().implode())).collect().sort("t", "id"), scelte)
    e = _segui(root, scelte, _tutti_i_momenti, dove / "tenuta")
    _scrivi(e, dove / "controllo.parquet")
    log(f"idee seguite: {e.height:,}")
    prova.giudizi(root, "crypto", log, dove, pl.read_parquet(sorted((dove / "imparo").glob("*.parquet"))))
    with ProcessPoolExecutor(3) as ex:
        u = pl.concat(list(ex.map(prova.uscite_crypto, [(root, m, scelte, dove) for m in prova._mesi(pl.read_parquet(scelte, columns=["t"]))])))
    _scrivi(u.rename({"id": "n"}).sort("n"), dove / "uscite.parquet")


# ------------------------------------------------------------------ verdetto
def ammessa(prima: list[criteri.Criterio], dopo: list[criteri.Criterio]) -> bool:
    """Regola fissata nel piano: più criteri superati, nessuno perso, limite basso del rendimento più alto."""
    a, z = ({c.numero for c in x if c.passa} for x in (prima, dopo))
    return len(z) > len(a) and a <= z and dopo[0].valore["basso"] > prima[0].valore["basso"]


def carica(root: Path, gruppo: str) -> pl.DataFrame:
    """Idee giudicate con il loro esito, nella stessa forma di `verdetto.carica`, già con l'uscita che vale per il gruppo."""
    dove, base = cartella(root, gruppo), ["id", "asset", "dati", "t", "lato", "fonte", "rif", "atr"]
    p = pl.read_parquet(dove / "previsioni.parquet")
    c = _tutte(root, gruppo).filter(pl.col("id").is_in(p["id"].unique().implode()))
    if gruppo == "altri":
        return p.join(c.select(*base, *verdetto.ESITO).collect(), on="id").sort("t", "id")
    u = pl.read_parquet(dove / "uscite.parquet").select("n", *(pl.col(x).alias(f"m_{x}") for x in verdetto.ESITO))
    d = p.join(c.select(base).collect(), on="id").join(pl.read_parquet(dove / "controllo.parquet").select("id", *verdetto.ESITO), on="id").join(u, on="n")
    d = d.filter((pl.col("uscita_ts") < blocchi.SIGILLO[gruppo]) & (pl.col("m_uscita_ts") < blocchi.SIGILLO[gruppo]))
    return verdetto.con_uscita_del_modello(d.with_columns(r_modello="m_r_netto").sort("t", "id"))


def segnali(root: Path, gruppo: str) -> pl.DataFrame:
    """Le occasioni di prova della tappa 3, con l'uscita scelta allora."""
    d = verdetto.carica(root, gruppo)
    d = verdetto.con_uscita_del_modello(d) if gruppo == "crypto" else d
    return d.filter(pl.col("uso") == "prova")


def _a_caso(root: Path, gruppo: str, presi: pl.DataFrame, nome: str) -> pl.DataFrame:
    """Ingressi a caso per i trade presi, ognuno con i modelli della sua fonte."""
    out = []
    for e_idea, x in ((True, presi.filter(pl.col("fonte") == FONTE)), (False, presi.filter(pl.col("fonte") != FONTE))):
        if x.is_empty():
            continue
        if gruppo == "altri":
            out.append(casuali.pesca(root, gruppo, x))
        else:
            mod = (cartella(root, gruppo) if e_idea else prova.cartella(root, gruppo)) / "modelli"
            out.append(casuali.pesca_col_modello(root, x, mod=mod, dove=cartella(root, gruppo) / "casuali" / f"{nome}_{'idee' if e_idea else 'segnali'}"))
    return pl.concat([x.select("per", "r_netto") for x in out])


def confronta(root: Path, gruppo: str, log=print) -> dict:
    """I 7 criteri con i soli segnali, con segnali e idee, e con le sole idee."""
    n, dati = len(blocchi.schema(gruppo)), "okx" if gruppo == "crypto" else "yahoo"
    s, i = (x.filter(pl.col("dati") == dati) for x in (segnali(root, gruppo), carica(root, gruppo).filter(pl.col("uso") == "prova")))
    colonne = [c for c in s.columns if c in i.columns]
    insieme_ = pl.concat([s.select(colonne), i.select(colonne)], how="vertical_relaxed")
    sorte = i.filter(sorteggiata(gruppo))
    tutti_s, tutti_i, libero = float(s["r_netto"].mean()), float(sorte["r_netto"].mean()), verdetto.senza_giudice(s)[0]
    out = {"gruppo": gruppo, "blocchi": n, "idee": i, "sorte": sorte, "tutti_idee": tutti_i, "tutti_segnali": tutti_s, "prove": {}}
    for nome, d, tutti in (("segnali", s, tutti_s), ("insieme", insieme_, max(tutti_s, tutti_i)), ("idee", i.select(colonne), tutti_i)):
        presi = conto.simula(d)
        if nome == "segnali" and gruppo == "crypto":
            e = pl.read_parquet(prova.cartella(root, gruppo) / "casuali" / "esiti.parquet")
            assert set(e["per"]) <= set(presi["id"]), "i soli segnali non sono quelli della tappa 3"
        else:
            e = _a_caso(root, gruppo, presi, nome) if presi.height else pl.DataFrame(schema={"per": pl.Int64, "r_netto": pl.Float64})
        c = criteri.valuta(presi, n, tutti, libero, casuali.simulazioni(e))
        out["prove"][nome] = {"presi": presi, "criteri": c}
        log(f"{nome}: {presi.height} trade, {sum(x.passa for x in c)} criteri su 7")
    out["ammessa"] = ammessa(out["prove"]["segnali"]["criteri"], out["prove"]["insieme"]["criteri"])
    return out


def controlli(root: Path, log=print) -> None:
    """Esiti mescolati e uscite rifatte minuto per minuto, sulle idee crypto: cercano errori prima di credere ai risultati."""
    from ml.giudice import controlli3
    dove = cartella(root, "crypto")
    d = carica(root, "crypto").filter((pl.col("uso") == "prova") & (pl.col("m_motivo") != "fuori listino"))
    out = {"uscite": controlli3.uscite_rifatte(root, d, dove=dove)}
    log(f"uscite rifatte: {out['uscite']}")
    c = pl.read_parquet(dove / "campione.parquet")
    out["mescolati"] = controlli3.mescolati(c.filter(pl.col("id") // 2 % 3 == 0), "crypto")
    log(f"mescolati: {out['mescolati']}")
    (root / "giudice" / "idee" / "controlli.json").write_text(json.dumps(out), encoding="utf-8")


PASSI = ("idee", "ingressi", "uscite", "controlli")


def esegui(gruppo: str, passo: str, root: Path = settings.DATA, log=print) -> None:
    insieme.PROCESSI = PROCESSI
    if passo == "idee":
        costruisci(root, gruppo, log)
    elif passo == "ingressi":
        giudica(root, gruppo, log)
    elif gruppo == "crypto":
        (esci if passo == "uscite" else controlli)(root, log)
