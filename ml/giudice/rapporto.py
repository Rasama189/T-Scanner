"""Controlli sugli esempi veri e rapporto della tappa 2. Nessuna statistica sugli esiti del periodo sigillato."""
from __future__ import annotations

import math
import sqlite3
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import polars as pl

from ml import settings
from ml.dati import bars
from ml.dati.serie import DAY, H1, H4
from ml.giudice import blocchi, esiti, insieme, regole, variabili as V

NOMI = {"trend_1h": "Trend 1h", "revert_1h": "Ritorno al VWAP 1h", "soldiers_15m": "3 soldati/corvi 15m", "orb_ny_15m": "ORB New York 15m",
        "alphatrend_4h": "AlphaTrend 4h", "trsi_crypto": "Triple RSI crypto 1g", "trsi_stock": "Triple RSI azioni 1g"}
NUMERI = [c for c in V.INGRESSO if c not in ("fonte", "rif", "classe", "rango")]


def media(d: pl.DataFrame, col: str) -> tuple[float, float]:
    """Media e semiampiezza dell'intervallo al 95%, con errori raggruppati per settimana."""
    m = d[col].mean()
    s = d.group_by(pl.col("t") // (7 * DAY)).agg(s=(pl.col(col) - m).sum())["s"]
    return m, 1.96 * math.sqrt((s**2).sum()) / d.height


def ritrovati(scanner: pl.DataFrame, nostri: pl.DataFrame, tolleranza: int) -> pl.DataFrame:
    n = nostri.select("asset", "fonte", "lato", t="t", _t="t").sort("t")
    return scanner.sort("t").join_asof(n, on="t", by=["asset", "fonte", "lato"], strategy="nearest", tolerance=tolleranza,
                                       check_sortedness=False).with_columns(trovato=pl.col("_t").is_not_null()).drop("_t")


# ------------------------------------------------------------------ controlli sui dati veri
def _scarto(a: pl.DataFrame, b: pl.DataFrame) -> tuple[float, str]:
    """La differenza più grande fra due righe di variabili, e dove."""
    peggio = (0.0, "")
    for c in NUMERI:
        x, y = a[c][0], b[c][0]
        s = 0.0 if x == y else math.inf if x is None or y is None else abs(x - y) / max(1.0, abs(y))
        peggio = max(peggio, (s, c))
    return peggio


def _rifai(a: tuple[Path, str, str, list[dict]]) -> list[tuple[float, str, float, str]]:
    """Variabili di alcune occasioni rifatte con le sole candele chiuse a quell'istante, e (crypto) con gli ultimi 400 giorni."""
    root, asset, dati, righe = a
    crypto, out = "-USDT-SWAP" in asset, []
    f = insieme.funding(root).filter(pl.col("key") == (asset if crypto else f"{asset}-USDT-SWAP"))
    if crypto:
        merc, vite = pl.read_parquet(root / "occasioni" / "crypto" / "mercato.parquet"), insieme._vite(root, asset)
    else:
        cat, merc = insieme._classi(root)[asset], insieme._guida(root, dati)
        vite = [insieme.barre_yahoo(root, asset, cat) if dati == "yahoo" else insieme.barre_okx(root, asset)[0]]
        f = None if dati == "yahoo" else f
    for r in righe:
        t = r["t"]
        q = pl.DataFrame([{k: r[k] for k in ("t", "lato", "fonte", "rif", "rango")}])
        prove = [{k: x.filter(pl.col("close_ts") <= t) for k, x in vite[r.get("vita") or 0].items()}]
        if crypto:
            prove.append(insieme._barre(prove[0]["15m"].filter(pl.col("ts") >= t // DAY * DAY - V.STORIA_GIORNI * DAY)))
        x = [V.calcola(q, z, merc.filter(pl.col("close_ts") <= t), f if f is None else f.filter(pl.col("ts") <= t), r["classe"]) for z in prove]
        salvata = pl.DataFrame([r], infer_schema_length=1)
        out.append((*_scarto(x[0], salvata), *_scarto(x[-1], salvata)))
    return out


def _passo_passo(a: tuple[Path, dict]) -> bool:
    """Un trade rifatto minuto per minuto con le regole usate dal vivo."""
    root, r = a
    m = bars.load(root, r["ingresso_ts"], r["ingresso_ts"] + 11 * DAY, [r["asset"]])
    t = regole.Trade(r["lato"], r["ingresso_ts"], m["o"][0], r["atr"])
    for ts, o, h, l, c in m.select("ts", "o", "h", "l", "c").iter_rows():
        u = t.candela(ts, o, h, l, c)
        if u:
            return (u.ts, u.motivo) == (r["uscita_ts"], r["motivo"]) and math.isclose(t.r(u.prezzo), r["r_lordo"], abs_tol=1e-9)
    return r["motivo"] == "fuori listino"


def _mercato_tagliato(a: tuple[Path, str, int]) -> pl.DataFrame:
    root, key, t = a
    return insieme._ore_crypto((root, key)).filter(pl.col("close_ts") <= t)


def mescolati(d: pl.DataFrame, gruppo: str, seme: int = 1) -> float:
    """Regressione semplice allenata su esiti rimescolati: fuori campione la correlazione deve essere circa zero."""
    X = d.select((pl.col(c).cast(pl.Float64).fill_null(0).clip(-20, 20)) for c in NUMERI).to_numpy()
    X = np.column_stack([(X - X.mean(0)) / np.where(X.std(0) > 0, X.std(0), 1), np.ones(len(X))])
    y = np.random.default_rng(seme).permutation(d["r_netto"].to_numpy())
    z, out = d.select("t", "uscita_ts").with_row_index("i"), []
    for b in blocchi.schema(gruppo):
        al, _, pr = blocchi.dividi(z, b)
        w = np.linalg.lstsq(X[al["i"]], y[al["i"]], rcond=None)[0]
        out.append(np.corrcoef(X[pr["i"]] @ w, y[pr["i"]])[0, 1])
    return float(np.mean(out))


def segnali_scanner(root: Path) -> pl.DataFrame:
    """Segnali salvati dallo scanner negli X-Perp (sola lettura), per confrontarli con i nostri sul perpetual USDT."""
    c = sqlite3.connect(f"file:{(settings.ROOT / 'data' / 'scanner.db').as_posix()}?mode=ro", uri=True)
    r = c.execute("SELECT inst, profile, side, close_ts FROM signals WHERE confirmed=1 AND profile<>'ema_vwap_3m' AND close_ts<?",
                  (insieme.FINE_DATI,)).fetchall()
    c.close()
    return pl.DataFrame([(i.split("-")[0], f"segnale:{p}", 1 if s == "long" else -1, t) for i, p, s, t in r],
                        schema=["asset", "fonte", "lato", "t"], orient="row")


def controlli(root: Path, quanti: int = 96) -> dict:
    d = insieme.leggi("crypto", root=root)
    camp = d.sample(quanti, seed=11)
    altri = insieme.leggi("altri", root=root).sample(quanti, seed=13)
    gruppi = [[(root, *k, x.to_dicts()) for k, x in z.partition_by("asset", "dati", as_dict=True).items()] for z in (camp, altri)]
    trade = d.sample(quanti, seed=12).select("asset", "lato", "atr", "ingresso_ts", "uscita_ts", "motivo", "r_lordo").to_dicts()
    t = int(camp["t"].max()) // H1 * H1  # il quadro del mercato si aggiorna a ogni ora
    keys = insieme._universo(root)["key"].unique().to_list()
    with ProcessPoolExecutor(6) as ex:
        v, va = ([x for r in ex.map(_rifai, g) for x in r] for g in gruppi)
        p = list(ex.map(_passo_passo, [(root, r) for r in trade], chunksize=4))
        ore = [x for x in ex.map(_mercato_tagliato, [(root, k, t) for k in keys], chunksize=8) if x.height]
        btc = pl.concat([b["1h"] for b in insieme._vite(root, "BTC-USDT-SWAP")]).filter(pl.col("close_ts") <= t)
    m = V.mercato(btc, ore).filter(pl.col("close_ts") == t)
    s = pl.read_parquet(root / "occasioni" / "crypto" / "mercato.parquet").filter(pl.col("close_ts") == t)
    merc = max(abs((m[c][0] or 0) - (s[c][0] or 0)) for c in m.columns[1:])
    return {"n": len(v), "taglio": max(x[:2] for x in v), "taglio_altri": max(x[:2] for x in va), "vivo": max(x[2:] for x in v), "passo": sum(p), "n_passo": len(p), "mercato": merc,
            "mescolati": {g: mescolati(insieme.leggi(g, root=root), g) for g in ("crypto", "altri")}}


def confronto_scanner(root: Path) -> pl.DataFrame:
    """Le occasioni si leggono senza esiti: qui serve solo sapere se il segnale c'è."""
    parti = []
    for g in ("crypto", "altri"):
        for sig in (False, True):
            x = pl.scan_parquet(insieme._file(root, g, "ingressi", sig)).select("asset", "dati", "fonte", "lato", "t").filter(
                (pl.col("t") > insieme.FINE_DATI - 40 * DAY) & (pl.col("dati") == "okx")).collect()
            parti.append(x.with_columns(pl.col("asset").str.split("-").list.first()))
    nostri = pl.concat(parti)
    s = segnali_scanner(root)
    mese = insieme._universo(root).filter(pl.col("month") == pl.col("month").max())["key"].str.split("-").list.first().to_list()
    altri = [b for b, in pl.read_parquet(root / "non_crypto.parquet").select("base").iter_rows()]
    s = s.filter(pl.col("asset").is_in(mese + altri) & (pl.col("t") >= insieme._ms(2026, 12, 1)))
    x = pl.concat([ritrovati(s.filter(pl.col("fonte").str.contains(p)), nostri, tol) for p, tol in (("15m|1h", H1), ("4h", H4), ("trsi", DAY))])
    return x.with_columns(gruppo=pl.when(pl.col("asset").is_in(altri)).then(pl.lit("altri")).otherwise(pl.lit("crypto")))


# ------------------------------------------------------------------ rapporto
def _n(v, dec=2, segno=False) -> str:
    if v is None:
        return "–"
    return f"{v:{'+' if segno else ''},.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _riga(nome: str, d: pl.DataFrame) -> str:
    m, i = media(d, "r_netto")
    return (f"| {nome} | {_n(d.height, 0)} | {_n((d['r_netto'] > 0).mean() * 100, 0)}% | {_n(d['r_lordo'].mean(), 3, True)} | "
            f"{_n(d['r_costi'].mean(), 3, True)} | {_n(d['r_funding'].mean(), 3, True)} | **{_n(m, 3, True)}** (± {_n(i, 3)}) | {_n(d['r_stress'].mean(), 3, True)} |")


TESTA = ["| | Occasioni | In utile | Prima dei costi | Costi | Funding | Netto medio | Costi × 1,5 |", "|---|---|---|---|---|---|---|---|"]


def report(root: Path = settings.DATA) -> str:
    k, conf = controlli(root), confronto_scanner(root)
    D = lambda ms: datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%d/%m/%Y")
    anno = pl.from_epoch("t", time_unit="ms").dt.year()
    L = ["# Tappa 2: le occasioni", "", f"Generato il {datetime.now():%Y-%m-%d %H:%M}.", "",
         "Ogni occasione è un segnale dello scanner ricostruito sullo storico, con ciò che si sapeva in quell'istante e com'è andata. "
         "Qui **non c'è ancora nessun modello**: sono i segnali presi tutti, senza scegliere. È il punto di partenza che il giudice dovrà battere.", "",
         "1 R = quanto si rischia nel trade (la distanza dello stop, 2 ATR). +0,10 R con 100 $ di rischio sono 10 $.", ""]
    nomi = {"crypto": "Crypto", "altri": "Azioni, ETF, indici e materie prime"}
    for g in ("crypto", "altri"):
        d, h = insieme.leggi(g, root=root), insieme.leggi(g, "tenuta", root=root)
        sig = pl.scan_parquet(insieme._file(root, g, "ingressi", True)).select(pl.len()).collect().item()
        L += [f"## {nomi[g]}", "",
              f"- {_n(d.height, 0)} occasioni visibili su {d['asset'].n_unique()} asset, dal {D(d['t'].min())} al {D(d['t'].max())}. "
              f"Altre {_n(sig, 0)} sono sigillate (dal {D(blocchi.SIGILLO[g])}): i loro esiti non compaiono in questo rapporto.",
              f"- {_n(h.height, 0)} momenti a trade aperto, per imparare quando restare e quando uscire.",
              "- Come finiscono: " + ", ".join(f"{m} {_n(n / d.height * 100, 0 if n / d.height > .01 else 1)}%" for m, n in d['motivo'].value_counts(sort=True).iter_rows())
              + f". Durata mediana {_n(d['ore'].median(), 0)} ore.",
              f"- Funding stimato (dato mancante): {_n(d['funding_stimato'].mean() * 100, 1)}% delle occasioni.", ""]
        gruppi = [("okx", "")] if g == "crypto" else [("yahoo", "Prezzi del titolo (Yahoo)"), ("okx", "Prezzi dello strumento OKX, dal 2026")]
        for dati, titolo in gruppi:
            x = d.filter(pl.col("dati") == dati)
            L += ([f"**{titolo}**", ""] if titolo else []) + TESTA
            L += [_riga(NOMI[f.split(":")[1]], y) for (f,), y in sorted(x.partition_by("fonte", as_dict=True).items())] + [_riga("Tutti", x), ""]
        x = d.filter(pl.col("dati") == gruppi[0][0])
        L += ["Per anno:", ""] + TESTA + [_riga(str(a), y) for (a,), y in sorted(x.with_columns(_y=anno).partition_by("_y", as_dict=True).items()) if y.height >= 50] + [""]
        for nome, y in (("Long", x.filter(pl.col("lato") > 0)), ("Short", x.filter(pl.col("lato") < 0))):
            L.append(f"- {nome}: {_n(y.height, 0)} occasioni, netto medio {_n(y['r_netto'].mean(), 3, True)} R.")
        L.append("")
    v = k["taglio"], k["vivo"]
    L += ["## Controlli sui dati veri", "",
          f"- **Nessuna informazione dal futuro.** {k['n']} occasioni a caso ricalcolate con le sole candele già chiuse: differenza massima {v[0][0]:.0e}. "
          f"Sugli altri asset, altre {k['n']}: {k['taglio_altri'][0]:.0e}. "
          f"Lo stesso per il quadro generale del mercato: {k['mercato']:.0e}.",
          f"- **Storico = dal vivo.** Le stesse, con solo gli ultimi 400 giorni di candele come avrà il modulo acceso: differenza massima {v[1][0]:.0e}"
          + (f" ({v[1][1]})." if v[1][1] else "."),
          f"- **Trade rifatti minuto per minuto** con le regole che userà dal vivo: {k['passo']} su {k['n_passo']} identici.",
          f"- **Esiti mescolati.** Una regressione semplice allenata su esiti rimescolati non prevede nulla: correlazione {_n(k['mescolati']['crypto'], 3, True)} "
          f"sulle crypto, {_n(k['mescolati']['altri'], 3, True)} sugli altri. Se restasse un vantaggio, ci sarebbe un errore.", "",
          "**Confronto con lo scanner vero, dicembre 2026.** Lo scanner lavora sugli X-Perp, il modulo impara dai perpetual USDT, che hanno più storia e più scambi. "
          "Quanti segnali dello scanner compaiono anche qui (stesso asset, stesso lato, al massimo una candela di differenza):", "",
          "| Profilo | Gruppo | Segnali dello scanner | Ritrovati |", "|---|---|---|---|"]
    for f, g, n, t in conf.group_by("fonte", "gruppo").agg(pl.len(), pl.col("trovato").mean()).sort("fonte", "gruppo").iter_rows():
        L.append(f"| {NOMI[f.split(':')[1]]} | {g} | {n} | {_n(t * 100, 0)}% |")
    L += ["", CONFRONTO, "", "## Cosa guarda il giudice", "", f"{len(V.INGRESSO)} variabili all'ingresso, {len(V.TENUTA)} a trade aperto. Il nome dell'asset non c'è: deve imparare comportamenti, non ticker.", ""]
    L += [f"- `{c}`: {V.DESCRIZIONI[c]}" for c in V.TENUTA]
    return "\n".join(L) + "\n" + LIMITI


CONFRONTO = """Nei casi provati la differenza viene dallo strumento, non dalle regole. Prova del 29 dicembre sulle candele degli stessi X-Perp (BTC, ETH, SOL, XRP, DOGE; Trend 1h e Ritorno al VWAP): ritrovati 26 segnali su 26. Su TSLA 9 su 11: per i 2 mancanti la causa non è stata cercata. Gli altri profili non sono stati provati così. Gli X-Perp hanno pochi scambi e il loro VWAP è diverso; per le azioni conta anche l'orario, perché lo scanner guarda le candele di giorno e di notte e il modulo solo quelle a borsa aperta.

**Conseguenza per la tappa 4:** dal vivo il modulo deve cercare le occasioni sulle stesse candele da cui ha imparato (perpetual USDT, orari di borsa) e poi aprire sull'X-Perp. I segnali dello scanner che non ritrova vanno mostrati, ma giudicati con più cautela."""


LIMITI = """
## Da tenere a mente

- Le occasioni si sovrappongono: più segnali nello stesso momento, sullo stesso asset o su asset che si muovono insieme. Il netto medio non è il rendimento di un conto.
- L'uscita qui è quella di controllo (stop a 2 ATR, 48 ore senza un nuovo miglior prezzo, massimo 10 giorni), non quella propria di ogni profilo.
- I parametri dei profili sono stati scelti in gran parte su dati 2024-2026: i risultati di quegli anni sono più rosei del dovuto.
- **Azioni scelte col senno di poi:** sono quelle che OKX ha quotato nel 2026, spesso perché salite molto. Nel passato i long risultano favoriti; per le crypto invece l'elenco è rifatto mese per mese, monete morte comprese.
- **Lo stop si considera eseguito al suo prezzo**, più lo slittamento. Nel minuto in cui scatta, però, il prezzo va oltre in media di 0,08-0,13 R (misurato su maggio 2022, agosto 2023 e ottobre 2025): nei crolli l'esecuzione vera sarebbe peggiore.
- Gli spread vengono da una sola sera di misure. Per le monete senza X-Perp si usa un valore prudente.
- Il funding dei titoli Yahoo non esiste: si usa la mediana osservata su OKX, vicina a zero. Quello vero in media costa poco di più.
- Yahoo: fuori US500 e US100 (doppioni di SPY e QQQ) e il Brent, che alterna due scadenze. Per metalli e petrolio si scartano i trade che toccano uno stacco di prezzo.
- Con i prezzi Yahoo i trade si seguono ora per ora, non minuto per minuto, e prima del 2024 giorno per giorno.
- Il profilo EMA9/VWAP a 3 minuti è escluso: lo stop sarebbe troppo stretto rispetto ai costi.
"""
