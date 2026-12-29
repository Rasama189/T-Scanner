"""Comandi del modulo ML: python -m ml scarica | catalogo | contratti | yahoo | spread | rapporto | occasioni | rapporto2 | giudice | rapporto3 | versione | analisi | vivo"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from logging.handlers import RotatingFileHandler

import httpx
import polars as pl

from ml import settings
from ml.dati import bulk, catalog, contracts, quality, spreads, yahoo
from ml.dati.registry import Registry

PASSI = ("ingressi", "tenuta", "giudizi", "uscite", "orizzonti")
PASSES, PAUSE = 60, 300  # giri di recupero e attesa fra uno e l'altro: copre anche ore senza rete


def _log() -> None:
    settings.DATA.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=[
        RotatingFileHandler(settings.DATA / "ml.log", maxBytes=3_000_000, backupCount=2, encoding="utf-8")])
    logging.getLogger("httpx").setLevel(logging.WARNING)


def scarica(start: date, end: date) -> int:
    cfg = settings.load()["dati"]
    reg, client = Registry(settings.DATA / "registro.db"), bulk.make_client()
    left = 0
    for n in range(PASSES):
        left = 0
        for kind in ("funding", "candele"):
            r = bulk.run(kind, start, end, cfg["connessioni"], cfg["max_gb"], reg=reg, client=client)
            print(kind, r, flush=True)
            if r["fermato"]:
                return 2
            left += r["errore"]
        if not left:
            return 0
        time.sleep(PAUSE)
    return 1 if left else 0


def scarica_yahoo() -> int:
    cat = pl.read_parquet(settings.DATA / "catalogo.parquet")
    bases = sorted(set(cat.filter((pl.col("kind") == "xperp") & (pl.col("cat") != "crypto"))["base"].to_list()))
    res = yahoo.run(bases)
    miss = {b: r["1h"]["motivo"] for b, r in res.items() if not r["1h"]["n"]}
    print(f"yahoo: {len(bases) - len(miss)} su {len(bases)} con storico orario. Senza: {miss}")
    return 1 if any(w.startswith("errore") for w in miss.values()) else 0


def fotografa_spread(every: int, times: int) -> int:
    client, got = bulk.make_client(), 0
    for i in range(times):
        if i:
            time.sleep(every)
        try:
            got = spreads.sample(client, settings.DATA / "spread.db")
        except httpx.HTTPError as e:
            logging.getLogger("ml.spread").warning("fotografia saltata: %s", e)
    print(f"spread: {got} strumenti nell'ultima fotografia")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="ml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scarica", help="storico OKX: candele 1m e funding")
    p.add_argument("--da", type=date.fromisoformat, default=None)
    p.add_argument("--a", type=date.fromisoformat, default=None)
    sub.add_parser("catalogo", help="strumenti OKX di oggi")
    sub.add_parser("contratti", help="valore dei contratti nel 2021-23, anche delle monete rimosse")
    sub.add_parser("yahoo", help="storico di azioni, indici e materie prime")
    p = sub.add_parser("spread", help="fotografa lo spread degli X-Perp")
    p.add_argument("--ogni", type=int, default=300)
    p.add_argument("--volte", type=int, default=1)
    sub.add_parser("rapporto", help="controllo qualità, scritto in ml/docs/TAPPA1_DATI.md")
    sub.add_parser("occasioni", help="tappa 2: candidati, variabili ed esiti da tutto lo storico")
    sub.add_parser("rapporto2", help="controlli sulle occasioni, scritti in ml/docs/TAPPA2_OCCASIONI.md")
    sub.add_parser("rapporto3", help="verdetto sui 7 criteri, scritto in ml/docs/TAPPA3_GIUDICE.md")
    p = sub.add_parser("giudice", help="tappa 3: il giudice alla prova sui mesi che non ha visto")
    p.add_argument("--gruppo", choices=("crypto", "altri"), default=None)
    p.add_argument("--passo", choices=PASSI, default=None)
    p = sub.add_parser("analisi", help="tappa 4: il modello di «Analizza il trade» e la sua prova")
    p.add_argument("--gruppo", choices=("crypto", "altri"), default=None)
    p.add_argument("--passo", choices=("esempi", "prova", "modello"), default=None)
    p = sub.add_parser("idee", help="tappa 5: le idee proprie del giudice alla prova")
    p.add_argument("--gruppo", choices=("crypto", "altri"), default=None)
    p.add_argument("--passo", choices=("idee", "ingressi", "uscite", "controlli", "rapporto"), default=None)
    sub.add_parser("storico", help="tappa 4: la prova storica nella forma della scheda")
    p = sub.add_parser("vivo", help="tappa 4: i due conti paper dal vivo e la scheda")
    p.add_argument("--padre", type=int, default=0, help="si spegne quando questo processo non c'è più")
    sub.add_parser("versione", help="tappa 4: allena i modelli da usare dal vivo")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # la console di Windows non è UTF-8
    _log()
    if a.cmd == "scarica":
        yesterday = datetime.now(timezone.utc).date() - timedelta(1)
        return scarica(a.da or settings.load()["dati"]["inizio"], a.a or yesterday)
    if a.cmd == "catalogo":
        print(catalog.refresh(bulk.make_client()).group_by("kind", "cat").len().sort("kind", "cat"))
        return 0
    if a.cmd == "contratti":
        d = contracts.refresh(bulk.make_client())
        print(f"contratti: {d['inst'].n_unique()} strumenti, {d['day'].n_unique()} fotografie, {d['day'].min()} → {d['day'].max()}")
        return 0
    if a.cmd == "yahoo":
        return scarica_yahoo()
    if a.cmd == "spread":
        return fotografa_spread(a.ogni, a.volte)
    if a.cmd == "occasioni":
        from ml.giudice import insieme
        insieme.costruisci(log=lambda m: print(f"{datetime.now():%H:%M:%S} {m}", flush=True))
        return 0
    if a.cmd == "giudice":
        from ml.giudice import prova
        os.environ["POLARS_MAX_THREADS"] = "2"  # per i processi figli: il PC resta usabile
        for passo in [a.passo] if a.passo else PASSI:
            for g in [a.gruppo] if a.gruppo else ("altri", "crypto"):
                prova.esegui(g, passo, log=lambda m: print(f"{datetime.now():%H:%M:%S} {g} {passo}: {m}", flush=True))
        return 0
    if a.cmd == "analisi":
        from ml.vivo import analisi
        os.environ["POLARS_MAX_THREADS"] = "2"
        dillo = lambda m: print(f"{datetime.now():%H:%M:%S} {m}", flush=True)
        for g in [a.gruppo] if a.gruppo else ("altri", "crypto"):
            if a.passo in (None, "esempi"):
                dillo(f"{g}: {analisi.costruisci(settings.DATA, g).height:,} esempi")
            if a.passo in (None, "prova"):
                analisi.prova(settings.DATA, g, log=lambda m: dillo(f"{g} {m}"))
            if a.passo in (None, "modello"):
                analisi.definitivo(settings.DATA, g)
                dillo(f"{g}: modello pronto")
        if all((analisi.cartella(settings.DATA, g) / "prova.parquet").exists() for g in ("crypto", "altri")):
            from ml.vivo import parere
            (settings.ROOT / "ml" / "docs" / "TAPPA4_ANALISI.md").write_text(parere.rapporto(), encoding="utf-8", newline="\n")
        return 0
    if a.cmd == "idee":
        from ml.giudice import idee
        if a.passo in (None, "rapporto"):
            from ml.giudice import rapporto5
        os.environ["POLARS_MAX_THREADS"] = "2"
        for passo in [a.passo] if a.passo else (*idee.PASSI, "rapporto"):
            if passo == "rapporto":
                (settings.ROOT / "ml" / "docs" / "TAPPA5_IDEE.md").write_text(rapporto5.report(), encoding="utf-8", newline="\n")
                continue
            for g in [a.gruppo] if a.gruppo else ("altri", "crypto"):
                idee.esegui(g, passo, log=lambda m: print(f"{datetime.now():%H:%M:%S} {g} {passo}: {m}", flush=True))
        return 0
    if a.cmd == "versione":
        from ml.vivo import modelli
        for g in modelli.GRUPPI:
            modelli.costruisci(g)
            print(f"{datetime.now():%H:%M:%S} {g}: versione pronta", flush=True)
        a.cmd = "storico"
    if a.cmd == "vivo":
        from ml.vivo import api
        return api.avvia(a.padre)
    if a.cmd == "storico":
        from ml.vivo import storico
        os.environ["POLARS_MAX_THREADS"] = "4"
        for c in storico.costruisci()["criteri"]:
            print(c["nome"], *(f"  {v['nome']} {v['ottenuto']}: {'sì' if v['passa'] else 'no'}" for v in c["voci"]), sep="\n")
        return 0
        return 0
    if a.cmd == "rapporto3":
        from ml.giudice import rapporto3
        os.environ["POLARS_MAX_THREADS"] = "2"
        (settings.ROOT / "ml" / "docs" / "TAPPA3_GIUDICE.md").write_text(rapporto3.report(), encoding="utf-8", newline="\n")
        return 0
    if a.cmd == "rapporto2":
        from ml.giudice import rapporto
        (settings.ROOT / "ml" / "docs" / "TAPPA2_OCCASIONI.md").write_text(rapporto.report(), encoding="utf-8", newline="\n")
        return 0
    (settings.ROOT / "ml" / "docs" / "TAPPA1_DATI.md").write_text(quality.report(), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
