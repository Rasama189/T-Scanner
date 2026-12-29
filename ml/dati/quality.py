"""Controlli sui dati della tappa 1 e rapporto in parole semplici."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import polars as pl

from ml import settings
from ml.dati import bars, contracts, spreads, universe, yahoo
from ml.dati.registry import Registry

HOUR = 3_600_000
LIMITS = """
## Da tenere a mente

- **Indici e materie prime su Yahoo sono future.** Contengono qualche prezzo sbagliato (30/10/2026: US500 apre un'ora a
  7.754 dopo una chiusura a 7.559, mentre SPY è fermo) e un gradino a ogni cambio di scadenza. Nella tappa 2 quelle ore
  vanno riconosciute ed escluse, non imparate.
- **Dal 2/9/2023 al 18/7/2024 OKX segna le candele come non concluse**, ma sono complete: confrontate con lo storico
  ufficiale su BTC e DOGE in tre giornate, tutti i minuti sono identici.
- **Prima del 21/8/2023 il valore dei contratti viene da un archivio pubblico** delle risposte OKX
  (crypto-crawler/crypto-market-raw-data). Sulle 134 monete confrontabili coincide sempre con quello misurato nei file.
- **Lo spread è misurato in una sola sera** (28/12/2026, dalle 19:51 alle 00:48, ora italiana): le liste qui sopra sono provvisorie.
"""
BLOCK = 30  # giornate per volta
MIN_HOURS = 100  # sotto 100 rendimenti orari in comune non si giudica


def compare(y: pl.DataFrame, okx: pl.DataFrame) -> dict:
    """Yahoo contro OKX: prezzi d'apertura negli stessi istanti e rendimenti fra ore consecutive (notti escluse).

    `rapporto` è il prezzo OKX diviso quello Yahoo: 1 se coincidono, il cambio per i titoli in valuta locale. Lo scarto
    si misura attorno a quel rapporto, perché al modello servono i movimenti e non il livello."""
    d = (y.select("ts", y="o").join(okx.select("ts", x="o"), on="ts").sort("ts")
         .with_columns(dt=pl.col("ts").diff(), ry=pl.col("y").pct_change(), rx=pl.col("x").pct_change()))
    r = d.filter(pl.col("dt") == HOUR)
    if r.height < MIN_HOURS:
        return {"n": r.height, "corr": None, "scarto_pct": None, "rapporto": None}
    ratio = d["x"] / d["y"]
    mid = ratio.median()
    return {"n": r.height, "corr": r.select(pl.corr("ry", "rx")).item(), "rapporto": mid,
            "scarto_pct": 100 * (ratio / mid - 1).abs().median()}


def days(reg: Registry, kind: str, start: date, end: date) -> dict:
    st = {r["giorno"]: r["stato"] for r in reg.rows(kind)}
    all_ = [(start + timedelta(n)).isoformat() for n in range((end - start).days + 1)]
    return {"ok": sum(st.get(d) == "ok" for d in all_), "assente": [d for d in all_ if st.get(d) == "assente"],
            "errore": [d for d in all_ if st.get(d) == "errore"], "mai_provati": [d for d in all_ if d not in st]}


def _spans(ds: list[str]) -> str:
    """Date raggruppate in intervalli: 2021-10-01 → 2022-01-16 (108)."""
    out: list[list[date]] = []
    for d in map(date.fromisoformat, ds):
        if out and d - out[-1][1] == timedelta(1):
            out[-1][1] = d
        else:
            out.append([d, d])
    txt = [f"{a}" if a == b else f"{a} → {b} ({(b - a).days + 1})" for a, b in out]
    return ", ".join(txt[:12]) + (f" e altri {len(txt) - 12} intervalli" if len(txt) > 12 else "") if txt else "nessuno"


def non_crypto(root: Path, cat: pl.DataFrame) -> pl.DataFrame:
    """Per ogni asset non crypto: storico Yahoo e accordo con il perpetual OKX negli ultimi 60 giorni archiviati."""
    x = cat.filter((pl.col("kind") == "xperp") & (pl.col("cat") != "crypto")).unique("base").sort("base")
    stems = sorted(p.stem for p in (root / "okx" / "candele").glob("*.parquet"))
    end = int(datetime.combine(date.fromisoformat(stems[-1]), datetime.min.time(), timezone.utc).timestamp() * 1000) + 16 * HOUR
    okx = bars.load(root, end - 60 * 24 * HOUR, end, [f"{b}-USDT-SWAP" for b in x["base"]])
    rows = []
    for base, kind in x.select("base", "cat").iter_rows():
        p = {b: yahoo.path(base, b, root) for b in yahoo.BAR_MS}
        h, d = (pl.read_parquet(p[b]) if p[b].exists() else None for b in ("1h", "1d"))
        c = compare(h, okx.filter(pl.col("key") == f"{base}-USDT-SWAP")) if h is not None else {
            "n": 0, "corr": None, "scarto_pct": None, "rapporto": None}
        rows.append((base, kind, h["ts"][0] if h is not None else None, h.height if h is not None else 0,
                     d.height if d is not None else 0, c["n"], c["corr"], c["scarto_pct"], c["rapporto"]))
    return pl.DataFrame(rows, schema={"base": pl.String, "cat": pl.String, "da": pl.Int64, "ore": pl.Int64, "giorni": pl.Int64,
                                      "comuni": pl.Int64, "corr": pl.Float64, "scarto_pct": pl.Float64,
                                      "rapporto": pl.Float64}, orient="row")


def issues(root: Path, keys: list[str]) -> pl.DataFrame:
    """Buchi e anomalie delle monete dell'universo, a blocchi di giornate per non riempire la memoria."""
    files = sorted((root / "okx" / "candele").glob("*.parquet"))
    return bars.join_blocks([bars.problems(bars.scan(files[i:i + BLOCK], keys).collect()) for i in range(0, len(files), BLOCK)])


