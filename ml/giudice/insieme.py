"""Applica candidati, variabili ed esiti a tutto l'archivio e salva gli esempi da cui imparerà il giudice.

Gli esempi del periodo sigillato stanno in file a parte: `leggi` li restituisce solo se richiesti, e lo annota.
"""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import polars as pl

from backend.scanner.triple_rsi import adjust_splits, split_factor
from ml import settings
from ml.dati import bars, borsa, serie, spreads, yahoo
from ml.dati.serie import COLONNE, DAY, H1, H4
from ml.giudice import blocchi, candidati, costi, esiti, regole, variabili

_ms = lambda *a: int(datetime(*a, tzinfo=timezone.utc).timestamp() * 1000)
FINE_DATI = _ms(2026, 12, 27, 16)
INIZIO_CRYPTO, INIZIO_ALTRI = _ms(2021, 9, 1), _ms(2026, 1, 15)
FUORI_YAHOO = ("US500", "US100", "BZ")  # i primi due sono doppioni di QQQ e SPY; il Brent di Yahoo alterna due scadenze
ATTESA_BORSA = 5 * DAY  # un ponte festivo
STACCO_CANDELE = 20
PROCESSI = 8
CHIAVI = ["id", "asset", "dati", "t"]


# ------------------------------------------------------------------ archivio degli esempi
def _file(root: Path, gruppo: str, cosa: str, sigillato: bool) -> Path:
    return root / "occasioni" / gruppo / f"{cosa}{'_sigillo' if sigillato else ''}.parquet"


def _scrivi(d: pl.DataFrame, p: Path) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    d.write_parquet(tmp)
    tmp.replace(p)


def salva(d: pl.DataFrame, gruppo: str, cosa: str, root: Path = settings.DATA) -> None:
    dentro = (pl.col("t") >= blocchi.SIGILLO[gruppo]) | (pl.col("uscita_ts") >= blocchi.SIGILLO[gruppo])
    _scrivi(d.filter(~dentro), _file(root, gruppo, cosa, False))
    _scrivi(d.filter(dentro), _file(root, gruppo, cosa, True))


def leggi(gruppo: str, cosa: str = "ingressi", sigillo: bool = False, root: Path = settings.DATA) -> pl.DataFrame:
    """Esempi di un gruppo ("crypto" o "altri"). Il periodo sigillato si apre una volta sola, alla fine della tappa 3."""
    d = pl.read_parquet(_file(root, gruppo, cosa, False))
    if not sigillo:
        return d
    with open(root / "sigillo_aperto.txt", "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {gruppo} {cosa}\n")
    return pl.concat([d, pl.read_parquet(_file(root, gruppo, cosa, True))])


# ------------------------------------------------------------------ correzioni
def senza_stacchi(e: pl.DataFrame, stacchi: list[int], chiusure: list[int]) -> pl.DataFrame:
    """Via i trade che attraversano uno stacco di prezzo o che lo hanno nelle 20 candele prima."""
    ch = pl.Series(chiusure, dtype=pl.Int64)
    for s in stacchi:
        i = ch.search_sorted(s, "right") + STACCO_CANDELE
        libero = ch[min(i, len(ch) - 1)]
        e = e.filter(~((pl.col("t") < libero) & (pl.col("uscita_ts") > s)))
    return e


def senza_split(d: pl.DataFrame) -> tuple[pl.DataFrame, list[int]]:
    """Candele OKX riportate alla scala di oggi (OKX non corregge gli split) e istanti degli split. OKX può farli a borsa
    chiusa: conta la chiusura della candela prima, da lì in poi il prezzo può essere già quello nuovo."""
    c, chiude = d["c"].to_list(), d["close_ts"].to_list()
    quando = [chiude[i - 1] for i in range(1, len(c)) if split_factor(c[i - 1], c[i])]
    if not quando:
        return d, []
    r = adjust_splits([list(x) for x in d.select("ts", "o", "h", "l", "c", "vol").rows()])
    x = pl.DataFrame(r, schema=["ts", "o", "h", "l", "c", "vol"], orient="row").with_columns(pl.col("ts").cast(pl.Int64), close_ts=d["close_ts"])
    return x.select(COLONNE), quando