def report(root: Path = settings.DATA) -> str:
    cfg = settings.load()
    reg = Registry(root / "registro.db")
    cat = pl.read_parquet(root / "catalogo.parquet")
    start, end = cfg["dati"]["inizio"], datetime.now(timezone.utc).date() - timedelta(1)
    s = universe.summary(root)
    snaps = contracts.load(root)
    u = cfg["universo"]
    noncry = set(cat.filter(pl.col("cat") != "crypto")["base"].to_list())
    uni = universe.monthly(universe.daily_usd(s, snaps), u["crypto_top"], u["giorni_volume"], u["eta_minima_giorni"], noncry)
    uni.write_parquet(root / "universo.parquet")
    keys = uni["key"].unique().sort().to_list()
    iss = issues(root, keys)
    nc = non_crypto(root, cat)
    nc.write_parquet(root / "non_crypto.parquet")
    sp = spreads.medians(root / "spread.db")
    D = lambda ms: datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d") if ms else "–"
    L = ["# Tappa 1: i dati", "", f"Generato il {datetime.now():%Y-%m-%d %H:%M}. Periodo chiesto: {start} → {end}.", "", "## Storico OKX", ""]
    for kind in ("candele", "funding"):
        g = days(reg, kind, start, end)
        L += [f"- **{kind.capitalize()}**: {g['ok']} giornate buone. Assenti su OKX: {_spans(g['assente'])}. "
              f"In errore: {_spans(g['errore'])}. Mai provate: {_spans(g['mai_provati'])}."]
    alive = set(s.filter(pl.col("day") >= s["day"].max() - timedelta(2))["key"].to_list())
    gone = [k for k in keys if k not in alive]
    unk = universe.unknown(s, snaps)
    tot = iss.select(pl.col("rows", "gaps", "missing", "stops", "bad", "jumps").sum()).row(0, named=True)
    L += ["", "## Universo crypto", "",
          f"- {uni['month'].n_unique()} mesi, da {uni['month'].min()} a {uni['month'].max()}, {len(keys)} monete diverse, "
          f"di cui {len(gone)} oggi fuori listino: {', '.join(k.split('-')[0] for k in gone)}.",
          f"- Candele 1m delle monete scelte: {tot['rows']:,}. Buchi {tot['gaps']:,}, minuti mancanti {tot['missing']:,}, "
          f"candele impossibili {tot['bad']}, salti oltre il 30% in un minuto {tot['jumps']}.",
          f"- Tolte dal listino e poi tornate: {', '.join(k.split('-')[0] for k in iss.filter(pl.col('stops') > 0)['key']) or 'nessuna'}. "
          "Dopo il ritorno ripartono da zero.",
          f"- Strumenti esclusi perché non si conosce il valore del contratto: {len(unk)} ({', '.join(k.split('-')[0] for k in unk) or '–'}).", "",
          "| Moneta | Minuti mancanti | Fuori listino (volte) | Impossibili | Salti |", "|---|---|---|---|---|"]
    L += [f"| {r['key']} | {r['missing']:,} | {r['stops']} | {r['bad']} | {r['jumps']} |" for r in iss.sort(
        ["bad", "jumps", "stops", "missing"], descending=True).head(15).iter_rows(named=True)
        if r["missing"] or r["stops"] or r["bad"] or r["jumps"]]
    good = nc.filter((pl.col("corr") >= 0.9) & (pl.col("scarto_pct") <= 0.5))
    judged = nc.filter(pl.col("corr").is_not_null())
    apart = judged.filter(~pl.col("base").is_in(good["base"].to_list()))["base"].to_list()
    first = s.filter(pl.col("key").is_in([f"{b}-USDT-SWAP" for b in nc["base"]])).group_by("key").agg(pl.col("day").min())["day"]
    L += ["", "## Azioni, ETF, indici e materie prime", "",
          f"- Su OKX esistono da poco: il primo dal {first.min()}, metà dopo il {first.median():%Y-%m-%d}. Il passato più lungo viene da Yahoo.",
          f"- {nc.height} asset, {nc.filter(pl.col('ore') > 0).height} con storico orario Yahoo.",
          f"- Senza storico: {', '.join(nc.filter(pl.col('ore') == 0)['base'].to_list()) or 'nessuno'}.",
          f"- In accordo con OKX negli ultimi 60 giorni (correlazione oraria ≥ 0,9 e scarto ≤ 0,5%): {good.height}. "
          f"Da trattare con cautela: {', '.join(apart) or 'nessuno'}.", "",
          "| Asset | Da | Ore | Giorni | Ore in comune | Correlazione | Scarto % | Prezzo OKX / Yahoo |",
          "|---|---|---|---|---|---|---|---|"]
    f = lambda v, n: "–" if v is None else f"{v:.{n}f}".replace(".", ",")
    L += [f"| {r['base']} | {D(r['da'])} | {r['ore']} | {r['giorni']} | {r['comuni']} | {f(r['corr'], 2)} | {f(r['scarto_pct'], 2)} | {f(r['rapporto'], 4)} |"
          for r in nc.iter_rows(named=True)]
    L += ["", "## Spread degli X-Perp", ""]
    if sp:
        n = max(v["n"] for v in sp.values())
        main = [k for k, v in sp.items() if v["usd24h"] >= 1e6 and v["spread_pct"] <= 0.06]
        expl = [k for k, v in sp.items() if v["usd24h"] >= 1e5 and v["spread_pct"] <= 0.25]
        L += [f"- {len(sp)} strumenti, fino a {n} fotografie ciascuno. Adatti al conto principale: {len(main)}. "
              f"All'esplorazione: {len(expl)}.", f"- Principale: {', '.join(k.split('-')[0] for k in main)}."]
    else:
        L += ["- Nessuna misura ancora."]
    return "\n".join(L) + "\n" + LIMITS