def dirada(t: pl.DataFrame) -> pl.DataFrame:
    """Con la candela da 1 ora le decisioni sono tante e quasi uguali: se ne tiene una su quattro."""
    return t.filter((pl.col("rif") != "1h") | ((pl.col("t") // H1 + pl.col("id")) % 4 == 0))


# ------------------------------------------------------------------ dati comuni
def _universo(root: Path) -> pl.DataFrame:
    return pl.read_parquet(root / "universo.parquet")


def funding(root: Path) -> pl.DataFrame:
    p = root / "serie" / "funding.parquet"
    if not p.exists():
        keys = _universo(root)["key"].unique().to_list() + [f"{b}-USDT-SWAP" for b in pl.read_parquet(root / "non_crypto.parquet")["base"]]
        d = bars.scan(sorted((root / "okx" / "funding").glob("*.parquet")), keys).select("key", "ts", "rate").collect()
        _scrivi(d.unique(["key", "ts"]).sort("key", "ts"), p)
    return pl.read_parquet(p)


def stima_giorno(f: pl.DataFrame) -> float:
    """Funding di una giornata qualsiasi: la mediana di quelle osservate."""
    return float(f.group_by("key", pl.col("ts") // DAY).agg(pl.col("rate").sum())["rate"].median() or 0.0)


def _classi(root: Path) -> dict[str, str]:
    return dict(pl.read_parquet(root / "non_crypto.parquet").select("base", "cat").iter_rows())


@lru_cache(1)
def _costi(root: Path) -> tuple[dict, dict, dict]:
    return (*costi.spread(spreads.medians(root / "spread.db"), _classi(root)), settings.load()["costi"])


def costo_lato(root: Path, asset: str, classe: str) -> float:
    per_asset, riserva, cfg = _costi(root)
    return costi.lato(per_asset.get(asset, riserva[classe]), cfg)


def _con_atr(c: pl.DataFrame, b: dict[str, pl.DataFrame]) -> pl.DataFrame:
    """ATR in percentuale della candela di riferimento chiusa per ultima, riportato sul prezzo del segnale."""
    parti = []
    for (rif,), x in c.partition_by("rif", as_dict=True, maintain_order=True).items():
        t = b[rif].select("close_ts", _a=variabili.atr(b[rif]) / b[rif]["c"])
        parti.append(x.sort("t").join_asof(t, left_on="t", right_on="close_ts", strategy="backward").drop("close_ts", strict=False))
    return pl.concat(parti).with_columns(atr=pl.col("_a") * pl.col("prezzo")).drop("_a").sort("t", "fonte", "lato") if parti else c.with_columns(atr=pl.lit(None, pl.Float64))


def _barre(q: pl.DataFrame) -> dict[str, pl.DataFrame]:
    return {"15m": q, "1h": serie.allunga(q, H1), "4h": serie.allunga(q, H4), "1d": serie.allunga(q, DAY)}


def _unisci(e: pl.DataFrame, t: pl.DataFrame, c: pl.DataFrame, tutte: bool = False) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Righe di tenuta con ciò che serve alle variabili: una su quattro per imparare, `tutte` per simulare l'uscita."""
    t = t.join(c.drop("t", "atr"), on="id").join(e.select("id", "uscita_ts"), on="id")
    return c.join(e, on="id"), t if tutte else dirada(t)


# ------------------------------------------------------------------ crypto
def _periodo(u: pl.DataFrame, key: str) -> tuple[int, int]:
    m = u.filter(pl.col("key") == key)["month"]
    a, z = m.min(), (m.max() + timedelta(32)).replace(day=1)
    return max(INIZIO_CRYPTO, _ms(a.year, a.month, 1) - variabili.STORIA_GIORNI * DAY), min(FINE_DATI, _ms(z.year, z.month, 1) + 11 * DAY)


def _vite(root: Path, key: str) -> list[dict[str, pl.DataFrame]]:
    return [_barre(v) for v in serie.vite(serie.crypto(root, key, *_periodo(_universo(root), key)))]


def _ore_crypto(a: tuple[Path, str]) -> pl.DataFrame:
    root, key = a
    m = _universo(root).filter(pl.col("key") == key)["month"].to_list()
    d = pl.concat([b["1h"].select("ts", "close_ts", "c") for b in _vite(root, key)])
    dentro = pl.from_epoch("ts", time_unit="ms").dt.date().dt.truncate("1mo").is_in(m)
    return d.with_columns(dentro=dentro)


def _occasioni_crypto(a: tuple[Path, str, int]) -> pl.DataFrame:
    root, key, n = a
    u, merc = _universo(root), pl.read_parquet(root / "occasioni" / "crypto" / "mercato.parquet")
    f = funding(root).filter(pl.col("key") == key)
    out = []
    for v, b in enumerate(_vite(root, key)):
        c = candidati.nell_universo(candidati.trova(b, "crypto"), key, u)
        if c.is_empty():
            continue
        c = _con_atr(c, b)
        out.append(pl.concat([c.select("t", "atr", "prezzo", vita=pl.lit(v)), variabili.calcola(c, b, merc, f, "crypto")], how="horizontal"))
    if not out:
        return pl.DataFrame()
    d = pl.concat(out)
    return d.select(id=pl.int_range(pl.len()) + n * 1_000_000, asset=pl.lit(key), dati=pl.lit("okx"), *(pl.col(x) for x in d.columns))


def percorsi_crypto(root: Path, mese: date, keys: list[str]):
    """(moneta, candele da 1 minuto, opzioni per `esiti.calcola`) per le occasioni nate in un mese."""
    da, z = _ms(mese.year, mese.month, 1), (mese + timedelta(32)).replace(day=1)
    f = funding(root)
    stima = stima_giorno(f.filter(pl.col("key").is_in(_universo(root)["key"].unique().to_list())))
    m1 = bars.load(root, da, min(_ms(z.year, z.month, 1) + 11 * DAY, FINE_DATI), keys)
    for (key,), x in m1.partition_by("key", as_dict=True).items():
        yield key, esiti.Percorso.da(x), dict(funding=f.filter(pl.col("key") == key), costo_lato=costo_lato(root, key.split("-")[0], "crypto"),
                                              fine_dati=FINE_DATI, stima_giorno=stima)


def _esiti_crypto(a: tuple[Path, date, Path, bool]) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Un mese di occasioni, seguite sulle candele da 1 minuto."""
    root, mese, file, tutte = a
    da, z = _ms(mese.year, mese.month, 1), (mese + timedelta(32)).replace(day=1)
    fine = _ms(z.year, z.month, 1)
    c = (pl.scan_parquet(file).filter(pl.col("t").is_between(da, fine, closed="left"))
         .select("id", "asset", "t", "lato", "fonte", "rif", "atr", "rango", "vita").collect())
    griglia = {n: pl.int_range(da, fine + 12 * DAY, ms, eager=True).to_numpy() for n, ms in (("1h", H1), ("4h", H4), ("1d", DAY))}
    es, te = [], []
    for key, p, com in percorsi_crypto(root, mese, c["asset"].unique().to_list()):
        cc = c.filter(pl.col("asset") == key)
        e, t = _unisci(*esiti.calcola(cc, p, chiusure=griglia, **com), cc, tutte)
        es.append(e.select(esiti.ESITI.keys()))
        te.append(t)
    return pl.concat(es), pl.concat(te)


def _tenuta_crypto(a: tuple[Path, str, Path]) -> pl.DataFrame:
    root, key, file = a
    q = pl.scan_parquet(file).filter(pl.col("asset") == key).collect()
    merc, f = pl.read_parquet(root / "occasioni" / "crypto" / "mercato.parquet"), funding(root).filter(pl.col("key") == key)
    out = []
    for v, b in enumerate(_vite(root, key)):
        x = q.filter(pl.col("vita") == v)
        if x.height:
            out.append(_riga_tenuta(x, variabili.calcola(x, b, merc, f, "crypto")))
    return pl.concat(out) if out else pl.DataFrame()


def _riga_tenuta(q: pl.DataFrame, v: pl.DataFrame) -> pl.DataFrame:
    altri = [c for c in q.columns if c not in v.columns and c not in ("vita", "prezzo")]
    return pl.concat([q.select(altri), v], how="horizontal")


def costruisci_crypto(root: Path, log) -> None:
    cart = root / "occasioni" / "crypto"
    keys = _universo(root)["key"].unique().sort().to_list()
    funding(root)
    with ProcessPoolExecutor(PROCESSI) as ex:
        btc = pl.concat([b["1h"] for b in _vite(root, "BTC-USDT-SWAP")])
        _scrivi(variabili.mercato(btc, list(ex.map(_ore_crypto, [(root, k) for k in keys]))), cart / "mercato.parquet")
        log("mercato pronto")
        d = [x for x in ex.map(_occasioni_crypto, [(root, k, n) for n, k in enumerate(keys)]) if x.height]
        d = pl.concat(d).sort("t", "id")
        _scrivi(d, cart / "variabili.parquet")
        log(f"occasioni crypto: {d.height:,}")
        mesi = [(root, m, cart / "variabili.parquet", False) for m in _universo(root)["month"].unique().sort().to_list()]
    with ProcessPoolExecutor(3) as ex:
        r = list(ex.map(_esiti_crypto, mesi))
    e, t = pl.concat([x[0] for x in r]), pl.concat([x[1] for x in r])
    log(f"esiti crypto: {e.height:,}, righe di tenuta: {t.height:,}")
    _scrivi(t.sort("asset", "t"), cart / "_tenuta.parquet")
    salva(d.join(e, on="id").sort("t", "id"), "crypto", "ingressi", root)
    with ProcessPoolExecutor(PROCESSI) as ex:
        t = pl.concat([x for x in ex.map(_tenuta_crypto, [(root, k, cart / "_tenuta.parquet") for k in keys]) if x.height])
    salva(t.sort("t", "id"), "crypto", "tenuta", root)
    (cart / "_tenuta.parquet").unlink()


# ------------------------------------------------------------------ azioni, ETF, materie prime
def barre_yahoo(root: Path, base: str, cat: str) -> dict[str, pl.DataFrame]:
    h = borsa.pulisci(pl.read_parquet(yahoo.path(base, "1h", root)), cat)
    g = yahoo.path(base, "1d", root)
    if cat == "azioni" and g.exists():
        d = pl.read_parquet(g).with_columns(close_ts=pl.col("ts") // DAY * DAY + DAY).select(COLONNE)
        return {"1h": h, "1d": d}
    return {"1h": h, "1d": borsa.giorni(h)}


def barre_okx(root: Path, base: str) -> tuple[dict[str, pl.DataFrame], list[int]]:
    b = borsa.okx(root, base, INIZIO_ALTRI, FINE_DATI)
    h, split = senza_split(b["1h"])
    return {"15m": senza_split(b["15m"])[0], "1h": h, "1d": borsa.giorni(h)}, split


def _guida(root: Path, dati: str) -> pl.DataFrame:
    p = root / "occasioni" / "altri" / f"mercato_{dati}.parquet"
    if not p.exists():
        az = [b for b, c in _classi(root).items() if c == "azioni" and b not in FUORI_YAHOO]
        if dati == "yahoo":
            tutte = {b: barre_yahoo(root, b, "azioni")["1h"] for b in az if yahoo.path(b, "1h", root).exists()}
        else:
            tutte = {b: barre_okx(root, b)[0]["1h"] for b in az if yahoo.path(b, "1h", root).exists()}
        _scrivi(variabili.mercato(tutte["SPY"], [x for x in tutte.values() if x.height], variabili.ore_al_giorno("azioni")), p)
    return pl.read_parquet(p)


class Lavoro(NamedTuple):
    """Un asset non crypto, con i prezzi del titolo (yahoo) o dello strumento (okx)."""
    root: Path
    base: str
    cat: str
    dati: str
    n: int
    stima: float


def barre_altro(w: Lavoro) -> tuple[dict[str, pl.DataFrame], list[int], pl.DataFrame | None]:
    """Candele, istanti in cui il prezzo si rompe (scadenze o split) e funding."""
    if w.dati == "yahoo":
        b = barre_yahoo(w.root, w.base, w.cat)
        return b, borsa.stacchi(b["1h"]) if w.cat != "azioni" else [], None
    return *barre_okx(w.root, w.base), funding(w.root).filter(pl.col("key") == f"{w.base}-USDT-SWAP")


def percorsi_altro(w: Lavoro, b: dict[str, pl.DataFrame], f: pl.DataFrame | None):
    """(quali occasioni, candele da seguire, opzioni per `esiti.calcola`)."""
    com = dict(costo_lato=costo_lato(w.root, w.base, w.cat), fine_dati=FINE_DATI, stima_giorno=w.stima, funding=f)
    if w.dati == "okx":
        return [(pl.lit(True), esiti.Percorso.da(bars.load(w.root, INIZIO_ALTRI, FINE_DATI, [f"{w.base}-USDT-SWAP"])), com)]
    com |= dict(orologio=regole.senza_fine_settimana, attesa=ATTESA_BORSA, continuo=False)
    inizio = b["1h"]["ts"][0]
    out = [(pl.col("t") >= inizio, esiti.Percorso.da(b["1h"]), com)]
    if w.cat == "azioni":
        out.append((pl.col("t") < inizio - 11 * DAY, esiti.Percorso.da(b["1d"].filter(pl.col("ts") < inizio)), com))
    return out


def _altro(w: Lavoro, tutte: bool = False) -> tuple[pl.DataFrame, pl.DataFrame] | None:
    root, base, cat, dati, n, _ = w
    merc, (b, rotture, f) = _guida(root, dati), barre_altro(w)
    if b["1h"].height < 30:
        return None
    c = candidati.trova(b, cat).with_columns(rango=pl.lit(None, pl.Int64))
    if dati == "okx" and rotture:  # il trade si segue sui prezzi veri, non su quelli corretti per lo split
        veri = borsa.okx(root, base, INIZIO_ALTRI, FINE_DATI)
        veri = pl.concat([x.select("close_ts", vero="c") for x in veri.values()]).unique("close_ts").sort("close_ts")
        c = c.sort("t").join_asof(veri, left_on="t", right_on="close_ts", strategy="backward").with_columns(prezzo="vero").drop("vero", "close_ts", strict=False)
    c = _con_atr(c, b).with_columns(id=pl.int_range(pl.len()) + n * 1_000_000)
    if c.is_empty():
        return None
    v = variabili.calcola(c, b, merc, f, cat)
    ch = {k: b[k]["close_ts"].to_numpy() for k in ("1h", "1d")}
    parti = [esiti.calcola(c.filter(quali), p, chiusure=ch, **com) for quali, p, com in percorsi_altro(w, b, f)]
    e, t = pl.concat([x[0] for x in parti]), pl.concat([x[1] for x in parti])
    e = senza_stacchi(c.select("id", "t").join(e, on="id"), rotture, b["1h"]["close_ts"].to_list()).drop("t")
    testa = c.select("id", asset=pl.lit(base), dati=pl.lit(dati), t="t", atr="atr", prezzo="prezzo")
    ing = pl.concat([testa, v], how="horizontal").join(e, on="id")
    _, q = _unisci(e, t, c.with_columns(asset=pl.lit(base), dati=pl.lit(dati)), tutte)
    return ing, _riga_tenuta(q, variabili.calcola(q, b, merc, f, cat)) if q.height else pl.DataFrame()


def lavori_altri(root: Path) -> list[Lavoro]:
    f = funding(root)
    classi = _classi(root)
    per_classe = {k: stima_giorno(f.filter(pl.col("key").is_in([f"{b}-USDT-SWAP" for b, c in classi.items() if c == k]))) for k in set(classi.values())}
    lavori = []
    for n, (base, cat) in enumerate(sorted(classi.items())):
        if base not in FUORI_YAHOO and yahoo.path(base, "1h", root).exists():
            lavori.append(Lavoro(root, base, cat, "yahoo", 2 * n, per_classe[cat]))
        lavori.append(Lavoro(root, base, cat, "okx", 2 * n + 1, per_classe[cat]))
    return lavori


def costruisci_altri(root: Path, log) -> None:
    for p in (root / "occasioni" / "altri").glob("mercato_*.parquet"):
        p.unlink()
    for d in ("yahoo", "okx"):
        _guida(root, d)
    with ProcessPoolExecutor(PROCESSI) as ex:
        r = [x for x in ex.map(_altro, lavori_altri(root)) if x]
    i, t = pl.concat([x[0] for x in r]), pl.concat([x[1] for x in r if x[1].height])
    log(f"occasioni degli altri asset: {i.height:,}, righe di tenuta: {t.height:,}")
    salva(i.sort("t", "id"), "altri", "ingressi", root)
    salva(t.sort("t", "id"), "altri", "tenuta", root)


def costruisci(root: Path = settings.DATA, log=print) -> None:
    os.environ["POLARS_MAX_THREADS"] = "2"  # per i processi figli: il PC resta usabile
    (root / "serie" / "funding.parquet").unlink(missing_ok=True)  # si rilegge: potrebbero esserci giornate nuove
    borsa.costruisci(root, _classi(root), INIZIO_ALTRI, FINE_DATI, log)
    serie.costruisci(root, INIZIO_CRYPTO, FINE_DATI, log)
    costruisci_altri(root, log)
    costruisci_crypto(root, log)
